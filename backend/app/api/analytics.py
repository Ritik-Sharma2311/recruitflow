"""
Basic recruiter-facing analytics: applications per job and a stage-wise
funnel (how many candidates currently sit at each checkpoint).
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import require_recruiter
from app.db.session import get_db
from app.models.application import Application
from app.models.job import Job
from app.models.pipeline import PipelineStage
from app.models.user import User

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview")
def overview(recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    job_ids = [j.id for j in db.query(Job.id).filter(Job.recruiter_id == recruiter.id).all()]
    total_jobs = len(job_ids)
    total_applications = (
        db.query(func.count(Application.id)).filter(Application.job_id.in_(job_ids)).scalar()
        if job_ids else 0
    )
    return {"total_jobs": total_jobs, "total_applications": total_applications}


@router.get("/jobs/{job_id}/funnel")
def job_funnel(job_id: uuid.UUID, recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id, Job.recruiter_id == recruiter.id).first()
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")

    rows = (
        db.query(PipelineStage.name, func.count(Application.id))
        .outerjoin(Application, Application.current_stage_id == PipelineStage.id)
        .filter(PipelineStage.job_id == job_id)
        .group_by(PipelineStage.name, PipelineStage.order)
        .order_by(PipelineStage.order)
        .all()
    )
    return {"job_id": str(job_id), "funnel": [{"stage": name, "count": count} for name, count in rows]}
