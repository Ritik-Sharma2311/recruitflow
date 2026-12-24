import pytest
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.application import ApplicationStageHistory

from .conftest import (
    DOCX_TYPE, PDF_BYTES, apply, applicant, applicants_of, auth_header, make_zip, upload_dir_files,
)


def test_applicant_applies_with_pdf(client, recruiter, candidate, job, fake_clamd):
    res = apply(client, candidate, job["id"])
    assert res.status_code == 201, res.text
    body = res.json()
    assert "cv_file_path" not in body  # internal path never leaks
    assert set(body) == {"id", "job_title", "message"}  # the public gets a receipt, not the record
    assert len(upload_dir_files()) == 1
    assert fake_clamd.scanned == [PDF_BYTES]  # every upload is virus-scanned

    stages = client.get(f"/api/applications/job/{job['id']}/stages", headers=recruiter).json()
    [stored] = applicants_of(client, recruiter, job["id"])
    assert stored["current_stage_id"] == stages[0]["id"]  # starts at "Applied"
    assert stored["source"] == "website"


def test_applying_needs_no_login(client, job, candidate):
    assert apply(client, candidate, job["id"]).status_code == 201  # no Authorization header anywhere


def test_applicant_applies_with_real_docx(client, candidate, job):
    docx = make_zip(["[Content_Types].xml", "word/document.xml"])
    res = apply(client, candidate, job["id"], docx, DOCX_TYPE, "cv.docx")
    assert res.status_code == 201, res.text


def test_cannot_apply_twice_with_the_same_email(client, candidate, job):
    assert apply(client, candidate, job["id"]).status_code == 201
    assert apply(client, candidate, job["id"]).status_code == 400
    assert apply(client, applicant("CAND@example.com"), job["id"]).status_code == 400  # case doesn't matter


@pytest.mark.parametrize(
    "content, content_type, filename",
    [
        (b"MZ\x90\x00fake-exe", "application/pdf", "resume.pdf"),  # exe renamed to .pdf
        (make_zip(["evil.exe"]), DOCX_TYPE, "resume.docx"),  # plain zip posing as docx
        (b"PK\x03\x04not-a-zip", DOCX_TYPE, "resume.docx"),  # broken zip
        (b"hello", "text/plain", "resume.txt"),  # type not allowed
        (b"", "application/pdf", "resume.pdf"),  # empty
    ],
)
def test_unsafe_or_invalid_files_are_rejected(client, candidate, job, content, content_type, filename):
    res = apply(client, candidate, job["id"], content, content_type, filename)
    assert res.status_code == 400
    assert upload_dir_files() == []


def test_oversized_cv_is_rejected(client, candidate, job):
    big = PDF_BYTES + b"0" * (5 * 1024 * 1024)
    res = apply(client, candidate, job["id"], big)
    assert res.status_code == 400
    assert "limit" in res.json()["detail"]


def test_infected_file_is_rejected(client, recruiter, candidate, job, fake_clamd):
    fake_clamd.reply = {"stream": ("FOUND", "Eicar-Test-Signature")}
    res = apply(client, candidate, job["id"])
    assert res.status_code == 400
    assert "malware" in res.json()["detail"]
    assert upload_dir_files() == []
    assert applicants_of(client, recruiter, job["id"]) == []


def test_scan_error_is_rejected(client, candidate, job, fake_clamd):
    fake_clamd.reply = {"stream": ("ERROR", "INSTREAM size limit exceeded")}
    assert apply(client, candidate, job["id"]).status_code == 400
    assert upload_dir_files() == []


def test_unreachable_scanner_is_rejected(client, candidate, job, fake_clamd):
    fake_clamd.error = ConnectionRefusedError("clamd down")
    res = apply(client, candidate, job["id"])
    assert res.status_code == 503
    assert "unreachable" in res.json()["detail"]
    assert upload_dir_files() == []


def test_cv_file_removed_if_saving_application_fails(client, candidate, job, monkeypatch):
    def broken_commit(self):
        raise RuntimeError("database went away")

    monkeypatch.setattr(Session, "commit", broken_commit)
    with pytest.raises(RuntimeError):
        apply(client, candidate, job["id"])
    assert upload_dir_files() == []


def test_cv_download_permissions(client, recruiter, candidate, job):
    app_id = apply(client, candidate, job["id"]).json()["id"]

    res = client.get(f"/api/applications/{app_id}/cv", headers=recruiter)
    assert res.status_code == 200
    assert res.content == PDF_BYTES
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["content-disposition"].startswith("attachment")
    assert 'filename="cv.pdf"' in res.headers["content-disposition"]

    other_recruiter = auth_header(client, "rec2@example.com", "recruiter")
    assert client.get(f"/api/applications/{app_id}/cv", headers=other_recruiter).status_code == 403
    assert client.get(f"/api/applications/{app_id}/cv").status_code == 401  # applicants have no login


def test_recruiter_sees_applicants_only_for_own_jobs(client, recruiter, candidate, job):
    apply(client, candidate, job["id"])
    assert len(applicants_of(client, recruiter, job["id"])) == 1
    other = auth_header(client, "rec2@example.com", "recruiter")
    assert client.get(f"/api/applications/job/{job['id']}", headers=other).status_code == 404
    assert client.get("/api/inbox", headers=other).json() == []


def test_move_stage_records_history_and_updates_funnel(client, recruiter, candidate, job):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    stages = client.get(f"/api/applications/job/{job['id']}/stages", headers=recruiter).json()
    interview = next(s for s in stages if s["name"] == "Interview")

    res = client.patch(f"/api/applications/{app_id}/stage", json={"stage_id": interview["id"]}, headers=recruiter)
    assert res.status_code == 200
    assert res.json()["current_stage_id"] == interview["id"]

    db = SessionLocal()
    try:
        history = db.query(ApplicationStageHistory).all()
    finally:
        db.close()
    assert len(history) == 2  # Applied on submit, then Interview

    funnel = client.get(f"/api/analytics/jobs/{job['id']}/funnel", headers=recruiter).json()["funnel"]
    counts = {row["stage"]: row["count"] for row in funnel}
    assert counts["Interview"] == 1
    assert counts["Applied"] == 0

    overview = client.get("/api/analytics/overview", headers=recruiter).json()
    assert overview == {"total_jobs": 1, "total_applications": 1}


def test_other_recruiter_cannot_move_stage(client, recruiter, candidate, job):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    stage_id = client.get(f"/api/applications/job/{job['id']}/stages", headers=recruiter).json()[1]["id"]
    other = auth_header(client, "rec2@example.com", "recruiter")
    res = client.patch(f"/api/applications/{app_id}/stage", json={"stage_id": stage_id}, headers=other)
    assert res.status_code == 403


def test_application_responses_include_readable_names(client, recruiter, candidate, job):
    apply(client, candidate, job["id"])
    row = applicants_of(client, recruiter, job["id"])[0]
    assert row["candidate_name"] == "cand"
    assert row["candidate_email"] == "cand@example.com"
    assert row["current_stage_name"] == "Applied"
    assert row["job_title"] == "Backend Engineer"


def test_an_applicant_can_be_deleted_with_their_cv(client, recruiter, candidate, job):
    from .conftest import auth_header

    application_id = apply(client, candidate, job["id"]).json()["id"]
    other = auth_header(client, "other@example.com", "recruiter")
    assert client.delete(f"/api/applications/{application_id}", headers=other).status_code == 403
    assert client.delete(f"/api/applications/{application_id}", headers=recruiter).status_code == 204
    assert applicants_of(client, recruiter, job["id"]) == [] and upload_dir_files() == []
