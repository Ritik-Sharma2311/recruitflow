import json

import httpx
import pytest

from app.core.config import settings
from app.services import linkedin
from app.services.linkedin import LinkedInApiPublisher, LinkedInPublishError, escape_little_text

from .conftest import auth_header


def test_new_job_is_posted_to_linkedin_automatically(client, recruiter, job):
    res = client.get(f"/api/jobs/{job['id']}/linkedin", headers=recruiter)
    assert res.status_code == 200
    post = res.json()
    assert post["status"] == "posted"
    assert post["mode"] == "mock"
    assert post["external_id"].startswith("urn:li:share:demo-")
    assert post["attempts"] == 1
    text = post["post_text"]
    assert "Backend Engineer" in text
    assert "📍 Remote" in text
    assert f"/apply/{job['id']}" in text
    assert "#hiring" in text and "#BackendEngineer" in text


def test_post_uses_company_name_and_template_fields(client):
    headers = auth_header(client, "acme@example.com", "recruiter")
    template = client.post(
        "/api/job-templates",
        json={
            "name": "LinkedIn style",
            "source": "linkedin",
            "title_template": "Data Engineer",
            "description_template": "Pipelines all day.",
            "fields": {"skills": ["Python", "SQL"], "seniority": "Mid-level"},
        },
        headers=headers,
    ).json()
    job = client.post(
        "/api/jobs", json={"title": "", "description": "", "template_id": template["id"]}, headers=headers
    ).json()

    text = client.get(f"/api/jobs/{job['id']}/linkedin", headers=headers).json()["post_text"]
    assert "Data Engineer" in text
    assert "🛠 Skills: Python, SQL" in text
    assert "🎯 Level: Mid-level" in text


def test_failed_post_does_not_block_job_and_can_be_retried(client, recruiter, monkeypatch):
    def broken_publish(self, text):
        raise LinkedInPublishError("LinkedIn is down")

    monkeypatch.setattr(linkedin.MockLinkedInPublisher, "publish", broken_publish)
    res = client.post("/api/jobs", json={"title": "QA", "description": "Test"}, headers=recruiter)
    assert res.status_code == 201  # the job is created regardless
    job_id = res.json()["id"]

    post = client.get(f"/api/jobs/{job_id}/linkedin", headers=recruiter).json()
    assert post["status"] == "failed"
    assert post["error"] == "LinkedIn is down"

    monkeypatch.undo()
    retried = client.post(f"/api/jobs/{job_id}/linkedin/retry", headers=recruiter)
    assert retried.status_code == 200

    post = client.get(f"/api/jobs/{job_id}/linkedin", headers=recruiter).json()
    assert post["status"] == "posted"
    assert post["error"] is None
    assert post["attempts"] == 2


def test_only_failed_posts_can_be_retried(client, recruiter, job):
    res = client.post(f"/api/jobs/{job['id']}/linkedin/retry", headers=recruiter)
    assert res.status_code == 400


def test_linkedin_post_is_private_to_the_job_owner(client, recruiter, job):
    other = auth_header(client, "rec2@example.com", "recruiter")
    assert client.get(f"/api/jobs/{job['id']}/linkedin", headers=other).status_code == 404
    assert client.post(f"/api/jobs/{job['id']}/linkedin/retry", headers=other).status_code == 404


