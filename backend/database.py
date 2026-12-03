import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]

_APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
if _APP_ENV in ("production", "prod"):
    if not DATABASE_URL or DATABASE_URL.startswith("sqlite"):
        raise RuntimeError(
            "SECURITY ERROR: DATABASE_URL must point to a managed PostgreSQL database "
            "in production. SQLite fallback is disabled."
        )
elif not DATABASE_URL:
    DATABASE_URL = "sqlite:///./drishti.db"

connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    pool_pre_ping=True
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
