"""
Public endpoints: no login. This is how an applicant applies.

* GET  /api/public/jobs/{id}        the job (only if it is open)
* POST /api/public/jobs/{id}/apply  the application form (CV optional)
* GET  /api/public/linkedin/start   "Apply with LinkedIn": LinkedIn's consent URL
* GET  /api/public/linkedin/profile read back what LinkedIn confirmed, to prefill the form

Because anyone can call these, they are rate limited per IP, include a hidden
honeypot field for bots, and run every CV through the same type, size,
signature and malware checks as before.
"""
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, Response, UploadFile, status
import jwt
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.auth import limiter
from app.api.linkedin_oauth import remember_browser
from app.core.config import settings
from app.core.file_validation import UnsafeFileError
from app.db.session import get_db
from app.models.application import SOURCE_LINKEDIN_COMMENT, SOURCE_WEBSITE
from app.models.job import Job, JobStatus
from app.schemas.job import JobOut
from app.services import intake
from app.services.cv_scan import wait_for_scan
from app.services.cv_storage import CvStorageError, ScanStatus, get_storage
from app.services.mailer import notify_new_application

router = APIRouter(prefix="/api/public", tags=["public"])

LINKEDIN_AUTHORIZE_URL = "https://www.linkedin.com/oauth/v2/authorization"
APPLY_STATE_PURPOSE = "linkedin_apply"
PROFILE_PURPOSE = "linkedin_profile"
PROFILE_TTL_MINUTES = 30
# Only what proves who the person is: no posting rights.
APPLY_SCOPES = "openid profile email"


class Receipt(BaseModel):
    id: uuid.UUID
    job_title: str | None = None
    message: str = "Thanks! Your application has been received."


def _open_job(db: Session, job_id: uuid.UUID) -> Job:
    job = db.query(Job).filter(Job.id == job_id, Job.status == JobStatus.OPEN).first()
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This job isn't open for applications.")
    return job


@router.get("/jobs/{job_id}", response_model=JobOut)
def public_job(job_id: uuid.UUID, db: Session = Depends(get_db)):
    return _open_job(db, job_id)


# -------------------------------------------------------- Apply with LinkedIn


