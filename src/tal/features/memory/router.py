import hashlib
import secrets
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tal.core.config import settings
from tal.db.session import get_db_session
from tal.features.auth.dependencies import get_current_user
from tal.features.auth.entities import User
from tal.features.conversations.entities import Conversation
from tal.features.memory.entities import CareerMemory
from tal.features.memory.schemas import MemoryApprove, MemoryEdit, MemoryRead, SuggestMemories

router = APIRouter(prefix="/memories")
MAX_APPROVED = 50


def fingerprint(value: str) -> str:
    return hashlib.sha256(" ".join(value.casefold().split()).encode()).hexdigest()


async def owned_memory(session: AsyncSession, user_id: UUID, memory_id: UUID) -> CareerMemory:
    memory = await session.scalar(
        select(CareerMemory).where(
            CareerMemory.id == memory_id,
            CareerMemory.user_id == user_id,
            CareerMemory.status.in_(("pending", "approved")),
        )
    )
    if memory is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    return memory


async def internal_user_id(
    x_tal_chat_tool_key: Annotated[str | None, Header()] = None,
    x_tal_user_id: Annotated[str | None, Header()] = None,
) -> UUID:
    if not x_tal_chat_tool_key or not secrets.compare_digest(
        x_tal_chat_tool_key, settings.chat_tool_secret.get_secret_value()
    ):
        raise HTTPException(status_code=404, detail="Not found")
    try:
        return UUID(x_tal_user_id or "")
    except ValueError as error:
        raise HTTPException(status_code=400, detail="Invalid user") from error


@router.get("", response_model=list[MemoryRead])
async def list_memories(
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    memory_status: Annotated[Literal["pending", "approved"] | None, Query(alias="status")] = None,
    conversation_id: UUID | None = None,
) -> list[CareerMemory]:
    query = select(CareerMemory).where(
        CareerMemory.user_id == user.id,
        CareerMemory.status == (memory_status or "approved"),
    )
    if conversation_id is not None:
        query = query.where(CareerMemory.source_conversation_id == conversation_id)
    result = await session.scalars(query.order_by(CareerMemory.created_at.desc()).limit(100))
    return list(result.all())


@router.patch("/{memory_id}", response_model=MemoryRead)
async def edit_memory(
    memory_id: UUID,
    payload: MemoryEdit,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CareerMemory:
    memory = await owned_memory(session, user.id, memory_id)
    if memory.status != "approved":
        raise HTTPException(status_code=409, detail="Approve this suggestion first")
    value = payload.text.strip()
    if not value:
        raise HTTPException(status_code=422, detail="Memory text is required")
    memory.text = value
    memory.category = payload.category
    memory.fingerprint = fingerprint(memory.text)
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise HTTPException(status_code=409, detail="That memory already exists") from error
    await session.refresh(memory)
    return memory


@router.post("/{memory_id}/approve", response_model=MemoryRead)
async def approve_memory(
    memory_id: UUID,
    payload: MemoryApprove,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> CareerMemory:
    # Serialize approvals for this user so concurrent requests respect the profile limit.
    await session.scalar(select(User).where(User.id == user.id).with_for_update())
    memory = await owned_memory(session, user.id, memory_id)
    if memory.status == "approved":
        return memory
    text = (payload.text or memory.text).strip()
    if not text:
        raise HTTPException(status_code=422, detail="Memory text is required")
    count = (
        await session.scalar(
            select(func.count())
            .select_from(CareerMemory)
            .where(
                CareerMemory.user_id == user.id,
                CareerMemory.status == "approved",
            )
        )
        or 0
    )
    replacement = None
    if memory.replaces_id:
        replacement = await session.scalar(
            select(CareerMemory).where(
                CareerMemory.id == memory.replaces_id,
                CareerMemory.user_id == user.id,
                CareerMemory.status == "approved",
            )
        )
        if replacement is None:
            raise HTTPException(status_code=409, detail="The memory to replace is unavailable")
    if count >= MAX_APPROVED and replacement is None:
        raise HTTPException(
            status_code=409, detail="Memory is full; remove a fact before approving"
        )
    if replacement is not None:
        await session.delete(replacement)
        await session.flush()
    memory.text = text
    memory.category = payload.category or memory.category
    memory.fingerprint = fingerprint(text)
    memory.status = "approved"
    memory.replaces_id = None
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise HTTPException(status_code=409, detail="That memory already exists") from error
    await session.refresh(memory)
    return memory


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: UUID,
    user: Annotated[User, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    memory = await owned_memory(session, user.id, memory_id)
    if memory.status == "pending":
        # Retain only the fingerprint so a dismissed suggestion is not repeated.
        memory.text = ""
        memory.status = "dismissed"
    else:
        await session.delete(memory)
    await session.commit()


@router.get("/internal/context", response_model=list[MemoryRead], include_in_schema=False)
async def internal_context(
    user_id: Annotated[UUID, Depends(internal_user_id)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[CareerMemory]:
    return list(
        (
            await session.scalars(
                select(CareerMemory)
                .where(
                    CareerMemory.user_id == user_id,
                    CareerMemory.status == "approved",
                )
                .order_by(CareerMemory.created_at, CareerMemory.id)
                .limit(MAX_APPROVED)
            )
        ).all()
    )


@router.post(
    "/internal/suggestions",
    status_code=status.HTTP_204_NO_CONTENT,
    include_in_schema=False,
)
async def internal_suggestions(
    payload: SuggestMemories,
    user_id: Annotated[UUID, Depends(internal_user_id)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> None:
    conversation = await session.scalar(
        select(Conversation).where(
            Conversation.id == payload.conversation_id,
            Conversation.user_id == user_id,
            Conversation.deleted_at.is_(None),
        )
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    for proposal in payload.proposals:
        value = proposal.text.strip()
        if not value:
            continue
        digest = fingerprint(value)
        if await session.scalar(
            select(CareerMemory.id).where(
                CareerMemory.user_id == user_id,
                CareerMemory.fingerprint == digest,
            )
        ):
            continue
        if proposal.replaces_id is not None and not await session.scalar(
            select(CareerMemory.id).where(
                CareerMemory.id == proposal.replaces_id,
                CareerMemory.user_id == user_id,
                CareerMemory.status == "approved",
            )
        ):
            continue
        session.add(
            CareerMemory(
                user_id=user_id,
                source_conversation_id=conversation.id,
                text=value,
                fingerprint=digest,
                category=proposal.category,
                replaces_id=proposal.replaces_id,
                status="pending",
            )
        )
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
