"""GEOSHIELD – Environmental Intelligence API Routes (v2)
Exposes all integrated data sources via FastAPI endpoints.
"""
from fastapi import APIRouter, Query
from typing import Optional

from ..services.environmental import get_regional_environmental_data, get_all_regional_assessments
from ..services.ingestion_v2 import (
    ingest_hub_observation,
    ingest_all_hubs,
    ingest_forecast,
    ingest_nasa_precipitation,
    get_pipeline_health,
    MONITORING_HUBS,
)
from ..services.data_sources.open_meteo_client import (
    fetch_current_weather,
    fetch_hourly_forecast,
    fetch_daily_forecast,
)
from ..services.data_sources.nasa_client import (
    fetch_nasa_power_precipitation,
    NASA_IMERG_INTEGRATION_STATUS,
    NASA_GRACE_INTEGRATION_STATUS,
)
from ..services.data_sources.copernicus_dem_client import (
    fetch_elevation_grid,
    fetch_elevation_open_meteo,
    COPERNICUS_DEM_STATUS,
)
from ..services.data_sources.nrsc_bhuvan_client import (
    check_bhuvan_wms_connectivity,
    get_bhuvan_catalogue,
)
from ..services.data_sources.landslide_validator import validate_landslide_csv
from ..services.env_ml_connector import run_live_prediction, run_all_hub_predictions

router = APIRouter(
    prefix="/environmental",
    tags=["Environmental Intelligence"],
)


# ---------------------------------------------------------------------------
# Existing endpoints (preserved for backwards compatibility)
# ---------------------------------------------------------------------------

@router.get("/regional", summary="Current environmental data for a region (legacy)")
def get_regional_data(region: str = Query("sikkim", description="State/Region name")):
    return get_regional_environmental_data(region)


@router.get("/all", summary="All regional environmental profiles (legacy)")
def get_all_regions():
    return get_all_regional_assessments()


# ---------------------------------------------------------------------------
# Open-Meteo endpoints
# ---------------------------------------------------------------------------

@router.get("/weather/current", summary="Live current weather observation")
def get_current_weather(
    lat: float = Query(..., ge=-90, le=90, description="Latitude"),
    lon: float = Query(..., ge=-180, le=180, description="Longitude"),
):
    return fetch_current_weather(lat, lon)


@router.get("/weather/forecast/hourly", summary="Open-Meteo hourly forecast with soil moisture")
def get_hourly_forecast(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    days: int = Query(7, ge=1, le=16, description="Forecast days (1–16)"),
):
    return fetch_hourly_forecast(lat, lon, days=days)


@router.get("/weather/forecast/daily", summary="Open-Meteo daily forecast summary")
def get_daily_forecast(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    days: int = Query(7, ge=1, le=16, description="Forecast days (1–16)"),
):
    return fetch_daily_forecast(lat, lon, days=days)


# ---------------------------------------------------------------------------
# NASA endpoints
# ---------------------------------------------------------------------------

@router.get("/nasa/precipitation", summary="NASA POWER / GPM IMERG precipitation (recent days)")
def get_nasa_precipitation(
    lat: float = Query(..., ge=6, le=38, description="Latitude (India bounds)"),
    lon: float = Query(..., ge=68, le=98.5, description="Longitude (India bounds)"),
    days_back: int = Query(10, ge=1, le=30, description="Days of historical data"),
):
    return ingest_nasa_precipitation(lat, lon, days_back=days_back)


@router.get("/nasa/integration-status", summary="NASA dataset integration status & requirements")
def get_nasa_status():
    return {
        "imerg_hdf5": NASA_IMERG_INTEGRATION_STATUS,
        "grace_tws": NASA_GRACE_INTEGRATION_STATUS,
        "power_api": {
            "status": "INTEGRATED",
            "auth": "None",
            "endpoint": "https://power.larc.nasa.gov/api/temporal/daily/point",
            "description": "NASA POWER delivers GPM IMERG-corrected daily precipitation without authentication.",
        },
    }


# ---------------------------------------------------------------------------
# Elevation / terrain (Copernicus / SRTM)
# ---------------------------------------------------------------------------

@router.get("/terrain/elevation", summary="Single-point elevation (Open-Meteo EU-DEM / SRTM)")
def get_elevation(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
):
    return fetch_elevation_open_meteo(lat, lon)


@router.get("/terrain/analysis", summary="Terrain grid analysis – slope, roughness, LSI (SRTM)")
def get_terrain_analysis(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(5.0, ge=1.0, le=50.0, description="Analysis radius in km"),
    grid_points: int = Query(9, ge=9, le=25, description="Grid sampling density (9 or 25)"),
):
    return fetch_elevation_grid(lat, lon, radius_km=radius_km, grid_points=grid_points)


@router.get("/terrain/copernicus-status", summary="Copernicus DEM GLO-30 integration status")
def get_copernicus_status():
    return COPERNICUS_DEM_STATUS


# ---------------------------------------------------------------------------
# NRSC / Bhuvan
# ---------------------------------------------------------------------------

@router.get("/bhuvan/connectivity", summary="Test Bhuvan WMS service reachability")
def check_bhuvan():
    return check_bhuvan_wms_connectivity()


@router.get("/bhuvan/catalogue", summary="NRSC/Bhuvan dataset catalogue and integration status")
def bhuvan_catalogue():
    return get_bhuvan_catalogue()


# ---------------------------------------------------------------------------
# Composite hub ingestion
# ---------------------------------------------------------------------------

@router.get("/hubs", summary="Composite live observation for all monitoring hubs")
def get_all_hub_observations(force_refresh: bool = Query(False)):
    return ingest_all_hubs(force_refresh=force_refresh)


@router.get("/hubs/{region}", summary="Composite live observation for a single hub")
def get_hub_observation(
    region: str,
    force_refresh: bool = Query(False),
):
    hub = next((h for h in MONITORING_HUBS if h["region"].lower() == region.lower()), None)
    if hub is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"Region '{region}' not found.")
    return ingest_hub_observation(hub, force_refresh=force_refresh)


@router.get("/hubs/{region}/forecast", summary="Weather forecast for a monitoring hub region")
def get_hub_forecast(region: str, days: int = Query(7, ge=1, le=16)):
    hub = next((h for h in MONITORING_HUBS if h["region"].lower() == region.lower()), None)
    if hub is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"Region '{region}' not found.")
    return ingest_forecast(hub["lat"], hub["lon"], days=days)


# ---------------------------------------------------------------------------
# ML prediction with live data
# ---------------------------------------------------------------------------

@router.get("/predict/{region}", summary="Live landslide risk prediction using real environmental data")
def predict_risk_from_live_data(region: str):
    return run_live_prediction(region)


@router.get("/predict-all", summary="Landslide risk predictions for all monitoring hubs")
def predict_all_hubs():
    return run_all_hub_predictions()


# ---------------------------------------------------------------------------
# Landslide dataset validation
# ---------------------------------------------------------------------------

@router.get("/landslide-dataset/validate", summary="Validate historical landslide CSV")
def validate_dataset():
    return validate_landslide_csv()


# ---------------------------------------------------------------------------
# Pipeline health & data source dashboard
# ---------------------------------------------------------------------------

@router.get("/pipeline/health", summary="Data ingestion pipeline health & freshness dashboard")
def pipeline_health():
    return get_pipeline_health()
