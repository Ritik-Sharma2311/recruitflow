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


class LinkedInConnection(Base):
    """
    A recruiter's connected LinkedIn account, created by the "Connect
    LinkedIn" OAuth flow. Jobs posted by that recruiter are published to their
    profile with this token. The token is stored encrypted, never in plain text.
    """

    __tablename__ = "linkedin_connections"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), unique=True, nullable=False)

    member_id = Column(String, nullable=False)  # LinkedIn member ID (OpenID "sub")
    name = Column(String, nullable=True)
    access_token_encrypted = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))

    @property
    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        expires = self.expires_at
        if expires.tzinfo is None:  # SQLite returns naive datetimes
            expires = expires.replace(tzinfo=timezone.utc)
        return expires <= datetime.now(timezone.utc)
