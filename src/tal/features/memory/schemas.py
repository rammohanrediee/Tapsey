from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["preference", "skill", "goal", "constraint"]


class MemoryProposal(BaseModel):
    text: str = Field(min_length=1, max_length=250)
    category: Category
    replaces_id: UUID | None = None


class SuggestMemories(BaseModel):
    conversation_id: UUID
    proposals: list[MemoryProposal] = Field(max_length=2)


class MemoryEdit(BaseModel):
    text: str = Field(min_length=1, max_length=250)
    category: Category


class MemoryApprove(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=250)
    category: Category | None = None


class MemoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    text: str
    category: Category
    status: Literal["pending", "approved"]
    replaces_id: UUID | None
    source_conversation_id: UUID | None
    created_at: datetime
    updated_at: datetime
