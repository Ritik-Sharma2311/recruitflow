"""
The hiring mailbox: emails become leads in the recruiter's inbox.

Gmail is replaced by a fake IMAP server holding hand-made emails.
"""
from email.message import EmailMessage

import pytest

from app.core.config import settings
from app.services import gmail_inbox, mailer

from .conftest import DOCX_TYPE, PDF_BYTES, apply, applicants_of, auth_header, make_zip, upload_dir_files


def make_mail(sender="Dev Patel <dev@example.com>", subject="Application for Backend Engineer", body="Hi, I'd like to apply.\nCall +91 91234 56789\nhttps://www.linkedin.com/in/dev-patel",
              attachment=None, message_id="<m1@example.com>", headers=None):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"], msg["Message-ID"] = sender, settings.GMAIL_ADDRESS, subject, message_id
    for k, v in (headers or {}).items():
        msg[k] = v
    msg.set_content(body)
    if attachment:
        content, mime, name = attachment
        maintype, subtype = mime.split("/")
        msg.add_attachment(content, maintype=maintype, subtype=subtype, filename=name)
    return msg.as_bytes()


class FakeImap:
    """Stands in for imaplib.IMAP4_SSL over a list of raw messages."""

    inbox: list = []
    seen: set = set()
    login_error = None
    instances = []

    def __init__(self, host=None, timeout=None):
        FakeImap.instances.append(self)
        self.logged_in = False

    def login(self, user, password):
        if FakeImap.login_error:
            raise FakeImap.login_error
        self.logged_in = True

    def select(self, folder):
        return "OK", [b"1"]

    def search(self, charset, criterion):
        ids = [str(i + 1).encode() for i in range(len(FakeImap.inbox)) if i not in FakeImap.seen]
        return "OK", [b" ".join(ids)]

    def fetch(self, msg_id, what):
        return "OK", [(b"1 (BODY[] {n}", FakeImap.inbox[int(msg_id) - 1]), b")"]

    def store(self, msg_id, op, flag):
        FakeImap.seen.add(int(msg_id) - 1)
        return "OK", []

    def logout(self):
        return "BYE", []


@pytest.fixture
def mailbox(monkeypatch):
    import imaplib

    FakeImap.inbox, FakeImap.seen, FakeImap.login_error, FakeImap.instances = [], set(), None, []
    monkeypatch.setattr(settings, "GMAIL_ADDRESS", "hiring@example.com")
    monkeypatch.setattr(settings, "GMAIL_APP_PASSWORD", "app-password-123")
    monkeypatch.setattr(gmail_inbox, "_imap_ssl", lambda host: FakeImap(host))
    monkeypatch.setattr(settings, "NOTIFY_ON_NEW_APPLICATION", False)
    monkeypatch.setattr(gmail_inbox, "state", {"last_sync": None, "last_result": None, "last_error": None})
    FakeImap.imaplib_error = imaplib.IMAP4.error
    return FakeImap


def sync(client, recruiter):
    return client.post("/api/inbox/sync", headers=recruiter)


def test_email_with_cv_becomes_a_lead_on_the_matching_job(client, recruiter, job, mailbox):
    mailbox.inbox = [make_mail(attachment=(PDF_BYTES, "application/pdf", "dev-cv.pdf"))]
    res = sync(client, recruiter)
    assert res.status_code == 200, res.text
    assert res.json()["created"] == 1

    [lead] = client.get("/api/inbox", headers=recruiter).json()
    assert lead["source"] == "email"
    assert lead["candidate_name"] == "Dev Patel"
    assert lead["candidate_email"] == "dev@example.com"
    assert lead["applicant_phone"] == "+91 91234 56789"
    assert lead["linkedin_url"] == "https://www.linkedin.com/in/dev-patel"
    assert lead["job_id"] == job["id"]  # the subject named the job
    assert lead["current_stage_name"] == "Applied"
    assert lead["has_cv"] and lead["cv_scan_status"] == "clean"
    assert "I'd like to apply" in lead["cover_note"]
    assert len(upload_dir_files()) == 1

    cv = client.get(f"/api/applications/{lead['id']}/cv", headers=recruiter)
    assert cv.status_code == 200 and cv.content == PDF_BYTES
    assert mailbox.seen == {0}  # marked read once handled


