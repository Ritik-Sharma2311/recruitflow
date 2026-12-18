import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, String, Boolean, DateTime
from sqlalchemy.dialects.postgresql import UUID

from app.db.session import Base


class LoginAttempt(Base):
    """
    Every login attempt (success or fail), used to detect brute-force /
    credential-stuffing patterns (many fails from one IP or against one
    email in a short window) -- the "shouldn't allow any type of malicious
    login" requirement from the brief.
    """

    __tablename__ = "login_attempts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, index=True, nullable=False)
    ip_address = Column(String, index=True, nullable=True)
    success = Column(Boolean, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
