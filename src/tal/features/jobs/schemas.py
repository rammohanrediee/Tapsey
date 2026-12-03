from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class WatchCreate(BaseModel):
    board_url: str = Field(max_length=2048)


class BoardRead(BaseModel):
    id: UUID
    provider: str
    company_name: str
    board_url: str
    last_scanned_at: datetime | None
    last_error: str | None


class JobRead(BaseModel):
    id: UUID
    company_name: str
    provider: str
    title: str
    location: str | None
    work_mode: str | None
    employment_type: str | None
    description: str | None
    job_url: str
    apply_url: str
    is_live: bool
    first_seen_at: datetime
    last_verified_at: datetime
    posted_at: datetime | None = None
    hiring_countries: list[str] = Field(default_factory=list)
    hiring_regions: list[str] = Field(default_factory=list)
    hiring_worldwide: bool = False
    workplace_city: str | None = None
    workplace_country: str | None = None
    role_category: str | None = None
    seniority: str | None = None
    contract_type: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    visa_sponsorship: bool | None = None
    relocation: str | None = None
    english_level: str | None = None
    experience_min_years: float | None = None


class JobSearchFilters(BaseModel):
    query: str | None = Field(default=None, max_length=100)
    title_terms: list[str] = Field(default_factory=list, max_length=10)
    exclude_title_terms: list[str] = Field(default_factory=list, max_length=10)
    description_terms: list[str] = Field(default_factory=list, max_length=10)
    exclude_description_terms: list[str] = Field(default_factory=list, max_length=10)
    location_exclude_terms: list[str] = Field(default_factory=list, max_length=10)
    role_categories: list[str] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=20)
    exclude_skills: list[str] = Field(default_factory=list, max_length=20)
    require_all_skills: bool = False
    seniorities: list[str] = Field(default_factory=list, max_length=20)
    experience_max_years: float | None = Field(default=None, ge=0, le=50)
    countries: list[str] = Field(default_factory=list, max_length=25)
    regions: list[str] = Field(default_factory=list, max_length=10)
    cities: list[str] = Field(default_factory=list, max_length=25)
    locations: list[str] = Field(default_factory=list, max_length=25)
    work_modes: list[str] = Field(default_factory=list, max_length=3)
    employment_types: list[str] = Field(default_factory=list, max_length=10)
    contract_types: list[str] = Field(default_factory=list, max_length=10)
    companies: list[str] = Field(default_factory=list, max_length=25)
    exclude_companies: list[str] = Field(default_factory=list, max_length=25)
    sources: list[str] = Field(default_factory=list, max_length=20)
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default=None, min_length=3, max_length=3)
    salary_period: str | None = Field(default=None, max_length=20)
    visa_sponsorship: bool | None = None
    relocation: list[str] = Field(default_factory=list, max_length=10)
    english_levels: list[str] = Field(default_factory=list, max_length=10)
    posted_within_days: int | None = Field(default=None, ge=1, le=365)
    new_within_days: int | None = Field(default=None, ge=1, le=365)
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=50, ge=1, le=100)

    @field_validator(
        "title_terms",
        "exclude_title_terms",
        "description_terms",
        "exclude_description_terms",
        "location_exclude_terms",
        "role_categories",
        "skills",
        "exclude_skills",
        "seniorities",
        "regions",
        "cities",
        "locations",
        "work_modes",
        "employment_types",
        "contract_types",
        "companies",
        "exclude_companies",
        "sources",
        "relocation",
        "english_levels",
    )
    @classmethod
    def bounded_values(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value or len(value) > 100 for value in cleaned):
            raise ValueError("Filter values must be 1–100 characters")
        return list(dict.fromkeys(cleaned))

    @field_validator("countries")
    @classmethod
    def country_codes(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip().upper() for value in values]
        if any(len(value) != 2 or not value.isascii() or not value.isalpha() for value in cleaned):
            raise ValueError("Countries must use two-letter ISO codes")
        return list(dict.fromkeys(cleaned))

    @model_validator(mode="after")
    def comparable_salary(self) -> "JobSearchFilters":
        if (self.salary_min is not None or self.salary_max is not None) and (
            not self.salary_currency or not self.salary_period
        ):
            raise ValueError("Salary filters need a currency and pay period")
        if (
            self.salary_min is not None
            and self.salary_max is not None
            and self.salary_min > self.salary_max
        ):
            raise ValueError("Minimum salary exceeds maximum salary")
        return self


class JobSearchResponse(BaseModel):
    jobs: list[JobRead]
    has_more: bool
    facets: dict[str, list[str]]


class ScanRead(BaseModel):
    board_id: UUID
    status: str
    found_count: int
    error: str | None


class JobFitRead(JobRead):
    fit_score: float | None
    matched_skills: list[str]
    jd_skills_missing_from_resume: list[str] = Field(default_factory=list)
    validation_status: Literal["ok", "thin_description"]
    matching_policy_version: str


class ChatSearchRequest(BaseModel):
    query: str | None = Field(default=None, max_length=100)
    location: str | None = Field(default=None, max_length=100)
    work_mode: str | None = Field(default=None, max_length=50)
    company: str | None = Field(default=None, max_length=100)
    since_days: int | None = Field(default=None, ge=1, le=90)
    use_resume_skills: bool = True
    min_fit_score: float | None = Field(default=None, ge=0.0, le=5.0)
    conversation_id: UUID | None = None
    search_filters: JobSearchFilters | None = None


class ChatSearchResponse(BaseModel):
    jobs: list[JobFitRead]
    skills_considered: list[str]
    resume_id: UUID | None
    feed_stale: bool
