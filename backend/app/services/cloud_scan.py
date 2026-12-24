"""
Virus scan through a hosted scanning API (Cloudmersive's /virus/scan/file).

The CV is sent over HTTPS, the API answers with a verdict, and the CV is only
accepted on an explicit clean result. Anything else is refused: a virus hit, a
reply we can't read, a rejected key, a busy or unreachable service.

Two kinds of refusal, matching how the rest of the app maps them:
* UnsafeFileError: the file itself is the problem (malware, unreadable verdict). HTTP 400.
* CvStorageError: the scanner is unavailable or not configured. HTTP 503.
"""
from __future__ import annotations

import logging

import httpx

from app.core.config import settings
from app.core.file_validation import UnsafeFileError

logger = logging.getLogger("cloud_scan")


def _http_client() -> httpx.Client:
    return httpx.Client(timeout=settings.CLOUD_SCAN_TIMEOUT_SECONDS)


def scan_with_api(content: bytes, content_type: str, ext: str) -> None:
    # Imported here because cv_storage imports this module lazily too.
    from app.services.cv_storage import CvStorageError

    if not settings.CLOUD_SCAN_API_KEY:
        raise CvStorageError("Virus scanning isn't configured (CLOUD_SCAN_API_KEY is empty); upload rejected.")

    try:
        with _http_client() as client:
            res = client.post(
                settings.CLOUD_SCAN_URL,
                headers={"Apikey": settings.CLOUD_SCAN_API_KEY},
                files={"inputFile": (f"cv{ext}", content, content_type)},
            )
    except httpx.HTTPError as exc:
        logger.error("Virus scanning service unreachable: %s", type(exc).__name__)
        raise CvStorageError("The virus scanning service is unreachable; upload rejected.") from exc

    if res.status_code in (401, 403):
        logger.error("Virus scanning service rejected our API key (HTTP %s)", res.status_code)
        raise CvStorageError("The virus scanning service rejected our credentials; upload rejected.")
    if res.status_code == 429:
        raise CvStorageError("The virus scanning service is busy right now; please try again in a moment.")
    if res.status_code != 200:
        logger.error("Virus scanning service returned HTTP %s", res.status_code)
        raise CvStorageError(f"The virus scanning service returned an error ({res.status_code}); upload rejected.")

    unreadable = UnsafeFileError("File could not be scanned for viruses; upload rejected.")
    try:
        body = res.json()
    except ValueError as exc:
        logger.error("Virus scanning service sent a reply that isn't JSON")
        raise unreadable from exc
    if not isinstance(body, dict) or not isinstance(body.get("CleanResult"), bool):
        logger.error("Virus scanning service sent an unexpected reply")
        raise unreadable

    found = body.get("FoundViruses") or []
    if body["CleanResult"] is True and not found:
        return

    names = sorted({str(v.get("VirusName", "unknown")) for v in found if isinstance(v, dict)}) or ["unknown"]
    logger.warning("Rejected infected upload: %s", ", ".join(names))
    raise UnsafeFileError(f"File rejected: malware detected ({', '.join(names)}).")
