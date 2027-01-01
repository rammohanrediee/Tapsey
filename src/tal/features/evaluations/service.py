import asyncio
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tal.features.applications.entities import Application
from tal.features.applications.models import ApplicationStatus
from tal.features.evaluations.analysis import analyze_job, build_optimized_draft
from tal.features.evaluations.entities import JobEvaluation
from tal.features.evaluations.pdf import render_cv_pdf
from tal.features.evaluations.schemas import EvaluationCreate
from tal.features.evaluations.source import _fetch
from tal.features.matching.jev import job_requirement_names, score_requirements
from tal.features.resumes.entities import Resume, ResumeEvidence
from tal.features.resumes.models import ResumeStatus
from tal.features.resumes.storage import StorageBackend
from tal.features.resumes.tal_cv import TalCV, save_tal_cv

logger = logging.getLogger(__name__)
EVALUATION_PROCESSING_STALE = timedelta(minutes=5)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def evaluation_processing_is_stale(evaluation: JobEvaluation) -> bool:
    return datetime.now(UTC) - _aware(evaluation.updated_at) > EVALUATION_PROCESSING_STALE


async def invalidate_ready_evaluations(
    session: AsyncSession, user_id: UUID, resume_id: UUID
) -> None:
    evaluations = list(
        (
            await session.scalars(
                select(JobEvaluation).where(
                    JobEvaluation.user_id == user_id,
                    JobEvaluation.resume_id == resume_id,
                    JobEvaluation.status == "ready",
                )
            )
        ).all()
    )
    for evaluation in evaluations:
        evaluation.status = "awaiting_review"
        evaluation.report = None
        evaluation.score = None
        evaluation.cv_draft = None
        evaluation.error_message = None
    if evaluations:
        await session.flush()


def _matches_request(evaluation: JobEvaluation, payload: EvaluationCreate) -> bool:
    return (
        evaluation.resume_id == payload.resume_id
        and evaluation.title == payload.title
        and evaluation.company_name == payload.company_name
        and evaluation.job_url == (str(payload.job_url) if payload.job_url else None)
        and evaluation.submitted_description == payload.description
    )


async def owned_evaluation(
    session: AsyncSession, user_id: UUID, evaluation_id: UUID
) -> JobEvaluation | None:
    return await session.scalar(
        select(JobEvaluation).where(
            JobEvaluation.id == evaluation_id, JobEvaluation.user_id == user_id
        )
    )


async def create_evaluation(
    session: AsyncSession, user_id: UUID, payload: EvaluationCreate, key: str
) -> tuple[JobEvaluation, bool]:
    existing = await session.scalar(
        select(JobEvaluation).where(
            JobEvaluation.user_id == user_id, JobEvaluation.idempotency_key == key
        )
    )
    if existing is not None:
        if not _matches_request(existing, payload):
            raise ValueError("Idempotency key already belongs to another job")
        return existing, False
    resume = await session.scalar(
        select(Resume).where(Resume.id == payload.resume_id, Resume.user_id == user_id)
    )
    if resume is None:
        raise LookupError("Résumé not found")
    if resume.status != ResumeStatus.READY:
        raise ValueError("Wait until résumé processing finishes")
    evaluation = JobEvaluation(
        user_id=user_id,
        resume_id=resume.id,
        idempotency_key=key,
        title=payload.title,
        company_name=payload.company_name,
        job_url=str(payload.job_url) if payload.job_url else None,
        submitted_description=payload.description,
        status="awaiting_review",
    )
    session.add(evaluation)
    try:
        await session.flush()
        session.add(
            Application(
                user_id=user_id,
                evaluation_id=evaluation.id,
                company_name=payload.company_name,
                role_title=payload.title,
                job_url=evaluation.job_url,
                status=ApplicationStatus.SAVED,
            )
        )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await session.scalar(
            select(JobEvaluation).where(
                JobEvaluation.user_id == user_id, JobEvaluation.idempotency_key == key
            )
        )
        if existing is None:
            raise
        if not _matches_request(existing, payload):
            raise ValueError("Idempotency key already belongs to another job") from None
        return existing, False
    return evaluation, True


