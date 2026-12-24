"""The public apply form: no login, optional CV, every field checked."""
import pytest
import jwt

from app.api.public import sign_profile_token
from app.core.config import settings

from .conftest import PDF_BYTES, apply, applicant, applicants_of, upload_dir_files


def test_full_form_is_stored_in_one_place(client, recruiter, candidate, job):
    res = apply(
        client, candidate, job["id"],
        phone="+91 98765 43210",
        linkedin_url="linkedin.com/in/cand-demo/?utm=x",
        current_company="Acme",
        experience_years="4.5",
        location="Pune",
        notice_period="30 days",
    )
    assert res.status_code == 201, res.text
    [row] = applicants_of(client, recruiter, job["id"])
    assert row["candidate_name"] == "cand"
    assert row["applicant_phone"] == "+91 98765 43210"
    assert row["linkedin_url"] == "https://www.linkedin.com/in/cand-demo"  # tidied
    assert row["current_company"] == "Acme"
    assert row["experience_years"] == 4.5
    assert row["location"] == "Pune"
    assert row["notice_period"] == "30 days"
    assert row["source"] == "website"
    assert row["has_cv"] is True


def test_cv_is_optional(client, recruiter, candidate, job):
    res = apply(client, candidate, job["id"], content=None, linkedin_url="https://www.linkedin.com/in/cand-demo")
    assert res.status_code == 201, res.text
    [row] = applicants_of(client, recruiter, job["id"])
    assert row["has_cv"] is False
    assert row["cv_scan_status"] == "none"
    assert row["linkedin_url"]  # the fallback profile is still there
    assert upload_dir_files() == []
    # ...and there is nothing to download
    assert client.get(f"/api/applications/{row['id']}/cv", headers=recruiter).status_code == 404


@pytest.mark.parametrize(
    "fields",
    [
        {"email": "not-an-email"},
        {"email": ""},
        {"linkedin_url": "https://evil.example.com/in/someone"},
        {"linkedin_url": "https://www.linkedin.com.evil.com/in/x"},
        {"phone": "call me maybe"},
        {"phone": "123"},
        {"experience_years": "99"},
        {"experience_years": "-1"},
    ],
)
def test_bad_details_are_rejected(client, recruiter, job, fields):
    who = {"full_name": "Sam", "email": "sam@example.com"}
    who.update({k: v for k, v in fields.items() if k in ("email",)})
    extra = {k: v for k, v in fields.items() if k != "email"}
    res = apply(client, who, job["id"], content=None, **extra)
    assert res.status_code in (400, 422)
    assert applicants_of(client, recruiter, job["id"]) == []


def test_closed_or_missing_job_is_refused(client, recruiter, job, candidate):
    import uuid

    assert apply(client, candidate, str(uuid.uuid4())).status_code == 404
    from app.db.session import SessionLocal
    from app.models.job import Job, JobStatus

    db = SessionLocal()
    try:
        db.query(Job).update({Job.status: JobStatus.CLOSED})
        db.commit()
    finally:
        db.close()
    assert apply(client, candidate, job["id"]).status_code == 404


def test_honeypot_catches_bots_without_telling_them(client, recruiter, candidate, job):
    res = apply(client, candidate, job["id"], website="http://spam.example.com")
    assert res.status_code == 201  # looks like success
    assert applicants_of(client, recruiter, job["id"]) == []
    assert upload_dir_files() == []


def test_public_apply_is_rate_limited(client, job):
    from app.api.auth import limiter

    limiter.enabled = True
    statuses = [apply(client, applicant(f"p{i}@example.com"), job["id"], content=None).status_code for i in range(31)]
    assert statuses[:30] == [201] * 30
    assert statuses[30] == 429


def test_public_job_page_only_shows_open_jobs(client, job):
    assert client.get(f"/api/public/jobs/{job['id']}").json()["title"] == "Backend Engineer"


def test_no_sensitive_fields_in_the_receipt(client, candidate, job):
    body = apply(client, candidate, job["id"]).json()
    assert "cv_file_path" not in body and "recruiter_id" not in body and "applicant_email" not in body


# ------------------------------------------------------- Apply with LinkedIn


def test_linkedin_verified_name_and_email_win_over_the_form(client, recruiter, job):
    token = sign_profile_token("Real Name", "real@example.com")
    res = apply(client, {"full_name": "Typed Name", "email": "typed@example.com"}, job["id"],
                content=None, linkedin_token=token)
    assert res.status_code == 201
    [row] = applicants_of(client, recruiter, job["id"])
    assert row["candidate_name"] == "Real Name"
    assert row["candidate_email"] == "real@example.com"
    assert row["linkedin_verified"] is True


