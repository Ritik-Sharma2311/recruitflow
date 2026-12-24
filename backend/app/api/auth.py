"""
Signup / login, plus the malicious-login defenses from the brief:
- every attempt (success or fail) is logged to `login_attempts`
- after MAX_FAILED_LOGIN_ATTEMPTS consecutive fails, the account is locked
  for LOGIN_LOCKOUT_MINUTES (brute-force / credential-stuffing defense)
- per-IP rate limiting on the login route via slowapi (protects against
  distributed password-spraying even across many different emails)
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db
from app.models.security import LoginAttempt
from app.models.user import User, UserRole
from app.schemas.user import LoginRequest, Token, UserCreate, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])
limiter = Limiter(key_func=get_remote_address)


def _is_locked(locked_until: datetime | None) -> bool:
    if locked_until is None:
        return False
    # Some drivers (e.g. SQLite) hand back naive datetimes even for
    # timezone=True columns. Values are always stored in UTC, so treat a
    # naive value as UTC instead of failing the comparison.
    if locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=timezone.utc)
    return locked_until > datetime.now(timezone.utc)


@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def signup(payload: UserCreate, db: Session = Depends(get_db)):
    # Applicants don't have accounts (they apply on the public form), so the
    # only accounts are recruiters.
    if payload.role != UserRole.RECRUITER:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only recruiter accounts can be created. Applicants don't need one.")
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Email already registered")

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        company_name=payload.company_name,
        headline=payload.headline,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
@limiter.limit("10/minute")
def login(request: Request, payload: LoginRequest, db: Session = Depends(get_db)):
    ip = get_remote_address(request)
    user = db.query(User).filter(User.email == payload.email).first()

    def log_attempt(success: bool):
        db.add(LoginAttempt(email=payload.email, ip_address=ip, success=success))
        db.commit()

    # Account locked from previous failed attempts.
    if user and _is_locked(user.locked_until):
        log_attempt(False)
        raise HTTPException(
            status.HTTP_423_LOCKED,
            f"Account locked due to repeated failed logins. Try again after "
            f"{user.locked_until.isoformat()}.",
        )

    if user and user.locked_until:  # the lock has run out: start counting afresh
        user.failed_login_attempts = 0
        user.locked_until = None
        db.commit()

    if not user or not verify_password(payload.password, user.hashed_password):
        if user:
            # counted in the database, so parallel attempts can't overwrite each other
            user.failed_login_attempts = User.failed_login_attempts + 1
            db.commit()
            if user.failed_login_attempts >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
                user.locked_until = datetime.now(timezone.utc) + timedelta(
                    minutes=settings.LOGIN_LOCKOUT_MINUTES
                )
            db.commit()
        log_attempt(False)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")

    if not user.is_active or user.role != UserRole.RECRUITER:
        log_attempt(False)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account disabled")

    # Successful login resets the failed-attempt counter.
    user.failed_login_attempts = 0
    user.locked_until = None
    db.commit()
    log_attempt(True)

    token = create_access_token(subject=str(user.id), role=user.role.value)
    return Token(access_token=token, role=user.role)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user
