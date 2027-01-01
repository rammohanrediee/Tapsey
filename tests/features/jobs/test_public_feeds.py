"""Public board adapters must establish a complete feed before reconciliation."""

import json

import pytest

from tal.features.jobs import public_feeds
from tal.features.jobs.providers import BoardSource, parse_board_url


@pytest.mark.parametrize(
    ("url", "provider"),
    [
        ("https://careers.smartrecruiters.com/Acme", "smartrecruiters"),
        ("https://acme.recruitee.com", "recruitee"),
        ("https://acme.applytojob.com/apply", "jazzhr"),
        ("https://jobs.jobvite.com/acme", "jobvite"),
    ],
)
def test_new_public_board_url_shapes(url: str, provider: str) -> None:
    assert parse_board_url(url).provider == provider


@pytest.mark.parametrize(
    "url",
    [
        "https://acme.wd5.myworkdayjobs.com/Careers",
        "https://careers-acme.icims.com/jobs/search",
    ],
)
def test_unverified_board_types_are_not_offered(url: str) -> None:
    with pytest.raises(ValueError, match="cannot be verified"):
        parse_board_url(url)


def test_public_feed_stops_when_scan_budget_expires(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(public_feeds, "FEED_BUDGET_SECONDS", -1)
    with pytest.raises(ValueError, match="timed out"):
        public_feeds.fetch_public_feed(parse_board_url("https://careers.smartrecruiters.com/acme"))


def test_smartrecruiters_requires_all_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def request(url: str, **_: object) -> bytes:
        calls.append(url)
        offset = 0 if "offset=0" in url else 100
        rows = [
            {"id": f"{offset + index}", "name": "Engineer", "location": {"country": "US"}}
            for index in range(100 if offset == 0 else 1)
        ]
        return json.dumps({"totalFound": 101, "content": rows}).encode()

    monkeypatch.setattr(public_feeds, "_request", request)
    feed = public_feeds.fetch_public_feed(
        parse_board_url("https://careers.smartrecruiters.com/acme")
    )
    assert len(feed.jobs) == 101
    assert feed.jobs[0].hiring_countries == ("US",)
    assert len(calls) == 2

    def partial(_: str, **__: object) -> bytes:
        return json.dumps({"totalFound": 101, "content": []}).encode()

    monkeypatch.setattr(public_feeds, "_request", partial)
    with pytest.raises(ValueError, match="pagination"):
        public_feeds.fetch_public_feed(parse_board_url("https://careers.smartrecruiters.com/acme"))


def test_recruitee_xml_carries_explicit_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    xml = b"""<offers><offer><id>42</id><title>Senior Engineer</title>
      <careers_url>https://acme.recruitee.com/o/engineer</careers_url>
      <apply_url>https://acme.recruitee.com/o/engineer/c/new</apply_url>
      <city>Berlin</city><country_code>DE</country_code><remote>true</remote>
      <published_at>2026-11-15 09:52:50 UTC</published_at>
      <employment_type_code>fulltime_permanent</employment_type_code>
      <category>engineering</category><experience_code>senior</experience_code>
      <salary><min>90000</min><max>120000</max>
      <currency>EUR</currency><period>year</period></salary></offer></offers>"""
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: xml)
    feed = public_feeds.fetch_public_feed(parse_board_url("https://acme.recruitee.com"))
    assert len(feed.jobs) == 1
    job = feed.jobs[0]
    assert (job.hiring_countries, job.salary_min, job.salary_currency) == (("DE",), 90000.0, "EUR")
    assert job.seniority == "senior"
    assert job.posted_at is not None


def test_jazzhr_xml_empty_and_malformed(monkeypatch: pytest.MonkeyPatch) -> None:
    source = parse_board_url("https://acme.applytojob.com/apply")
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: b"<jobs />")
    assert public_feeds.fetch_public_feed(source).jobs == []
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: b"<html />")
    with pytest.raises(ValueError, match="JazzHR"):
        public_feeds.fetch_public_feed(source)


def test_workday_incomplete_page_is_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    source = BoardSource("workday", "acme", "https://acme.wd5.myworkdayjobs.com/Careers")
    responses = iter(
        [
            json.dumps(
                {
                    "total": 2,
                    "jobPostings": [
                        {"title": "Engineer", "externalPath": "/job/Berlin/Engineer_1"}
                    ],
                }
            ).encode(),
            json.dumps({"total": 2, "jobPostings": []}).encode(),
        ]
    )
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: next(responses))
    with pytest.raises(ValueError, match="pagination"):
        public_feeds.fetch_public_feed(source)


