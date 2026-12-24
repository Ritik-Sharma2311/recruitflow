"""
The hiring mailbox (Gmail, over IMAP).

Anyone who emails their CV (or just their interest) to the hiring address
becomes a lead in the recruiter's inbox, marked "email". Each unread message:

* is skipped if it looks automated (newsletters, auto-replies, our own mail);
* otherwise becomes an applicant: name and email from the sender, phone and
  LinkedIn link picked out of the text, the body as the cover note;
* is matched to one of the recruiter's open jobs if its title appears in the
  subject or body, and left "unassigned" for the recruiter to file otherwise;
* has its first PDF/Word attachment put through exactly the same checks and
  malware scan as an uploaded CV.

A message is only marked read once it is dealt with. If the scanner is down
it stays unread and is retried on the next check, so no CV is ever accepted
unscanned and no applicant is lost.
"""
from __future__ import annotations

import imaplib
import logging
import re
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email import message_from_bytes, policy
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import parseaddr

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.file_validation import UnsafeFileError
from app.db.session import SessionLocal
from app.models.application import SOURCE_EMAIL
from app.models.job import Job, JobStatus
from app.models.user import User, UserRole
from app.services import intake
from app.services.cv_storage import CvStorageError, ScanStatus, get_storage
from app.services.mailer import mailbox_configured, notify_new_application

logger = logging.getLogger("gmail_inbox")

MAX_PER_POLL = 25
# Messages that crash don't use up the allowance, so they can't block newer mail; this caps one check.
MAX_ATTEMPTS_PER_POLL = MAX_PER_POLL * 4
MAX_BODY_CHARS = 4000
MAX_MESSAGE_BYTES = 25 * 1024 * 1024
_TAG = re.compile(r"<[^<>]*>")
_poll_lock = threading.Lock()


@dataclass
class PollResult:
    created: int = 0
    skipped: int = 0
    duplicates: int = 0
    updated: int = 0  # a CV added to an application that already existed
    retry_later: int = 0
    error: str | None = None
    created_ids: list = field(default_factory=list)


# Shown on the inbox page.
state = {"last_sync": None, "last_result": None, "last_error": None}


def _imap_ssl(host: str):
    """Every IMAP connection goes through here (tests swap it for a fake)."""
    return imaplib.IMAP4_SSL(host, timeout=30)


def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value))).strip()
    except Exception:
        return value.strip()


def _strip_html(html: str) -> str:
    """Drop tags, and everything inside <script>/<style>, in one linear pass (mail is untrusted input)."""
    out, pos, skip = [], 0, None
    for match in _TAG.finditer(html):
        if skip is None:
            out.append(html[pos:match.start()])
        pos = match.end()
        words = match.group(0)[1:-1].strip().lower().split(None, 1)
        name = words[0] if words else ""
        if skip is None and name in ("script", "style"):
            skip = name
        elif skip and name == "/" + skip:
            skip = None
        out.append(" ")
    if skip is None:
        out.append(html[pos:])
    return "".join(out)


def _body_text(message: EmailMessage) -> str:
    part = message.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        text = part.get_content()
    except Exception:
        return ""
    if part.get_content_type() == "text/html":
        text = _strip_html(text)
    return re.sub(r"[ \t]+", " ", re.sub(r"\r\n?", "\n", text)).strip()


def _is_automated(message: EmailMessage, sender: str) -> bool:
    if sender.lower() == settings.GMAIL_ADDRESS.lower():
        return True
    if re.search(r"(no-?reply|mailer-daemon|postmaster|notifications?@)", sender, re.I):
        return True
    if (message.get("Auto-Submitted") or "no").lower() != "no":
        return True
    if (message.get("Precedence") or "").lower() in ("bulk", "junk", "list"):
        return True
    return bool(message.get("List-Unsubscribe"))


def _attachment(message: EmailMessage):
    """The first PDF/Word attachment as (bytes, content_type), or None."""
    for part in message.iter_attachments():
        filename = (part.get_filename() or "").lower()
        ext = "." + filename.rsplit(".", 1)[-1] if "." in filename else ""
        content_type = part.get_content_type()
        if content_type not in intake.ALLOWED_CV_TYPES:
            content_type = intake.EXTENSION_TYPES.get(ext, content_type)
        if content_type in intake.ALLOWED_CV_TYPES:
            payload = part.get_payload(decode=True)
            if payload is not None:
                return payload, content_type
    return None


def _message_size(imap, msg_id) -> int:
    """The size Gmail reports, so a huge message is never downloaded. 0 if unknown."""
    kind, data = imap.fetch(msg_id, "(RFC822.SIZE)")
    if kind != "OK" or not data or not isinstance(data[0], bytes):
        return 0
    found = re.search(rb"RFC822.SIZE (\d+)", data[0])
    return int(found.group(1)) if found else 0


