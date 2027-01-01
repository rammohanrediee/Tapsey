from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tal.db.session import get_db_session
from tal.features.auth.dependencies import get_current_user
from tal.features.auth.entities import User
from tal.features.evaluations.entities import JobEvaluation
from tal.features.evaluations.schemas import EvaluationCreate, EvaluationRead
from tal.features.evaluations.service import (
    approve_evaluation,
    create_evaluation,
    evaluation_processing_is_stale,
    optimize_evaluation,
    owned_evaluation,
)
from tal.features.resumes.storage import StorageBackend, get_resume_storage
from tal.worker.tasks.evaluations import process_evaluation_task

router = APIRouter(prefix="/evaluations")


def _queue(evaluation: JobEvaluation) -> None:
    try:
        process_evaluation_task.delay(str(evaluation.id))
    except Exception as error:
        raise HTTPException(
            status_code=503, detail="Evaluation queue unavailable; retry shortly"
        ) from error


@router.post(
    "",
    response_model=EvaluationRead,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
@router.post("/", response_model=EvaluationRead, status_code=status.HTTP_201_CREATED)
async def create(
    payload: EvaluationCreate,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    idempotency_key: Annotated[str, Header(min_length=8, max_length=100)],
) -> EvaluationRead:
    try:
        evaluation, created = await create_evaluation(session, user.id, payload, idempotency_key)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if created or evaluation.status in {"awaiting_review", "failed"}:
        _queue(evaluation)
    return EvaluationRead.model_validate(evaluation)


@router.get("", response_model=list[EvaluationRead], include_in_schema=False)
@router.get("/", response_model=list[EvaluationRead])
async def list_evaluations(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[EvaluationRead]:
    results = await session.scalars(
        select(JobEvaluation)
        .where(JobEvaluation.user_id == user.id)
        .order_by(JobEvaluation.created_at.desc())
        .limit(100)
    )
    return [EvaluationRead.model_validate(item) for item in results]


@router.get("/{evaluation_id}", response_model=EvaluationRead)
async def get_evaluation(
    evaluation_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> EvaluationRead:
    evaluation = await owned_evaluation(session, user.id, evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    return EvaluationRead.model_validate(evaluation)


@router.post("/{evaluation_id}/retry", response_model=EvaluationRead)
async def retry(
    evaluation_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> EvaluationRead:
    evaluation = await owned_evaluation(session, user.id, evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    if evaluation.status in {"awaiting_review", "failed"} or (
        evaluation.status == "processing" and evaluation_processing_is_stale(evaluation)
    ):
        _queue(evaluation)
    return EvaluationRead.model_validate(evaluation)


@router.post("/{evaluation_id}/approve", response_model=EvaluationRead)
async def approve(
    evaluation_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    storage: Annotated[StorageBackend, Depends(get_resume_storage)],
) -> EvaluationRead:
    evaluation = await owned_evaluation(session, user.id, evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    try:
        approved = await approve_evaluation(session, storage, evaluation)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return EvaluationRead.model_validate(approved)


@router.post("/{evaluation_id}/optimize", response_model=EvaluationRead)
async def optimize(
    evaluation_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> EvaluationRead:
    evaluation = await owned_evaluation(session, user.id, evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    try:
        optimized = await optimize_evaluation(session, evaluation)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return EvaluationRead.model_validate(optimized)


@router.get("/{evaluation_id}/cv.pdf")
async def download_cv(
    evaluation_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    storage: Annotated[StorageBackend, Depends(get_resume_storage)],
) -> Response:
    evaluation = await owned_evaluation(session, user.id, evaluation_id)
    if evaluation is None or not evaluation.pdf_storage_key or evaluation.approved_at is None:
        raise HTTPException(status_code=404, detail="Approved CV not found")
    pdf = await storage.download(storage_key=evaluation.pdf_storage_key)
    return StreamingResponse(
        iter([pdf]),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="tailored-cv.pdf"'},
    )
