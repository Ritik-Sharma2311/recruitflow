import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Text, DateTime, Enum, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.session import Base


class JobStatus(str, enum.Enum):
    DRAFT = "draft"
    OPEN = "open"
    CLOSED = "closed"


class JobTemplate(Base):
    """
    Reusable job-post templates (e.g. imported/modeled on LinkedIn job post
    formats) so a recruiter can spin up a new posting fast instead of
    writing one from scratch every time.
    """

    __tablename__ = "job_templates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recruiter_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    name = Column(String, nullable=False)
    source = Column(String, default="custom")  # "linkedin" | "custom"
    title_template = Column(String, nullable=False)
    description_template = Column(Text, nullable=False)
    fields = Column(JSON, default=dict)  # extra structured fields (skills, seniority, etc.)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class Job(Base):
    __tablename__ = "jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recruiter_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    template_id = Column(UUID(as_uuid=True), ForeignKey("job_templates.id"), nullable=True)

    title = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    location = Column(String, nullable=True)
    employment_type = Column(String, nullable=True)  # full-time / contract / intern
    status = Column(Enum(JobStatus), default=JobStatus.DRAFT, nullable=False)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    applications = relationship("Application", back_populates="job")
    stages = relationship("PipelineStage", back_populates="job", order_by="PipelineStage.order")
    linkedin_post = relationship("LinkedInPost", uselist=False)
    recruiter = relationship("User")

    @property
    def application_count(self) -> int:
        counted = getattr(self, "_application_count", None)  # set by list_my_jobs
        return len(self.applications) if counted is None else counted

    @property
    def linkedin_status(self) -> str | None:
        return self.linkedin_post.status.value if self.linkedin_post else None

    @property
    def company_name(self) -> str | None:
        return self.recruiter.company_name if self.recruiter else None