def sign_profile_token(name: str | None, email: str | None) -> str:
    """A short-lived signed note saying "LinkedIn confirmed this name and email"."""
    return jwt.encode(
        {
            "purpose": PROFILE_PURPOSE,
            "name": name,
            "email": email,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=PROFILE_TTL_MINUTES),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


def read_profile_token(token: str | None) -> dict | None:
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.PyJWTError:
        return None
    return payload if payload.get("purpose") == PROFILE_PURPOSE else None


@router.get("/linkedin/start")
def start_linkedin_apply(job_id: uuid.UUID, response: Response, db: Session = Depends(get_db)):
    _open_job(db, job_id)
    if not (settings.LINKEDIN_CLIENT_ID and settings.LINKEDIN_CLIENT_SECRET):
        raise HTTPException(status.HTTP_409_CONFLICT, "Apply with LinkedIn isn't set up on this server.")
    nonce = secrets.token_urlsafe(16)
    remember_browser(response, APPLY_STATE_PURPOSE, nonce)
    state = jwt.encode(
        {
            "purpose": APPLY_STATE_PURPOSE,
            "job_id": str(job_id),
            "nonce": nonce,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    query = urlencode({
        "response_type": "code",
        "client_id": settings.LINKEDIN_CLIENT_ID,
        "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
        "state": state,
        "scope": APPLY_SCOPES,
    })
    return {"url": f"{LINKEDIN_AUTHORIZE_URL}?{query}"}


@router.get("/linkedin/profile")
def linkedin_profile(token: str):
    payload = read_profile_token(token)
    if payload is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That LinkedIn sign-in has expired. Please try again.")
    return {"name": payload.get("name"), "email": payload.get("email")}


# ------------------------------------------------------------------- Apply


@router.post("/jobs/{job_id}/apply", response_model=Receipt, status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.PUBLIC_APPLY_RATE_LIMIT)
def apply(
    request: Request,
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    full_name: str = Form(...),
    email: str = Form(""),
    phone: str | None = Form(None),
    linkedin_url: str | None = Form(None),
    current_company: str | None = Form(None),
    experience_years: float | None = Form(None),
    location: str | None = Form(None),
    notice_period: str | None = Form(None),
    cover_note: str | None = Form(None),
    linkedin_token: str | None = Form(None),
    website: str | None = Form(None),  # honeypot: real people never see or fill this
    cv: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    job = _open_job(db, job_id)

    if website:  # a bot filled the hidden field: pretend it worked, store nothing
        return Receipt(id=uuid.uuid4(), job_title=job.title)

    # If the applicant signed in with LinkedIn, trust the name and email
    # LinkedIn confirmed over whatever the form says.
    verified = read_profile_token(linkedin_token)
    try:
        name = intake.clean_text(verified["name"] if verified and verified.get("name") else full_name, 120)
        if not name:
            raise intake.InvalidApplicant("Please tell us your name.")
        email_value = intake.clean_email(
            verified["email"] if verified and verified.get("email") else email, required=True
        )
        applicant = intake.Applicant(
            name=name,
            email=email_value,
            phone=intake.clean_phone(phone),
            linkedin_url=intake.clean_linkedin_url(linkedin_url),
            current_company=intake.clean_text(current_company, 120),
            experience_years=_experience(experience_years),
            location=intake.clean_text(location, 120),
            notice_period=intake.clean_text(notice_period, 60),
            cover_note=intake.clean_text(cover_note, 2000, multiline=True),
            linkedin_verified=bool(verified and verified.get("email")),
        )
    except intake.InvalidApplicant as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    # A lead picked up from a LinkedIn comment doesn't stop that person applying properly.
    lead = intake.find_application(db, job.id, applicant.email)
    if lead and lead.source != SOURCE_LINKEDIN_COMMENT:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You've already applied to this job with that email.")

    application_id = lead.id if lead else intake.new_application_id()
    cv_path, storage, cv_status = None, None, ScanStatus.NONE
    if cv is not None and cv.filename:
        content_type = cv.content_type or ""
        content = cv.file.read(settings.MAX_CV_SIZE_MB * 1024 * 1024 + 1)
        db.commit()  # give the connection back: scanning and storing can take a while
        try:
            intake.check_cv(content, content_type)
            storage = get_storage()
            cv_path = storage.save(content, content_type, application_id, intake.ALLOWED_CV_TYPES[content_type])
        except intake.CvRejected as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        except UnsafeFileError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        except CvStorageError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
        cv_status = storage.initial_status

    try:
        if lead:
            _upgrade_lead(lead, applicant, cv_path, storage, cv_status)
        application = lead or intake.create_application(
            db,
            application_id=application_id,
            recruiter_id=job.recruiter_id,
            job=job,
            applicant=applicant,
            source=SOURCE_WEBSITE,
            cv_path=cv_path,
            cv_storage=storage.name if storage else "local",
            cv_status=cv_status.value,
        )
        db.commit()
    except IntegrityError as exc:  # the same person submitted twice at the same moment
        db.rollback()
        if storage and cv_path:
            storage.delete(cv_path)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You've already applied to this job with that email.") from exc
    except Exception:
        # Don't leave an orphaned CV in storage with no application pointing at it.
        db.rollback()
        if storage and cv_path:
            storage.delete(cv_path)
        raise

    if cv_status == ScanStatus.PENDING:
        background_tasks.add_task(wait_for_scan, application.id)  # pick up the scan result soon
    background_tasks.add_task(notify_new_application, application.id)
    return Receipt(id=application.id, job_title=job.title)


def _upgrade_lead(lead, applicant: intake.Applicant, cv_path, storage, cv_status: ScanStatus) -> None:
    """Fill a comment lead with what the person typed into the form. Stage, notes and source_ref stay."""
    lead.source = SOURCE_WEBSITE
    lead.applicant_name = applicant.name
    for column, value in (
        ("applicant_phone", applicant.phone),
        ("linkedin_url", applicant.linkedin_url),
        ("current_company", applicant.current_company),
        ("experience_years", applicant.experience_years),
        ("location", applicant.location),
        ("notice_period", applicant.notice_period),
    ):
        if value is not None:
            setattr(lead, column, value)
    lead.linkedin_verified = applicant.linkedin_verified
    lead.cover_note = "\n\n---\n".join(filter(None, [applicant.cover_note, lead.cover_note])) or None
    if cv_path:
        lead.cv_file_path = cv_path
        lead.cv_storage = storage.name
        lead.cv_scan_status = cv_status.value
        lead.cv_uploaded_at = datetime.now(timezone.utc)


def _experience(value: float | None) -> float | None:
    if value is None:
        return None
    if not 0 <= value <= 60:
        raise intake.InvalidApplicant("Years of experience should be between 0 and 60.")
    return round(value, 1)
