"""Search semantics shared by the Jobs page and chat."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tal.db.base import Base
from tal.features.auth.entities import User
from tal.features.jobs import service
from tal.features.jobs.chat_search import ChatSearchFilters, chat_search_jobs
from tal.features.jobs.entities import JobBoard, JobPosting, JobWatch
from tal.features.jobs.providers import BoardSource, FetchedFeed, FoundJob
from tal.features.jobs.schemas import JobSearchFilters
from tal.features.jobs.service import job_facets, list_jobs


@pytest.mark.asyncio
async def test_global_country_filters_unknown_and_user_scope() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    now = datetime.now(UTC)
    async with sessions() as session:
        owner = User(email="filters-owner@example.com")
        other = User(email="filters-other@example.com")
        session.add_all([owner, other])
        await session.flush()
        global_board = JobBoard(
            provider="smartrecruiters",
            slug="global",
            company_name="Global Co",
            board_url="https://jobs.smartrecruiters.com/global",
            is_catalog=True,
            last_scanned_at=now,
        )
        private_board = JobBoard(
            provider="jazzhr",
            slug="private",
            company_name="Private Co",
            board_url="https://private.applytojob.com/apply",
            is_catalog=False,
            last_scanned_at=now,
        )
        session.add_all([global_board, private_board])
        await session.flush()
        session.add(JobWatch(user_id=owner.id, board_id=private_board.id))

        def posting(board: JobBoard, key: str, title: str, **fields: object) -> JobPosting:
            return JobPosting(
                board_id=board.id,
                external_id=key,
                title=title,
                job_url=f"https://example.com/{key}",
                apply_url=f"https://example.com/{key}",
                is_live=True,
                first_seen_at=now,
                last_seen_at=now,
                last_verified_at=now,
                **fields,
            )

        session.add_all(
            [
                posting(
                    global_board,
                    "us",
                    "Backend Engineer",
                    hiring_countries="|US|",
                    workplace_city="New York",
                    location="New York",
                    work_mode="Remote",
                    description="Python API",
                    posted_at=now - timedelta(days=40),
                    salary_min=100000,
                    salary_max=150000,
                    salary_currency="USD",
                    salary_period="year",
                ),
                posting(
                    global_board,
                    "de",
                    "Designer",
                    hiring_countries="|DE|",
                    workplace_city="Berlin",
                    location="Berlin",
                    work_mode="Hybrid",
                ),
                posting(global_board, "unknown", "Unknown Engineer", description=None),
                posting(
                    global_board,
                    "world",
                    "Worldwide Engineer",
                    hiring_worldwide=True,
                    work_mode="Remote",
                ),
                posting(private_board, "owner", "Private Engineer", hiring_countries="|US|"),
            ]
        )
        await session.commit()

        async def titles(user: User, search: JobSearchFilters) -> set[str]:
            return {job.title for job, _ in await list_jobs(session, user.id, search=search)}

        assert await titles(other, JobSearchFilters(countries=["US"])) == {
            "Backend Engineer",
            "Worldwide Engineer",
        }
        assert await titles(other, JobSearchFilters(countries=["US", "DE"])) == {
            "Backend Engineer",
            "Designer",
            "Worldwide Engineer",
        }
        assert await titles(owner, JobSearchFilters(countries=["US"])) == {
            "Backend Engineer",
            "Worldwide Engineer",
            "Private Engineer",
        }
        assert await titles(other, JobSearchFilters(exclude_description_terms=["Python"])) == {
            "Designer",
            "Unknown Engineer",
            "Worldwide Engineer",
        }
        assert await titles(
            other,
            JobSearchFilters(
                countries=["US"],
                cities=["New York"],
                skills=["Python"],
                salary_min=120000,
                salary_currency="USD",
                salary_period="year",
            ),
        ) == {"Backend Engineer"}
        assert await titles(other, JobSearchFilters(posted_within_days=7)) == set()
        assert "Private Co" not in (await job_facets(session, other.id))["companies"]
        assert "Private Co" in (await job_facets(session, owner.id))["companies"]

        chat = await chat_search_jobs(
            session,
            other.id,
            conversation_id=None,
            filters=ChatSearchFilters(search_filters=JobSearchFilters(countries=["DE"])),
        )
        assert {job.title for job in chat.jobs} == await titles(
            other, JobSearchFilters(countries=["DE"])
        )
    await engine.dispose()


def test_salary_comparison_requires_currency_and_period() -> None:
    with pytest.raises(ValueError, match="currency and pay period"):
        JobSearchFilters(salary_min=100000)
    with pytest.raises(ValueError, match="two-letter ISO"):
        JobSearchFilters(countries=["United States"])


@pytest.mark.asyncio
async def test_rescan_backfills_existing_posting_without_resetting_first_seen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    old_seen = datetime.now(UTC) - timedelta(days=30)
    posted = datetime.now(UTC) - timedelta(days=3)
    async with sessions() as session:
        user = User(email="backfill@example.com")
        session.add(user)
        await session.flush()
        board = JobBoard(
            provider="smartrecruiters",
            slug="backfill",
            company_name="Backfill Co",
            board_url="https://jobs.smartrecruiters.com/backfill",
            is_catalog=True,
        )
        session.add(board)
        await session.flush()
        session.add(
            JobPosting(
                board_id=board.id,
                external_id="1",
                title="Engineer",
                job_url="https://jobs.smartrecruiters.com/backfill/1",
                apply_url="https://jobs.smartrecruiters.com/backfill/1",
                first_seen_at=old_seen,
                last_seen_at=old_seen,
                last_verified_at=old_seen,
            )
        )
        await session.commit()

        async def feed(_: BoardSource) -> FetchedFeed:
            return FetchedFeed(
                [
                    FoundJob(
                        "1",
                        "Engineer",
                        "Berlin",
                        "Hybrid",
                        "Full-time",
                        None,
                        "https://jobs.smartrecruiters.com/backfill/1",
                        "https://jobs.smartrecruiters.com/backfill/1",
                        posted_at=posted,
                        hiring_countries=("DE",),
                        workplace_city="Berlin",
                    )
                ],
                b"snapshot",
            )

        monkeypatch.setattr(service, "fetch_jobs", feed)
        assert (await service.scan_board(session, board, force=True)).status == "success"
        posting, _ = (await list_jobs(session, user.id))[0]
        assert posting.first_seen_at.replace(tzinfo=UTC) == old_seen
        assert posting.posted_at.replace(tzinfo=UTC) == posted
        assert posting.hiring_countries == "|DE|"
        assert posting.workplace_city == "Berlin"
    await engine.dispose()
