"""
Candidate application flow: CV -> Application -> Entry (per the brief),
plus the hiring-pipeline "checkpoint" moves a recruiter makes afterwards.
"""
import os
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, require_candidate, require_recruiter
from app.core.config import settings
from app.core.file_validation import UnsafeFileError, scan_for_viruses, verify_file_signature
from app.db.session import get_db
from app.models.application import Application, ApplicationStageHistory
from app.models.job import Job
from app.models.pipeline import PipelineStage
from app.models.user import User, UserRole
from app.schemas.application import ApplicationOut, PipelineStageOut, StageMoveRequest

router = APIRouter(prefix="/api/applications", tags=["applications"])

# Extension is derived from the *verified* content type, never trusted from
# the client's filename -- that avoids path-traversal tricks via a crafted
# filename (e.g. "resume.pdf/../../evil.sh") and extension spoofing both.
ALLOWED_CV_TYPES = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}


def _save_cv(file: UploadFile, candidate_id: uuid.UUID) -> str:
    if file.content_type not in ALLOWED_CV_TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "CV must be a PDF or Word document")

    # Read at most max size + 1 byte so an oversized upload is never loaded
    # fully into memory. (The web server has already spooled the raw upload
    # to a temp file by this point; a hard request-size limit belongs in the
    # reverse proxy, e.g. nginx client_max_body_size.)
    max_bytes = settings.MAX_CV_SIZE_MB * 1024 * 1024
    content = file.file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"CV exceeds {settings.MAX_CV_SIZE_MB}MB limit")
    if not content:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Uploaded file is empty")

    # 1) Magic-byte check: is this file what it claims to be, regardless of
    #    the (attacker-controlled) Content-Type header or filename?
    try:
        verify_file_signature(content, file.content_type)
    except UnsafeFileError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    # 2) Mandatory virus/malware scan (ClamAV). Rejects the upload if the
    #    file is infected or the scanner can't vouch for it.
    try:
        scan_for_viruses(content, settings.CLAMD_HOST, settings.CLAMD_PORT, settings.CLAMD_TIMEOUT_SECONDS)
    except UnsafeFileError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    os.makedirs(settings.CV_UPLOAD_DIR, exist_ok=True)
    ext = ALLOWED_CV_TYPES[file.content_type]
    dest_path = os.path.join(settings.CV_UPLOAD_DIR, f"{candidate_id}_{uuid.uuid4().hex}{ext}")
    with open(dest_path, "wb") as out:
        out.write(content)
    return dest_path


@router.post("", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def apply_to_job(
    job_id: uuid.UUID = Form(...),
    cover_note: str | None = Form(None),
    cv: UploadFile = File(...),
    candidate: User = Depends(require_candidate),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")

    existing = (
        db.query(Application)
        .filter(Application.job_id == job_id, Application.candidate_id == candidate.id)
        .first()
    )
    if existing:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Already applied to this job")

    first_stage = (
        db.query(PipelineStage)
        .filter(PipelineStage.job_id == job_id)
        .order_by(PipelineStage.order)
        .first()
    )

    cv_path = _save_cv(cv, candidate.id)

    try:
        application = Application(
            job_id=job_id,
            candidate_id=candidate.id,
            current_stage_id=first_stage.id if first_stage else None,
            cv_file_path=cv_path,
            cover_note=cover_note,
        )
        db.add(application)
        db.flush()

        if first_stage:
            db.add(
                ApplicationStageHistory(
                    application_id=application.id,
                    stage_id=first_stage.id,
                    changed_by=candidate.id,
                )
            )

        db.commit()
    except Exception:
        # Don't leave an orphaned CV on disk with no application pointing at it.
        db.rollback()
        if os.path.exists(cv_path):
            os.remove(cv_path)
        raise

    db.refresh(application)
    return application


@router.get("/me", response_model=list[ApplicationOut])
def my_applications(candidate: User = Depends(require_candidate), db: Session = Depends(get_db)):
    return (
        db.query(Application)
        .options(selectinload(Application.job), selectinload(Application.current_stage))
        .filter(Application.candidate_id == candidate.id)
        .order_by(Application.created_at.desc())
        .all()
    )


@router.get("/job/{job_id}", response_model=list[ApplicationOut])
def applications_for_job(
    job_id: uuid.UUID,
    recruiter: User = Depends(require_recruiter),
    db: Session = Depends(get_db),
):
    job = db.query(Job).filter(Job.id == job_id, Job.recruiter_id == recruiter.id).first()
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return (
        db.query(Application)
        .options(selectinload(Application.candidate), selectinload(Application.current_stage))
        .filter(Application.job_id == job_id)
        .order_by(Application.created_at.desc())
        .all()
    )


@router.get("/job/{job_id}/stages", response_model=list[PipelineStageOut])
def stages_for_job(job_id: uuid.UUID, db: Session = Depends(get_db)):
    return (
        db.query(PipelineStage)
        .filter(PipelineStage.job_id == job_id)
        .order_by(PipelineStage.order)
        .all()
    )


@router.get("/{application_id}/cv")
def download_cv(
    application_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Serves the CV through an authenticated, authorized endpoint -- never as
    a raw static file -- so only the recruiter who owns the job or the
    candidate who submitted it can fetch it. Always forced as a download
    (never rendered inline) with nosniff, so even a file that slipped past
    validation can't be used for stored-content tricks in the browser.
    """
    application = db.query(Application).filter(Application.id == application_id).first()
    if not application:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Application not found")

    job = db.query(Job).filter(Job.id == application.job_id).first()
    is_owning_recruiter = user.role == UserRole.RECRUITER and job and job.recruiter_id == user.id
    is_owning_candidate = user.role == UserRole.CANDIDATE and application.candidate_id == user.id
    if not (is_owning_recruiter or is_owning_candidate):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not authorized to access this file")

    if not os.path.exists(application.cv_file_path):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "CV file missing from storage")

    ext = os.path.splitext(application.cv_file_path)[1]
    media_type = {v: k for k, v in ALLOWED_CV_TYPES.items()}.get(ext, "application/octet-stream")
    return FileResponse(
        application.cv_file_path,
        media_type=media_type,
        filename=f"cv{ext}",
        headers={"X-Content-Type-Options": "nosniff"},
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

    job = db.query(Job).filter(Job.id == application.job_id, Job.recruiter_id == recruiter.id).first()
    if not job:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your job posting")

    stage = db.query(PipelineStage).filter(
        PipelineStage.id == payload.stage_id, PipelineStage.job_id == job.id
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
