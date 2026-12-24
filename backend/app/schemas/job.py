import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from app.models.job import JobStatus

StageName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class JobTemplateCreate(BaseModel):
    name: str
    source: str = "custom"
    title_template: str
    description_template: str
    fields: dict = {}


class JobTemplateOut(JobTemplateCreate):
    id: uuid.UUID
    created_at: datetime

    class Config:
        from_attributes = True


class JobCreate(BaseModel):
    title: str  # may be empty when a template supplies it; checked after that
    description: str
    location: str | None = None
    employment_type: str | None = None
    template_id: uuid.UUID | None = None
    # optional custom checkpoint names; defaults used if omitted
    pipeline_stages: list[StageName] | None = None


class JobStatusUpdate(BaseModel):
    status: Literal["open", "closed"]


class JobOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str
    location: str | None
    employment_type: str | None
    status: JobStatus
    created_at: datetime
    company_name: str | None = None

    class Config:
        from_attributes = True


class RecruiterJobOut(JobOut):
    """A recruiter's own jobs, with stats that aren't shown to candidates."""

    application_count: int
    linkedin_status: str | None = None
