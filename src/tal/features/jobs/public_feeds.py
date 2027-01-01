"""Bounded readers for public ATS boards with more than one feed shape."""

import html
import json
import math
import re
import time
import xml.etree.ElementTree as ET
import zlib
from contextvars import ContextVar
from dataclasses import replace
from typing import cast
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlparse
from urllib.request import Request, build_opener

from tal.features.jobs.metadata import explicit_country_code, posting_date, text_metadata
from tal.features.jobs.providers import BoardSource, FetchedFeed, FoundJob, NoRedirect, _public_url

MAX_PAGE_BYTES = 16 * 1024 * 1024
MAX_SNAPSHOT_BYTES = 24 * 1024 * 1024
MAX_PAGES = 100
FEED_BUDGET_SECONDS = 150
_feed_deadline: ContextVar[float | None] = ContextVar("feed_deadline", default=None)


def _request(
    url: str, *, body: dict[str, object] | None = None, accept: str = "application/json"
) -> bytes:
    data = json.dumps(body).encode() if body is not None else None
    headers = {
        "Accept": accept,
        "User-Agent": "Tapsey-Job-Scanner/1.0",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"
    deadline = _feed_deadline.get()
    if deadline is not None and time.monotonic() >= deadline:
        raise ValueError("Public job board scan timed out")
    try:
        with build_opener(NoRedirect()).open(
            Request(url, data=data, headers=headers), timeout=30
        ) as response:
            payload = response.read(MAX_PAGE_BYTES + 1)
    except (HTTPError, URLError, TimeoutError) as error:
        raise ValueError("Public job board is unavailable") from error
    if len(payload) > MAX_PAGE_BYTES:
        raise ValueError("Public job board response is too large")
    return cast(bytes, payload)


def _json(payload: bytes) -> dict[str, object]:
    try:
        result = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid JSON job board") from error
    if not isinstance(result, dict):
        raise ValueError("Unexpected JSON job board")
    return result


def _keep_page(pages: list[bytes], data: bytes) -> None:
    if sum(map(len, pages)) + len(data) > MAX_SNAPSHOT_BYTES:
        raise ValueError("Public job board snapshot is too large")
    pages.append(data)


def _xml(payload: bytes) -> ET.Element:
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", payload, re.I):
        raise ValueError("Unsafe XML job board")
    try:
        return ET.fromstring(payload)
    except ET.ParseError as error:
        raise ValueError("Invalid XML job board") from error


def _child(row: ET.Element, *names: str) -> str | None:
    for name in names:
        node = row.find(name)
        if node is not None and node.text and node.text.strip():
            return node.text.strip()
    return None


def _job(
    external_id: object,
    title: object,
    job_url: object,
    *,
    apply_url: object = None,
    location: object = None,
    description: object = None,
    employment_type: object = None,
    work_mode: object = None,
    country_code: object = None,
    workplace_city: object = None,
    workplace_country: object = None,
    posted_at: object = None,
    role_category: object = None,
    seniority: object = None,
    contract_type: object = None,
    salary_min: object = None,
    salary_max: object = None,
    salary_currency: object = None,
    salary_period: object = None,
) -> FoundJob:
    public_job_url = _public_url(job_url)
    public_apply_url = _public_url(apply_url) or public_job_url
    if not external_id or not isinstance(title, str) or not title.strip() or not public_job_url:
        raise ValueError("Incomplete public job row")
    meta = text_metadata(title.strip(), description if isinstance(description, str) else None)

    def amount(value: object) -> float | None:
        try:
            number = float(str(value)) if value is not None and str(value).strip() else None
            return number if number is None or math.isfinite(number) else None
        except (TypeError, ValueError):
            return None

    return FoundJob(
        external_id=str(external_id),
        title=html.unescape(title.strip())[:300],
        location=location[:300] if isinstance(location, str) and location else None,
        work_mode=work_mode[:24] if isinstance(work_mode, str) and work_mode else None,
        employment_type=(
            employment_type[:80] if isinstance(employment_type, str) and employment_type else None
        ),
        description=description[:50_000] if isinstance(description, str) else None,
        job_url=public_job_url,
        apply_url=public_apply_url or public_job_url,
        hiring_countries=explicit_country_code(country_code),
        hiring_worldwide=(
            isinstance(location, str)
            and location.strip().lower() in {"worldwide", "anywhere", "global"}
            and isinstance(work_mode, str)
            and "remote" in work_mode.lower()
        ),
        workplace_city=workplace_city if isinstance(workplace_city, str) else None,
        workplace_country=workplace_country if isinstance(workplace_country, str) else None,
        posted_at=posting_date(posted_at),
        role_category=role_category
        if isinstance(role_category, str) and role_category
        else meta["role_category"],
        seniority=seniority if isinstance(seniority, str) and seniority else meta["seniority"],
        contract_type=contract_type if isinstance(contract_type, str) else None,
        salary_min=amount(salary_min),
        salary_max=amount(salary_max),
        salary_currency=salary_currency if isinstance(salary_currency, str) else None,
        salary_period=salary_period if isinstance(salary_period, str) else None,
        experience_min_years=meta["experience_min_years"],
        visa_sponsorship=meta["visa_sponsorship"],
        relocation=meta["relocation"],
        english_level=meta["english_level"],
    )


def _unique(jobs: list[FoundJob]) -> list[FoundJob]:
    ids: set[str] = set()
    for job in jobs:
        if job.external_id in ids:
            raise ValueError("Duplicate job ID in public feed")
        ids.add(job.external_id)
    return jobs


def _smartrecruiters(source: BoardSource, pages: list[bytes]) -> list[FoundJob]:
    jobs: list[FoundJob] = []
    expected: int | None = None
    for page in range(MAX_PAGES):
        url = (
            f"https://api.smartrecruiters.com/v1/companies/{quote(source.slug)}/postings?"
            + urlencode({"limit": 100, "offset": page * 100, "destination": "PUBLIC"})
        )
        data = _request(url)
        _keep_page(pages, data)
        payload = _json(data)
        rows = payload.get("content")
        total = payload.get("totalFound")
        if not isinstance(rows, list) or not isinstance(total, int) or total < 0:
            raise ValueError("Unexpected SmartRecruiters page")
        if expected is None:
            expected = total
        elif total != expected:
            raise ValueError("SmartRecruiters board changed during pagination")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Unexpected SmartRecruiters row")
            external_id = row.get("id")
            location_data = row.get("location")
            location = None
            if isinstance(location_data, dict):
                location = (
                    ", ".join(
                        str(location_data[key])
                        for key in ("city", "region", "country")
                        if isinstance(location_data.get(key), str) and location_data[key]
                    )
                    or None
                )
            job_url = f"https://jobs.smartrecruiters.com/{source.slug}/{external_id}"
            jobs.append(
                _job(
                    external_id,
                    row.get("name"),
                    job_url,
                    location=location,
                    employment_type=row.get("typeOfEmployment", {}).get("label")
                    if isinstance(row.get("typeOfEmployment"), dict)
                    else None,
                    work_mode=(
                        "Hybrid"
                        if location_data.get("hybrid")
                        else "Remote"
                        if location_data.get("remote")
                        else "Onsite"
                    )
                    if isinstance(location_data, dict)
                    else None,
                    country_code=location_data.get("country")
                    if isinstance(location_data, dict)
                    else None,
                    workplace_city=location_data.get("city")
                    if isinstance(location_data, dict)
                    else None,
                    workplace_country=location_data.get("country")
                    if isinstance(location_data, dict)
                    else None,
                    posted_at=row.get("releasedDate"),
                    role_category=row.get("function", {}).get("label")
                    if isinstance(row.get("function"), dict)
                    else None,
                    seniority=row.get("experienceLevel", {}).get("label")
                    if isinstance(row.get("experienceLevel"), dict)
                    else None,
                )
            )
        if len(jobs) == expected:
            return _unique(jobs)
        if not rows or len(jobs) > expected:
            raise ValueError("Incomplete SmartRecruiters pagination")
    raise ValueError("SmartRecruiters page limit reached")


def _recruitee(source: BoardSource, pages: list[bytes]) -> list[FoundJob]:
    data = _request(
        f"https://{source.slug}.recruitee.com/api/feeds/offers.xml", accept="application/xml"
    )
    _keep_page(pages, data)
    root = _xml(data)
    if root.tag != "offers":
        raise ValueError("Unexpected Recruitee XML feed")
    if any(child.tag != "offer" for child in root):
        raise ValueError("Unexpected Recruitee feed content")
    jobs: list[FoundJob] = []
    for row in root.findall("offer"):
        country_codes = [
            code
            for location in row.findall("./locations/location")
            for code in explicit_country_code(_child(location, "country_code", "country"))
        ]
        if not country_codes:
            country_codes = list(explicit_country_code(_child(row, "country_code", "country")))
        work_mode = (
            "Hybrid"
            if _child(row, "hybrid") == "true"
            else "Remote"
            if _child(row, "remote") == "true"
            else "Onsite"
            if _child(row, "on_site") == "true"
            else None
        )
        salary = row.find("salary")
        jobs.append(
            _job(
                _child(row, "id"),
                _child(row, "title"),
                _child(row, "careers_url"),
                apply_url=_child(row, "apply_url"),
                location=_child(row, "location", "city"),
                description=_child(row, "description"),
                employment_type=_child(row, "employment_type_code"),
                contract_type=_child(row, "employment_type_code"),
                work_mode=work_mode,
                workplace_city=_child(row, "city"),
                workplace_country=_child(row, "country"),
                country_code=country_codes[0] if country_codes else None,
                posted_at=_child(row, "published_at"),
                role_category=_child(row, "category"),
                seniority=_child(row, "experience_code"),
                salary_min=_child(salary, "min") if salary is not None else None,
                salary_max=_child(salary, "max") if salary is not None else None,
                salary_currency=_child(salary, "currency") if salary is not None else None,
                salary_period=_child(salary, "period") if salary is not None else None,
            )
        )
        if len(country_codes) > 1:
            jobs[-1] = replace(jobs[-1], hiring_countries=tuple(dict.fromkeys(country_codes)))
    return _unique(jobs)


def _jazzhr(source: BoardSource, pages: list[bytes]) -> list[FoundJob]:
    data = _request(
        f"https://app.jazz.co/feeds/export/jobs/{quote(source.slug)}", accept="application/xml"
    )
    _keep_page(pages, data)
    root = _xml(data)
    if root.tag != "jobs":
        raise ValueError("Unexpected JazzHR XML feed")
    rows = root.findall("job")
    if any(
        child.tag.lower() not in {"publisher", "publisherurl", "lastbuilddate", "company", "job"}
        for child in root
    ):
        raise ValueError("Unexpected JazzHR feed content")
    jobs: list[FoundJob] = []
    for row in rows:
        url = _child(row, "url", "apply_url", "application_url", "link")
        jobs.append(
            _job(
                _child(row, "id", "job_id", "code") or (urlparse(url).path if url else None),
                _child(row, "title", "job_title"),
                url,
                location=_child(row, "location", "city"),
                description=_child(row, "description", "job_description"),
                employment_type=_child(row, "employment_type", "type"),
                country_code=_child(row, "country_code", "country"),
                workplace_city=_child(row, "city"),
                workplace_country=_child(row, "country"),
                seniority=_child(row, "experience"),
            )
        )
    return _unique(jobs)


def _workday(source: BoardSource, pages: list[bytes]) -> list[FoundJob]:
    parsed = urlparse(source.board_url)
    parts = [part for part in parsed.path.split("/") if part]
    host = parsed.hostname or ""
    if host.endswith(".myworkdaysite.com"):
        _, tenant, site = parts
        job_base = f"https://{host}/recruiting/{tenant}/{site}"
    else:
        tenant = host.split(".")[0]
        site = parts[-1]
        job_base = f"https://{host}/{site}"
    api = f"https://{host}/wday/cxs/{quote(tenant)}/{quote(site)}/jobs"
    jobs: list[FoundJob] = []
    expected: int | None = None
    for page in range(MAX_PAGES):
        data = _request(
            api, body={"limit": 20, "offset": page * 20, "searchText": "", "appliedFacets": {}}
        )
        _keep_page(pages, data)
        payload = _json(data)
        rows = payload.get("jobPostings")
        total = payload.get("total")
        if not isinstance(rows, list) or not isinstance(total, int) or total < 0:
            raise ValueError("Unexpected Workday page")
        if expected is None:
            expected = total
        elif total != expected:
            raise ValueError("Workday board changed during pagination")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("externalPath"), str):
                raise ValueError("Unexpected Workday row")
            path = row["externalPath"]
            if not path.startswith("/job/"):
                raise ValueError("Unexpected Workday job path")
            jobs.append(
                _job(
                    row.get("bulletFields", [None])[0]
                    if isinstance(row.get("bulletFields"), list) and row.get("bulletFields")
                    else path,
                    row.get("title"),
                    job_base + path,
                    location=row.get("locationsText"),
                    work_mode=row.get("remoteType"),
                    posted_at=row.get("postedAt"),
                )
            )
        if len(jobs) == expected and expected < 2000:
            return _unique(jobs)
        if not rows or len(jobs) > expected:
            raise ValueError("Incomplete Workday pagination")
    raise ValueError("Workday page or offset limit reached")


