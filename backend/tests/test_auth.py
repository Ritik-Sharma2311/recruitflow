from app.api.auth import limiter
from app.db.session import SessionLocal
from app.models.security import LoginAttempt

from .conftest import login, signup


def test_signup_and_login(client):
    user = signup(client, "a@example.com", "recruiter")
    assert user["role"] == "recruiter"
    assert "hashed_password" not in user

    res = login(client, "a@example.com")
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["role"] == "recruiter"


def test_signup_rejects_duplicate_email(client):
    signup(client, "a@example.com", "recruiter")
    res = client.post(
        "/api/auth/signup",
        json={"email": "a@example.com", "full_name": "A", "password": "password123", "role": "recruiter"},
    )
    assert res.status_code == 400


def test_signup_rejects_short_password(client):
    res = client.post(
        "/api/auth/signup",
        json={"email": "a@example.com", "full_name": "A", "password": "short", "role": "recruiter"},
    )
    assert res.status_code == 422


def test_wrong_password_is_rejected(client):
    signup(client, "a@example.com", "recruiter")
    assert login(client, "a@example.com", "wrong-password").status_code == 401
    assert login(client, "nobody@example.com").status_code == 401


def test_account_locks_after_repeated_failures(client):
    signup(client, "a@example.com", "recruiter")
    for _ in range(5):
        assert login(client, "a@example.com", "wrong-password").status_code == 401

    # Locked now -- even the correct password is refused.
    assert login(client, "a@example.com").status_code == 423


def test_every_login_attempt_is_logged(client):
    signup(client, "a@example.com", "recruiter")
    login(client, "a@example.com", "wrong-password")
    login(client, "a@example.com")

    db = SessionLocal()
    try:
        attempts = db.query(LoginAttempt).filter(LoginAttempt.email == "a@example.com").all()
    finally:
        db.close()
    assert sorted(a.success for a in attempts) == [False, True]


def test_login_is_rate_limited_per_ip(client):
    limiter.enabled = True
    statuses = [login(client, "nobody@example.com").status_code for _ in range(11)]
    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429


def test_protected_route_requires_token(client):
    assert client.get("/api/jobs/mine").status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert client.get("/api/jobs/mine", headers=bad).status_code == 401


def test_me_returns_current_user(client):
    signup(client, "a@example.com", "recruiter")
    token = login(client, "a@example.com").json()["access_token"]
    res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    assert res.json()["email"] == "a@example.com"
    assert res.json()["role"] == "recruiter"
    assert client.get("/api/auth/me").status_code == 401


def test_applicants_cannot_create_accounts(client):
    res = client.post(
        "/api/auth/signup",
        json={"email": "x@example.com", "full_name": "X", "password": "password123", "role": "candidate"},
    )
    assert res.status_code == 400
    assert "recruiter" in res.json()["detail"].lower()


def test_old_candidate_accounts_cannot_log_in(client):
    from app.core.security import hash_password
    from app.models.user import User, UserRole

    db = SessionLocal()
    try:
        db.add(User(email="old@example.com", full_name="Old", hashed_password=hash_password("password123"),
                    role=UserRole.CANDIDATE))
        db.commit()
    finally:
        db.close()
    assert login(client, "old@example.com").status_code == 403


def test_one_wrong_password_after_a_lock_expires_does_not_lock_again(client, recruiter):
    from datetime import datetime, timedelta, timezone

    from app.db.session import SessionLocal
    from app.models.user import User

    for _ in range(5):
        login(client, "rec@example.com", "wrong")
    db = SessionLocal()
    db.query(User).update({"locked_until": datetime.now(timezone.utc) - timedelta(minutes=1)})
    db.commit()
    db.close()
    assert login(client, "rec@example.com", "wrong").status_code == 401
    assert login(client, "rec@example.com").status_code == 200


def test_email_case_does_not_matter(client):
    signup(client, "Mixed@Example.com", "recruiter")
    assert login(client, "mixed@example.com").status_code == 200
    res = client.post("/api/auth/signup", json={"email": "MIXED@example.com", "full_name": "x", "password": "password123", "role": "recruiter"})
    assert res.status_code == 400


def test_signup_can_require_an_invite_code(client, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "SIGNUP_CODE", "let-me-in")
    body = {"email": "a@example.com", "full_name": "A", "password": "password123", "role": "recruiter"}
    assert client.post("/api/auth/signup", json=body).status_code == 403
    assert client.post("/api/auth/signup", json={**body, "signup_code": "wrong"}).status_code == 403
    assert client.post("/api/auth/signup", json={**body, "signup_code": "let-me-in"}).status_code == 201
