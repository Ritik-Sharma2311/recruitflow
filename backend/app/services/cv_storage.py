"""
Where CVs are stored and how they get virus-scanned.

Interchangeable backends, picked by CV_SCAN_MODE:

* S3Storage: the CV goes to a private S3 bucket and AWS GuardDuty Malware
  Protection scans it. The scan is asynchronous, so a fresh upload is
  "pending" until GuardDuty tags the object.
* ApiScanStorage: the CV is scanned synchronously by a hosted scanning API,
  then saved to local disk.
* LocalDiskStorage: the CV goes to local disk after a synchronous ClamAV
  scan (the original setup, kept as an opt-in fallback).

Either way a CV is only ever served once its status is "clean". Anything
unknown (no tag yet, an unexpected tag value, the scanner failing) is never
treated as clean.
"""
from __future__ import annotations

import enum
import logging
import os
import uuid
from functools import lru_cache

from app.core.config import settings
from app.core.file_validation import clamav_is_available, scan_for_viruses

logger = logging.getLogger("cv_storage")

# The tag GuardDuty puts on every object it scans.
GUARDDUTY_TAG = "GuardDutyMalwareScanStatus"


class ScanStatus(str, enum.Enum):
    NONE = "none"  # the applicant supplied no CV, so there is nothing to scan
    PENDING = "pending"
    CLEAN = "clean"
    INFECTED = "infected"
    FAILED = "failed"


class CvStorageError(Exception):
    """Storage is unavailable or not configured. Uploads are refused (503)."""


class CvNotFound(Exception):
    """The stored CV no longer exists."""


def status_from_guardduty_tag(value: str | None) -> ScanStatus:
    """Map GuardDuty's tag value to ours. Only an explicit clean result is clean."""
    if value is None:
        return ScanStatus.PENDING  # not scanned yet
    if value == "NO_THREATS_FOUND":
        return ScanStatus.CLEAN
    if value == "THREATS_FOUND":
        return ScanStatus.INFECTED
    # UNSUPPORTED, ACCESS_DENIED, FAILED, or anything new AWS adds later.
    return ScanStatus.FAILED


class LocalDiskStorage:
    name = "local"
    initial_status = ScanStatus.CLEAN  # scanned before it is written

    def _scan(self, content: bytes, content_type: str, ext: str) -> None:
        # Raises UnsafeFileError if infected, unscannable or the scanner is down.
        scan_for_viruses(content, settings.CLAMD_HOST, settings.CLAMD_PORT, settings.CLAMD_TIMEOUT_SECONDS)

    def save(self, content: bytes, content_type: str, candidate_id: uuid.UUID, ext: str) -> str:
        self._scan(content, content_type, ext)
        os.makedirs(settings.CV_UPLOAD_DIR, exist_ok=True)
        path = os.path.join(settings.CV_UPLOAD_DIR, f"{candidate_id}_{uuid.uuid4().hex}{ext}")
        with open(path, "wb") as out:
            out.write(content)
        return path

    def read(self, location: str) -> bytes:
        try:
            with open(location, "rb") as f:
                return f.read()
        except FileNotFoundError as exc:
            raise CvNotFound(location) from exc

    def delete(self, location: str) -> None:
        if os.path.exists(location):
            os.remove(location)

    def scan_status(self, location: str) -> ScanStatus:
        return ScanStatus.CLEAN

    def is_available(self) -> bool:
        return clamav_is_available(settings.CLAMD_HOST, settings.CLAMD_PORT, timeout=2)


class ApiScanStorage(LocalDiskStorage):
    """Local disk like LocalDiskStorage, but the scan is done by a hosted API."""

    def _scan(self, content: bytes, content_type: str, ext: str) -> None:
        from app.services.cloud_scan import scan_with_api

        scan_with_api(content, content_type, ext)

    def is_available(self) -> bool:
        # Only checks that a key is set. Pinging the API would use up the
        # provider's call quota on every health check.
        return bool(settings.CLOUD_SCAN_API_KEY)


@lru_cache(maxsize=1)
def _s3_client():
    import boto3
    from botocore.config import Config

    kwargs = {
        # Fail fast instead of hanging a request if AWS is unreachable.
        "config": Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 2}),
    }
    if settings.AWS_REGION:
        kwargs["region_name"] = settings.AWS_REGION
    if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
        kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
        kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY
    return boto3.client("s3", **kwargs)


class S3Storage:
    name = "s3"
    initial_status = ScanStatus.PENDING  # until GuardDuty tags the object

    def _bucket(self) -> str:
        if not settings.S3_BUCKET:
            raise CvStorageError("CV storage isn't configured (S3_BUCKET is empty); upload rejected.")
        return settings.S3_BUCKET

    def save(self, content: bytes, content_type: str, candidate_id: uuid.UUID, ext: str) -> str:
        from botocore.exceptions import BotoCoreError, ClientError

        key = f"{settings.S3_CV_PREFIX}{candidate_id}_{uuid.uuid4().hex}{ext}"
        try:
            _s3_client().put_object(
                Bucket=self._bucket(),
                Key=key,
                Body=content,
                ContentType=content_type,
                ServerSideEncryption="AES256",
            )
        except (BotoCoreError, ClientError) as exc:
            logger.error("S3 upload failed: %s", exc)
            raise CvStorageError("CV storage is unreachable; upload rejected.") from exc
        return key

    def read(self, location: str) -> bytes:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            return _s3_client().get_object(Bucket=self._bucket(), Key=location)["Body"].read()
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise CvNotFound(location) from exc
            raise CvStorageError("CV storage is unreachable.") from exc
        except BotoCoreError as exc:
            raise CvStorageError("CV storage is unreachable.") from exc

    def delete(self, location: str) -> None:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            _s3_client().delete_object(Bucket=self._bucket(), Key=location)
        except (BotoCoreError, ClientError) as exc:
            logger.error("Could not delete %s from S3: %s", location, exc)

    def scan_status(self, location: str) -> ScanStatus:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            tags = _s3_client().get_object_tagging(Bucket=self._bucket(), Key=location)["TagSet"]
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                return ScanStatus.FAILED  # the object is gone
            raise CvStorageError("Could not read the scan result.") from exc
        except BotoCoreError as exc:
            raise CvStorageError("Could not read the scan result.") from exc
        value = next((t["Value"] for t in tags if t["Key"] == GUARDDUTY_TAG), None)
        return status_from_guardduty_tag(value)

    def is_available(self) -> bool:
        from botocore.exceptions import BotoCoreError, ClientError

        if not settings.S3_BUCKET:
            return False
        try:
            _s3_client().head_bucket(Bucket=settings.S3_BUCKET)
            return True
        except (BotoCoreError, ClientError):
            return False


def storage_by_name(name: str):
    if name == "local":
        return LocalDiskStorage()
    if name == "s3":
        return S3Storage()
    raise CvStorageError(f"Unknown CV storage '{name}'")


def get_storage():
    """The backend for new uploads, per CV_SCAN_MODE."""
    mode = settings.CV_SCAN_MODE.lower()
    if mode == "s3":
        return S3Storage()
    if mode == "api":
        return ApiScanStorage()
    if mode == "clamav":
        return LocalDiskStorage()
    raise CvStorageError(f"Unknown CV_SCAN_MODE '{settings.CV_SCAN_MODE}' (use 's3', 'api' or 'clamav')")
