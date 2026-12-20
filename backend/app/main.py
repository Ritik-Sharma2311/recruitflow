from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.auth import limiter, router as auth_router
from app.api.jobs import router as jobs_router, templates_router
from app.api.applications import router as applications_router
from app.api.analytics import router as analytics_router
from app.api.linkedin_oauth import router as linkedin_router
from app.core.config import settings
from app.core.file_validation import clamav_is_available
from app.db.session import Base, engine
from app import models  # noqa: F401  (ensures models are registered before create_all)

app = FastAPI(title=settings.PROJECT_NAME)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],  # Vite dev server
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


@app.on_event("startup")
def on_startup():
    # For local dev convenience. Use Alembic migrations in real deployments.
    Base.metadata.create_all(bind=engine)


@app.get("/health")
def health():
    # CV uploads are rejected while ClamAV is down, so report it here.
    clamav_ok = clamav_is_available(settings.CLAMD_HOST, settings.CLAMD_PORT, timeout=2)
    return {
        "status": "ok" if clamav_ok else "degraded",
        "service": settings.PROJECT_NAME,
        "clamav": "up" if clamav_ok else "down",
    }
