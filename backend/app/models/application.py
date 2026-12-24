import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.session import Base

# Where an applicant came from.
SOURCE_WEBSITE = "website"
SOURCE_EMAIL = "email"
SOURCE_LINKEDIN_COMMENT = "linkedin_comment"
SOURCES = (SOURCE_WEBSITE, SOURCE_EMAIL, SOURCE_LINKEDIN_COMMENT)


class Application(Base):
    """
    One applicant for one job (or, for an email that couldn't be matched to a
    job yet, for the recruiter's inbox). Applicants never log in: the details
    come from the public apply form, from an email to the hiring mailbox, or
    from a comment on the LinkedIn post, and `source` says which.

    Everything we know about the person is on this row, so the recruiter sees
    it in one place even when there is no CV.
    """

    __tablename__ = "applications"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # The recruiter who owns this lead. Always set; it is how the inbox finds
    # applicants that don't belong to a job yet.
    recruiter_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), nullable=True)
    current_stage_id = Column(UUID(as_uuid=True), ForeignKey("pipeline_stages.id"), nullable=True)
    # Only set on applications made before applicants stopped having accounts.
    candidate_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)

    # Who the applicant is.
    applicant_name = Column(String, nullable=False, default="Unknown")
    applicant_email = Column(String, nullable=True, index=True)
    applicant_phone = Column(String, nullable=True)
    linkedin_url = Column(String, nullable=True)
    current_company = Column(String, nullable=True)
    experience_years = Column(Float, nullable=True)
    location = Column(String, nullable=True)
    notice_period = Column(String, nullable=True)
    # True when the applicant proved the name/email by signing in with LinkedIn.
    linkedin_verified = Column(Boolean, nullable=False, default=False, server_default="false")

    # Where it came from, and an id that stops the same thing being imported
    # twice (an email's Message-ID, a LinkedIn comment's URN).
    source = Column(String(24), nullable=False, default=SOURCE_WEBSITE, server_default=SOURCE_WEBSITE)
    source_ref = Column(String, nullable=True, index=True)

    # The CV, if there is one. Where it lives: a file path (cv_storage "local")
    # or an S3 key ("s3"). cv_scan_status: pending until the malware scan
    # reports back, "none" when no CV was supplied; only "clean" CVs can be
    # downloaded.
    cv_file_path = Column(String, nullable=True)
    cv_storage = Column(String(16), nullable=False, default="local", server_default="local")
    cv_scan_status = Column(String(16), nullable=False, default="clean", server_default="clean")
    # Set when a CV reaches an application that already existed; the scan timeout counts from here.
    cv_uploaded_at = Column(DateTime(timezone=True), nullable=True)
    cover_note = Column(Text, nullable=True)
    recruiter_notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    job = relationship("Job", back_populates="applications")
    current_stage = relationship("PipelineStage")

    # Read-only conveniences for API responses, so the UI can show names
    # instead of raw IDs.
    @property
    def candidate_name(self) -> str:
        return self.applicant_name

    @property
    def candidate_email(self) -> str | None:
        return self.applicant_email

    @property
    def has_cv(self) -> bool:
        return self.cv_file_path is not None

    @property
    def is_demo(self) -> bool:
        return bool(
            self.source == SOURCE_LINKEDIN_COMMENT and self.source_ref and self.source_ref.startswith("mock:")
        )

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
