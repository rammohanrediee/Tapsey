
import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tal.core.config import get_settings
from tal.core.errors import DomainError
from tal.db.session import get_db_session
from tal.features.auth.dependencies import get_current_user
from tal.features.auth.entities import User
from tal.features.evaluations.entities import JobEvaluation
from tal.features.resumes.entities import Resume
from tal.features.resumes.evidence import (
    correct_resume_evidence,
    list_resume_evidence,
    review_resume_evidence,
)
from tal.features.resumes.evidence_client_factory import (
    create_configured_evidence_extractor,
)
from tal.features.resumes.models import ResumeStatus
from tal.features.resumes.processing import process_resume, resume_processing_is_stale
from tal.features.resumes.schemas import (
    ResumeEvidenceCorrection,
    ResumeEvidenceRead,
    ResumeEvidenceReview,
    ResumeRead,
)
from tal.features.resumes.service import (
    create_resume_from_upload,
    delete_resume,
    get_resume_by_id,
)
from tal.features.resumes.storage import StorageBackend, get_resume_storage
from tal.features.resumes.tal_cv import save_tal_cv
from tal.worker.tasks import resumes as resume_tasks
from tal.worker.tasks.evaluations import process_evaluation_task

router = APIRouter(prefix="/resumes")

logger = logging.getLogger(__name__)


async def _queue_waiting_evaluations(
    session: AsyncSession, user_id: UUID, resume_id: UUID
) -> None:
    ids = await session.scalars(
        select(JobEvaluation.id).where(
            JobEvaluation.user_id == user_id,
            JobEvaluation.resume_id == resume_id,
            JobEvaluation.status == "awaiting_review",
        )
    )
    for evaluation_id in ids:
        try:
            process_evaluation_task.delay(str(evaluation_id))
        except Exception:
            logger.exception("Could not queue evaluation %s after evidence review", evaluation_id)


@router.get("", response_model=list[ResumeRead], include_in_schema=False)
@router.get("/", response_model=list[ResumeRead])
async def list_resumes(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> list[ResumeRead]:
    resumes = await session.scalars(
        select(Resume).where(Resume.user_id == current_user.id)
        .order_by(Resume.created_at.desc()).limit(100)
    )
    return [ResumeRead.model_validate(resume) for resume in resumes]


@router.post(
    "",
    response_model=ResumeRead,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
@router.post("/", response_model=ResumeRead, status_code=status.HTTP_201_CREATED)
async def upload_resume(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    storage: Annotated[StorageBackend, Depends(get_resume_storage)],
    file: Annotated[UploadFile, File()],
) -> ResumeRead:
    resume = await create_resume_from_upload(
        file,
        session,
        current_user.id,
        storage,
    )
    try:
        await process_resume(resume_id=resume.id, session=session, storage=storage)
    except DomainError:
        logger.info("Résumé %s could not be parsed", resume.id)
    else:
        if get_settings().evidence_provider != "none":
            try:
                resume_tasks.process_resume_task.delay(str(resume.id))
            except Exception:
                logger.exception("Evidence queue unavailable for résumé %s", resume.id)
                try:
                    await process_resume(
                        resume_id=resume.id,
                        session=session,
                        storage=storage,
                        evidence_extractor=create_configured_evidence_extractor(),
                    )
                except Exception:
                    await session.rollback()
                    logger.exception("Optional evidence extraction failed for résumé %s", resume.id)

    return await get_resume_by_id(resume.id, current_user.id, session)


@router.get(
    "/{resume_id}",response_model=ResumeRead
)
async def get_resume(
    resume_id:UUID,
     session: Annotated[AsyncSession, Depends(get_db_session)],
     current_user: Annotated[User, Depends(get_current_user)],
     storage: Annotated[StorageBackend, Depends(get_resume_storage)],
)->ResumeRead:
    resume = await session.scalar(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == current_user.id)
    )
    if (
        resume is not None
        and resume.status == ResumeStatus.PROCESSING
        and resume_processing_is_stale(resume.updated_at)
    ):
        try:
            await process_resume(resume_id=resume.id, session=session, storage=storage)
        except DomainError:
            logger.info("Stale résumé %s could not be recovered", resume.id)
        except Exception:
            logger.exception("Stale résumé %s recovery failed", resume.id)
    return await get_resume_by_id(resume_id,current_user.id,session)



@router.delete(
    "/{resume_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def del_resume(
    resume_id: UUID,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    current_user: Annotated[User, Depends(get_current_user)],
    storage: Annotated[StorageBackend, Depends(get_resume_storage)],
) -> None:
    await delete_resume(
        resume_id=resume_id,
        user_id=current_user.id,
        session=session,
        storage=storage,
    )

@router.get("/{resume_id}/evidence",response_model=list[ResumeEvidenceRead])
async def get_resume_evidence(
    resume_id:UUID,
    current_user:Annotated[User, Depends(get_current_user)],
    session:Annotated[AsyncSession, Depends(get_db_session)],
)->list[ResumeEvidenceRead]:
    evidence = await list_resume_evidence(
        resume_id=resume_id,
        user_id=current_user.id,
        session=session,
    )
    return [ResumeEvidenceRead.model_validate(item) for item in evidence]


@router.patch("/evidence/{evidence_id}",
              response_model=ResumeEvidenceRead)
async def correct_evidence(
    evidence_id:UUID,
    correction:ResumeEvidenceCorrection,
    current_user:Annotated[User, Depends(get_current_user)],
    session:Annotated[AsyncSession, Depends(get_db_session)],
)->ResumeEvidenceRead:
    evidence=await correct_resume_evidence(
        evidence_id=evidence_id,
        user_id=current_user.id,
        corrected_text=correction.corrected_text,
        session=session
    )
    await save_tal_cv(session, current_user.id, evidence.resume_id)
    from tal.features.evaluations.service import invalidate_ready_evaluations

    await invalidate_ready_evaluations(session, current_user.id, evidence.resume_id)
    await session.commit()
    await _queue_waiting_evaluations(session, current_user.id, evidence.resume_id)

    return ResumeEvidenceRead.model_validate(evidence)


@router.patch("/evidence/{evidence_id}/review", response_model=ResumeEvidenceRead)
async def review_evidence(
    evidence_id: UUID,
    payload: ResumeEvidenceReview,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ResumeEvidenceRead:
    if payload.status.value not in {"confirmed", "rejected"}:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="Choose confirmed or rejected")
    evidence = await review_resume_evidence(
        evidence_id=evidence_id, user_id=current_user.id, status=payload.status, session=session
    )
    await save_tal_cv(session, current_user.id, evidence.resume_id)
    from tal.features.evaluations.service import invalidate_ready_evaluations

    await invalidate_ready_evaluations(session, current_user.id, evidence.resume_id)
    await session.commit()
    await _queue_waiting_evaluations(session, current_user.id, evidence.resume_id)
    return ResumeEvidenceRead.model_validate(evidence)
