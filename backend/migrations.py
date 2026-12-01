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
            text("ALTER TABLE users ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT 0")
        )
    return True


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
