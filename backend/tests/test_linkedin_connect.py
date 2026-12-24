"""The "Connect LinkedIn" OAuth flow and posting with a connected account."""
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import jwt

from app.api import linkedin_oauth
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.linkedin import LinkedInConnection
from app.services import linkedin as service


@pytest.fixture
def oauth_app(monkeypatch):
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_ID", "client-abc")
    monkeypatch.setattr(settings, "LINKEDIN_CLIENT_SECRET", "secret-xyz")


class FakeLinkedIn:
    """A fake linkedin.com: token exchange, userinfo and the Posts API."""

    def __init__(self):
        self.requests = []
        self.token_status = 200
        self.post_status = 201

    def handler(self, request):
        self.requests.append(request)
        if request.url.path == "/oauth/v2/accessToken":
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "member-token-1", "expires_in": 5184000})
        if request.url.path == "/v2/userinfo":
            return httpx.Response(200, json={"sub": "member-42", "name": "Ritu Sharma"})
        if request.url.path == "/rest/posts":
            if self.post_status != 201:
                return httpx.Response(self.post_status, text="nope")
            return httpx.Response(201, headers={"x-restli-id": "urn:li:share:555"})
        return httpx.Response(404)


@pytest.fixture
def fake_linkedin(monkeypatch):
    fake = FakeLinkedIn()
    monkeypatch.setattr(service, "http_client", lambda: httpx.Client(transport=httpx.MockTransport(fake.handler)))
    return fake


def _connect(client, recruiter):
    url = client.get("/api/linkedin/connect", headers=recruiter).json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    return client.get(f"/api/linkedin/callback?code=abc&state={state}", follow_redirects=False)


def test_status_when_app_not_configured(client, recruiter):
    data = client.get("/api/linkedin/status", headers=recruiter).json()
    assert data["configured"] is False
    assert data["connected"] is False
    res = client.get("/api/linkedin/connect", headers=recruiter)
    assert res.status_code == 409
    assert "LINKEDIN_CLIENT_ID" in res.json()["detail"]


def test_only_recruiters_can_connect(client, oauth_app):
    assert client.get("/api/linkedin/connect").status_code == 401
    assert client.get("/api/linkedin/status").status_code == 401
    assert client.get("/api/linkedin/connect").status_code == 401


def test_connect_url_points_to_linkedin_consent(client, recruiter, oauth_app):
    url = client.get("/api/linkedin/connect", headers=recruiter).json()["url"]
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == "https://www.linkedin.com/oauth/v2/authorization"
    assert query["client_id"] == ["client-abc"]
    assert query["redirect_uri"] == [settings.LINKEDIN_REDIRECT_URI]
    assert query["scope"] == ["openid profile w_member_social"]
    assert "secret-xyz" not in url  # the client secret never goes to the browser


def test_callback_stores_encrypted_token_and_returns_to_dashboard(client, recruiter, oauth_app, fake_linkedin):
    res = _connect(client, recruiter)
    assert res.status_code == 302
    assert res.headers["location"] == f"{settings.PUBLIC_APP_URL}/recruiter?linkedin=connected"

    exchange = fake_linkedin.requests[0]
    form = parse_qs(exchange.content.decode())
    assert form["grant_type"] == ["authorization_code"] and form["client_secret"] == ["secret-xyz"]

    db = SessionLocal()
    conn = db.query(LinkedInConnection).one()
    db.close()
    assert conn.member_id == "member-42"
    assert "member-token-1" not in conn.access_token_encrypted  # encrypted at rest

    status = client.get("/api/linkedin/status", headers=recruiter).json()
    assert status["connected"] is True and status["name"] == "Ritu Sharma" and status["expired"] is False


def test_callback_rejects_forged_state(client, recruiter, oauth_app, fake_linkedin):
    forged = jwt.encode({"sub": "x", "purpose": "linkedin_connect"}, "wrong-key", algorithm="HS256")
    res = client.get(f"/api/linkedin/callback?code=abc&state={forged}", follow_redirects=False)
    assert res.headers["location"].endswith("linkedin=error&reason=invalid_state")
    assert fake_linkedin.requests == []  # never talked to LinkedIn


