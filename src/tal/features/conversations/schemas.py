from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    created_at: datetime


class ConversationTitle(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    only_if_new: bool = False


class ChatConnectionToken(BaseModel):
    token: str
    expires_at: datetime
