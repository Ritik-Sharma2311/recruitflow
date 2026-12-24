"""Outgoing email through the hiring Gmail account (used for "new applicant" alerts)."""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("mailer")


def mailbox_configured() -> bool:
    return bool(settings.GMAIL_ADDRESS and settings.GMAIL_APP_PASSWORD)


def _smtp_ssl(host: str, port: int = 465):
    """Every SMTP connection goes through here (tests swap it for a fake)."""
    return smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=20)


def send_mail(to: str, subject: str, body: str) -> bool:
    """Send a plain-text email. Returns False (and logs why) instead of raising: an alert must never break an apply."""
    if not mailbox_configured():
        return False
    try:
        message = EmailMessage()
        message["From"] = settings.GMAIL_ADDRESS
        message["To"] = to
        message["Subject"] = " ".join(subject.split())  # a newline would be refused as a header
        message.set_content(body)
        with _smtp_ssl(settings.SMTP_HOST) as smtp:
            smtp.login(settings.GMAIL_ADDRESS, settings.GMAIL_APP_PASSWORD)
            smtp.send_message(message)
    except (smtplib.SMTPException, OSError, ValueError) as exc:
        logger.warning("Could not send email to the recruiter: %s", type(exc).__name__)
        return False
    return True


def notify_new_application(application_id) -> None:
    """Background task: tell the owning recruiter a new applicant arrived."""
    if not (settings.NOTIFY_ON_NEW_APPLICATION and mailbox_configured()):
        return
    from app.db.session import SessionLocal
    from app.models.application import Application
    from app.models.user import User

    db = SessionLocal()
    try:
        application = db.get(Application, application_id)
        recruiter = db.get(User, application.recruiter_id) if application and application.recruiter_id else None
        if not recruiter:
            return
        where = application.job_title or "your hiring inbox"
        send_mail(
            recruiter.email,
            f"New applicant: {application.applicant_name} ({where})",
            "\n".join([
                f"{application.applicant_name} just applied via {application.source.replace('_', ' ')}.",
                f"Role: {where}",
                f"Email: {application.applicant_email or 'not given'}",
                f"Phone: {application.applicant_phone or 'not given'}",
                f"LinkedIn: {application.linkedin_url or 'not given'}",
                f"CV: {'attached' if application.has_cv else 'none supplied'}",
                "",
                f"Open RecruitFlow: {settings.PUBLIC_APP_URL.rstrip('/')}/recruiter/inbox",
            ]),
        )
    finally:
        db.close()