def resolve_recruiter(db: Session) -> User | None:
    if settings.INBOX_RECRUITER_EMAIL:
        return db.query(User).filter(func.lower(User.email) == settings.INBOX_RECRUITER_EMAIL.lower()).first()
    recruiters = db.query(User).filter(User.role == UserRole.RECRUITER, User.is_active.is_(True)).limit(2).all()
    return recruiters[0] if len(recruiters) == 1 else None


def match_job(db: Session, recruiter_id: uuid.UUID, subject: str, body: str) -> Job | None:
    """The one open job whose title appears in the subject (else the body); None if zero or several do."""
    jobs = db.query(Job).filter(Job.recruiter_id == recruiter_id, Job.status == JobStatus.OPEN).all()
    titles = {j.id: j.title.strip().lower() for j in jobs}
    for text in (subject, body):
        lowered = text.lower()
        hits = [  # whole words only: a job called "HR" must not match "through"
            j for j in jobs
            if titles[j.id] and re.search(rf"(?<!\w){re.escape(titles[j.id])}(?!\w)", lowered)
        ]
        # "Senior Data Engineer" also contains "Data Engineer": the longer title is what was meant.
        hits = [
            j for j in hits
            if not any(titles[j.id] != titles[k.id] and titles[j.id] in titles[k.id] for k in hits)
        ]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            return None
    return None


def _process(db: Session, message: EmailMessage, recruiter: User, result: PollResult) -> bool:
    """Turn one email into a lead. Returns False if it should be retried later (leave unread)."""
    name, sender = parseaddr(_decode(message.get("From")))
    sender = sender.lower()
    message_id = (message.get("Message-ID") or "").strip()
    if not sender or _is_automated(message, sender):
        result.skipped += 1
        return True

    source_ref = f"mail:{message_id}" if message_id else None
    if source_ref and intake.find_duplicate(db, recruiter_id=recruiter.id, job=None, email=None, source_ref=source_ref):
        result.duplicates += 1
        return True

    subject = _decode(message.get("Subject"))
    body = _body_text(message)[:MAX_BODY_CHARS]
    job = match_job(db, recruiter.id, subject, body)
    contacts = intake.extract_contacts(body)
    existing = intake.find_application(db, job.id, sender) if job else None
    attachment = _attachment(message)
    if existing and (existing.cv_file_path or not attachment):
        result.duplicates += 1  # they already applied to this job, and this adds nothing
        return True

    application_id = existing.id if existing else intake.new_application_id()
    cv_path, storage, cv_status, note = None, None, ScanStatus.NONE, None
    if attachment:
        content, content_type = attachment
        try:
            intake.check_cv(content, content_type)
            storage = get_storage()
            cv_path = storage.save(content, content_type, application_id, intake.ALLOWED_CV_TYPES[content_type])
            cv_status = storage.initial_status
        except intake.CvRejected as exc:
            cv_status, note = ScanStatus.FAILED, f"The CV attachment was rejected: {exc}"
        except UnsafeFileError as exc:
            cv_status, note = ScanStatus.INFECTED, f"The CV attachment was rejected: {exc}"
        except CvStorageError as exc:
            logger.warning("Scanner unavailable, leaving the email unread to retry: %s", exc)
            result.retry_later += 1
            return False

    if existing:
        _add_emailed_cv(db, existing, cv_path, storage, cv_status, note)
        result.updated += 1
        return True

    applicant = intake.Applicant(
        name=intake.clean_text(name, 120) or sender.split("@")[0][:120],
        email=sender,
        phone=contacts.get("phone"),
        linkedin_url=contacts.get("linkedin_url"),
        cover_note=intake.clean_text(f"Subject: {subject}\n\n{body}" if subject else body, MAX_BODY_CHARS + 500, multiline=True),
    )
    try:
        application = intake.create_application(
            db,
            application_id=application_id,
            recruiter_id=recruiter.id,
            job=job,
            applicant=applicant,
            source=SOURCE_EMAIL,
            source_ref=source_ref,
            cv_path=cv_path,
            cv_storage=storage.name if storage else "local",
            cv_status=cv_status.value,
            recruiter_notes=note,
        )
        db.commit()
    except IntegrityError:  # they applied another way while this mail was being scanned
        db.rollback()
        if storage and cv_path:
            storage.delete(cv_path)
        result.retry_later += 1
        return False  # next check finds the application and attaches the CV to it
    except Exception:
        db.rollback()
        if storage and cv_path:
            storage.delete(cv_path)
        raise
    result.created += 1
    result.created_ids.append(application.id)
    return True