def _icims(source: BoardSource, pages: list[bytes]) -> list[FoundJob]:
    host = urlparse(source.board_url).hostname
    assert host is not None
    origin = f"https://{host}"
    jobs: list[FoundJob] = []
    previous_first: str | None = None
    for page in range(30):
        url = f"{origin}/jobs/search?ss=1&pr={page}&in_iframe=1"
        data = _request(url, accept="text/html")
        _keep_page(pages, data)
        markup = data.decode("utf-8", "replace")
        if "iCIMS_JobCardItem" not in markup and "iCIMS" not in markup:
            raise ValueError("Unexpected iCIMS portal page")
        page_jobs: list[FoundJob] = []
        for card in markup.split("iCIMS_JobCardItem")[1:]:
            link = re.search(
                r"href=[\"\']([^\"\']*/jobs/(\d+)/[^\"\']*/job[^\"\']*)[\"\']", card, re.I
            )
            title = re.search(r"<h3\b[^>]*>(.*?)</h3>", card, re.I | re.S)
            if not link or not title:
                continue
            job_url = urljoin(origin, html.unescape(link.group(1)))
            if urlparse(job_url).hostname != host:
                raise ValueError("iCIMS job link left the portal")
            clean_title = re.sub(r"<[^>]+>", "", title.group(1))
            page_jobs.append(_job(link.group(2), clean_title, job_url))
        if not page_jobs:
            if page == 0 and not re.search(r"no (?:jobs|results|open positions)", markup, re.I):
                raise ValueError("Cannot verify empty iCIMS board")
            return _unique(jobs)
        if page_jobs[0].job_url == previous_first:
            raise ValueError("iCIMS pagination repeated a page")
        previous_first = page_jobs[0].job_url
        jobs.extend(page_jobs)
    raise ValueError("iCIMS page limit reached")


