import uuid
from datetime import datetime
from pydantic import BaseModel


class ApplicationOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID | None
    current_stage_id: uuid.UUID | None
    # Note: the raw server-side file path is intentionally NOT exposed here
    # (it's an internal detail and a minor info leak). Use
    # GET /api/applications/{id}/cv to fetch the actual file.
    cover_note: str | None
    recruiter_notes: str | None = None
    # none | pending | clean | infected | failed. A CV can only be downloaded
    # once this is "clean".
    cv_scan_status: str = "clean"
    has_cv: bool = True
    created_at: datetime
    # Who the applicant is (the names candidate_* are kept for the UI).
    candidate_name: str | None = None
    candidate_email: str | None = None
    applicant_phone: str | None = None
    linkedin_url: str | None = None
    current_company: str | None = None
    experience_years: float | None = None
    location: str | None = None
    notice_period: str | None = None
    linkedin_verified: bool = False
    source: str = "website"
    is_demo: bool = False
    job_title: str | None = None
    current_stage_name: str | None = None

    class Config:
        from_attributes = True


class AssignJobRequest(BaseModel):
    job_id: uuid.UUID


class StageMoveRequest(BaseModel):
    stage_id: uuid.UUID


class PipelineStageOut(BaseModel):
    id: uuid.UUID
    name: str
    order: int

    class Config:
        from_attributes = True
