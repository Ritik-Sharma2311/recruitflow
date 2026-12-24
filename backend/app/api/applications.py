"""
What a recruiter does with applicants: see them per job, download a CV, move
them through the pipeline, and file an inbox lead under a job. (Applying
itself is public: see app/api/public.py. Applicants don't have accounts.)
"""
import os
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_recruiter
from app.db.session import get_db
from app.models.application import Application, ApplicationStageHistory
from app.models.job import Job
from app.models.pipeline import PipelineStage
from app.models.user import User
from app.schemas.application import ApplicationOut, AssignJobRequest, PipelineStageOut, StageMoveRequest
from app.services import intake
from app.services.cv_scan import refresh_pending, refresh_scan_status
from app.services.cv_storage import CvNotFound, CvStorageError, ScanStatus, storage_by_name

router = APIRouter(prefix="/api/applications", tags=["applications"])

ALLOWED_CV_TYPES = intake.ALLOWED_CV_TYPES


def _own_application(db: Session, application_id: uuid.UUID, recruiter: User) -> Application:
    application = db.query(Application).filter(Application.id == application_id).first()
    if not application:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Application not found")
    if application.recruiter_id != recruiter.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not authorized to access this applicant")
    return application


@router.get("/job/{job_id}", response_model=list[ApplicationOut])
def applications_for_job(
    job_id: uuid.UUID,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id, Job.recruiter_id == recruiter.id).first()
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    applications = (
        db.query(Application)
        .options(selectinload(Application.current_stage))
        .filter(Application.job_id == job_id)
        .order_by(Application.created_at.desc())
        .all()
    )
    refresh_pending(applications, db)
    return applications


@router.get("/job/{job_id}/stages", response_model=list[PipelineStageOut])
def stages_for_job(
    job_id: uuid.UUID,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    if not db.query(Job.id).filter(Job.id == job_id, Job.recruiter_id == recruiter.id).first():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return (
        db.query(PipelineStage)
        .filter(PipelineStage.job_id == job_id)
        .order_by(PipelineStage.order)
        .all()
    )


@router.delete("/{application_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_applicant(
    application_id: uuid.UUID,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    """Erase an applicant: their details, stage history and CV file."""
    application = _own_application(db, application_id, recruiter)
    path, storage_name = application.cv_file_path, application.cv_storage
    db.query(ApplicationStageHistory).filter(ApplicationStageHistory.application_id == application.id).delete()
    db.delete(application)
    db.commit()
    if path:
        storage_by_name(storage_name).delete(path)


@router.get("/{application_id}/cv")
def download_cv(
    application_id: uuid.UUID,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    """
    Serves the CV through an authenticated, authorized endpoint -- never as
    a raw static file -- so only the recruiter who owns the applicant can
    fetch it. Always forced as a download (never rendered inline) with
    nosniff, so even a file that slipped past validation can't be used for
    stored-content tricks in the browser.
    """
    application = _own_application(db, application_id, recruiter)
    if not application.has_cv or application.cv_scan_status == ScanStatus.NONE.value:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This applicant didn't attach a CV.")

    # Only a CV the scanner has cleared is ever served. Pending, failed and
    # infected files are all refused.
    scan = refresh_scan_status(application, db)
    if scan == ScanStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "This CV is still being scanned for viruses. Try again in a moment.")
    if scan == ScanStatus.INFECTED:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This CV was blocked because malware was detected in it.")
    if scan != ScanStatus.CLEAN:
        raise HTTPException(status.HTTP_409_CONFLICT, "This CV could not be scanned, so it can't be downloaded.")

    try:
        data = storage_by_name(application.cv_storage).read(application.cv_file_path)
    except CvNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "CV file missing from storage") from exc
    except CvStorageError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc

    ext = os.path.splitext(application.cv_file_path)[1]
    media_type = {v: k for k, v in ALLOWED_CV_TYPES.items()}.get(ext, "application/octet-stream")
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="cv{ext}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/{application_id}/stage", response_model=ApplicationOut)
def move_stage(
    application_id: uuid.UUID,
    payload: StageMoveRequest,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    application = db.query(Application).filter(Application.id == application_id).first()
    if not application:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Application not found")
    if application.recruiter_id != recruiter.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your job posting")
    if application.job_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "File this applicant under a job first.")

    stage = db.query(PipelineStage).filter(
        PipelineStage.id == payload.stage_id, PipelineStage.job_id == application.job_id
    ).first()
    if not stage:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stage not found for this job")

    application.current_stage_id = stage.id
    db.add(ApplicationStageHistory(
        application_id=application.id, stage_id=stage.id, changed_by=recruiter.id
    ))
    db.commit()
    db.refresh(application)
    return application


@router.patch("/{application_id}/assign", response_model=ApplicationOut)
def assign_to_job(
    application_id: uuid.UUID,
    payload: AssignJobRequest,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    """File an inbox lead (e.g. an email that didn't say which job) under one of your jobs."""
    application = _own_application(db, application_id, recruiter)
    if application.job_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This applicant is already filed under a job.")
    job = db.query(Job).filter(Job.id == payload.job_id, Job.recruiter_id == recruiter.id).first()
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    if application.applicant_email and intake.find_duplicate(
        db, recruiter_id=recruiter.id, job=job, email=application.applicant_email, source_ref=None
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "This person already applied to that job.")

    stage = intake.first_stage(db, job)
    application.job_id = job.id
    application.current_stage_id = stage.id if stage else None
    if stage:
        db.add(ApplicationStageHistory(application_id=application.id, stage_id=stage.id, changed_by=recruiter.id))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "This person already applied to that job.") from exc
    db.refresh(application)
    return application
