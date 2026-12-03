"""Public, no-auth ATS job feeds. Board URLs are validated before any HTTP call."""

import asyncio
import hashlib
import json
import re
import zlib
from dataclasses import dataclass
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from tal.features.jobs.metadata import explicit_country_code, posting_date, text_metadata

MAX_RESPONSE_BYTES = 4 * 1024 * 1024
BOARD_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,159}$")


@dataclass(frozen=True)
class BoardSource:
    provider: str
    slug: str
    board_url: str


@dataclass(frozen=True)
class FoundJob:
    external_id: str
    title: str
    location: str | None
    work_mode: str | None
    employment_type: str | None
    description: str | None
    job_url: str
    apply_url: str
    posted_at: datetime | None = None
    hiring_countries: tuple[str, ...] = ()
    hiring_regions: tuple[str, ...] = ()
    hiring_worldwide: bool = False
    workplace_city: str | None = None
    workplace_country: str | None = None
    role_category: str | None = None
    seniority: str | None = None
    contract_type: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    visa_sponsorship: bool | None = None
    relocation: str | None = None
    english_level: str | None = None
    experience_min_years: float | None = None


@dataclass(frozen=True)
class FetchedFeed:
    jobs: list[FoundJob]
    source_snapshot: bytes
    complete: bool = True


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(
        self, request: Request, fp: object, code: int, msg: str, headers: object, newurl: str
    ) -> None:
        raise ValueError("Job feed redirects are not allowed")


def parse_board_url(value: str) -> BoardSource:
    parsed = urlparse(value.strip())
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Use a supported public HTTPS ATS board URL")
    host = (parsed.hostname or "").lower()
    parts = [part for part in parsed.path.split("/") if part]
    if (
        host
        in {
            "boards.greenhouse.io",
            "boards.eu.greenhouse.io",
            "job-boards.greenhouse.io",
            "job-boards.eu.greenhouse.io",
        }
        and len(parts) == 1
    ):
        provider = "greenhouse"
    elif host in {"jobs.lever.co", "jobs.eu.lever.co"} and len(parts) == 1:
        provider = "lever-eu" if host == "jobs.eu.lever.co" else "lever"
    elif host == "jobs.ashbyhq.com" and len(parts) == 1:
        provider = "ashby"
    elif host == "apply.workable.com" and len(parts) == 1:
        provider = "workable"
    elif host in {"careers.smartrecruiters.com", "jobs.smartrecruiters.com"} and len(parts) == 1:
        provider = "smartrecruiters"
    elif host.endswith(".recruitee.com") and host.count(".") == 2 and not parts:
        provider = "recruitee"
        parts = [host.split(".")[0]]
    elif host.endswith(".applytojob.com") and host.count(".") == 2 and parts in ([], ["apply"]):
        provider = "jazzhr"
        parts = [host.split(".")[0]]
    elif host.endswith(".icims.com") and host.count(".") >= 2 and parts in ([], ["jobs", "search"]):
        provider = "icims"
        parts = [host.removesuffix(".icims.com").replace(".", "-")]
    elif host == "jobs.jobvite.com" and len(parts) == 1:
        provider = "jobvite"
    elif (
        re.fullmatch(r"[a-z0-9-]+\.wd[a-z0-9-]+\.myworkdayjobs\.com", host) and len(parts) in {1, 2}
    ) or (
        re.fullmatch(r"[a-z0-9-]+\.myworkdaysite\.com", host)
        and len(parts) == 3
        and parts[0] == "recruiting"
    ):
        provider = "workday"
        parts = [hashlib.sha256(f"{host}/{parsed.path.strip('/')}".encode()).hexdigest()[:32]]
    else:
        raise ValueError("That board is not supported yet")
    if provider in {"workday", "icims"}:
        raise ValueError(f"{provider} public boards cannot be verified completely yet")
    slug = parts[0]
    if not BOARD_SLUG.fullmatch(slug):
        raise ValueError("Invalid board identifier")
    if provider == "recruitee":
        board_url = f"https://{host}"
    elif provider == "jazzhr":
        board_url = f"https://{host}/apply"
    elif provider == "icims":
        board_url = f"https://{host}/jobs/search"
    elif provider == "workday":
        board_url = f"https://{host}/{parsed.path.strip('/')}"
    else:
        board_url = f"https://{host}/{slug}"
    return BoardSource(provider, slug, board_url)


