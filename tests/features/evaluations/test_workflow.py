from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from tal.db.base import Base
from tal.db.session import get_db_session
from tal.features.applications.entities import Application
from tal.features.auth.dependencies import get_current_user
from tal.features.auth.entities import User
from tal.features.evaluations.entities import JobEvaluation
from tal.features.evaluations.service import process_evaluation
from tal.features.resumes.entities import Resume, ResumeEvidence, ResumeTextBlock
from tal.features.resumes.models import EvidenceStatus, EvidenceType, ResumeStatus
from tal.features.resumes.storage import get_resume_storage
from tal.main import app


class MemoryStorage:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def upload(self, *, storage_key: str, data: bytes, content_type: str) -> None:
        self.files[storage_key] = data

    async def download(self, *, storage_key: str) -> bytes:
        return self.files[storage_key]

    async def delete(self, *, storage_key: str) -> None:
        self.files.pop(storage_key, None)


@pytest.mark.asyncio
async def test_job_evaluation_is_reviewed_saved_idempotent_and_private(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        owner = User(email="evaluation-owner@example.com")
        stranger = User(email="evaluation-stranger@example.com")
        session.add_all([owner, stranger])
        await session.flush()
        resume = Resume(
            user_id=owner.id,
            status=ResumeStatus.READY,
            original_filename="cv.pdf",
            content_type="application/pdf",
            size_bytes=100,
            storage_key="source.pdf",
            sha256="a" * 64,
        )
        session.add(resume)
        await session.flush()
        block = ResumeTextBlock(
            resume_id=resume.id, ordinal=1, text="Built Python APIs for clients"
        )
        session.add_all(
            [
                block,
                ResumeTextBlock(resume_id=resume.id, ordinal=2, text="Worked at Example Ltd"),
            ]
        )
        await session.flush()
        evidence = ResumeEvidence(
            resume_id=resume.id,
            source_block_id=block.id,
            evidence_type=EvidenceType.SKILL,
            status=EvidenceStatus.PENDING,
            extracted_text="Python",
            source_text="Python",
            confidence=0.9,
            canonical_skill_key="python",
            canonical_skill_name="Python",
        )
        session.add(evidence)
        await session.commit()
    user = owner
    storage = MemoryStorage()

    async def db() -> AsyncIterator[AsyncSession]:
        async with sessions() as session:
            yield session

    async def current_user() -> User:
        return user

    app.dependency_overrides[get_db_session] = db
    app.dependency_overrides[get_current_user] = current_user
    app.dependency_overrides[get_resume_storage] = lambda: storage
    from tal.features.evaluations import router
    from tal.features.resumes import router as resume_router

    monkeypatch.setattr(router, "_queue", lambda evaluation: None)
    queued: list[str] = []
    monkeypatch.setattr(resume_router.process_evaluation_task, "delay", queued.append)
    try:
        with TestClient(app) as client:
            payload = {
                "resume_id": str(resume.id),
                "title": "Python Engineer",
                "company_name": "Example",
                "description": "We need a Python engineer who builds Python services and APIs " * 3,
            }
            headers = {"Idempotency-Key": str(uuid4())}
            first = client.post("/api/v1/evaluations/", json=payload, headers=headers)
            assert first.status_code == 201, first.text
            evaluation_id = first.json()["id"]
            assert first.json()["status"] == "awaiting_review"
            duplicate = client.post("/api/v1/evaluations/", json=payload, headers=headers)
            assert duplicate.json()["id"] == evaluation_id
            assert (
                client.post(
                    "/api/v1/evaluations/",
                    json={**payload, "company_name": "Other"},
                    headers=headers,
                ).status_code
                == 409
            )
            async with sessions() as session:
                assert len((await session.scalars(select(Application))).all()) == 1
                await process_evaluation(session, UUID(evaluation_id))
                pending = await session.get(JobEvaluation, UUID(evaluation_id))
                assert pending is not None and pending.status == "awaiting_review"
            reviewed = client.patch(
                f"/api/v1/resumes/evidence/{evidence.id}/review", json={"status": "confirmed"}
            )
            assert reviewed.status_code == 200
            assert evaluation_id in queued
            saved_cvs = client.get("/api/v1/tal-cvs/").json()
            assert len(saved_cvs) == 1
            assert saved_cvs[0]["content"]["reviewed_evidence"][0]["source_quote"] == "Python"
            async with sessions() as session:
                await process_evaluation(session, UUID(evaluation_id))
            report = client.get(f"/api/v1/evaluations/{evaluation_id}").json()
            assert report["status"] == "ready"
            assert report["tal_cv_id"] == saved_cvs[0]["id"]
            assert report["cv_draft"] is None
            assert report["report"]["score"] == 100
            assert report["report"]["requirements"][0]["source_quote"] == "Python"
            assert "Python engineer" in report["report"]["requirements"][0]["job_quote"]
            assert client.get(f"/api/v1/evaluations/{evaluation_id}/cv.pdf").status_code == 404
            optimized = client.post(f"/api/v1/evaluations/{evaluation_id}/optimize")
            assert optimized.status_code == 200, optimized.text
            assert optimized.json()["cv_draft"]["tal_cv_id"] == saved_cvs[0]["id"]
            approved = client.post(f"/api/v1/evaluations/{evaluation_id}/approve")
            assert approved.status_code == 200, approved.text
            pdf_response = client.get(f"/api/v1/evaluations/{evaluation_id}/cv.pdf")
            assert pdf_response.status_code == 200
            assert b"%PDF" in pdf_response.content[:8]
            pdf_text = PdfReader(BytesIO(pdf_response.content)).pages[0].extract_text() or ""
            assert "Python" in pdf_text
            assert "Worked at Example Ltd" in pdf_text
            second = client.post(
                "/api/v1/evaluations/",
                json=payload,
                headers={"Idempotency-Key": str(uuid4())},
            )
            second_id = second.json()["id"]
            async with sessions() as session:
                await process_evaluation(session, UUID(second_id))
            assert client.post(f"/api/v1/evaluations/{second_id}/optimize").status_code == 200
            assert (
                client.patch(
                    f"/api/v1/resumes/evidence/{evidence.id}/review",
                    json={"status": "rejected"},
                ).status_code
                == 200
            )
            versions = client.get("/api/v1/tal-cvs/").json()
            assert [cv["version"] for cv in versions] == [2, 1]
            assert versions[0]["content"]["reviewed_evidence"] == []
            stale_report = client.get(f"/api/v1/evaluations/{second_id}").json()
            assert stale_report["status"] == "awaiting_review"
            assert stale_report["report"] is None
            stale = client.post(f"/api/v1/evaluations/{second_id}/approve")
            assert stale.status_code == 409
            user = stranger
            assert client.get(f"/api/v1/evaluations/{evaluation_id}").status_code == 404
            assert client.get(f"/api/v1/tal-cvs/{saved_cvs[0]['id']}").status_code == 404
            assert client.get("/api/v1/tal-cvs/").json() == []
            assert client.post(f"/api/v1/evaluations/{evaluation_id}/optimize").status_code == 404
            assert client.post(f"/api/v1/evaluations/{evaluation_id}/approve").status_code == 404
            assert client.get(f"/api/v1/evaluations/{evaluation_id}/cv.pdf").status_code == 404
            assert client.get("/api/v1/evaluations/").json() == []
            assert client.get("/api/v1/applications/").json() == []
            assert client.get("/api/v1/resumes/").json() == []
            assert (
                client.post(
                    "/api/v1/evaluations/",
                    json=payload,
                    headers={"Idempotency-Key": str(uuid4())},
                ).status_code
                == 404
            )
            user = owner
            storage.files["source.pdf"] = b"source"
            assert any(key.endswith("approved.pdf") for key in storage.files)
            assert client.delete(f"/api/v1/resumes/{resume.id}").status_code == 204
            assert not any(key.endswith("approved.pdf") for key in storage.files)
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


@pytest.mark.asyncio
async def test_stale_processing_evaluation_can_run_again() -> None:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with sessions() as session:
        owner = User(email="stale-evaluation@example.com")
        session.add(owner)
        await session.flush()
        resume = Resume(
            user_id=owner.id,
            status=ResumeStatus.READY,
            original_filename="cv.pdf",
            content_type="application/pdf",
            size_bytes=100,
            storage_key="source.pdf",
            sha256="b" * 64,
        )
        session.add(resume)
        await session.flush()
        block = ResumeTextBlock(
            resume_id=resume.id, ordinal=1, text="Built Python APIs for clients"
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
                source_text="Built Python APIs for clients",
                confidence=0.9,
                canonical_skill_key="python",
                canonical_skill_name="Python",
            )
        )
        evaluation = JobEvaluation(
            user_id=owner.id,
            resume_id=resume.id,
            idempotency_key="stale-eval",
            title="Python Engineer",
            company_name="Example",
            submitted_description=(
                "We need a Python engineer who builds Python services and APIs " * 3
            ),
            status="processing",
            updated_at=datetime.now(UTC) - timedelta(minutes=6),
        )
        session.add(evaluation)
        await session.commit()
        await process_evaluation(session, evaluation.id)
        await session.refresh(evaluation)
        assert evaluation.status == "ready"
        assert evaluation.score == 100
    await engine.dispose()