def test_callback_rejects_login_token_used_as_state(client, recruiter, oauth_app, fake_linkedin):
    login_token = recruiter["Authorization"].split()[1]
    res = client.get(f"/api/linkedin/callback?code=abc&state={login_token}", follow_redirects=False)
    assert "invalid_state" in res.headers["location"]


def test_cancel_on_linkedin_returns_to_dashboard(client, oauth_app):
    res = client.get("/api/linkedin/callback?error=user_cancelled_authorize", follow_redirects=False)
    assert res.headers["location"].endswith("linkedin=error&reason=cancelled")


def test_failed_token_exchange_is_reported(client, recruiter, oauth_app, fake_linkedin):
    fake_linkedin.token_status = 400
    res = _connect(client, recruiter)
    assert "token_exchange_failed" in res.headers["location"]
    assert client.get("/api/linkedin/status", headers=recruiter).json()["connected"] is False


def test_jobs_post_to_connected_profile(client, recruiter, oauth_app, fake_linkedin):
    _connect(client, recruiter)
    job = client.post("/api/jobs", json={"title": "SRE", "description": "Keep it up"}, headers=recruiter).json()

    post = client.get(f"/api/jobs/{job['id']}/linkedin", headers=recruiter).json()
    assert post["status"] == "posted", post["error"]
    assert post["mode"] == "profile"
    assert post["posted_as"] == "person" and post["author_name"] == "Ritu Sharma"
    assert post["post_url"] == "https://www.linkedin.com/feed/update/urn:li:share:555/"

    sent = [r for r in fake_linkedin.requests if r.url.path == "/rest/posts"][0]
    body = json.loads(sent.content)
    assert sent.headers["authorization"] == "Bearer member-token-1"
    assert body["author"] == "urn:li:person:member-42"
    assert body["visibility"] == "CONNECTIONS"


def test_other_recruiters_jobs_are_not_posted_with_my_account(client, recruiter, oauth_app, fake_linkedin):
    from tests.conftest import auth_header

    _connect(client, recruiter)
    other = auth_header(client, "other@example.com", "recruiter")
    job = client.post("/api/jobs", json={"title": "QA", "description": "Test"}, headers=other).json()
    post = client.get(f"/api/jobs/{job['id']}/linkedin", headers=other).json()
    assert post["mode"] == "mock" and post["posted_as"] == "organization"


def test_expired_connection_fails_with_reconnect_hint(client, recruiter, oauth_app, fake_linkedin):
    _connect(client, recruiter)
    db = SessionLocal()
    conn = db.query(LinkedInConnection).one()
    conn.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db.commit()
    db.close()

    assert client.get("/api/linkedin/status", headers=recruiter).json()["expired"] is True
    job = client.post("/api/jobs", json={"title": "QA", "description": "Test"}, headers=recruiter).json()
    post = client.get(f"/api/jobs/{job['id']}/linkedin", headers=recruiter).json()
    assert post["status"] == "failed"
    assert "Reconnect LinkedIn" in post["error"]


def test_disconnect_removes_the_account(client, recruiter, oauth_app, fake_linkedin):
    _connect(client, recruiter)
    assert client.delete("/api/linkedin/connection", headers=recruiter).status_code == 204
    assert client.get("/api/linkedin/status", headers=recruiter).json()["connected"] is False
    job = client.post("/api/jobs", json={"title": "QA", "description": "Test"}, headers=recruiter).json()
    assert client.get(f"/api/jobs/{job['id']}/linkedin", headers=recruiter).json()["mode"] == "mock"


def test_the_redirect_only_works_in_the_browser_that_started_it(client, recruiter, oauth_app, fake_linkedin):
    url = client.get("/api/linkedin/connect", headers=recruiter).json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    client.cookies.clear()  # the link was opened somewhere else
    res = client.get(f"/api/linkedin/callback?code=abc&state={state}", follow_redirects=False)
    assert "invalid_state" in res.headers["location"]
    assert client.get("/api/linkedin/status", headers=recruiter).json()["connected"] is False
