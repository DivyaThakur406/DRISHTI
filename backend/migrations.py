"""Safe, idempotent database schema migrations for GEOSHIELD / DRISHTI 2.0.
Preserves all existing users, incidents, resources, and verification records.
"""
from sqlalchemy import inspect, text
from .database import engine


def migrate_add_must_change_password(target_engine=None) -> bool:
    """Safely add must_change_password column to users table if absent.

    Returns True if migration ran, False if column already existed or table does not exist yet.
    """
    eng = target_engine or engine
    inspector = inspect(eng)
    if "users" not in inspector.get_table_names():
        return False

    columns = {col["name"] for col in inspector.get_columns("users")}
    if "must_change_password" in columns:
        return False

    with eng.begin() as conn:
        conn.execute(
            text("ALTER TABLE users ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT FALSE")
        )
    return True


def migrate_add_reporter_user_id(target_engine=None) -> bool:
    """Safely add reporter_user_id column to incidents table if absent."""
    eng = target_engine or engine
    inspector = inspect(eng)
    if "incidents" not in inspector.get_table_names():
        return False

    columns = {col["name"] for col in inspector.get_columns("incidents")}
    if "reporter_user_id" in columns:
        return False

    with eng.begin() as conn:
        conn.execute(
            text("ALTER TABLE incidents ADD COLUMN reporter_user_id INTEGER")
        )
    return True


def migrate_add_verification_metadata(target_engine=None) -> bool:
    """Safely add verified_by and verified_at columns to incidents table if absent."""
    eng = target_engine or engine
    inspector = inspect(eng)
    if "incidents" not in inspector.get_table_names():
        return False

    columns = {col["name"] for col in inspector.get_columns("incidents")}
    ran = False
    with eng.begin() as conn:
        if "verified_by" not in columns:
            conn.execute(text("ALTER TABLE incidents ADD COLUMN verified_by VARCHAR(100)"))
            ran = True
        if "verified_at" not in columns:
            conn.execute(text("ALTER TABLE incidents ADD COLUMN verified_at TIMESTAMP"))
            ran = True
    return ran


def migrate_add_user_approval_fields(target_engine=None) -> bool:
    """Safely add duty_id and approval_status columns to users table if absent."""
    eng = target_engine or engine
    inspector = inspect(eng)
    if "users" not in inspector.get_table_names():
        return False

    columns = {col["name"] for col in inspector.get_columns("users")}
    ran = False
    with eng.begin() as conn:
        if "duty_id" not in columns:
            conn.execute(text("ALTER TABLE users ADD COLUMN duty_id VARCHAR(60) DEFAULT ''"))
            ran = True
        if "approval_status" not in columns:
            conn.execute(
                text("ALTER TABLE users ADD COLUMN approval_status VARCHAR(30) NOT NULL DEFAULT 'APPROVED'")
            )
            ran = True
    return ran


def migrate_add_live_location_metadata(target_engine=None) -> bool:
    """Safely add location_source and location_accuracy_m columns to incidents table if absent."""
    eng = target_engine or engine
    inspector = inspect(eng)
    if "incidents" not in inspector.get_table_names():
        return False

    columns = {col["name"] for col in inspector.get_columns("incidents")}
    ran = False
    with eng.begin() as conn:
        if "location_source" not in columns:
            conn.execute(text("ALTER TABLE incidents ADD COLUMN location_source VARCHAR(20) DEFAULT 'manual'"))
            ran = True
        if "location_accuracy_m" not in columns:
            conn.execute(text("ALTER TABLE incidents ADD COLUMN location_accuracy_m FLOAT"))
            ran = True
    return ran


def run_migrations(target_engine=None) -> list[str]:
    """Ensure all SQLAlchemy model tables exist and run safe idempotent migrations."""
    from .database import Base
    from . import models  # noqa: F401 - register all ORM models

    eng = target_engine or engine
    Base.metadata.create_all(bind=eng)
    migrate_add_must_change_password(eng)
    migrate_add_user_approval_fields(eng)
    migrate_add_reporter_user_id(eng)
    migrate_add_verification_metadata(eng)
    migrate_add_live_location_metadata(eng)
    return inspect(eng).get_table_names()


def rollback_must_change_password(target_engine=None) -> tuple[bool, str]:
    """Rollback must_change_password column where supported (SQLite >= 3.35 / PostgreSQL).

    Returns (success, message).
    """
    eng = target_engine or engine
    inspector = inspect(eng)
    if "users" not in inspector.get_table_names():
        return False, "users table does not exist"

    columns = {col["name"] for col in inspector.get_columns("users")}
    if "must_change_password" not in columns:
        return False, "must_change_password column already absent"

    try:
        with eng.begin() as conn:
            conn.execute(text("ALTER TABLE users DROP COLUMN must_change_password"))
        return True, "Rolled back must_change_password column successfully"
    except Exception as exc:
        return False, f"Rollback not supported or failed: {exc}"
