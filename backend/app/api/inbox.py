"""
The recruiter's inbox: every applicant across all jobs and all sources
(website form, email, LinkedIn comments) in one list, plus the actions that
fill it (check the mailbox, read LinkedIn comments).
"""
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_recruiter
from app.core.config import settings
from app.db.session import get_db
from app.models.application import SOURCES, Application
from app.models.job import Job
from app.models.user import User
from app.schemas.application import ApplicationOut
from app.services import gmail_inbox, linkedin_comments
from app.services.cv_scan import refresh_pending
from app.services.mailer import mailbox_configured, notify_new_application

router = APIRouter(prefix="/api", tags=["inbox"])


@router.get("/inbox", response_model=list[ApplicationOut])
def inbox(
    source: str | None = None,
    job_id: uuid.UUID | None = None,
    unassigned: bool = False,
    limit: int = Query(500, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    if source is not None and source not in SOURCES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"source must be one of: {', '.join(SOURCES)}")
    query = (
        db.query(Application)
        .options(selectinload(Application.job), selectinload(Application.current_stage))
        .filter(Application.recruiter_id == recruiter.id)
    )
    if source:
        query = query.filter(Application.source == source)
    if job_id:
        query = query.filter(Application.job_id == job_id)
    if unassigned:
        query = query.filter(Application.job_id.is_(None))
    applications = query.order_by(Application.created_at.desc()).offset(offset).limit(limit).all()
    refresh_pending(applications, db)
    return applications


@router.get("/inbox/unassigned-count")
def unassigned_count(recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    count = db.query(func.count(Application.id)).filter(
        Application.recruiter_id == recruiter.id, Application.job_id.is_(None)
    ).scalar()
    return {"count": count}


def _owned_by_other(db: Session, recruiter: User) -> bool:
    owner = gmail_inbox.resolve_recruiter(db)
    return owner is not None and owner.id != recruiter.id


@router.get("/inbox/status")
def inbox_status(recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    if mailbox_configured() and _owned_by_other(db, recruiter):
        return {"mailbox_configured": False, "owned_by_other": True, "mailbox": None, "auto_check_seconds": 0,
                "last_sync": None, "last_result": None, "last_error": None}
    state = gmail_inbox.state
    return {
        "owned_by_other": False,
        "mailbox_configured": mailbox_configured(),
        "mailbox": settings.GMAIL_ADDRESS or None,
        "auto_check_seconds": settings.INBOX_POLL_SECONDS if mailbox_configured() else 0,
        "last_sync": state["last_sync"],
        "last_result": state["last_result"],
        "last_error": state["last_error"],
    }


@router.post("/inbox/sync")
def sync_mailbox(recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    """Check the hiring mailbox right now."""
    if not mailbox_configured():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The hiring mailbox isn't set up yet: add GMAIL_ADDRESS and GMAIL_APP_PASSWORD.",
        )
    if _owned_by_other(db, recruiter):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "The hiring mailbox belongs to another account.")
    db.close()  # don't hold a connection while Gmail is being read
    result = gmail_inbox.poll_mailbox()
    if result.error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, result.error)
    return {
        "created": result.created,
        "skipped": result.skipped,
        "duplicates": result.duplicates,
        "updated": result.updated,
        "retry_later": result.retry_later,
    }


# ----------------------------------------------------------- LinkedIn comments


def _own_job(db: Session, job_id: uuid.UUID, recruiter: User) -> Job:
    job = db.query(Job).filter(Job.id == job_id, Job.recruiter_id == recruiter.id).first()
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job


def _comments_response(result: linkedin_comments.SyncResult) -> dict:
    return {
        "source": result.source,
        "fetched": result.fetched,
        "created": result.created,
        "duplicates": result.duplicates,
        "message": result.message,
    }


@router.post("/jobs/{job_id}/linkedin/comments/sync")
def sync_linkedin_comments(
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    """Read the comments on this job's LinkedIn post and add each commenter as an applicant."""
    job = _own_job(db, job_id, recruiter)
    try:
        result = linkedin_comments.sync_job_comments(db, job)
    except linkedin_comments.CommentsError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    for application_id in result.created_ids:
        background_tasks.add_task(notify_new_application, application_id)
    return _comments_response(result)


class PastedComments(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


@router.post("/jobs/{job_id}/linkedin/comments/import")
def import_pasted_comments(
    job_id: uuid.UUID,
    payload: PastedComments,
    background_tasks: BackgroundTasks,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    """Import comments the recruiter copied from LinkedIn (works without any LinkedIn permission)."""
    job = _own_job(db, job_id, recruiter)
    comments = linkedin_comments.parse_pasted(payload.text, job.id)
    if not comments:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No comments found in that text.")
    result = linkedin_comments.import_comments(db, job, comments, "manual")
    result.message = f"Imported {result.created} new applicant(s)."
    for application_id in result.created_ids:
        background_tasks.add_task(notify_new_application, application_id)
    return _comments_response(result)
