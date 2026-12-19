import uuid
from datetime import datetime
from pydantic import BaseModel

from app.models.job import JobStatus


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
    title: str
    description: str
    location: str | None = None
    employment_type: str | None = None
    template_id: uuid.UUID | None = None
    # optional custom checkpoint names; defaults used if omitted
    pipeline_stages: list[str] | None = None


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
