"""Versioned, job-independent Tapsey CV snapshots for one candidate."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, UniqueConstraint, Uuid, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from tal.db.base import Base
from tal.features.resumes.entities import Resume, ResumeEvidence, ResumeTextBlock


class TalCV(Base):
    __tablename__ = "tal_cvs"
    __table_args__ = (UniqueConstraint("resume_id", "version", name="uq_tal_cv_resume_version"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    resume_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False
    )


async def latest_tal_cv(session: AsyncSession, user_id: UUID, resume_id: UUID) -> TalCV | None:
    return await session.scalar(
        select(TalCV)
        .where(TalCV.user_id == user_id, TalCV.resume_id == resume_id)
        .order_by(TalCV.version.desc())
        .limit(1)
    )


async def save_tal_cv(session: AsyncSession, user_id: UUID, resume_id: UUID) -> TalCV:
    resume = await session.scalar(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user_id).with_for_update()
    )
    if resume is None:
        raise LookupError("Résumé not found")
    blocks = list(
        (
            await session.scalars(
                select(ResumeTextBlock)
                .where(ResumeTextBlock.resume_id == resume_id)
                .order_by(ResumeTextBlock.ordinal)
            )
        ).all()
    )
    evidence = list(
        (
            await session.scalars(
                select(ResumeEvidence)
                .where(ResumeEvidence.resume_id == resume_id)
                .order_by(ResumeEvidence.created_at, ResumeEvidence.id)
            )
        ).all()
    )
    content: dict[str, object] = {
        "source_blocks": [
            {"id": str(block.id), "ordinal": block.ordinal, "text": block.text} for block in blocks
        ],
        "reviewed_evidence": [
            {
                "id": str(item.id),
                "type": item.evidence_type.value,
                "text": item.corrected_text or item.extracted_text,
                "source_quote": item.source_text,
                "canonical_skill_key": item.canonical_skill_key,
            }
            for item in evidence
            if item.status.value in {"confirmed", "corrected"}
        ],
    }
    latest = await latest_tal_cv(session, user_id, resume_id)
    if latest is not None and latest.content == content:
        return latest
    cv = TalCV(
        user_id=user_id,
        resume_id=resume_id,
        version=1 if latest is None else latest.version + 1,
        content=content,
    )
    session.add(cv)
    await session.flush()
    return cv
