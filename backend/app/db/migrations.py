"""
Tiny schema upgrade for databases created before a column existed.

`Base.metadata.create_all()` creates missing tables but never alters existing
ones, and this project doesn't use Alembic yet. So columns added to an
existing table are listed here and added on startup if they're missing.
"""
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

# table -> {column: DDL fragment}. Old rows get the default, which describes
# how they were stored before the column existed.
NEW_COLUMNS: dict[str, dict[str, str]] = {
    "applications": {
        "cv_storage": "VARCHAR(16) NOT NULL DEFAULT 'local'",
        "cv_scan_status": "VARCHAR(16) NOT NULL DEFAULT 'clean'",
    },
}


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
    return added
