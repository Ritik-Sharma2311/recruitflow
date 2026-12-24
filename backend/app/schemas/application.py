import uuid
from datetime import datetime
from pydantic import BaseModel


class ApplicationOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    candidate_id: uuid.UUID
    current_stage_id: uuid.UUID | None
    # Note: the raw server-side file path is intentionally NOT exposed here
    # (it's an internal detail and a minor info leak). Use
    # GET /api/applications/{id}/cv to fetch the actual file.
    cover_note: str | None
    # pending | clean | infected | failed. A CV can only be downloaded once
    # this is "clean".
    cv_scan_status: str = "clean"
    created_at: datetime
    candidate_name: str | None = None
    candidate_email: str | None = None
    job_title: str | None = None
    current_stage_name: str | None = None

    class Config:
        from_attributes = True


class StageMoveRequest(BaseModel):
    stage_id: uuid.UUID


class PipelineStageOut(BaseModel):
    id: uuid.UUID
    name: str
    order: int

    class Config:
        from_attributes = True
