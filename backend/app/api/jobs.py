"""
Job postings + reusable templates (the "LinkedIn templates -> Portal"
requirement: a recruiter can save a template once -- e.g. modeled on a
LinkedIn job-post format -- and reuse it to spin up new postings fast).
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import require_recruiter
from app.db.session import get_db
from app.models.job import Job, JobStatus, JobTemplate
from app.models.pipeline import DEFAULT_STAGES, PipelineStage
from app.models.user import User
from app.schemas.job import JobCreate, JobOut, JobTemplateCreate, JobTemplateOut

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

    db.commit()
    db.refresh(job)
    return job


@router.get("", response_model=list[JobOut])
def list_open_jobs(db: Session = Depends(get_db)):
    """Public-ish listing (candidates browse open jobs)."""
    return db.query(Job).filter(Job.status == JobStatus.OPEN).all()


@router.get("/mine", response_model=list[JobOut])
def list_my_jobs(recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    return db.query(Job).filter(Job.recruiter_id == recruiter.id).all()


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job
