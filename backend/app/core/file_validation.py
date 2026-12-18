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
2. Optional ClamAV scan (off by default; needs a clamd daemon reachable --
   see docker-compose's `clamav` service) for actual virus/malware
   signature detection inside otherwise well-formed files (e.g. a real PDF
   or Word doc with an embedded exploit/macro payload). Magic-byte checking
   alone can't catch that -- only a real antivirus engine can.
"""
from __future__ import annotations

import io
import logging

logger = logging.getLogger("file_validation")

# (magic bytes, offset) signatures for the file types we accept.
_SIGNATURES: dict[str, list[bytes]] = {
    "application/pdf": [b"%PDF-"],
    # .docx / .xlsx / .pptx are all ZIP containers -> same signature
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": [b"PK\x03\x04"],
    # legacy .doc (OLE Compound File)
    "application/msword": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"],
}


class UnsafeFileError(Exception):
    """Raised when an upload fails a safety check (bad signature or virus hit)."""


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


def scan_for_viruses(file_bytes: bytes, enabled: bool, host: str, port: int) -> None:
    """
    Optional ClamAV scan via clamd. No-op if `enabled` is False (the default),
    so this never breaks local dev setups that don't run ClamAV. In
    production, set ENABLE_VIRUS_SCAN=true and run the `clamav` service from
    docker-compose.yml.

    Raises UnsafeFileError if infected. If clamd is enabled but unreachable,
    fails CLOSED (rejects the upload) rather than silently skipping the scan
    -- a security control that's supposed to be on shouldn't fail open.
    """
    if not enabled:
        return

    try:
        import clamd
    except ImportError as exc:
        raise UnsafeFileError(
            "Virus scanning is enabled but the 'clamd' package isn't installed."
        ) from exc

    try:
        cd = clamd.ClamdNetworkSocket(host=host, port=port)
        result = cd.instream(io.BytesIO(file_bytes))
    except Exception as exc:  # connection refused, timeout, etc.
        logger.error("ClamAV scan unavailable: %s", exc)
        raise UnsafeFileError(
            "Virus scanner is unreachable; rejecting upload as a precaution."
        ) from exc

    status, signature = result.get("stream", (None, None))
    if status == "FOUND":
        logger.warning("Rejected infected upload: %s", signature)
        raise UnsafeFileError(f"File rejected: malware detected ({signature}).")
