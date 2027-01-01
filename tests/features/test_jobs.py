import asyncio
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from tal.core.config import settings
from tal.db.base import Base
from tal.db.session import get_db_session
from tal.features.auth.dependencies import get_current_user
from tal.features.auth.entities import User
from tal.features.jobs import service
from tal.features.jobs.entities import JobBoard, JobPosting, JobScan
from tal.features.jobs.providers import (
    BoardSource,
    FetchedFeed,
    FoundJob,
    feed_url,
    normalize_jobs,
    parse_board_url,
)
from tal.main import app


def test_internal_scan_rejects_missing_wrong_or_jwt_secret() -> None:
    jwt_secret = os.environ.get("JWT_SECRET_KEY", "test-jwt-secret")
    with TestClient(app) as client:
        path = "/api/v1/jobs/internal/scan"
        assert client.post(path).status_code == 404
        assert client.post(path, headers={"X-Tal-Scan-Key": "wrong"}).status_code == 404
        assert client.post(path, headers={"X-Tal-Scan-Key": jwt_secret}).status_code == 404


@pytest.mark.parametrize(
    ("url", "provider", "slug"),
    [
        ("https://job-boards.greenhouse.io/acme", "greenhouse", "acme"),
        ("https://jobs.lever.co/acme", "lever", "acme"),
        ("https://jobs.eu.lever.co/acme", "lever-eu", "acme"),
        ("https://jobs.ashbyhq.com/acme", "ashby", "acme"),
        ("https://apply.workable.com/acme", "workable", "acme"),
    ],
)
def test_supported_public_board_urls(url: str, provider: str, slug: str) -> None:
    source = parse_board_url(url)
    assert (source.provider, source.slug) == (provider, slug)


@pytest.mark.parametrize(
    "url",
    [
        "http://jobs.lever.co/acme",
        "https://jobs.lever.co@127.0.0.1/acme",
        "https://127.0.0.1/acme",
        "https://jobs.ashbyhq.com/acme/other",
        "https://jobs.ashbyhq.com/acme?next=https://example.org",
        "https://jobs.lever.co/acme%2Fother",
    ],
)
def test_untrusted_board_urls_are_rejected(url: str) -> None:
    with pytest.raises(ValueError):
        parse_board_url(url)


def test_feed_urls_use_documented_public_endpoints() -> None:
    assert feed_url(BoardSource("greenhouse", "acme", "")).endswith("/jobs?content=true")
    assert feed_url(BoardSource("workable", "acme", "")) == (
        "https://apply.workable.com/api/v1/widget/accounts/acme?details=true"
    )


def test_provider_shapes_normalize_without_model() -> None:
    cases = [
        (
            BoardSource("greenhouse", "acme", ""),
            {
                "jobs": [
                    {
                        "id": 1,
                        "title": "Engineer",
                        "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/1",
                        "location": {"name": "Remote"},
                    }
                ]
            },
        ),
        (
            BoardSource("lever", "acme", ""),
            [
                {
                    "id": "2",
                    "text": "Designer",
                    "hostedUrl": "https://jobs.lever.co/acme/2",
                    "categories": {"location": "London"},
                }
            ],
        ),
        (
            BoardSource("ashby", "acme", ""),
            {
                "jobs": [
                    {
                        "id": "3",
                        "title": "Manager",
                        "jobUrl": "https://jobs.ashbyhq.com/acme/3",
                        "location": "Berlin",
                    }
                ]
            },
        ),
        (
            BoardSource("workable", "acme", ""),
            {
                "jobs": [
                    {
                        "shortcode": "ABC123",
                        "title": "Researcher",
                        "application_url": "https://apply.workable.com/acme/j/ABC123/",
                        "url": "https://apply.workable.com/acme/j/ABC123/apply/",
                        "city": "London",
                        "country": "United Kingdom",
                        "workplace_type": "hybrid",
                        "description": "Research jobs",
                    }
                ]
            },
        ),
    ]
    for source, payload in cases:
        jobs = normalize_jobs(source, payload)
        assert len(jobs) == 1
        assert jobs[0].title
        assert jobs[0].job_url.startswith("https://")


def test_malformed_feed_row_is_not_a_complete_empty_board() -> None:
    source = BoardSource("lever", "acme", "")
    with pytest.raises(ValueError, match="Incomplete job feed row"):
        normalize_jobs(source, [{"id": "1", "text": "Engineer"}])
    with pytest.raises(ValueError, match="Unexpected job feed row"):
        normalize_jobs(source, [None])


