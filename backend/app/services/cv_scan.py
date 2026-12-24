"""
Keeps Application.cv_scan_status in step with the scanner's verdict.

Status is refreshed in two places so a restart or a slow scan never leaves a
CV stuck: a background poll right after the upload, and a lazy refresh
whenever a pending application is read or downloaded.
"""
from __future__ import annotations

import logging
import random
import time
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.application import Application
from app.services.cv_storage import CvStorageError, ScanStatus, storage_by_name

logger = logging.getLogger("cv_scan")

REFRESH_PER_REQUEST = 5


def _age(application: Application) -> timedelta:
    created = application.cv_uploaded_at or application.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - created


def refresh_scan_status(application: Application, db: Session) -> ScanStatus:
    """
    Ask the scanner about a pending CV and store the answer. Already-settled
    statuses are returned as they are. If the scanner can't be reached the CV
    simply stays pending, it is never assumed clean.
    """
    current = ScanStatus(application.cv_scan_status)
    if current != ScanStatus.PENDING:
        return current

    storage = storage_by_name(application.cv_storage)
    try:
        result = storage.scan_status(application.cv_file_path)
    except CvStorageError as exc:
        logger.warning("Scan status unavailable for %s: %s", application.id, exc)
        return ScanStatus.PENDING

    if result == ScanStatus.PENDING and _age(application) > timedelta(minutes=settings.CV_SCAN_TIMEOUT_MINUTES):
        logger.error("CV for application %s was never scanned; is Malware Protection enabled?", application.id)
        result = ScanStatus.FAILED

    if result == ScanStatus.PENDING:
        return result

    application.cv_scan_status = result.value
    db.commit()
    if result == ScanStatus.INFECTED:
        # Don't leave malware sitting in storage.
        logger.warning("Malware found in CV for application %s; deleting the file", application.id)
        storage.delete(application.cv_file_path)
    return result


def refresh_pending(applications: list[Application], db: Session) -> None:
    """A list request checks a few pending CVs at most, so it never waits on many storage calls."""
    pending = [a for a in applications if a.cv_scan_status == ScanStatus.PENDING.value]
    for application in random.sample(pending, min(len(pending), REFRESH_PER_REQUEST)):
        refresh_scan_status(application, db)


def wait_for_scan(application_id: uuid.UUID) -> None:
    """Background task: check for the scan result until it arrives or we give up."""
    deadline = time.monotonic() + settings.CV_SCAN_POLL_SECONDS
    while True:
        db = SessionLocal()  # a new short session each time: no connection is held while sleeping
        try:
            application = db.get(Application, application_id)
            if application is None or refresh_scan_status(application, db) != ScanStatus.PENDING:
                return
        finally:
            db.close()
        if time.monotonic() >= deadline:
            return  # later reads will keep checking
        time.sleep(settings.CV_SCAN_POLL_INTERVAL_SECONDS)
