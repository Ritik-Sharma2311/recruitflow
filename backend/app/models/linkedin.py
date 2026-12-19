import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID

from app.db.session import Base


class LinkedInPostStatus(str, enum.Enum):
    PENDING = "pending"
    POSTED = "posted"
    FAILED = "failed"


class LinkedInPost(Base):
    """
    The LinkedIn post created automatically for a job. One per job. Kept in
    its own table (rather than columns on `jobs`) so publishing state, errors
    and retries don't clutter the job itself.
    """

    __tablename__ = "linkedin_posts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id = Column(UUID(as_uuid=True), ForeignKey("jobs.id"), unique=True, nullable=False)

    status = Column(Enum(LinkedInPostStatus), default=LinkedInPostStatus.PENDING, nullable=False)
    mode = Column(String, nullable=False)  # "mock" | "api"
    post_text = Column(Text, nullable=False)

    external_id = Column(String, nullable=True)  # LinkedIn post URN, e.g. urn:li:share:123
    post_url = Column(String, nullable=True)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, default=0, nullable=False)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    posted_at = Column(DateTime(timezone=True), nullable=True)