def _add_emailed_cv(db: Session, application, cv_path, storage, cv_status, note) -> None:
    """Someone who applied without a CV has now emailed one."""
    try:
        application.cv_file_path = cv_path  # None if the file was rejected: keep the note, attach nothing
        application.cv_storage = storage.name if cv_path else "local"
        application.cv_scan_status = cv_status.value
        application.cv_uploaded_at = datetime.now(timezone.utc)
        application.recruiter_notes = "\n".join(filter(None, [application.recruiter_notes, note or "CV received by email."]))
        db.commit()
    except Exception:
        db.rollback()
        if storage and cv_path:
            storage.delete(cv_path)
        raise


def _search_criteria() -> list[str]:
    if not settings.INBOX_START_DATE:
        return ["UNSEEN"]
    since = datetime.strptime(settings.INBOX_START_DATE, "%Y-%m-%d")
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()  # IMAP wants English names
    return ["UNSEEN", "SINCE", f"{since.day:02d}-{months[since.month - 1]}-{since.year}"]


def poll_mailbox() -> PollResult:
    """Check the mailbox once. Safe to call from the background thread and from the Sync button."""
    result = PollResult()
    if not mailbox_configured():
        result.error = "The hiring mailbox isn't set up (GMAIL_ADDRESS and GMAIL_APP_PASSWORD)."
        return result
    if not _poll_lock.acquire(blocking=False):
        result.error = "A mailbox check is already running."
        return result

    db = SessionLocal()
    imap = None
    try:
        recruiter = resolve_recruiter(db)
        if recruiter is None:
            result.error = "Can't tell which recruiter owns the mailbox. Set INBOX_RECRUITER_EMAIL."
            return result

        imap = _imap_ssl(settings.IMAP_HOST)
        imap.login(settings.GMAIL_ADDRESS, settings.GMAIL_APP_PASSWORD)
        imap.select("INBOX")
        kind, data = imap.search(None, *_search_criteria())
        ids = data[0].split()[:MAX_ATTEMPTS_PER_POLL] if kind == "OK" and data and data[0] else []
        allowance = MAX_PER_POLL
        for msg_id in ids:
            if allowance <= 0:
                break
            if _message_size(imap, msg_id) > MAX_MESSAGE_BYTES:
                logger.warning("Skipped an email over %s bytes; it is flagged in the mailbox", MAX_MESSAGE_BYTES)
                imap.store(msg_id, "+FLAGS", "(\\Seen \\Flagged)")
                result.skipped += 1
                allowance -= 1
                continue
            kind, parts = imap.fetch(msg_id, "(BODY.PEEK[])")  # PEEK: don't mark it read yet
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None) if kind == "OK" else None
            if raw is None:
                continue
            message = message_from_bytes(raw, policy=policy.default)
            already = len(result.created_ids)
            try:
                handled = _process(db, message, recruiter, result)
            except Exception:
                logger.exception("Could not process one email; leaving it unread")
                db.rollback()
                result.retry_later += 1
                continue
            allowance -= 1
            if handled:
                imap.store(msg_id, "+FLAGS", "\\Seen")
            # Alert straight away, so a dropped connection later on doesn't lose it.
            for application_id in result.created_ids[already:]:
                try:
                    notify_new_application(application_id)
                except Exception:
                    logger.exception("Could not send a new-applicant alert")
    except (imaplib.IMAP4.error, OSError) as exc:
        # Never log the exception text: it can echo the login line.
        logger.warning("Mailbox check failed: %s", type(exc).__name__)
        result.error = "Couldn't read the mailbox. Check the Gmail address and app password, and that IMAP is on."
    finally:
        if imap is not None:
            try:
                imap.logout()
            except Exception:
                pass
        db.close()
        _poll_lock.release()
        state["last_sync"] = datetime.now(timezone.utc)
        state["last_result"] = {"created": result.created, "skipped": result.skipped, "duplicates": result.duplicates, "updated": result.updated}
        state["last_error"] = result.error
    return result


# ------------------------------------------------------------- background loop

_stop = threading.Event()


def _loop() -> None:
    _stop.wait(5)  # let the app finish starting
    while not _stop.is_set():
        try:
            poll_mailbox()
        except Exception:
            logger.exception("Mailbox check crashed")
        _stop.wait(settings.INBOX_POLL_SECONDS)


def start_worker() -> bool:
    if not mailbox_configured():
        return False
    if not settings.INBOX_RECRUITER_EMAIL:
        logger.error("Set INBOX_RECRUITER_EMAIL: without it, a second recruiter account stops the mailbox check")
    if settings.INBOX_POLL_SECONDS <= 0:
        return False
    _stop.clear()
    threading.Thread(target=_loop, name="inbox-poller", daemon=True).start()
    logger.info("Watching the hiring mailbox every %ss", settings.INBOX_POLL_SECONDS)
    return True


def stop_worker() -> None:
    _stop.set()
