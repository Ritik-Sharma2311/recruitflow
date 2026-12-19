import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.linkedin import LinkedInPostStatus


class LinkedInPostOut(BaseModel):
    job_id: uuid.UUID
    status: LinkedInPostStatus
    mode: str
    post_text: str
    external_id: str | None
    post_url: str | None
    error: str | None
    attempts: int
    posted_at: datetime | None
    company_name: str | None = None

    class Config:
        from_attributes = True