def feed_url(source: BoardSource) -> str:
    slug = quote(source.slug, safe="")
    if source.provider == "greenhouse":
        return f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
    if source.provider in {"lever", "lever-eu"}:
        host = "api.eu.lever.co" if source.provider == "lever-eu" else "api.lever.co"
        return f"https://{host}/v0/postings/{slug}?mode=json"
    if source.provider == "ashby":
        return f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true"
    if source.provider == "workable":
        return f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"
    if source.provider == "smartrecruiters":
        return f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset=0&destination=PUBLIC"
    if source.provider == "recruitee":
        return f"https://{slug}.recruitee.com/api/feeds/offers.xml"
    if source.provider == "jazzhr":
        return f"https://app.jazz.co/feeds/export/jobs/{slug}"
    raise ValueError("Unsupported provider")


def _fetch_json(url: str) -> object:
    opener = build_opener(NoRedirect())
    request = Request(
        url, headers={"Accept": "application/json", "User-Agent": "Tapsey-Job-Scanner/1.0"}
    )
    try:
        with opener.open(request, timeout=12) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ValueError("Job feed is too large")
            return json.loads(data)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
        raise ValueError("Job feed is unavailable or invalid") from error


def _public_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    return (
        value
        if parsed.scheme == "https"
        and parsed.hostname
        and not parsed.username
        and not parsed.password
        else None
    )


def normalize_jobs(source: BoardSource, data: object) -> list[FoundJob]:
    if source.provider in {"greenhouse", "ashby", "workable"}:
        rows = data.get("jobs") if isinstance(data, dict) else None
    else:
        rows = data
    if not isinstance(rows, list):
        raise ValueError("Unexpected job feed format")
    jobs: list[FoundJob] = []
    seen_ids: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Unexpected job feed row")
        if source.provider == "greenhouse":
            external_id, title = row.get("id"), row.get("title")
            location = (
                row.get("location", {}).get("name")
                if isinstance(row.get("location"), dict)
                else None
            )
            job_url = _public_url(row.get("absolute_url"))
            apply_url = job_url
            description = row.get("content")
            employment_type = None
            work_mode = None
        elif source.provider == "ashby":
            if row.get("isListed") is False:
                continue
            external_id, title = row.get("id"), row.get("title")
            location = row.get("location")
            job_url = _public_url(row.get("jobUrl"))
            apply_url = _public_url(row.get("applyUrl")) or job_url
            description = row.get("descriptionPlain")
            employment_type = row.get("employmentType")
            work_mode = row.get("workplaceType")
        elif source.provider == "workable":
            external_id, title = row.get("shortcode"), row.get("title")
            location = (
                ", ".join(
                    part
                    for part in (row.get("city"), row.get("state"), row.get("country"))
                    if isinstance(part, str) and part.strip()
                )
                or None
            )
            job_url = _public_url(row.get("application_url")) or _public_url(row.get("shortlink"))
            apply_url = _public_url(row.get("url")) or job_url
            description = row.get("description")
            employment_type = row.get("employment_type")
            work_mode = row.get("workplace_type")
        else:
            external_id, title = row.get("id"), row.get("text")
            categories = row.get("categories") or {}
            if not isinstance(categories, dict):
                categories = {}
            location = categories.get("location")
            job_url = _public_url(row.get("hostedUrl"))
            apply_url = _public_url(row.get("applyUrl")) or job_url
            description = row.get("descriptionPlain")
            employment_type = categories.get("commitment")
            work_mode = row.get("workplaceType")
        if (
            not external_id
            or not isinstance(title, str)
            or not title.strip()
            or not job_url
            or not apply_url
        ):
            raise ValueError("Incomplete job feed row")
        if str(external_id) in seen_ids:
            raise ValueError("Duplicate job ID in feed")
        seen_ids.add(str(external_id))
        jobs.append(
            FoundJob(
                str(external_id),
                title.strip(),
                location[:300] if isinstance(location, str) else None,
                work_mode[:24] if isinstance(work_mode, str) else None,
                employment_type[:80] if isinstance(employment_type, str) else None,
                description[:50_000] if isinstance(description, str) else None,
                job_url,
                apply_url,
                posted_at=posting_date(row.get("publishedAt"))
                if source.provider == "ashby"
                else None,
                hiring_countries=explicit_country_code(row.get("country_code"))
                if source.provider == "workable"
                else (),
                workplace_city=row.get("city") if source.provider == "workable" else None,
                workplace_country=row.get("country") if source.provider == "workable" else None,
                **text_metadata(
                    title.strip(), description if isinstance(description, str) else None
                ),
            )
        )
    return jobs


async def fetch_jobs(source: BoardSource) -> FetchedFeed:
    if source.provider in {"smartrecruiters", "recruitee", "jazzhr", "workday", "icims", "jobvite"}:
        from tal.features.jobs.public_feeds import fetch_public_feed

        return await asyncio.to_thread(fetch_public_feed, source)
    data = await asyncio.to_thread(_fetch_json, feed_url(source))
    return FetchedFeed(
        normalize_jobs(source, data),
        zlib.compress(json.dumps(data, separators=(",", ":")).encode("utf-8")),
    )
