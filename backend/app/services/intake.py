"""
Turning "someone wants this job" into an Application, whichever way it
arrived: the public apply form, an email to the hiring mailbox, or a comment
on the LinkedIn post. They all end up here, so every source gets the same CV
checks, the same duplicate rules and the same first pipeline stage.
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.file_validation import UnsafeFileError, verify_file_signature
from app.models.application import SOURCE_LINKEDIN_COMMENT, Application, ApplicationStageHistory
from app.models.job import Job
from app.models.pipeline import PipelineStage

logger = logging.getLogger("intake")

ALLOWED_CV_TYPES = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}
EXTENSION_TYPES = {ext: ctype for ctype, ext in ALLOWED_CV_TYPES.items()}

_email_adapter = TypeAdapter(EmailStr)
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
LINKEDIN_PROFILE = re.compile(
    r"^(?:https?://)?(?:[a-z]{2,3}\.|www\.)?linkedin\.com/(?:in|pub)/([A-Za-z0-9\-_%.]{2,100})/?(?:[?#].*)?$",
    re.IGNORECASE,
)
_URL_IN_TEXT = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.|www\.)?linkedin\.com/(?:in|pub)/[A-Za-z0-9\-_%.]{2,100}/?", re.IGNORECASE)
_EMAIL_IN_TEXT = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_IN_TEXT = re.compile(r"(?<![\w/])(\+?\d[\d\s().\-]{8,16}\d)(?![\w/])")


class InvalidApplicant(ValueError):
    """The details given can't be used; the message is safe to show."""


class DuplicateApplicant(Exception):
    """This person already applied to this job (or this item was already imported)."""


class CvRejected(Exception):
    """The CV failed a cheap check (type, size, empty, signature). Message is safe to show."""

    def __init__(self, message: str, *, spoofed: bool = False):
        super().__init__(message)
        self.spoofed = spoofed


@dataclass
class Applicant:
    name: str
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    current_company: str | None = None
    experience_years: float | None = None
    location: str | None = None
    notice_period: str | None = None
    cover_note: str | None = None
    linkedin_verified: bool = False


# ------------------------------------------------------------- field checks


def clean_email(value: str | None, *, required: bool = False) -> str | None:
    value = (value or "").strip()
    if not value:
        if required:
            raise InvalidApplicant("An email address is required.")
        return None
    try:
        return _email_adapter.validate_python(value).lower()
    except ValidationError as exc:
        raise InvalidApplicant("That email address doesn't look right.") from exc


def clean_linkedin_url(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    match = LINKEDIN_PROFILE.match(value)
    if not match:
        raise InvalidApplicant("The LinkedIn link should look like https://www.linkedin.com/in/your-name")
    return f"https://www.linkedin.com/in/{match.group(1)}"


def clean_phone(value: str | None) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15 or not re.fullmatch(r"[+\d\s().\-]+", value):
        raise InvalidApplicant("That phone number doesn't look right.")
    return value[:30]


def clean_text(value: str | None, limit: int, *, multiline: bool = False) -> str | None:
    """Trim free text and drop control characters (a NUL byte breaks Postgres, a newline breaks email headers)."""
    value = _CONTROL_CHARS.sub("", value or "")
    if not multiline:
        value = " ".join(value.split())
    value = value.strip()
    return value[:limit] or None


def extract_contacts(text: str) -> dict:
    """Pick an email, phone number and LinkedIn link out of free text (a comment, an email body)."""
    found: dict = {}
    if m := _EMAIL_IN_TEXT.search(text or ""):
        found["email"] = m.group(0).lower()
    if m := _URL_IN_TEXT.search(text or ""):
        try:
            found["linkedin_url"] = clean_linkedin_url(m.group(0))
        except InvalidApplicant:
            pass
    without_urls = _URL_IN_TEXT.sub(" ", _EMAIL_IN_TEXT.sub(" ", text or ""))
    if m := _PHONE_IN_TEXT.search(without_urls):
        try:
            found["phone"] = clean_phone(m.group(1))
        except InvalidApplicant:
            pass
    return found


# ---------------------------------------------------------------------- CVs


def check_cv(content: bytes, content_type: str) -> None:
    """The cheap checks every CV gets before it is scanned: type, size, not empty, real file signature."""
    if content_type not in ALLOWED_CV_TYPES:
        raise CvRejected("CV must be a PDF or Word document")
    max_bytes = settings.MAX_CV_SIZE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise CvRejected(f"CV exceeds {settings.MAX_CV_SIZE_MB}MB limit")
    if not content:
        raise CvRejected("Uploaded file is empty")
    try:
        verify_file_signature(content, content_type)
    except UnsafeFileError as exc:
        raise CvRejected(str(exc), spoofed=True) from exc


# ------------------------------------------------------------- applications


def first_stage(db: Session, job: Job | None) -> PipelineStage | None:
    if job is None:
        return None
    return (
        db.query(PipelineStage).filter(PipelineStage.job_id == job.id).order_by(PipelineStage.order).first()
    )


def find_duplicate(db: Session, *, recruiter_id: uuid.UUID, job: Job | None, email: str | None, source_ref: str | None):
    if source_ref:
        hit = db.query(Application.id).filter(
            Application.recruiter_id == recruiter_id, Application.source_ref == source_ref
        ).first()
        if hit:
            return hit
    if email and job is not None:
        return db.query(Application.id).filter(
            Application.job_id == job.id, func.lower(Application.applicant_email) == email.lower()
        ).first()
    return None


def find_application(db: Session, job_id: uuid.UUID, email: str) -> Application | None:
    """This person's application for the job. A real one is preferred over a LinkedIn-comment lead."""
    return (
        db.query(Application)
        .filter(Application.job_id == job_id, func.lower(Application.applicant_email) == email.lower())
        .order_by(Application.source == SOURCE_LINKEDIN_COMMENT, Application.created_at)
        .first()
    )


def new_application_id() -> uuid.UUID:
    return uuid.uuid4()


def create_application(
    db: Session,
    *,
    application_id: uuid.UUID,
    recruiter_id: uuid.UUID,
    job: Job | None,
    applicant: Applicant,
    source: str,
    source_ref: str | None = None,
    cv_path: str | None = None,
    cv_storage: str = "local",
    cv_status: str = "none",
    recruiter_notes: str | None = None,
) -> Application:
    """Add the application (and its first stage-history row) to the session and flush. The caller commits."""
    stage = first_stage(db, job)
    application = Application(
        id=application_id,
        recruiter_id=recruiter_id,
        job_id=job.id if job else None,
        current_stage_id=stage.id if stage else None,
        applicant_name=applicant.name,
        applicant_email=applicant.email,
        applicant_phone=applicant.phone,
        linkedin_url=applicant.linkedin_url,
        current_company=applicant.current_company,
        experience_years=applicant.experience_years,
        location=applicant.location,
        notice_period=applicant.notice_period,
        linkedin_verified=applicant.linkedin_verified,
        cover_note=applicant.cover_note,
        recruiter_notes=recruiter_notes,
        source=source,
        source_ref=source_ref,
        cv_file_path=cv_path,
        cv_storage=cv_storage,
        cv_scan_status=cv_status,
    )
    db.add(application)
    db.flush()
    if stage:
        db.add(ApplicationStageHistory(application_id=application.id, stage_id=stage.id, changed_by=recruiter_id))
    return application