async def process_evaluation(session: AsyncSession, evaluation_id: UUID) -> None:
    evaluation = await session.scalar(
        select(JobEvaluation).where(JobEvaluation.id == evaluation_id).with_for_update()
    )
    if evaluation is None or evaluation.status in {"ready", "approved"}:
        return
    if evaluation.status == "processing" and not evaluation_processing_is_stale(evaluation):
        return
    evidence = list(
        (
            await session.scalars(
                select(ResumeEvidence).where(ResumeEvidence.resume_id == evaluation.resume_id)
            )
        ).all()
    )
    if not any(item.status.value in {"confirmed", "corrected"} for item in evidence):
        evaluation.status = "awaiting_review"
        await session.commit()
        return
    cv = await save_tal_cv(session, evaluation.user_id, evaluation.resume_id)
    evaluation.tal_cv_id = cv.id
    evaluation.status = "processing"
    evaluation.error_message = None
    await session.commit()
    try:
        if evaluation.job_url:
            try:
                description = await asyncio.to_thread(_fetch, evaluation.job_url)
                source = "url"
            except ValueError:
                if evaluation.submitted_description is None:
                    raise
                description = evaluation.submitted_description
                source = "pasted"
        else:
            description = evaluation.submitted_description or ""
            source = "pasted"
        if len(description.strip()) < 80:
            raise ValueError("Job description is too short; paste the full description")
        reviewed_quotes = tuple(
            item.source_text.strip()
            for item in evidence
            if item.status.value in {"confirmed", "corrected"} and item.source_text.strip()
        )
        jev_scores = await score_requirements(
            title=evaluation.title,
            description=description,
            evidence_quotes=reviewed_quotes,
            requirements=job_requirement_names(evaluation.title, description),
        )
        report, score = analyze_job(
            title=evaluation.title,
            description=description,
            source=source,
            evidence=evidence,
            jev_normalized_scores=(
                {item.requirement: item.normalized for item in jev_scores} if jev_scores else None
            ),
        )
        evaluation.source_description = description
        evaluation.report = report
        evaluation.score = score
        evaluation.status = "ready"
    except ValueError as error:
        evaluation.status = "failed"
        evaluation.error_message = str(error)[:300]
    except Exception:
        logger.exception("Evaluation %s failed", evaluation.id)
        evaluation.status = "failed"
        evaluation.error_message = "Evaluation failed; retry shortly"
    await session.commit()


async def optimize_evaluation(session: AsyncSession, evaluation: JobEvaluation) -> JobEvaluation:
    if evaluation.status == "approved" and evaluation.cv_draft:
        return evaluation
    if evaluation.status != "ready" or not evaluation.report:
        raise ValueError("The report card is not ready")
    cv = await session.scalar(
        select(TalCV).where(
            TalCV.id == evaluation.tal_cv_id,
            TalCV.user_id == evaluation.user_id,
            TalCV.resume_id == evaluation.resume_id,
        )
    )
    if cv is None:
        raise ValueError("The saved Tapsey CV is unavailable; retry the evaluation")
    evaluation.cv_draft = build_optimized_draft(evaluation.title, evaluation.report, cv)
    await session.commit()
    return evaluation


async def approve_evaluation(
    session: AsyncSession, storage: StorageBackend, evaluation: JobEvaluation
) -> JobEvaluation:
    if evaluation.approved_at is not None:
        return evaluation
    if evaluation.status != "ready" or not evaluation.cv_draft:
        raise ValueError("The CV draft is not ready")
    sections = evaluation.cv_draft.get("sections")
    if not isinstance(sections, list):
        raise ValueError("The CV draft is invalid")
    selected_sections = [section for section in sections if section.get("evidence_id")]
    evidence_ids = [UUID(str(section["evidence_id"])) for section in selected_sections]
    current_evidence = list(
        (
            await session.scalars(
                select(ResumeEvidence).where(
                    ResumeEvidence.resume_id == evaluation.resume_id,
                    ResumeEvidence.id.in_(evidence_ids),
                )
            )
        ).all()
    )
    by_id = {item.id: item for item in current_evidence}
    if any(
        evidence_id not in by_id
        or by_id[evidence_id].status.value not in {"confirmed", "corrected"}
        or by_id[evidence_id].source_text != section["text"]
        for evidence_id, section in zip(evidence_ids, selected_sections, strict=True)
    ):
        raise ValueError("Résumé evidence changed; run a new evaluation before approving")
    pdf = render_cv_pdf(evaluation.title, sections)
    key = f"users/{evaluation.user_id}/evaluations/{evaluation.id}/approved.pdf"
    await storage.upload(storage_key=key, data=pdf, content_type="application/pdf")
    evaluation.pdf_storage_key = key
    evaluation.approved_at = datetime.now(UTC)
    evaluation.status = "approved"
    await session.commit()
    return evaluation