def test_email_without_cv_is_still_a_lead(client, recruiter, job, mailbox):
    mailbox.inbox = [make_mail(subject="Interested", body="Please send me details.")]
    sync(client, recruiter)
    [lead] = client.get("/api/inbox", headers=recruiter).json()
    assert lead["has_cv"] is False and lead["cv_scan_status"] == "none"
    assert lead["candidate_email"] == "dev@example.com"


def test_email_that_names_no_job_waits_unassigned_until_filed(client, recruiter, job, mailbox):
    mailbox.inbox = [make_mail(subject="Hello", body="I am interested in working with you.")]
    sync(client, recruiter)
    [lead] = client.get("/api/inbox", params={"unassigned": "true"}, headers=recruiter).json()
    assert lead["job_id"] is None and lead["job_title"] is None

    # It can't be moved through a pipeline it isn't in...
    stage = client.get(f"/api/applications/job/{job['id']}/stages", headers=recruiter).json()[1]["id"]
    assert client.patch(f"/api/applications/{lead['id']}/stage", json={"stage_id": stage}, headers=recruiter).status_code == 409
    # ...but can be filed under a job.
    res = client.patch(f"/api/applications/{lead['id']}/assign", json={"job_id": job["id"]}, headers=recruiter)
    assert res.status_code == 200
    assert res.json()["job_id"] == job["id"] and res.json()["current_stage_name"] == "Applied"
    assert client.patch(f"/api/applications/{lead['id']}/assign", json={"job_id": job["id"]}, headers=recruiter).status_code == 409


def test_cannot_file_a_lead_under_someone_elses_job(client, recruiter, job, mailbox):
    mailbox.inbox = [make_mail(subject="Hello")]
    sync(client, recruiter)
    lead = client.get("/api/inbox", headers=recruiter).json()[0]
    other = auth_header(client, "rec2@example.com", "recruiter")
    assert client.patch(f"/api/applications/{lead['id']}/assign", json={"job_id": job["id"]}, headers=other).status_code == 403


def test_same_email_is_never_imported_twice(client, recruiter, job, mailbox):
    mailbox.inbox = [make_mail()]
    assert sync(client, recruiter).json()["created"] == 1
    mailbox.seen.clear()  # as if it were unread again
    res = sync(client, recruiter).json()
    assert res["created"] == 0 and res["duplicates"] == 1
    assert len(client.get("/api/inbox", headers=recruiter).json()) == 1


def test_person_who_applied_on_the_site_is_not_duplicated_by_their_email(client, recruiter, job, mailbox):
    from .conftest import apply, applicant

    apply(client, applicant("dev@example.com"), job["id"], content=None)
    mailbox.inbox = [make_mail()]
    assert sync(client, recruiter).json()["duplicates"] == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"sender": "newsletter@example.com", "headers": {"List-Unsubscribe": "<mailto:x@example.com>"}},
        {"sender": "noreply@example.com"},
        {"sender": "someone@example.com", "headers": {"Auto-Submitted": "auto-replied"}},
        {"sender": "hiring@example.com"},  # our own mail
        {"sender": "x@example.com", "headers": {"Precedence": "bulk"}},
    ],
)
def test_automated_mail_is_ignored(client, recruiter, job, mailbox, kwargs):
    mailbox.inbox = [make_mail(**kwargs)]
    res = sync(client, recruiter).json()
    assert res["created"] == 0 and res["skipped"] == 1
    assert client.get("/api/inbox", headers=recruiter).json() == []


def test_infected_attachment_keeps_the_lead_but_blocks_the_file(client, recruiter, job, mailbox, fake_clamd):
    fake_clamd.reply = {"stream": ("FOUND", "Eicar-Test-Signature")}
    mailbox.inbox = [make_mail(attachment=(PDF_BYTES, "application/pdf", "cv.pdf"))]
    sync(client, recruiter)
    [lead] = client.get("/api/inbox", headers=recruiter).json()
    assert lead["cv_scan_status"] == "infected" and lead["has_cv"] is False
    assert "malware" in lead["recruiter_notes"]
    assert upload_dir_files() == []
    assert client.get(f"/api/applications/{lead['id']}/cv", headers=recruiter).status_code == 404


def test_spoofed_attachment_is_rejected(client, recruiter, job, mailbox):
    mailbox.inbox = [make_mail(attachment=(b"MZ\x90\x00fake", "application/pdf", "cv.pdf"))]
    sync(client, recruiter)
    [lead] = client.get("/api/inbox", headers=recruiter).json()
    assert lead["cv_scan_status"] == "failed" and lead["has_cv"] is False
    assert upload_dir_files() == []


