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
    # Who the post is published as, for the preview: "organization" or "person".
    posted_as: str = "organization"
    author_name: str | None = None
    visibility: str = "PUBLIC"

    class Config:
        from_attributes = True