def _jobvite(source: BoardSource, pages: list[bytes]) -> list[FoundJob]:
    board = _request(
        f"https://jobs.jobvite.com/{quote(source.slug)}?fr=true&nl=1", accept="text/html"
    )
    _keep_page(pages, board)
    match = re.search(rb"companyEId\s*[:=]\s*['\"]([A-Za-z0-9_-]{4,40})['\"]", board)
    if not match:
        raise ValueError("Cannot verify Jobvite company feed")
    data = _request(
        f"https://app.jobvite.com/CompanyJobs/Xml.aspx?c={quote(match.group(1).decode())}",
        accept="application/xml",
    )
    _keep_page(pages, data)
    root = _xml(data)
    if root.tag != "result":
        raise ValueError("Unexpected Jobvite XML feed")
    if any(child.tag != "job" for child in root):
        raise ValueError("Unexpected Jobvite feed content")
    jobs: dict[str, FoundJob] = {}
    for row in root.findall("job"):
        external_id = _child(row, "id")
        job = _job(
            external_id,
            _child(row, "title"),
            f"https://jobs.jobvite.com/{source.slug}/job/{external_id}",
            location=_child(row, "location"),
            description=_child(row, "description"),
            employment_type=_child(row, "jobtype"),
            role_category=_child(row, "category"),
            posted_at=_child(row, "date"),
        )
        location = _child(row, "location")
        country = location.rsplit(",", 1)[-1].strip() if location else None
        codes = explicit_country_code(country)
        if codes:
            job = replace(job, hiring_countries=codes, workplace_country=country)
        if region := _child(row, "region"):
            job = replace(job, hiring_regions=(region,))
        previous = jobs.get(job.external_id)
        if previous is not None:
            if previous.job_url != job.job_url:
                raise ValueError("Duplicate Jobvite ID with different URLs")
            job = replace(
                job,
                hiring_countries=tuple(
                    dict.fromkeys((*previous.hiring_countries, *job.hiring_countries))
                ),
                hiring_regions=tuple(
                    dict.fromkeys((*previous.hiring_regions, *job.hiring_regions))
                ),
            )
        jobs[job.external_id] = job
    return list(jobs.values())


def fetch_public_feed(source: BoardSource) -> FetchedFeed:
    readers = {
        "smartrecruiters": _smartrecruiters,
        "recruitee": _recruitee,
        "jazzhr": _jazzhr,
        "workday": _workday,
        "icims": _icims,
        "jobvite": _jobvite,
    }
    try:
        reader = readers[source.provider]
    except KeyError as error:
        raise ValueError("Unsupported public job board") from error
    pages: list[bytes] = []
    token = _feed_deadline.set(time.monotonic() + FEED_BUDGET_SECONDS)
    try:
        jobs = reader(source, pages)
    finally:
        _feed_deadline.reset(token)
    return FetchedFeed(jobs, zlib.compress(b"\n".join(pages)))
