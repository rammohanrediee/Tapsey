from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tal.db.session import get_db_session
from tal.features.auth.dependencies import get_current_user
from tal.features.auth.entities import User
from tal.features.resumes.tal_cv import TalCV

router = APIRouter(prefix="/tal-cvs")


class TalCVRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    resume_id: UUID
    version: int
    content: dict[str, object]
    created_at: datetime


@router.get("", response_model=list[TalCVRead], include_in_schema=False)
@router.get("/", response_model=list[TalCVRead])
async def list_tal_cvs(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[TalCVRead]:
    cvs = await session.scalars(
        select(TalCV).where(TalCV.user_id == user.id).order_by(TalCV.created_at.desc()).limit(100)
    )
    return [TalCVRead.model_validate(cv) for cv in cvs]


@router.get("/{cv_id}", response_model=TalCVRead)
async def get_tal_cv(
    cv_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TalCVRead:
    cv = await session.scalar(select(TalCV).where(TalCV.id == cv_id, TalCV.user_id == user.id))
    if cv is None:
        raise HTTPException(status_code=404, detail="Tapsey CV not found")
    return TalCVRead.model_validate(cv)
