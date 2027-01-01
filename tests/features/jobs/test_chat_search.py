from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tal.db.base import Base
from tal.features.auth.entities import User
from tal.features.jobs.chat_search import ChatSearchFilters, catalog_is_stale, chat_search_jobs
from tal.features.jobs.entities import JobBoard, JobPosting
from tal.features.matching.fit import MIN_DESCRIPTION_CHARS
from tal.features.resumes.entities import Resume, ResumeEvidence, ResumeTextBlock
from tal.features.resumes.models import EvidenceStatus, EvidenceType, ResumeStatus


@pytest.mark.asyncio
async def test_catalog_is_stale_when_one_board_has_failed() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        for slug, error in (("healthy", None), ("failed", "provider unavailable")):
            session.add(
                JobBoard(
                    provider="greenhouse",
                    slug=slug,
                    company_name=slug.title(),
                    board_url=f"https://job-boards.greenhouse.io/{slug}",
                    is_catalog=True,
                    last_scanned_at=datetime.now(UTC),
                    last_error=error,
                )
            )
        await session.commit()
        assert await catalog_is_stale(session)
    await engine.dispose()


@pytest.mark.asyncio
async def test_catalog_is_stale_when_empty_and_fresh_when_scanned() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        assert await catalog_is_stale(session)
        session.add(
            JobBoard(
                provider="greenhouse",
                slug="fresh",
                company_name="Fresh",
                board_url="https://job-boards.greenhouse.io/fresh",
                is_catalog=True,
                last_scanned_at=datetime.now(UTC),
            )
        )
        await session.commit()
        assert not await catalog_is_stale(session)
    await engine.dispose()


@pytest.mark.asyncio
async def test_chat_search_ranks_higher_fit_first() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    now = datetime.now(UTC)
    async with sessions() as session:
        user = User(email="searcher@example.com")
        session.add(user)
        await session.flush()

        resume = Resume(
            user_id=user.id,
            original_filename="resume.pdf",
            content_type="application/pdf",
            size_bytes=100,
            storage_key="users/test/resumes/search.pdf",
            sha256="a" * 64,
            status=ResumeStatus.READY,
        )
        session.add(resume)
        await session.flush()

        block = ResumeTextBlock(
            resume_id=resume.id,
            ordinal=1,
            text="Python FastAPI PostgreSQL",
        )
        session.add(block)
        await session.flush()

        for label in ("Python", "FastAPI", "PostgreSQL"):
            session.add(
                ResumeEvidence(
                    resume_id=resume.id,
                    source_block_id=block.id,
                    evidence_type=EvidenceType.SKILL,
                    status=EvidenceStatus.CONFIRMED,
                    extracted_text=label,
                    source_text=label,
                    confidence=0.9,
                    canonical_skill_name=label,
                )
            )

        board = JobBoard(
            provider="greenhouse",
            slug="acme",
            company_name="Acme",
            board_url="https://job-boards.greenhouse.io/acme",
            is_catalog=True,
            last_scanned_at=now,
        )
        session.add(board)
        await session.flush()
        strong = JobPosting(
            board_id=board.id,
            external_id="1",
            title="Python Backend Engineer",
            description=("Python FastAPI PostgreSQL " * 20)[: MIN_DESCRIPTION_CHARS + 50],
            job_url="https://example.com/1",
            apply_url="https://example.com/1",
            is_live=True,
            first_seen_at=now,
            last_seen_at=now,
            last_verified_at=now,
        )
        weak = JobPosting(
            board_id=board.id,
            external_id="2",
            title="Graphic Designer",
            description=("Design Figma illustrations " * 20)[: MIN_DESCRIPTION_CHARS + 50],
            job_url="https://example.com/2",
            apply_url="https://example.com/2",
            is_live=True,
            first_seen_at=now,
            last_seen_at=now,
            last_verified_at=now,
        )
        session.add_all([strong, weak])
        await session.commit()

        result = await chat_search_jobs(
            session,
            user.id,
            conversation_id=None,
            filters=ChatSearchFilters(),
        )
        assert len(result.jobs) == 2
        assert result.jobs[0].title == "Python Backend Engineer"
        assert result.jobs[0].fit_score is not None
        assert (result.jobs[1].fit_score or 0) <= (result.jobs[0].fit_score or 0)


