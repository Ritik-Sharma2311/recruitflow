from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from app.api.auth import limiter, router as auth_router
from app.api.jobs import router as jobs_router, templates_router
from app.api.applications import router as applications_router
from app.api.inbox import router as inbox_router
from app.api.public import router as public_router
from app.api.analytics import router as analytics_router
from app.api.linkedin_oauth import router as linkedin_router
from app.core.config import settings
from app.db.migrations import add_missing_columns
from app.db.session import Base, engine
from app.services import gmail_inbox, linkedin
from app.services.cv_storage import CvStorageError, get_storage
from app import models  # noqa: F401  (ensures models are registered before create_all)

app = FastAPI(title=settings.PROJECT_NAME)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Browsers hide most response headers from cross-origin JS unless they're
    # exposed explicitly. The frontend reads Content-Disposition to get the
    # downloaded CV's filename (with its .pdf/.docx extension).
    expose_headers=["Content-Disposition"],
)

app.include_router(auth_router)
app.include_router(jobs_router)
app.include_router(templates_router)
app.include_router(applications_router)
app.include_router(analytics_router)
app.include_router(linkedin_router)
app.include_router(public_router)
app.include_router(inbox_router)


@app.on_event("startup")
def on_startup():
    # For local dev convenience. Use Alembic migrations in real deployments.
    Base.metadata.create_all(bind=engine)
    add_missing_columns(engine)  # columns added after a table already existed
    linkedin.fail_interrupted_posts()
    gmail_inbox.start_worker()  # watches the hiring mailbox, if one is configured


@app.on_event("shutdown")
def on_shutdown():
    gmail_inbox.stop_worker()


@app.get("/health")
def health():
    # CV uploads are refused while the scanner/storage is unavailable, so
    # report it here.
    try:
        storage = get_storage()
        scanner_ok = storage.is_available()
    except CvStorageError:
        scanner_ok = False
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        database_ok = True
    except Exception:
        database_ok = False
    body = {
        "status": "ok" if scanner_ok and database_ok else "degraded",
        "database": "up" if database_ok else "down",
        "service": settings.PROJECT_NAME,
        "scan_mode": settings.CV_SCAN_MODE,
        "scanner": "up" if scanner_ok else "down",
    }
    if settings.CV_SCAN_MODE == "clamav":
        body["clamav"] = body["scanner"]
    return body
