"""
Tiny schema upgrade for databases created before a column existed.

`Base.metadata.create_all()` creates missing tables but never alters existing
ones, and this project doesn't use Alembic yet. So columns added to an
existing table are listed here and added on startup if they're missing.
"""
import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

logger = logging.getLogger("migrations")

# Postgres doesn't index foreign keys by itself. The two unique ones also stop
# the same person being saved twice by requests that arrive together.
INDEXES = [
    "CREATE INDEX IF NOT EXISTS ix_app_recruiter_created ON applications (recruiter_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_app_job_created ON applications (job_id, created_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_jobs_recruiter ON jobs (recruiter_id)",
    "CREATE INDEX IF NOT EXISTS ix_stages_job ON pipeline_stages (job_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_app_job_email ON applications (job_id, lower(applicant_email)) "
    "WHERE job_id IS NOT NULL AND applicant_email IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_app_source_ref ON applications (recruiter_id, source_ref) "
    "WHERE source_ref IS NOT NULL",
]

# table -> {column: DDL fragment}. Old rows get the default, which describes
# how they were stored before the column existed.
NEW_COLUMNS: dict[str, dict[str, str]] = {
    "applications": {
        "cv_storage": "VARCHAR(16) NOT NULL DEFAULT 'local'",
        "cv_scan_status": "VARCHAR(16) NOT NULL DEFAULT 'clean'",
        "recruiter_id": "UUID",
        "applicant_name": "VARCHAR",
        "applicant_email": "VARCHAR",
        "applicant_phone": "VARCHAR",
        "linkedin_url": "VARCHAR",
        "current_company": "VARCHAR",
        "experience_years": "DOUBLE PRECISION",
        "location": "VARCHAR",
        "notice_period": "VARCHAR",
        "linkedin_verified": "BOOLEAN NOT NULL DEFAULT false",
        "source": "VARCHAR(24) NOT NULL DEFAULT 'website'",
        "source_ref": "VARCHAR",
        "cv_uploaded_at": "TIMESTAMP WITH TIME ZONE",
    },
}

# Columns that used to be required and no longer are (an applicant may have no
# account, no CV, or no job yet).
NOW_OPTIONAL = {"applications": ["candidate_id", "job_id", "cv_file_path"]}


def add_missing_columns(engine: Engine) -> list[str]:
    """Add any column from NEW_COLUMNS that the live table lacks. Returns what was added."""
    added = []
    inspector = inspect(engine)
    for table, columns in NEW_COLUMNS.items():
        if not inspector.has_table(table):
            continue  # create_all makes it with every column
        existing = {c["name"] for c in inspector.get_columns(table)}
        with engine.begin() as conn:
            for name, ddl in columns.items():
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                    added.append(f"{table}.{name}")
    _relax_required_columns(engine)
    _backfill_applicants(engine)
    _create_indexes(engine)
    return added


def _create_indexes(engine: Engine) -> None:
    for statement in INDEXES:
        try:
            with engine.begin() as conn:
                conn.execute(text(statement))
        except Exception as exc:  # e.g. duplicates already stored: keep them, let a person decide
            logger.error("Could not create an index (%s): %s", type(exc).__name__, statement)


def _relax_required_columns(engine: Engine) -> None:
    if engine.dialect.name != "postgresql":
        return  # create_all already builds new databases with the right shape
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, columns in NOW_OPTIONAL.items():
            if not inspector.has_table(table):
                continue
            for col in inspector.get_columns(table):
                if col["name"] in columns and not col["nullable"]:
                    conn.execute(text(f"ALTER TABLE {table} ALTER COLUMN {col['name']} DROP NOT NULL"))


def _backfill_applicants(engine: Engine) -> None:
    """Applications made while applicants had accounts: copy the account's details onto the row."""
    inspector = inspect(engine)
    if not inspector.has_table("applications") or not inspector.has_table("users"):
        return
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE applications SET applicant_name = u.full_name, applicant_email = u.email "
            "FROM users u WHERE applications.candidate_id = u.id AND applications.applicant_name IS NULL"
        ))
        conn.execute(text(
            "UPDATE applications SET recruiter_id = j.recruiter_id "
            "FROM jobs j WHERE applications.job_id = j.id AND applications.recruiter_id IS NULL"
        ))
        conn.execute(text("UPDATE applications SET applicant_name = 'Unknown' WHERE applicant_name IS NULL"))
