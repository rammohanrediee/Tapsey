from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class EvaluationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    resume_id: UUID
    title: str = Field(min_length=1, max_length=200)
    company_name: str = Field(min_length=1, max_length=200)
    job_url: HttpUrl | None = None
    description: str | None = Field(default=None, min_length=80, max_length=50_000)

    @model_validator(mode="after")
    def require_source(self) -> "EvaluationCreate":
        if self.job_url is None and self.description is None:
            raise ValueError("Provide a job URL or description")
        if self.job_url is not None and self.job_url.scheme != "https":
            raise ValueError("Use a public HTTPS job URL")
        return self


class EvaluationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    resume_id: UUID
    tal_cv_id: UUID | None
    title: str
    company_name: str
    job_url: str | None
    status: str
    error_message: str | None
    report: dict[str, object] | None
    cv_draft: dict[str, object] | None
    score: int | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime
