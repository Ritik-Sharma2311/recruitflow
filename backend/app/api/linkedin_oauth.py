"""
"Connect LinkedIn": lets each recruiter link their own LinkedIn account, so
jobs they post are published to their LinkedIn profile.

Standard OAuth 2.0 authorization-code flow:
1. GET /api/linkedin/connect   -> the frontend gets LinkedIn's consent URL
   (with a signed, short-lived `state` naming the recruiter) and sends the
   browser there.
2. The recruiter logs in on LinkedIn and clicks Allow. RecruitFlow never
   sees their LinkedIn password.
3. LinkedIn redirects to GET /api/linkedin/callback?code=...&state=...
   We check `state`, swap the code for an access token (server to server,
   using the app's client secret), read the member's ID and name, store the
   token encrypted, and send the browser back to the dashboard.

The app's own credentials (LINKEDIN_CLIENT_ID / LINKEDIN_CLIENT_SECRET) are
server settings, set once. Recruiters never handle tokens.
"""
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
import jwt
from sqlalchemy.orm import Session

from app.api.deps import require_recruiter
from app.core.config import settings
from app.core.crypto import encrypt
from app.db.session import get_db
from app.models.linkedin import LinkedInConnection
from app.models.user import User, UserRole
from app.services import linkedin as linkedin_service

router = APIRouter(prefix="/api/linkedin", tags=["linkedin"])

AUTHORIZE_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
SCOPES = "openid profile w_member_social"  # all self-serve, no LinkedIn review
STATE_PURPOSE = "linkedin_connect"
STATE_TTL_MINUTES = 10


def remember_browser(response: Response, purpose: str, nonce: str) -> None:
    """Keep the state's nonce in this browser, so the redirect only works where the flow started."""
    response.set_cookie(
        f"rf_{purpose}", nonce, max_age=STATE_TTL_MINUTES * 60, httponly=True, samesite="lax",
        secure=settings.LINKEDIN_REDIRECT_URI.startswith("https"), path="/api/linkedin",
    )


def _same_browser(request: Request, state: str, purpose: str) -> bool:
    nonce = jwt.decode(state, settings.SECRET_KEY, algorithms=[settings.ALGORITHM]).get("nonce")
    return bool(nonce) and secrets.compare_digest(request.cookies.get(f"rf_{purpose}", ""), nonce)


def _configured() -> bool:
    return bool(settings.LINKEDIN_CLIENT_ID and settings.LINKEDIN_CLIENT_SECRET)


def _connection(db: Session, user_id) -> LinkedInConnection | None:
    return db.query(LinkedInConnection).filter(LinkedInConnection.user_id == user_id).first()


