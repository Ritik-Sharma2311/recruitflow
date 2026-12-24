"""
Real file-safety checks for untrusted uploads (candidate CVs), because the
previous check only trusted the client-supplied Content-Type header -- which
an attacker fully controls and can spoof (a renamed .exe can claim to be a
PDF). Fake CVs carrying malware is a real, common attack against recruiters
specifically, since opening stranger-submitted attachments is their job.

Two layers here:
1. Magic-byte / file-signature check -- reads the actual first bytes of the
   file and confirms they match a real PDF/DOC/DOCX, regardless of what the
   browser claimed. This alone blocks "virus.exe renamed to resume.pdf".
2. The ClamAV scan used when CV_SCAN_MODE=clamav (needs a clamd daemon
   reachable -- see docker-compose's `clamav` service) for actual virus/malware signature
   detection inside otherwise well-formed files (e.g. a real PDF or Word doc
   with an embedded exploit/macro payload). Magic-byte checking alone can't
   catch that -- only a real antivirus engine can. Every upload is scanned;
   there is no switch to turn this off.
"""
from __future__ import annotations

import io
import logging
import zipfile

logger = logging.getLogger("file_validation")

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

# (magic bytes, offset) signatures for the file types we accept.
_SIGNATURES: dict[str, list[bytes]] = {
    "application/pdf": [b"%PDF-"],
    # .docx / .xlsx / .pptx are all ZIP containers -> same signature
    DOCX_TYPE: [b"PK\x03\x04"],
    # legacy .doc (OLE Compound File)
    "application/msword": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"],
}


class UnsafeFileError(Exception):
    """Raised when an upload fails a safety check (bad signature or virus hit)."""


class CvStorageError(Exception):
    """Storage or the scanner is unavailable or not configured. Says nothing about the file (503)."""


def verify_file_signature(file_bytes: bytes, claimed_content_type: str) -> None:
    """
    Check the file's real magic bytes against what it claims to be.
    Raises UnsafeFileError if they don't match (or the type isn't allowed).
    """
    signatures = _SIGNATURES.get(claimed_content_type)
    if not signatures:
        raise UnsafeFileError(f"Unsupported file type: {claimed_content_type}")

    if not any(file_bytes.startswith(sig) for sig in signatures):
        raise UnsafeFileError(
            "File content doesn't match its declared type (failed signature check). "
            "This usually means the file extension/type was spoofed."
        )

    # Every ZIP file starts with PK\x03\x04, so for .docx also confirm the
    # archive is laid out like a Word document. Only the central directory
    # is read -- nothing gets decompressed.
    if claimed_content_type == DOCX_TYPE:
        _verify_docx_structure(file_bytes)


def _verify_docx_structure(file_bytes: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile as exc:
        raise UnsafeFileError("File is not a valid Word (.docx) document.") from exc

    if "[Content_Types].xml" not in names or "word/document.xml" not in names:
        raise UnsafeFileError(
            "File is a ZIP archive but not a Word (.docx) document."
        )


def scan_for_viruses(file_bytes: bytes, host: str, port: int, timeout: float | None = None) -> None:
    """
    Scan the file with ClamAV via clamd. Always runs -- every CV is scanned.

    Fails CLOSED: the upload is only accepted when clamd explicitly reports
    the stream as clean ("OK"). A virus hit, a clamd error (e.g. the file is
    over clamd's StreamMaxLength), an unexpected reply, or an unreachable
    scanner all reject the upload.
    """
    try:
        import clamd
    except ImportError as exc:
        raise CvStorageError(
            "Virus scanning is required but the 'clamd' package isn't installed."
        ) from exc

    try:
        cd = clamd.ClamdNetworkSocket(host=host, port=port, timeout=timeout)
        result = cd.instream(io.BytesIO(file_bytes))
    except Exception as exc:  # connection refused, timeout, etc.
        logger.error("ClamAV scan unavailable: %s", exc)
        raise CvStorageError(
            "Virus scanner is unreachable; rejecting upload as a precaution."
        ) from exc

    status, signature = (result or {}).get("stream", (None, None))
    if status == "OK":
        return
    if status == "FOUND":
        logger.warning("Rejected infected upload: %s", signature)
        raise UnsafeFileError(f"File rejected: malware detected ({signature}).")

    logger.error("ClamAV could not scan upload: status=%s detail=%s", status, signature)
    raise UnsafeFileError("File could not be scanned for viruses; upload rejected.")


def clamav_is_available(host: str, port: int, timeout: float | None = None) -> bool:
    """Ping clamd. Used by the health check so a missing scanner is visible."""
    try:
        import clamd

        return clamd.ClamdNetworkSocket(host=host, port=port, timeout=timeout).ping() == "PONG"
    except Exception:
        return False