def test_real_docx_attachment_is_accepted(client, recruiter, job, mailbox):
    docx = make_zip(["[Content_Types].xml", "word/document.xml"])
    mailbox.inbox = [make_mail(attachment=(docx, DOCX_TYPE, "cv.docx"))]
    sync(client, recruiter)
    assert client.get("/api/inbox", headers=recruiter).json()[0]["cv_scan_status"] == "clean"


def test_scanner_down_leaves_the_email_unread_for_a_retry(client, recruiter, job, mailbox, fake_clamd):
    fake_clamd.error = ConnectionRefusedError("down")
    mailbox.inbox = [make_mail(attachment=(PDF_BYTES, "application/pdf", "cv.pdf"))]
    res = sync(client, recruiter).json()
    assert res["created"] == 0 and res["retry_later"] == 1
    assert mailbox.seen == set()  # still unread
    assert client.get("/api/inbox", headers=recruiter).json() == []

    fake_clamd.error = None
    assert sync(client, recruiter).json()["created"] == 1  # picked up on the next check


def test_sync_without_a_mailbox_explains_itself(client, recruiter):
    res = sync(client, recruiter)
    assert res.status_code == 409
    assert "GMAIL_ADDRESS" in res.json()["detail"]
    assert client.get("/api/inbox/status", headers=recruiter).json()["mailbox_configured"] is False


def test_bad_gmail_login_is_reported_without_leaking_the_password(client, recruiter, mailbox):
    import imaplib

    mailbox.login_error = imaplib.IMAP4.error("AUTHENTICATIONFAILED app-password-123")
    res = sync(client, recruiter)
    assert res.status_code == 502
    assert "app-password-123" not in res.text
    status = client.get("/api/inbox/status", headers=recruiter).json()
    assert status["last_error"] and "app-password-123" not in str(status)


def test_ambiguous_owner_is_not_guessed(client, recruiter, mailbox):
    auth_header(client, "rec2@example.com", "recruiter")  # two recruiters now
    res = sync(client, recruiter)
    assert res.status_code == 502 and "INBOX_RECRUITER_EMAIL" in res.json()["detail"]


def test_owner_can_be_named(client, recruiter, mailbox, monkeypatch):
    auth_header(client, "rec2@example.com", "recruiter")
    monkeypatch.setattr(settings, "INBOX_RECRUITER_EMAIL", "rec@example.com")
    mailbox.inbox = [make_mail(subject="Hello")]
    assert sync(client, recruiter).json()["created"] == 1


def test_job_match_needs_exactly_one_title(client, recruiter, job, mailbox):
    client.post("/api/jobs", json={"title": "Frontend Engineer", "description": "UI"}, headers=recruiter)
    mailbox.inbox = [make_mail(subject="Backend Engineer or Frontend Engineer?")]
    sync(client, recruiter)
    assert client.get("/api/inbox", headers=recruiter).json()[0]["job_id"] is None


def test_inbox_lists_every_source_and_filters(client, recruiter, job, candidate, mailbox):
    from .conftest import apply

    apply(client, candidate, job["id"])
    mailbox.inbox = [make_mail(subject="Hello")]
    sync(client, recruiter)
    everyone = client.get("/api/inbox", headers=recruiter).json()
    assert sorted(a["source"] for a in everyone) == ["email", "website"]
    assert [a["source"] for a in client.get("/api/inbox", params={"source": "email"}, headers=recruiter).json()] == ["email"]
    assert client.get("/api/inbox", params={"source": "fax"}, headers=recruiter).status_code == 400
    assert client.get("/api/inbox").status_code == 401


def test_new_applicant_alert_email(client, recruiter, job, candidate, monkeypatch):
    sent = []

    class FakeSmtp:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, user, password): sent.append(("login", user))
        def send_message(self, message): sent.append(("mail", message["To"], message["Subject"], message.get_content()))

    monkeypatch.setattr(settings, "GMAIL_ADDRESS", "hiring@example.com")
    monkeypatch.setattr(settings, "GMAIL_APP_PASSWORD", "pw")
    monkeypatch.setattr(settings, "NOTIFY_ON_NEW_APPLICATION", True)
    monkeypatch.setattr(mailer, "_smtp_ssl", lambda host: FakeSmtp())
    from .conftest import apply

    apply(client, candidate, job["id"])
    mails = [m for m in sent if m[0] == "mail"]
    assert len(mails) == 1
    assert mails[0][1] == "rec@example.com"
    assert "cand" in mails[0][2] and "Backend Engineer" in mails[0][2]


