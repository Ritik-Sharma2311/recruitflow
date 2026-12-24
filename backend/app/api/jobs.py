"""
Job postings + reusable templates (the "LinkedIn templates -> Portal"
requirement: a recruiter can save a template once -- e.g. modeled on a
LinkedIn job-post format -- and reuse it to spin up new postings fast).
"""
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_recruiter
from app.db.session import get_db
from app.models.application import Application
from app.models.job import Job, JobStatus, JobTemplate
from app.models.linkedin import LinkedInConnection, LinkedInPost, LinkedInPostStatus
from app.models.pipeline import DEFAULT_STAGES, PipelineStage
from app.models.user import User
from app.schemas.job import JobCreate, JobOut, JobStatusUpdate, JobTemplateCreate, JobTemplateOut, RecruiterJobOut
from app.core.config import settings
from app.schemas.linkedin import LinkedInPostOut
from app.services import linkedin

router = APIRouter(prefix="/api/jobs", tags=["jobs"])
templates_router = APIRouter(prefix="/api/job-templates", tags=["job-templates"])


@templates_router.post("", response_model=JobTemplateOut, status_code=status.HTTP_201_CREATED)
def create_template(
    payload: JobTemplateCreate,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    template = JobTemplate(recruiter_id=recruiter.id, **payload.model_dump())
    db.add(template)
    db.commit()
    db.refresh(template)
    return template


@templates_router.get("", response_model=list[JobTemplateOut])
def list_templates(recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    return db.query(JobTemplate).filter(JobTemplate.recruiter_id == recruiter.id).all()


@router.post("", response_model=JobOut, status_code=status.HTTP_201_CREATED)
def create_job(
    payload: JobCreate,
    background_tasks: BackgroundTasks,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    title, description = payload.title, payload.description
    if payload.template_id:
        template = (
            db.query(JobTemplate)
            .filter(JobTemplate.id == payload.template_id, JobTemplate.recruiter_id == recruiter.id)
            .first()
        )
        if not template:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Template not found")
        title = title or template.title_template
        description = description or template.description_template

    title, description = title.strip(), description.strip()
    if not title or not description:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A job needs a title and a description.")

    job = Job(
        recruiter_id=recruiter.id,
        template_id=payload.template_id,
        title=title,
        description=description,
        location=payload.location,
        employment_type=payload.employment_type,
        status=JobStatus.OPEN,
    )
    db.add(job)
    db.flush()  # get job.id before creating stages

    stage_names = payload.pipeline_stages or DEFAULT_STAGES
    for i, name in enumerate(stage_names):
        db.add(PipelineStage(job_id=job.id, name=name, order=i))

    # Auto-post to LinkedIn: the pending post is saved with the job, then
    # published after the response is sent so the recruiter never waits on
    # LinkedIn (and a LinkedIn outage can't block job creation).
    if linkedin.linkedin_enabled():
        linkedin.create_pending_post(db, job, recruiter.company_name)

    db.commit()
    db.refresh(job)

    if linkedin.linkedin_enabled():
        background_tasks.add_task(linkedin.publish_job_post, job.id)
    return job


@router.get("", response_model=list[JobOut])
def list_open_jobs(db: Session = Depends(get_db)):
    """Public-ish listing (candidates browse open jobs)."""
    return (
        db.query(Job)
        .options(selectinload(Job.recruiter))
        .filter(Job.status == JobStatus.OPEN)
        .order_by(Job.created_at.desc())
        .all()
    )


@router.get("/mine", response_model=list[RecruiterJobOut])
def list_my_jobs(recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    jobs = (
        db.query(Job)
        .options(selectinload(Job.linkedin_post))
        .filter(Job.recruiter_id == recruiter.id)
        .order_by(Job.created_at.desc())
        .all()
    )
    counts = dict(
        db.query(Application.job_id, func.count(Application.id))
        .filter(Application.job_id.in_([job.id for job in jobs]))
        .group_by(Application.job_id)
        .all()
    )
    for job in jobs:
        job._application_count = counts.get(job.id, 0)
    return jobs


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    return _own_job(job_id, recruiter, db)


def _own_job(job_id: uuid.UUID, recruiter: User, db: Session) -> Job:
    job = db.query(Job).filter(Job.id == job_id, Job.recruiter_id == recruiter.id).first()
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job


@router.patch("/{job_id}", response_model=JobOut)
def set_job_status(
    job_id: uuid.UUID,
    payload: JobStatusUpdate,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    """Close a filled job (no more applications), or reopen it."""
    job = _own_job(job_id, recruiter, db)
    job.status = JobStatus(payload.status)
    db.commit()
    db.refresh(job)
    return job


def _own_job_post(job_id: uuid.UUID, recruiter: User, db: Session) -> LinkedInPost:
    _own_job(job_id, recruiter, db)
    post = db.query(LinkedInPost).filter(LinkedInPost.job_id == job_id).first()
    if not post:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This job has no LinkedIn post")
    return post


def _post_out(post: LinkedInPost, recruiter: User, db: Session) -> LinkedInPostOut:
    out = LinkedInPostOut.model_validate(post)
    out.company_name = recruiter.company_name
    if post.mode == "profile":  # published with the recruiter's connected account
        connection = db.query(LinkedInConnection).filter(LinkedInConnection.user_id == recruiter.id).first()
        out.posted_as = "person"
        out.author_name = (connection.name if connection else None) or recruiter.full_name
        out.visibility = settings.LINKEDIN_VISIBILITY.upper()
    elif post.mode == "api" and settings.LINKEDIN_AUTHOR_TYPE.lower() == "person":
        out.posted_as = "person"
        out.author_name = recruiter.full_name
        out.visibility = settings.LINKEDIN_VISIBILITY.upper()
    return out


@router.get("/{job_id}/linkedin", response_model=LinkedInPostOut)
def get_linkedin_post(
    job_id: uuid.UUID,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    return _post_out(_own_job_post(job_id, recruiter, db), recruiter, db)


@router.post("/{job_id}/linkedin/retry", response_model=LinkedInPostOut)
def retry_linkedin_post(
    job_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    post = _own_job_post(job_id, recruiter, db)
    if post.status != LinkedInPostStatus.FAILED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only a failed post can be retried")
    post.status = LinkedInPostStatus.PENDING
    post.error = None
    db.commit()
    db.refresh(post)
    background_tasks.add_task(linkedin.publish_job_post, job_id)
    return _post_out(post, recruiter, db)