@pytest.mark.asyncio
async def test_scan_upserts_closes_and_isolates_users(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        owner = User(email="jobs-owner@example.com")
        stranger = User(email="jobs-stranger@example.com")
        session.add_all([owner, stranger])
        await session.commit()
        await session.refresh(owner)
        await session.refresh(stranger)

    async def db() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    current = owner

    async def current_user() -> User:
        return current

    calls = 0

    async def feed(_: BoardSource) -> FetchedFeed:
        nonlocal calls
        calls += 1
        if calls <= 2:
            return FetchedFeed(
                [
                    FoundJob(
                        "job-1",
                        "Backend Engineer",
                        "Remote",
                        "Remote",
                        "Full-time",
                        "Build services",
                        "https://jobs.lever.co/acme/job-1",
                        "https://jobs.lever.co/acme/job-1",
                    )
                ],
                b"snapshot",
            )
        return FetchedFeed([], b"empty")

    monkeypatch.setattr(service, "fetch_jobs", feed)
    app.dependency_overrides[get_db_session] = db
    app.dependency_overrides[get_current_user] = current_user
    try:
        with TestClient(app) as client:
            assert (
                client.post(
                    "/api/v1/jobs/boards", json={"board_url": "https://jobs.lever.co/acme"}
                ).status_code
                == 201
            )
            assert (
                client.post(
                    "/api/v1/jobs/boards", json={"board_url": "https://jobs.lever.co/acme"}
                ).status_code
                == 201
            )
            assert len(client.get("/api/v1/jobs/boards").json()) == 1
            first = client.post("/api/v1/jobs/scan").json()
            assert first[0]["status"] == "success"
            initial_jobs = client.get("/api/v1/jobs").json()
            assert len(initial_jobs) == 1
            posting_id = initial_jobs[0]["id"]
            assert client.get("/api/v1/jobs?query=designer").json() == []
            current = stranger
            assert client.get("/api/v1/jobs").json() == []
            current = owner
            async with sessions() as session:
                board = (await service.list_watches(session, owner.id))[0]
                await service.scan_board(session, board, force=True)
                assert len(await service.list_jobs(session, owner.id)) == 1
                await service.scan_board(session, board, force=True)
                assert len(await service.list_jobs(session, owner.id)) == 1
                posting = await session.scalar(
                    select(JobPosting).where(JobPosting.board_id == board.id)
                )
                assert posting is not None
                posting.last_seen_at = (
                    datetime.now(UTC) - service.MISSING_GRACE - timedelta(hours=1)
                )
                await session.commit()
                await service.scan_board(session, board, force=True)
            assert client.get("/api/v1/jobs").json() == []
            closed = client.get("/api/v1/jobs?live_only=false").json()
            assert len(closed) == 1 and closed[0]["is_live"] is False
            calls = 0
            async with sessions() as session:
                board = (await service.list_watches(session, owner.id))[0]
                assert (await service.scan_board(session, board, force=True)).status == "success"
            reopened = client.get("/api/v1/jobs").json()
            assert len(reopened) == 1 and reopened[0]["id"] == posting_id
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_failed_feed_does_not_close_existing_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        user = User(email="jobs-failure@example.com")
        session.add(user)
        await session.commit()
        await session.refresh(user)
        board = await service.watch_board(session, user.id, "https://jobs.ashbyhq.com/acme")

        async def good(_: BoardSource) -> FetchedFeed:
            return FetchedFeed(
                [
                    FoundJob(
                        "1",
                        "Engineer",
                        None,
                        None,
                        None,
                        None,
                        "https://jobs.ashbyhq.com/acme/1",
                        "https://jobs.ashbyhq.com/acme/1",
                    )
                ],
                b"snapshot",
            )

        async def bad(_: BoardSource) -> FetchedFeed:
            raise ValueError("provider unavailable")

        monkeypatch.setattr(service, "fetch_jobs", good)
        await service.scan_board(session, board, force=True)
        monkeypatch.setattr(service, "fetch_jobs", bad)
        result = await service.scan_board(session, board, force=True)
        assert result.status == "failed"
        assert len(await service.list_jobs(session, user.id)) == 1
    await engine.dispose()


@pytest.mark.asyncio
async def test_incomplete_feed_keeps_live_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        user = User(email="partial-feed@example.com")
        session.add(user)
        await session.commit()
        board = await service.watch_board(session, user.id, "https://jobs.lever.co/acme")

        async def complete(_: BoardSource) -> FetchedFeed:
            return FetchedFeed(
                [
                    FoundJob(
                        "1", "Engineer", None, None, None, None,
                        "https://jobs.lever.co/acme/1", "https://jobs.lever.co/acme/1",
                    )
                ],
                b"complete",
            )

        async def partial(_: BoardSource) -> FetchedFeed:
            return FetchedFeed([], b"partial", complete=False)

        monkeypatch.setattr(service, "fetch_jobs", complete)
        await service.scan_board(session, board, force=True)
        monkeypatch.setattr(service, "fetch_jobs", partial)
        result = await service.scan_board(session, board, force=True)
        assert result.status == "failed"
        assert len(await service.list_jobs(session, user.id)) == 1
    await engine.dispose()


@pytest.mark.asyncio
async def test_board_lease_prevents_overlapping_scans(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'scans.db'}")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        user = User(email="lease-owner@example.com")
        session.add(user)
        await session.commit()
        board = await service.watch_board(session, user.id, "https://jobs.ashbyhq.com/acme")
        board_id = board.id

    started = asyncio.Event()
    release = asyncio.Event()

    async def delayed(_: BoardSource) -> FetchedFeed:
        started.set()
        await release.wait()
        return FetchedFeed([], b"empty")

    monkeypatch.setattr(service, "fetch_jobs", delayed)
    async with sessions() as first, sessions() as second:
        first_board = await first.get(JobBoard, board_id)
        second_board = await second.get(JobBoard, board_id)
        assert first_board is not None and second_board is not None
        active = asyncio.create_task(service.scan_board(first, first_board, force=True))
        await started.wait()
        skipped = await service.scan_board(second, second_board, force=True)
        assert skipped.status == "skipped"
        release.set()
        assert (await active).status == "success"
    await engine.dispose()


@pytest.mark.asyncio
async def test_expired_board_lease_is_recovered(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def empty_board(_: BoardSource) -> FetchedFeed:
        return FetchedFeed([], b"empty")

    monkeypatch.setattr(service, "fetch_jobs", empty_board)
    async with sessions() as session:
        user = User(email="expired-lease@example.com")
        session.add(user)
        await session.commit()
        board = await service.watch_board(session, user.id, "https://jobs.ashbyhq.com/acme")
        board.scan_lease_token = uuid4()
        board.scan_lease_until = datetime.now(UTC) - timedelta(minutes=1)
        old_scan = JobScan(
            board_id=board.id,
            status="running",
            created_at=datetime.now(UTC) - service.SCAN_LEASE - timedelta(minutes=1),
        )
        session.add(old_scan)
        await session.commit()
        assert (await service.scan_board(session, board, force=True)).status == "success"
        await session.refresh(old_scan)
        assert old_scan.status == "failed"
        assert board.scan_lease_token is None
    await engine.dispose()


@pytest.mark.asyncio
async def test_curated_board_registration_validates_and_reuses_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    probes = 0

    async def empty_board(_: BoardSource) -> FetchedFeed:
        nonlocal probes
        probes += 1
        return FetchedFeed([], b"valid empty board")

    monkeypatch.setattr(service, "fetch_jobs", empty_board)
    async with sessions() as session:
        user = User(email="catalog-curator@example.com")
        session.add(user)
        await session.commit()
        watched = await service.watch_board(session, user.id, "https://jobs.lever.co/curated")
        board = await service.register_catalog_board(
            session, "https://jobs.lever.co/curated", "Curated Co"
        )
        again = await service.register_catalog_board(
            session, "https://jobs.lever.co/curated", "Curated Inc"
        )
        assert board.id == watched.id == again.id
        assert board.is_catalog and board.company_name == "Curated Inc"
        assert len(await service.list_catalog(session)) == 1
        assert len(await service.list_watches(session, user.id)) == 1
        assert probes == 1

        async def incomplete(_: BoardSource) -> FetchedFeed:
            return FetchedFeed([], b"partial", complete=False)

        monkeypatch.setattr(service, "fetch_jobs", incomplete)
        with pytest.raises(ValueError, match="Incomplete board probe"):
            await service.register_catalog_board(
                session, "https://jobs.ashbyhq.com/unverified", "Unverified"
            )
        assert len(await service.list_catalog(session)) == 1
        with pytest.raises(ValueError):
            await service.register_catalog_board(session, "http://127.0.0.1/private", "Local")
    await engine.dispose()


@pytest.mark.asyncio
async def test_scheduled_scan_limits_batch_and_retries_remaining_boards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def empty_board(_: BoardSource) -> FetchedFeed:
        return FetchedFeed([], b"empty")

    monkeypatch.setattr(service, "fetch_jobs", empty_board)
    monkeypatch.setattr(
        service,
        "CATALOG_BOARDS",
        tuple((f"https://jobs.lever.co/board{index}", f"Board {index}") for index in range(6)),
    )
    async with sessions() as session:
        first = await service.scan_all_boards(session)
        second = await service.scan_all_boards(session)
        assert len(first) == service.MAX_BOARDS_PER_TICK
        assert len(second) == 1
        assert all(item.status == "success" for item in first + second)
        assert len(await service.list_catalog(session)) == 6
    await engine.dispose()


@pytest.mark.asyncio
async def test_public_catalog_is_visible_without_a_watch_and_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        user = User(email="public-jobs@example.com")
        session.add(user)
        await session.commit()
        await session.refresh(user)

    async def db() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    async def current_user() -> User:
        return user

    async def feed(_: BoardSource) -> FetchedFeed:
        return FetchedFeed(
            [
                FoundJob(
                    str(index),
                    f"Engineer {index}",
                    "Remote - India",
                    "Remote",
                    "Full-time",
                    None,
                    f"https://job-boards.greenhouse.io/testco/jobs/{index}",
                    f"https://job-boards.greenhouse.io/testco/jobs/{index}",
                )
                for index in range(55)
            ],
            b"snapshot",
        )

    monkeypatch.setattr(
        service, "CATALOG_BOARDS", (("https://job-boards.greenhouse.io/testco", "Test Co"),)
    )
    monkeypatch.setattr(service, "fetch_jobs", feed)
    app.dependency_overrides[get_db_session] = db
    app.dependency_overrides[get_current_user] = current_user
    try:
        async with sessions() as session:
            scans = await service.scan_all_boards(session)
            assert len(scans) == 1 and scans[0].found_count == 55
            assert len(await service.list_jobs(session, user.id, offset=50)) == 5
            await service.ensure_catalog(session)
            assert len(await service.list_catalog(session)) == 1
        with TestClient(app) as client:
            assert client.get("/api/v1/jobs/boards").json() == []
            assert client.get("/api/v1/jobs/catalog").json()[0]["company_name"] == "Test Co"
            assert len(client.get("/api/v1/jobs").json()) == 51
            assert len(client.get("/api/v1/jobs?offset=50").json()) == 5
            assert len(client.get("/api/v1/jobs?location=India").json()) == 51
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_internal_watch_follows_a_board_for_the_chat_user_only() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        owner = User(email="watch-owner@example.com")
        stranger = User(email="watch-stranger@example.com")
        session.add_all([owner, stranger])
        await session.commit()
        await session.refresh(owner)
        await session.refresh(stranger)

    async def db() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    current = owner

    async def current_user() -> User:
        return current

    app.dependency_overrides[get_db_session] = db
    app.dependency_overrides[get_current_user] = current_user
    headers = {
        "X-Tal-Chat-Tool-Key": settings.chat_tool_secret.get_secret_value(),
        "X-Tal-User-Id": str(owner.id),
    }
    try:
        with TestClient(app) as client:
            path = "/api/v1/jobs/internal/watch"
            payload = {"board_url": "https://jobs.ashbyhq.com/linear"}
            assert client.post(path, json=payload).status_code == 404
            wrong_key = client.post(
                path, json=payload, headers={"X-Tal-Chat-Tool-Key": "wrong"}
            )
            assert wrong_key.status_code == 404
            watched = client.post(path, json=payload, headers=headers)
            assert watched.status_code == 200
            assert watched.json()["company_name"] == "Linear"
            assert watched.json()["board_url"] == "https://jobs.ashbyhq.com/linear"
            again = client.post(path, json=payload, headers=headers)
            assert again.status_code == 200
            assert [board["board_url"] for board in client.get("/api/v1/jobs/boards").json()] == [
                "https://jobs.ashbyhq.com/linear"
            ]
            current = stranger
            assert client.get("/api/v1/jobs/boards").json() == []
            rejected = client.post(
                path,
                json={"board_url": "https://example.com/careers"},
                headers=headers,
            )
            assert rejected.status_code == 422
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()
