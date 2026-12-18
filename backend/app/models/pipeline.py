import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Integer, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.db.session import Base

# Default hiring "checkpoints" created for every new job unless the
# recruiter customizes them. This is the "Hire checkpoint add in my
# system" requirement from the brief.
DEFAULT_STAGES = ["Applied", "Screening", "Interview", "Offer", "Hired", "Rejected"]


class PipelineStage(Base):
    """
    A checkpoint in a job's hiring pipeline, e.g. Applied -> Screening ->
    Interview -> Offer -> Hired/Rejected. `order` controls display/progress
    order; Rejected is a terminal stage reachable from any other stage.
    """

    __tablename__ = "pipeline_stages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), nullable=False)
    name = Column(String, nullable=False)
    order = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    job = relationship("Job", back_populates="stages")
