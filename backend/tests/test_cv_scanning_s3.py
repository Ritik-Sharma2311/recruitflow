"""
CV storage and scanning in s3 mode (AWS GuardDuty Malware Protection).

GuardDuty tags each scanned object with GuardDutyMalwareScanStatus. These
tests use a fake bucket and set that tag by hand to play out the scanner's
answers. The rule under test: only an explicit clean result is ever served.
"""
import uuid

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.migrations import add_missing_columns
from app.db.session import SessionLocal
from app.models.application import Application
from app.services.cv_storage import ScanStatus, status_from_guardduty_tag

from .conftest import PDF_BYTES, apply, auth_header, upload_dir_files


def stored_status(app_id):
    db = SessionLocal()
    try:
        return db.query(Application).filter(Application.id == uuid.UUID(app_id)).one().cv_scan_status
    finally:
        db.close()


def download(client, headers, app_id):
    return client.get(f"/api/applications/{app_id}/cv", headers=headers)


def test_upload_goes_to_s3_as_pending(client, candidate, job, s3_mode):
    res = apply(client, candidate, job["id"])
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["cv_scan_status"] == "pending"
    assert "cv_file_path" not in body

    assert upload_dir_files() == []  # nothing is written to local disk
    [call] = s3_mode.put_calls
    assert call["Bucket"] == "test-bucket"
    assert call["Key"].startswith("cvs/") and call["Key"].endswith(".pdf")
    assert call["Body"] == PDF_BYTES
    assert call["ContentType"] == "application/pdf"
    assert call["ServerSideEncryption"] == "AES256"


def test_unscanned_cv_cannot_be_downloaded(client, recruiter, candidate, job, s3_mode):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    for who in (recruiter, candidate):
        res = download(client, who, app_id)
        assert res.status_code == 409
        assert "being scanned" in res.json()["detail"]


def test_clean_cv_can_be_downloaded(client, recruiter, candidate, job, s3_mode):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    s3_mode.set_scan_result("NO_THREATS_FOUND")

    res = download(client, recruiter, app_id)
    assert res.status_code == 200
    assert res.content == PDF_BYTES
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["content-disposition"] == 'attachment; filename="cv.pdf"'
    assert download(client, candidate, app_id).status_code == 200
    assert stored_status(app_id) == "clean"


def test_lists_show_the_scan_result(client, recruiter, candidate, job, s3_mode):
    apply(client, candidate, job["id"])
    assert client.get("/api/applications/me", headers=candidate).json()[0]["cv_scan_status"] == "pending"

    s3_mode.set_scan_result("NO_THREATS_FOUND")
    mine = client.get("/api/applications/me", headers=candidate).json()
    assert mine[0]["cv_scan_status"] == "clean"
    theirs = client.get(f"/api/applications/job/{job['id']}", headers=recruiter).json()
    assert theirs[0]["cv_scan_status"] == "clean"


def test_infected_cv_is_blocked_and_deleted(client, recruiter, candidate, job, s3_mode):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    s3_mode.set_scan_result("THREATS_FOUND")

    res = download(client, recruiter, app_id)
    assert res.status_code == 403
    assert "malware" in res.json()["detail"]
    assert stored_status(app_id) == "infected"
    assert s3_mode.objects == {}  # removed from the bucket
    assert download(client, candidate, app_id).status_code == 403


@pytest.mark.parametrize("tag", ["UNSUPPORTED", "ACCESS_DENIED", "FAILED", "SOMETHING_NEW"])
def test_any_other_scan_result_is_never_treated_as_clean(client, recruiter, candidate, job, s3_mode, tag):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    s3_mode.set_scan_result(tag)

    res = download(client, recruiter, app_id)
    assert res.status_code == 409
    assert "could not be scanned" in res.json()["detail"]
    assert stored_status(app_id) == "failed"


def test_cv_that_is_never_scanned_eventually_fails(client, recruiter, candidate, job, s3_mode, monkeypatch):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    assert download(client, recruiter, app_id).status_code == 409
    assert stored_status(app_id) == "pending"

    monkeypatch.setattr(settings, "CV_SCAN_TIMEOUT_MINUTES", 0)  # as if 15 minutes had passed
    res = download(client, recruiter, app_id)
    assert res.status_code == 409
    assert stored_status(app_id) == "failed"


def test_scanner_outage_keeps_the_cv_pending_not_clean(client, recruiter, candidate, job, s3_mode):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    s3_mode.fail_tagging = ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "GetObjectTagging")

    assert download(client, recruiter, app_id).status_code == 409
    assert stored_status(app_id) == "pending"


def test_result_is_picked_up_in_the_background(client, candidate, job, s3_mode):
    s3_mode.auto_scan_result = "NO_THREATS_FOUND"  # GuardDuty answers instantly
    app_id = apply(client, candidate, job["id"]).json()["id"]
    assert stored_status(app_id) == "clean"  # saved by the background check