@pytest.mark.asyncio
async def test_chat_search_reranks_with_jev_when_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tal.features.matching.jev import JevRequirementScore

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    now = datetime.now(UTC)
    async with sessions() as session:
        user = User(email="jev-searcher@example.com")
        session.add(user)
        await session.flush()
        resume = Resume(
            user_id=user.id,
            original_filename="resume.pdf",
            content_type="application/pdf",
            size_bytes=100,
            storage_key="users/test/resumes/jev-search.pdf",
            sha256="b" * 64,
            status=ResumeStatus.READY,
        )
        session.add(resume)
        await session.flush()
        block = ResumeTextBlock(
            resume_id=resume.id,
            ordinal=1,
            text="Python FastAPI PostgreSQL",
        )
        session.add(block)
        await session.flush()
        session.add(
            ResumeEvidence(
                resume_id=resume.id,
                source_block_id=block.id,
                evidence_type=EvidenceType.SKILL,
                status=EvidenceStatus.CONFIRMED,
                extracted_text="Python",
                source_text="Python FastAPI PostgreSQL",
                confidence=0.9,
                canonical_skill_name="Python",
            )
        )
        board = JobBoard(
            provider="greenhouse",
            slug="acme",
            company_name="Acme",
            board_url="https://job-boards.greenhouse.io/acme",
            is_catalog=True,
            last_scanned_at=now,
        )
        session.add(board)
        await session.flush()
        session.add_all(
            [
                JobPosting(
                    board_id=board.id,
                    external_id="1",
                    title="Python Backend Engineer",
                    description=("Python FastAPI PostgreSQL " * 20)[: MIN_DESCRIPTION_CHARS + 50],
                    job_url="https://example.com/1",
                    apply_url="https://example.com/1",
                    is_live=True,
                    first_seen_at=now,
                    last_seen_at=now,
                    last_verified_at=now,
                ),
                JobPosting(
                    board_id=board.id,
                    external_id="2",
                    title="Graphic Designer",
                    description=("Design Figma illustrations " * 20)[: MIN_DESCRIPTION_CHARS + 50],
                    job_url="https://example.com/2",
                    apply_url="https://example.com/2",
                    is_live=True,
                    first_seen_at=now,
                    last_seen_at=now,
                    last_verified_at=now,
                ),
            ]
        )
        await session.commit()

        async def fake_score_requirements(**kwargs: object) -> tuple[JevRequirementScore, ...]:
            title = str(kwargs["title"])
            if title == "Graphic Designer":
                return (JevRequirementScore("Figma", 3.0, 1.0, 1.0),)
            return (JevRequirementScore("Python", 0.3, 0.8, 0.1),)

        monkeypatch.setattr("tal.features.jobs.chat_search.jev_configured", lambda: True)
        monkeypatch.setattr(
            "tal.features.jobs.chat_search.score_requirements",
            fake_score_requirements,
        )
        result = await chat_search_jobs(
            session,
            user.id,
            conversation_id=None,
            filters=ChatSearchFilters(),
        )
        assert result.jobs[0].title == "Graphic Designer"
        assert result.jobs[0].matching_policy_version == "fit-v2-jev"
        assert result.jobs[0].fit_score == 5.0

        filtered = await chat_search_jobs(
            session,
            user.id,
            conversation_id=None,
            filters=ChatSearchFilters(min_fit_score=4.0),
        )
        assert [job.title for job in filtered.jobs] == ["Graphic Designer"]
        assert filtered.jobs[0].fit_score == 5.0
    await engine.dispose()


@pytest.mark.asyncio
async def test_chat_search_filters_query_text() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    user = User(email="filter@example.com")
    now = datetime.now(UTC)
    async with sessions() as session:
        session.add(user)
        await session.flush()
        board = JobBoard(
            provider="greenhouse",
            slug="acme",
            company_name="Acme",
            board_url="https://job-boards.greenhouse.io/acme",
            is_catalog=True,
            last_scanned_at=now,
        )
        session.add(board)
        await session.flush()
        session.add(
            JobPosting(
                board_id=board.id,
                external_id="1",
                title="Python Backend Engineer",
                description=("Python " * 50)[: MIN_DESCRIPTION_CHARS + 20],
                job_url="https://example.com/1",
                apply_url="https://example.com/1",
                is_live=True,
                first_seen_at=now,
                last_seen_at=now,
                last_verified_at=now,
            )
        )
        session.add(
            JobPosting(
                board_id=board.id,
                external_id="2",
                title="Graphic Designer",
                description=("Design " * 50)[: MIN_DESCRIPTION_CHARS + 20],
                job_url="https://example.com/2",
                apply_url="https://example.com/2",
                is_live=True,
                first_seen_at=now,
                last_seen_at=now,
                last_verified_at=now,
            )
        )
        await session.commit()

        result = await chat_search_jobs(
            session,
            user.id,
            conversation_id=None,
            filters=ChatSearchFilters(query="Python"),
        )
        assert len(result.jobs) == 1
        assert result.jobs[0].title == "Python Backend Engineer"