def test_linkedin_off_creates_no_post(client, recruiter, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_MODE", "off")
    job = client.post("/api/jobs", json={"title": "QA", "description": "Test"}, headers=recruiter).json()
    assert client.get(f"/api/jobs/{job['id']}/linkedin", headers=recruiter).status_code == 404


def test_api_mode_without_credentials_fails_clearly(client, recruiter, monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_MODE", "api")
    monkeypatch.setattr(settings, "LINKEDIN_ACCESS_TOKEN", "")
    job = client.post("/api/jobs", json={"title": "QA", "description": "Test"}, headers=recruiter).json()
    post = client.get(f"/api/jobs/{job['id']}/linkedin", headers=recruiter).json()
    assert post["status"] == "failed"
    assert "not connected" in post["error"]


# --- the real LinkedIn API publisher, against a fake HTTP transport ---------


def _publisher(handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return LinkedInApiPublisher("token-123", "4242", "202501", client=client)


def test_api_publisher_sends_company_page_post():
    seen = {}

    def handler(request):
        seen["request"] = request
        return httpx.Response(201, headers={"x-restli-id": "urn:li:share:999"})

    result = _publisher(handler).publish("We're hiring (Python) #jobs")

    req = seen["request"]
    assert str(req.url) == "https://api.linkedin.com/rest/posts"
    assert req.headers["authorization"] == "Bearer token-123"
    assert req.headers["linkedin-version"] == "202501"
    assert req.headers["x-restli-protocol-version"] == "2.0.0"
    body = json.loads(req.content)
    assert body["author"] == "urn:li:organization:4242"
    assert body["visibility"] == "PUBLIC"
    assert body["lifecycleState"] == "PUBLISHED"
    assert body["commentary"] == r"We're hiring \(Python\) \#jobs"

    assert result.external_id == "urn:li:share:999"
    assert result.post_url == "https://www.linkedin.com/feed/update/urn:li:share:999/"


def test_api_publisher_reports_linkedin_errors():
    publisher = _publisher(lambda request: httpx.Response(401, text="invalid token"))
    with pytest.raises(LinkedInPublishError, match="401"):
        publisher.publish("hello")


def test_api_publisher_requires_credentials():
    with pytest.raises(LinkedInPublishError, match="not connected"):
        LinkedInApiPublisher("", "", "202501")


def test_escape_little_text():
    assert escape_little_text("a_b*c [x](y) @me #tag") == r"a\_b\*c \[x\]\(y\) \@me \#tag"


# --- posting as a personal profile ------------------------------------------


def _person_publisher(handler, visibility="CONNECTIONS"):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return LinkedInApiPublisher("token-123", api_version="202501", client=client,
                                author_type="person", visibility=visibility)


def test_person_publisher_looks_up_profile_and_posts_to_connections():
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path == "/v2/userinfo":
            return httpx.Response(200, json={"sub": "abc123", "name": "Ritu"})
        return httpx.Response(201, headers={"x-restli-id": "urn:li:share:7"})

    result = _person_publisher(handler).publish("hello")

    assert [c.url.path for c in calls] == ["/v2/userinfo", "/rest/posts"]
    assert calls[0].headers["authorization"] == "Bearer token-123"
    body = json.loads(calls[1].content)
    assert body["author"] == "urn:li:person:abc123"
    assert body["visibility"] == "CONNECTIONS"
    assert result.external_id == "urn:li:share:7"


def test_person_publisher_can_post_publicly():
    def handler(request):
        if request.url.path == "/v2/userinfo":
            return httpx.Response(200, json={"sub": "abc123"})
        assert json.loads(request.content)["visibility"] == "PUBLIC"
        return httpx.Response(201, headers={"x-restli-id": "urn:li:share:8"})

    _person_publisher(handler, visibility="public").publish("hello")


def test_person_publisher_explains_missing_profile_scope():
    publisher = _person_publisher(lambda request: httpx.Response(403, json={"message": "no scope"}))
    with pytest.raises(LinkedInPublishError, match="openid and profile"):
        publisher.publish("hello")


def test_person_mode_needs_no_organization_id_but_validates_settings():
    LinkedInApiPublisher("token", author_type="person")  # fine without an org ID
    with pytest.raises(LinkedInPublishError, match="CONNECTIONS or PUBLIC"):
        LinkedInApiPublisher("token", author_type="person", visibility="ONLY_ME")
    with pytest.raises(LinkedInPublishError, match="organization' or 'person"):
        LinkedInApiPublisher("token", "1", author_type="page")


def test_company_page_posts_stay_public():
    publisher = LinkedInApiPublisher("token", "42", author_type="organization", visibility="CONNECTIONS")
    assert publisher.visibility == "PUBLIC"


def test_preview_shows_person_author_in_person_mode(client, recruiter, monkeypatch):
    from app.services import linkedin as service

    monkeypatch.setattr(settings, "LINKEDIN_MODE", "api")
    monkeypatch.setattr(settings, "LINKEDIN_AUTHOR_TYPE", "person")
    monkeypatch.setattr(settings, "LINKEDIN_VISIBILITY", "CONNECTIONS")
    monkeypatch.setattr(service, "get_publisher", lambda: service.MockLinkedInPublisher())

    job = client.post("/api/jobs", json={"title": "SRE", "description": "Keep it up"}, headers=recruiter).json()
    post = client.get(f"/api/jobs/{job['id']}/linkedin", headers=recruiter).json()
    assert post["status"] == "posted"
    assert post["posted_as"] == "person"
    assert post["author_name"]
    assert post["visibility"] == "CONNECTIONS"


# --- LinkedIn API versions --------------------------------------------------


def test_default_api_version_is_recent():
    from datetime import datetime, timezone

    from app.services.linkedin import default_api_version

    assert default_api_version(datetime(2026, 12, 21, tzinfo=timezone.utc)) == "202610"
    assert default_api_version(datetime(2027, 1, 5, tzinfo=timezone.utc)) == "202611"


def test_retired_api_version_falls_back_to_an_older_month():
    versions = []

    def handler(request):
        versions.append(request.headers["linkedin-version"])
        if request.headers["linkedin-version"] in ("202610", "202609"):
            return httpx.Response(426, json={"code": "NONEXISTENT_VERSION", "message": "not active"})
        return httpx.Response(201, headers={"x-restli-id": "urn:li:share:1"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = LinkedInApiPublisher("t", "42", "202610", client=client).publish("hi")
    assert versions == ["202610", "202609", "202608"]
    assert result.external_id == "urn:li:share:1"


def test_gives_up_after_a_few_versions():
    handler = lambda request: httpx.Response(426, json={"code": "NONEXISTENT_VERSION"})  # noqa: E731
    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(LinkedInPublishError, match="426"):
        LinkedInApiPublisher("t", "42", "202610", client=client).publish("hi")


def test_a_post_left_pending_by_a_restart_can_be_retried(client, recruiter, job):
    from fastapi.testclient import TestClient

    from app.db.session import SessionLocal
    from app.main import app
    from app.models.linkedin import LinkedInPost, LinkedInPostStatus

    db = SessionLocal()
    db.query(LinkedInPost).update({"status": LinkedInPostStatus.PENDING})
    db.commit()
    db.close()
    with TestClient(app) as restarted:
        post = restarted.get(f"/api/jobs/{job['id']}/linkedin", headers=recruiter).json()
        assert post["status"] == "failed" and "restart" in post["error"]
        assert restarted.post(f"/api/jobs/{job['id']}/linkedin/retry", headers=recruiter).status_code == 200