@router.get("/status")
def connection_status(recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    conn = _connection(db, recruiter.id)
    return {
        "configured": _configured(),
        "mode": settings.LINKEDIN_MODE,
        "connected": conn is not None,
        "name": conn.name if conn else None,
        "expires_at": conn.expires_at if conn else None,
        "expired": conn.is_expired if conn else False,
        "visibility": settings.LINKEDIN_VISIBILITY.upper(),
    }


@router.get("/connect")
def start_connect(response: Response, recruiter: User = Depends(require_recruiter)):
    if not _configured():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "LinkedIn isn't set up on this server yet: add LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET.",
        )
    # `state` ties LinkedIn's redirect back to this recruiter and stops
    # cross-site request forgery: it's signed and expires in 10 minutes.
    nonce = secrets.token_urlsafe(16)
    remember_browser(response, STATE_PURPOSE, nonce)
    state = jwt.encode(
        {
            "sub": str(recruiter.id),
            "purpose": STATE_PURPOSE,
            "nonce": nonce,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=STATE_TTL_MINUTES),
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    query = urlencode({
        "response_type": "code",
        "client_id": settings.LINKEDIN_CLIENT_ID,
        "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
        "state": state,
        "scope": " ".join([SCOPES, *settings.LINKEDIN_EXTRA_SCOPES.split()]),
    })
    return {"url": f"{AUTHORIZE_URL}?{query}"}


def _back_to_dashboard(result: str, reason: str | None = None) -> RedirectResponse:
    params = {"linkedin": result}
    if reason:
        params["reason"] = reason
    return RedirectResponse(f"{settings.PUBLIC_APP_URL.rstrip('/')}/recruiter?{urlencode(params)}", status_code=302)


def _recruiter_from_state(state: str | None, db: Session) -> User | None:
    if not state:
        return None
    try:
        payload = jwt.decode(state, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("purpose") != STATE_PURPOSE:
            return None
        user = db.get(User, uuid.UUID(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
    if user is None or user.role != UserRole.RECRUITER or not user.is_active:
        return None
    return user


def _apply_job_from_state(state: str | None) -> str | None:
    if not state:
        return None
    try:
        payload = jwt.decode(state, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.PyJWTError:
        return None
    return payload.get("job_id") if payload.get("purpose") == "linkedin_apply" else None


def _finish_apply(job_id: str, code: str | None, error: str | None) -> RedirectResponse:
    """The applicant signed in with LinkedIn: read their name and email, then send them back to the form."""
    from app.api.public import sign_profile_token

    base = f"{settings.PUBLIC_APP_URL.rstrip('/')}/apply/{job_id}"
    if error or not code:
        return RedirectResponse(f"{base}?{urlencode({'linkedin': 'cancelled'})}", status_code=302)
    try:
        with linkedin_service.http_client() as client:
            token_res = client.post(TOKEN_URL, data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
                "client_id": settings.LINKEDIN_CLIENT_ID,
                "client_secret": settings.LINKEDIN_CLIENT_SECRET,
            })
            if token_res.status_code != 200 or "access_token" not in token_res.json():
                return RedirectResponse(f"{base}?{urlencode({'linkedin': 'failed'})}", status_code=302)
            profile_res = client.get(
                linkedin_service.LINKEDIN_USERINFO_URL,
                headers={"Authorization": f"Bearer {token_res.json()['access_token']}"},
            )
            if profile_res.status_code != 200:
                return RedirectResponse(f"{base}?{urlencode({'linkedin': 'failed'})}", status_code=302)
            profile = profile_res.json()
    except (httpx.HTTPError, ValueError):
        return RedirectResponse(f"{base}?{urlencode({'linkedin': 'failed'})}", status_code=302)
    # The LinkedIn access token is dropped here: only the confirmed name and
    # email travel on, in a short-lived signed note.
    email = profile.get("email") if profile.get("email_verified") else None
    token = sign_profile_token(profile.get("name"), email)
    return RedirectResponse(f"{base}?{urlencode({'li': token})}", status_code=302)


@router.get("/callback", include_in_schema=False)
def oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
):
    # LinkedIn sends the browser here; answer with redirects, not JSON.
    # The same registered redirect URL also serves "Apply with LinkedIn" on the
    # public form; the signed state says which flow this is.
    apply_job = _apply_job_from_state(state)
    if apply_job is not None:
        if not _same_browser(request, state, "linkedin_apply"):
            return RedirectResponse(
                f"{settings.PUBLIC_APP_URL.rstrip('/')}/apply/{apply_job}?linkedin=failed", status_code=302
            )
        return _finish_apply(apply_job, code, error)

    if error:  # e.g. the recruiter clicked Cancel on LinkedIn
        return _back_to_dashboard("error", "cancelled" if "cancel" in error else error)

    recruiter = _recruiter_from_state(state, db)
    if recruiter is None or not _same_browser(request, state, STATE_PURPOSE):
        return _back_to_dashboard("error", "invalid_state")
    if not code or not _configured():
        return _back_to_dashboard("error", "missing_code")

    try:
        with linkedin_service.http_client() as client:
            token_res = client.post(TOKEN_URL, data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.LINKEDIN_REDIRECT_URI,
                "client_id": settings.LINKEDIN_CLIENT_ID,
                "client_secret": settings.LINKEDIN_CLIENT_SECRET,
            })
            if token_res.status_code != 200 or "access_token" not in token_res.json():
                return _back_to_dashboard("error", "token_exchange_failed")
            token_data = token_res.json()
            access_token = token_data["access_token"]

            profile_res = client.get(
                linkedin_service.LINKEDIN_USERINFO_URL,
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if profile_res.status_code != 200 or not profile_res.json().get("sub"):
                return _back_to_dashboard("error", "profile_failed")
            profile = profile_res.json()
    except (httpx.HTTPError, ValueError):
        return _back_to_dashboard("error", "linkedin_unreachable")

    expires_in = token_data.get("expires_in")
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(expires_in)) if expires_in else None

    conn = _connection(db, recruiter.id) or LinkedInConnection(user_id=recruiter.id)
    conn.member_id = profile["sub"]
    conn.name = profile.get("name")
    conn.access_token_encrypted = encrypt(access_token)
    conn.expires_at = expires_at
    db.add(conn)
    db.commit()
    return _back_to_dashboard("connected")


@router.delete("/connection", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(recruiter: User = Depends(require_recruiter), db: Session = Depends(get_db)):
    conn = _connection(db, recruiter.id)
    if conn is not None:
        db.delete(conn)
        db.commit()
