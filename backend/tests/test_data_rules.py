"""Rules the database enforces, and not holding connections while waiting on other servers."""
from app.core.config import settings
from app.db.session import engine
from app.services import cv_storage, intake

from .conftest import applicants_of, apply, upload_dir_files


def test_the_database_refuses_a_second_application(client, recruiter, job, candidate, monkeypatch):
    assert apply(client, candidate, job["id"]).status_code == 201
    monkeypatch.setattr(intake, "find_application", lambda *a: None)  # as if both passed the check at once
    res = apply(client, candidate, job["id"])
    assert res.status_code == 400 and "already applied" in res.json()["detail"]
    assert len(applicants_of(client, recruiter, job["id"])) == 1
    assert len(upload_dir_files()) == 1  # the second CV was not left behind


def test_no_connection_is_held_while_the_cv_is_scanned(client, job, candidate, monkeypatch):
    held = []
    monkeypatch.setattr(cv_storage.LocalDiskStorage, "_scan", lambda *a: held.append(engine.pool.checkedout()))
    assert apply(client, candidate, job["id"]).status_code == 201
    assert held == [0]


def test_no_connection_is_held_while_waiting_for_a_scan(client, job, candidate, s3_mode, monkeypatch):
    from app.services import cv_scan

    apply(client, candidate, job["id"])
    held = []
    monkeypatch.setattr(settings, "CV_SCAN_POLL_SECONDS", 0.05)
    monkeypatch.setattr(settings, "CV_SCAN_POLL_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(cv_scan.time, "sleep", lambda s: held.append(engine.pool.checkedout()))
    from app.db.session import SessionLocal
    from app.models.application import Application

    db = SessionLocal()
    application_id = db.query(Application.id).one()[0]
    db.close()
    cv_scan.wait_for_scan(application_id)
    assert held and set(held) == {0}


def test_job_list_counts_applicants_and_the_inbox_pages(client, recruiter, job):
    for n in range(3):
        apply(client, {"full_name": f"P{n}", "email": f"p{n}@example.com"}, job["id"], content=None)
    assert client.get("/api/jobs/mine", headers=recruiter).json()[0]["application_count"] == 3
    assert len(client.get("/api/inbox?limit=2", headers=recruiter).json()) == 2
    assert len(client.get("/api/inbox?limit=2&offset=2", headers=recruiter).json()) == 1