def test_forged_or_expired_linkedin_token_is_ignored(client, recruiter, job):
    forged = jwt.encode({"purpose": "linkedin_profile", "name": "Fake", "email": "fake@example.com"}, "wrong-key", algorithm="HS256")
    res = apply(client, {"full_name": "Typed", "email": "typed@example.com"}, job["id"], content=None, linkedin_token=forged)
    assert res.status_code == 201
    [row] = applicants_of(client, recruiter, job["id"])
    assert row["candidate_name"] == "Typed"
    assert row["linkedin_verified"] is False


def test_profile_endpoint_reads_back_the_token(client):
    token = sign_profile_token("Real Name", "real@example.com")
    assert client.get("/api/public/linkedin/profile", params={"token": token}).json() == {
        "name": "Real Name", "email": "real@example.com",
    }
    assert client.get("/api/public/linkedin/profile", params={"token": "junk"}).status_code == 400


def test_linkedin_start_needs_the_app_credentials(client, job, monkeypatch):
    res = client.get("/api/public/linkedin/start", params={"job_id": job["id"]})
    assert res.status_code == 409
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    url = client.get("/api/public/linkedin/start", params={"job_id": job["id"]}).json()["url"]
    assert "scope=openid+profile+email" in url
    assert "w_member_social" not in url  # signing in to apply never asks for posting rights


def test_linkedin_callback_for_apply_returns_to_the_form(client, job, monkeypatch):
    import httpx
    from urllib.parse import parse_qs, urlparse

    from app.services import linkedin

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    start = client.get("/api/public/linkedin/start", params={"job_id": job["id"]}).json()["url"]
    state = parse_qs(urlparse(start).query)["state"][0]

    def handler(request):
        if request.url.path.endswith("accessToken"):
            return httpx.Response(200, json={"access_token": "tok"})
        return httpx.Response(200, json={"sub": "1", "name": "Li Person", "email": "li@example.com", "email_verified": True})

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(linkedin, "http_client", lambda: httpx.Client(transport=transport))
    res = client.get("/api/linkedin/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert res.status_code == 302
    location = urlparse(res.headers["location"])
    assert location.path == f"/apply/{job['id']}"
    token = parse_qs(location.query)["li"][0]
    assert client.get("/api/public/linkedin/profile", params={"token": token}).json()["email"] == "li@example.com"
    assert "tok" not in res.headers["location"]  # LinkedIn's access token is never passed on


def test_linkedin_callback_cancel_returns_to_the_form(client, job, monkeypatch):
    from urllib.parse import parse_qs, urlparse

    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "cid")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret")
    start = client.get("/api/public/linkedin/start", params={"job_id": job["id"]}).json()["url"]
    state = parse_qs(urlparse(start).query)["state"][0]
    res = client.get("/api/linkedin/callback", params={"error": "user_cancelled_login", "state": state}, follow_redirects=False)
    assert res.status_code == 302
    assert f"/apply/{job['id']}" in res.headers["location"] and "linkedin=cancelled" in res.headers["location"]


def test_odd_characters_in_a_name_are_cleaned_and_the_alert_still_works(client, recruiter, job, monkeypatch):
    from app.core.config import settings
    from app.services import mailer

    sent = []

    class Smtp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def login(self, *a):
            pass

        def send_message(self, message):
            sent.append(message["Subject"])

    monkeypatch.setattr(settings, "GMAIL_ADDRESS", "hiring@example.com")
    monkeypatch.setattr(settings, "GMAIL_APP_PASSWORD", "x")
    monkeypatch.setattr(mailer, "_smtp_ssl", lambda *a: Smtp())
    who = {"full_name": "Asha\x00 \r\nRao", "email": "asha@example.com"}
    assert apply(client, who, job["id"], content=None).status_code == 201
    assert applicants_of(client, recruiter, job["id"])[0]["candidate_name"] == "Asha Rao"
    assert sent == ["New applicant: Asha Rao (Backend Engineer)"]
    assert mailer.send_mail("a@example.com", "two\nlines", "b") is True


def test_a_typed_email_is_never_marked_linkedin_verified(client, recruiter, job):
    from app.api.public import sign_profile_token

    who = {"full_name": "x", "email": "typed@example.com"}
    apply(client, who, job["id"], content=None, linkedin_token=sign_profile_token("Li Person", None))
    assert applicants_of(client, recruiter, job["id"])[0]["linkedin_verified"] is False
