import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, DateTime, ForeignKey, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.session import Base


class Application(Base):
    """
    The "entry" created when a candidate applies: CV -> Job Application ->
    Entry, per the brief. One row per (candidate, job) pair.
    """

    __tablename__ = "applications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), nullable=False)
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    current_stage_id = Column(UUID(as_uuid=True), ForeignKey("pipeline_stages.id"), nullable=True)

    # Where the CV lives: a file path (cv_storage "local") or an S3 key
    # ("s3"). cv_scan_status is pending until the malware scan reports back;
    # only "clean" CVs can be downloaded.
    cv_file_path = Column(String, nullable=False)
    cv_storage = Column(String(16), nullable=False, default="local", server_default="local")
    cv_scan_status = Column(String(16), nullable=False, default="clean", server_default="clean")
    cover_note = Column(Text, nullable=True)
    recruiter_notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    job = relationship("Job", back_populates="applications")
    candidate = relationship("User")
    current_stage = relationship("PipelineStage")

    # Read-only conveniences for API responses, so the UI can show names
    # instead of raw IDs.
    @property
    def candidate_name(self) -> str | None:
        return self.candidate.full_name if self.candidate else None

    @property
    def candidate_email(self) -> str | None:
        return self.candidate.email if self.candidate else None

    @property
    def job_title(self) -> str | None:
        return self.job.title if self.job else None

    @property
    def current_stage_name(self) -> str | None:
        return self.current_stage.name if self.current_stage else None


class ApplicationStageHistory(Base):
    """Audit trail of every stage move, so the pipeline is traceable."""

    __tablename__ = "application_stage_history"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_id = Column(UUID(as_uuid=True), ForeignKey("applications.id"), nullable=False)
    stage_id = Column(UUID(as_uuid=True), ForeignKey("pipeline_stages.id"), nullable=False)
    changed_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    changed_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
