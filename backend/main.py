import os
from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import engine, Base
from .migrations import migrate_add_must_change_password
from .security import validate_security_config
from .routes import (
    auth,
    incidents,
    resources,
    verification,
    landslide,
    alerts,
    analytics,
    environmental
)
from .seed import seed_database

load_dotenv()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail fast if production security configuration is missing/insecure
    validate_security_config()
    # Ensure tables are created and safe migrations applied
    Base.metadata.create_all(bind=engine)
    migrate_add_must_change_password(engine)
    # Automatically seed default users (non-production only) and benchmark resources if fresh
    try:
        seed_database(reset=False)
    except Exception as e:
        print(f"[STARTUP] Seed check: {e}")
    yield


app = FastAPI(
    title="DRISHTI 2.0 Backend API",
    description="Disaster Response Intelligence & Situational Tracking Interface - Intelligent API Services",
    version="2.0.0",
    lifespan=lifespan
)

# Enable CORS for Streamlit frontend and external deployment
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routes
app.include_router(auth.router)
app.include_router(incidents.router)
app.include_router(resources.router)
app.include_router(verification.router)
app.include_router(landslide.router)
app.include_router(alerts.router)
app.include_router(analytics.router)
app.include_router(environmental.router)


@app.get("/")
def root():
    return {
        "service": "DRISHTI 2.0 API",
        "status": "OPERATIONAL",
        "version": "2.0.0",
        "architecture": "Intelligent Multi-Disaster Response & Decision Support"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "database": "connected",
        "version": "2.0.0"
    }