def test_failed_alert_never_breaks_applying(client, job, candidate, monkeypatch):
    import smtplib

    class BrokenSmtp:
        def __enter__(self): raise smtplib.SMTPException("down")
        def __exit__(self, *a): return False

    monkeypatch.setattr(settings, "GMAIL_ADDRESS", "hiring@example.com")
    monkeypatch.setattr(settings, "GMAIL_APP_PASSWORD", "pw")
    monkeypatch.setattr(mailer, "_smtp_ssl", lambda host: BrokenSmtp())
    from .conftest import apply

    assert apply(client, candidate, job["id"]).status_code == 201


def test_emailed_cv_is_attached_to_the_existing_application(client, recruiter, job, mailbox):
    apply(client, {"full_name": "Dev Patel", "email": "dev@example.com"}, job["id"], content=None)
    mailbox.inbox = [make_mail(attachment=(PDF_BYTES, "application/pdf", "cv.pdf"))]
    res = sync(client, recruiter).json()
    assert res["created"] == 0 and res["updated"] == 1
    [row] = applicants_of(client, recruiter, job["id"])
    assert row["has_cv"] and row["cv_scan_status"] == "clean" and row["source"] == "website"


def test_a_late_emailed_cv_is_pending_not_failed(client, recruiter, job, mailbox, s3_mode):
    from datetime import datetime, timedelta, timezone

    from app.db.session import SessionLocal
    from app.models.application import Application

    apply(client, {"full_name": "Dev Patel", "email": "dev@example.com"}, job["id"], content=None)
    db = SessionLocal()
    db.query(Application).update({"created_at": datetime.now(timezone.utc) - timedelta(hours=2)})
    db.commit()
    db.close()
    mailbox.inbox = [make_mail(attachment=(PDF_BYTES, "application/pdf", "cv.pdf"))]
    sync(client, recruiter)
    [row] = applicants_of(client, recruiter, job["id"])
    assert row["cv_scan_status"] == "pending"


def test_only_the_mailbox_owner_sees_and_syncs_it(client, recruiter, mailbox, monkeypatch):
    other = auth_header(client, "rec2@example.com", "recruiter")
    monkeypatch.setattr(settings, "INBOX_RECRUITER_EMAIL", "REC@example.com")
    status = client.get("/api/inbox/status", headers=other).json()
    assert status["mailbox"] is None and status["mailbox_configured"] is False and status["owned_by_other"]
    assert sync(client, other).status_code == 403
    assert sync(client, recruiter).status_code == 200


def test_short_titles_match_whole_words_and_the_longer_title_wins(client, recruiter, mailbox):
    for title in ("HR", "Data Engineer", "Senior Data Engineer"):
        client.post("/api/jobs", json={"title": title, "description": "d"}, headers=recruiter)
    mailbox.inbox = [
        make_mail(sender="a@example.com", message_id="<a@x>", subject="Please read through my CV", body="x"),
        make_mail(sender="b@example.com", message_id="<b@x>", subject="Senior Data Engineer role", body="x"),
    ]
    sync(client, recruiter)
    by_email = {a["candidate_email"]: a["job_title"] for a in client.get("/api/inbox", headers=recruiter).json()}
    assert by_email == {"a@example.com": None, "b@example.com": "Senior Data Engineer"}


def test_failing_messages_do_not_block_newer_mail(client, recruiter, mailbox, monkeypatch):
    real = gmail_inbox._process

    def flaky(db, message, owner, result):
        if "bad" in str(message["Subject"]):
            raise RuntimeError("boom")
        return real(db, message, owner, result)

    monkeypatch.setattr(gmail_inbox, "_process", flaky)
    mailbox.inbox = [make_mail(subject="bad", message_id=f"<{i}@x>") for i in range(30)]
    mailbox.inbox.append(make_mail(subject="good", sender="new@example.com", message_id="<good@x>"))
    assert sync(client, recruiter).json()["created"] == 1


def test_old_mail_can_be_left_alone(client, recruiter, mailbox, monkeypatch):
    seen = []
    monkeypatch.setattr(mailbox, "search", lambda self, charset, *criteria: seen.append(criteria) or ("OK", [b""]))
    monkeypatch.setattr(settings, "INBOX_START_DATE", "2026-12-25")
    sync(client, recruiter)
    assert seen == [("UNSEEN", "SINCE", "25-Dec-2026")]