def test_only_the_owners_can_download(client, recruiter, candidate, job, s3_mode):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    s3_mode.set_scan_result("NO_THREATS_FOUND")
    other_recruiter = auth_header(client, "rec2@example.com", "recruiter")
    other_candidate = auth_header(client, "cand2@example.com", "candidate")
    assert download(client, other_recruiter, app_id).status_code == 403
    assert download(client, other_candidate, app_id).status_code == 403


def test_bad_files_never_reach_s3(client, candidate, job, s3_mode):
    res = apply(client, candidate, job["id"], b"MZ\x90\x00fake-exe", "application/pdf", "resume.pdf")
    assert res.status_code == 400
    assert s3_mode.put_calls == []


def test_upload_refused_when_s3_is_unreachable(client, recruiter, candidate, job, s3_mode):
    s3_mode.fail_put = EndpointConnectionError(endpoint_url="https://s3.example.com")
    res = apply(client, candidate, job["id"])
    assert res.status_code == 503
    assert "unreachable" in res.json()["detail"]
    assert client.get(f"/api/applications/job/{job['id']}", headers=recruiter).json() == []


def test_upload_refused_when_bucket_is_not_configured(client, candidate, job, s3_mode, monkeypatch):
    monkeypatch.setattr(settings, "S3_BUCKET", "")
    res = apply(client, candidate, job["id"])
    assert res.status_code == 503
    assert "isn't configured" in res.json()["detail"]


def test_unknown_scan_mode_is_refused(client, candidate, job, monkeypatch):
    monkeypatch.setattr(settings, "CV_SCAN_MODE", "nonsense")
    assert apply(client, candidate, job["id"]).status_code == 503


def test_object_removed_from_s3_if_saving_application_fails(client, candidate, job, s3_mode, monkeypatch):
    def broken_commit(self):
        raise RuntimeError("database went away")

    monkeypatch.setattr(Session, "commit", broken_commit)
    with pytest.raises(RuntimeError):
        apply(client, candidate, job["id"])
    assert s3_mode.objects == {}


def test_cv_missing_from_s3_returns_404(client, recruiter, candidate, job, s3_mode):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    s3_mode.set_scan_result("NO_THREATS_FOUND")
    assert download(client, recruiter, app_id).status_code == 200  # now recorded as clean
    s3_mode.objects.clear()  # then the object disappears from the bucket
    assert download(client, recruiter, app_id).status_code == 404


def test_unscanned_cv_that_vanishes_is_marked_failed(client, recruiter, candidate, job, s3_mode):
    app_id = apply(client, candidate, job["id"]).json()["id"]
    s3_mode.objects.clear()
    assert download(client, recruiter, app_id).status_code == 409
    assert stored_status(app_id) == "failed"


def test_cv_stored_locally_stays_downloadable_after_switching_to_s3(client, recruiter, candidate, job, monkeypatch, fake_s3):
    # Uploaded while ClamAV mode was on...
    app_id = apply(client, candidate, job["id"]).json()["id"]
    # ...then the deployment moves to s3 mode.
    from app.services import cv_storage

    monkeypatch.setattr(settings, "CV_SCAN_MODE", "s3")
    monkeypatch.setattr(settings, "S3_BUCKET", "test-bucket")
    monkeypatch.setattr(cv_storage, "_s3_client", lambda: fake_s3)
    res = download(client, recruiter, app_id)
    assert res.status_code == 200
    assert res.content == PDF_BYTES


@pytest.mark.parametrize(
    "tag, expected",
    [
        (None, ScanStatus.PENDING),
        ("NO_THREATS_FOUND", ScanStatus.CLEAN),
        ("THREATS_FOUND", ScanStatus.INFECTED),
        ("UNSUPPORTED", ScanStatus.FAILED),
        ("ACCESS_DENIED", ScanStatus.FAILED),
        ("FAILED", ScanStatus.FAILED),
        ("no_threats_found", ScanStatus.FAILED),  # exact match only
        ("", ScanStatus.FAILED),
    ],
)
def test_guardduty_tag_mapping(tag, expected):
    assert status_from_guardduty_tag(tag) == expected


def test_old_database_gets_the_new_columns():
    from sqlalchemy import create_engine, inspect, text

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE applications (id INTEGER PRIMARY KEY, cv_file_path VARCHAR NOT NULL)"))
        conn.execute(text("INSERT INTO applications (id, cv_file_path) VALUES (1, 'uploads/cvs/old.pdf')"))

    added = add_missing_columns(engine)
    assert sorted(added) == ["applications.cv_scan_status", "applications.cv_storage"]
    assert add_missing_columns(engine) == []  # safe to run again

    with engine.connect() as conn:
        row = conn.execute(text("SELECT cv_storage, cv_scan_status FROM applications")).one()
    assert row == ("local", "clean")  # old CVs were scanned before they were saved
    assert {"cv_storage", "cv_scan_status"} <= {c["name"] for c in inspect(engine).get_columns("applications")}