def test_icims_pagination_and_jobvite_public_xml(monkeypatch: pytest.MonkeyPatch) -> None:
    icims_pages = iter(
        [
            (
                b'<html>iCIMS<li class="iCIMS_JobCardItem">'
                b'<a href="/jobs/21/engineer/job"><h3>Engineer</h3></a></li></html>'
            ),
            b"<html>iCIMS No jobs found</html>",
        ]
    )
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: next(icims_pages))
    icims = public_feeds.fetch_public_feed(
        BoardSource("icims", "careers-acme", "https://careers-acme.icims.com/jobs/search")
    )
    assert [job.external_id for job in icims.jobs] == ["21"]

    jobvite_pages = iter(
        [
            b"<html>companyEId: 'abcd1234'</html>",
            (
                b"<result><job><id>7</id><title>Designer</title>"
                b"<location>London, United Kingdom</location><date>11/24/2026</date>"
                b"<detail-url>http://app.jobvite.com/CompanyJobs/Job.aspx?c=abcd1234&amp;j=7</detail-url>"
                b"</job></result>"
            ),
        ]
    )
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: next(jobvite_pages))
    jobvite = public_feeds.fetch_public_feed(parse_board_url("https://jobs.jobvite.com/acme"))
    assert [job.external_id for job in jobvite.jobs] == ["7"]
    assert jobvite.jobs[0].job_url == "https://jobs.jobvite.com/acme/job/7"
    assert jobvite.jobs[0].hiring_countries == ("GB",)


@pytest.mark.parametrize(
    ("url", "empty"),
    [
        ("https://jobs.smartrecruiters.com/acme", b'{"totalFound":0,"content":[]}'),
        ("https://acme.recruitee.com", b"<offers />"),
        ("https://acme.applytojob.com/apply", b"<jobs />"),
    ],
)
def test_verified_empty_and_interrupted_pages(
    monkeypatch: pytest.MonkeyPatch, url: str, empty: bytes
) -> None:
    source = parse_board_url(url)
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: empty)
    assert public_feeds.fetch_public_feed(source).jobs == []

    def interrupted(*_args: object, **_kwargs: object) -> bytes:
        raise ValueError("Network interrupted")

    monkeypatch.setattr(public_feeds, "_request", interrupted)
    with pytest.raises(ValueError, match="interrupted"):
        public_feeds.fetch_public_feed(source)


@pytest.mark.parametrize(
    ("source", "empty"),
    [
        (
            BoardSource("workday", "acme", "https://acme.wd5.myworkdayjobs.com/Careers"),
            b'{"total":0,"jobPostings":[]}',
        ),
        (
            BoardSource("icims", "careers-acme", "https://careers-acme.icims.com/jobs/search"),
            b"<html>iCIMS No jobs found</html>",
        ),
    ],
)
def test_unverified_readers_remain_conservative(
    monkeypatch: pytest.MonkeyPatch, source: BoardSource, empty: bytes
) -> None:
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: empty)
    assert public_feeds.fetch_public_feed(source).jobs == []


@pytest.mark.parametrize(
    ("source", "payload"),
    [
        (
            BoardSource("recruitee", "acme", "https://acme.recruitee.com"),
            b"<offers><error>blocked</error></offers>",
        ),
        (
            BoardSource("jazzhr", "acme", "https://acme.applytojob.com/apply"),
            b"<jobs><error>blocked</error></jobs>",
        ),
    ],
)
def test_xml_error_is_not_empty_board(
    monkeypatch: pytest.MonkeyPatch, source: BoardSource, payload: bytes
) -> None:
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: payload)
    with pytest.raises(ValueError):
        public_feeds.fetch_public_feed(source)


def test_jobvite_duplicate_locations_preserve_both_countries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = iter(
        [
            b"companyEId: 'abcd1234'",
            b"<result><job><id>7</id><title>Engineer</title>"
            b"<location>New York, United States</location></job>"
            b"<job><id>7</id><title>Engineer</title>"
            b"<location>Berlin, Germany</location></job></result>",
        ]
    )
    monkeypatch.setattr(public_feeds, "_request", lambda *_args, **_kwargs: next(pages))
    feed = public_feeds.fetch_public_feed(
        BoardSource("jobvite", "acme", "https://jobs.jobvite.com/acme")
    )
    assert feed.jobs[0].hiring_countries == ("US", "DE")
