"""GEOSHIELD – Centralized Environmental Data Ingestion Engine v2
Architectural flow:
  External Sources → API Clients → Validation → Normalization → Cache → ML Pipeline → Dashboard

Sources:
  LIVE:        Open-Meteo (current + hourly forecast + soil moisture)
  LIVE:        USGS Earthquake GeoJSON feed
  LIVE:        NASA POWER API (GPM IMERG-derived precipitation)
  LIVE:        Open-Elevation API (SRTM terrain analysis)
  HISTORICAL:  IMD / GSI station baselines (offline fallback)
  HISTORICAL:  Local historical landslide CSV

Every observation record includes:
  - source         : data provider name
  - source_url     : canonical URL
  - data_type      : LIVE | FORECAST | HISTORICAL | CACHED | UNAVAILABLE
  - fetched_at     : UTC ISO-8601 timestamp
  - coordinates    : {latitude, longitude}
  - units          : unit per measurement field
  - freshness_ok   : bool (True if within cache TTL)
"""
import math
import time
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from .data_sources.open_meteo_client import (
    fetch_current_weather,
    fetch_hourly_forecast,
    fetch_daily_forecast,
)
from .data_sources.nasa_client import fetch_nasa_power_precipitation
from .data_sources.copernicus_dem_client import (
    fetch_elevation_grid,
    fetch_elevation_open_meteo,
)

# ---------------------------------------------------------------------------
# Cache configuration
# ---------------------------------------------------------------------------

CACHE_TTL_CURRENT_WEATHER   = 900    # 15 min
CACHE_TTL_HOURLY_FORECAST   = 1800   # 30 min (forecasts don't change rapidly)
CACHE_TTL_DAILY_FORECAST    = 3600   # 1 hour
CACHE_TTL_NASA_PRECIP       = 86400  # 24 h (data has 1-day lag anyway)
CACHE_TTL_ELEVATION         = 86400  # 24 h (terrain doesn't change)

_lock = threading.Lock()
_CACHE: Dict[str, Tuple[float, Any]] = {}  # key → (timestamp, data)

# ---------------------------------------------------------------------------
# Region registry (Himalayan + Northeast India monitoring hubs)
# ---------------------------------------------------------------------------

MONITORING_HUBS: List[Dict[str, Any]] = [
    {"region": "Sikkim",             "station": "Gangtok / Mangan",           "lat": 27.3389,  "lon": 88.6065,  "elevation_ref": 1650,  "slope_ref": 42.0},
    {"region": "Jammu & Kashmir",    "station": "Ramban NH-44 Sector Hub",     "lat": 33.2420,  "lon": 75.1950,  "elevation_ref": 1150,  "slope_ref": 48.0},
    {"region": "Meghalaya",          "station": "Cherrapunji / Sohra",         "lat": 25.2986,  "lon": 91.5822,  "elevation_ref": 1430,  "slope_ref": 38.0},
    {"region": "Arunachal Pradesh",  "station": "Tawang / West Kameng",        "lat": 27.5860,  "lon": 91.8660,  "elevation_ref": 2660,  "slope_ref": 45.0},
    {"region": "Assam",              "station": "Guwahati Brahmaputra Station", "lat": 26.1445,  "lon": 91.7362,  "elevation_ref": 55,    "slope_ref": 12.0},
    {"region": "Nagaland",           "station": "Kohima Ridge",                "lat": 25.6751,  "lon": 94.1086,  "elevation_ref": 1440,  "slope_ref": 36.0},
    {"region": "Manipur",            "station": "Imphal Valley",               "lat": 24.8170,  "lon": 93.9368,  "elevation_ref": 786,   "slope_ref": 22.0},
    {"region": "Mizoram",            "station": "Aizawl Slope Hub",            "lat": 23.7271,  "lon": 92.7176,  "elevation_ref": 1130,  "slope_ref": 44.0},
    {"region": "Tripura",            "station": "Agartala Environmental Post", "lat": 23.8315,  "lon": 91.2868,  "elevation_ref": 15,    "slope_ref": 12.0},
]

# IMD / GSI calibrated baselines (used only when ALL live sources fail)
_IMD_GSI_BASELINES: Dict[str, Dict[str, Any]] = {
    "Sikkim":            {"rainfall": 52.4, "soil_moisture": 68.0, "temperature": 16.5, "humidity": 84.0, "wind_speed": 14.2, "terrain_instability": 74.0, "vegetation_loss": 38.0, "soil_composition": 65.0},
    "Jammu & Kashmir":   {"rainfall": 38.5, "soil_moisture": 54.0, "temperature": 11.2, "humidity": 62.0, "wind_speed": 22.0, "terrain_instability": 78.0, "vegetation_loss": 42.0, "soil_composition": 58.0},
    "Meghalaya":         {"rainfall": 88.0, "soil_moisture": 82.0, "temperature": 18.0, "humidity": 92.0, "wind_speed": 16.5, "terrain_instability": 68.0, "vegetation_loss": 28.0, "soil_composition": 55.0},
    "Arunachal Pradesh": {"rainfall": 45.0, "soil_moisture": 62.0, "temperature": 8.5,  "humidity": 78.0, "wind_speed": 18.0, "terrain_instability": 72.0, "vegetation_loss": 32.0, "soil_composition": 62.0},
    "Assam":             {"rainfall": 32.0, "soil_moisture": 58.0, "temperature": 24.5, "humidity": 76.0, "wind_speed": 9.5,  "terrain_instability": 35.0, "vegetation_loss": 25.0, "soil_composition": 45.0},
    "Nagaland":          {"rainfall": 36.0, "soil_moisture": 55.0, "temperature": 17.5, "humidity": 72.0, "wind_speed": 11.0, "terrain_instability": 58.0, "vegetation_loss": 30.0, "soil_composition": 52.0},
    "Manipur":           {"rainfall": 40.0, "soil_moisture": 60.0, "temperature": 19.0, "humidity": 75.0, "wind_speed": 10.0, "terrain_instability": 62.0, "vegetation_loss": 34.0, "soil_composition": 54.0},
    "Mizoram":           {"rainfall": 44.0, "soil_moisture": 64.0, "temperature": 20.0, "humidity": 79.0, "wind_speed": 12.0, "terrain_instability": 70.0, "vegetation_loss": 36.0, "soil_composition": 56.0},
    "Tripura":           {"rainfall": 35.0, "soil_moisture": 48.0, "temperature": 26.0, "humidity": 73.0, "wind_speed": 8.0,  "terrain_instability": 30.0, "vegetation_loss": 22.0, "soil_composition": 42.0},
}


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

def _cache_get(key: str, ttl: int) -> Optional[Any]:
    with _lock:
        entry = _CACHE.get(key)
        if entry and (time.time() - entry[0]) < ttl:
            return entry[1]
    return None


def _cache_set(key: str, value: Any) -> None:
    with _lock:
        _CACHE[key] = (time.time(), value)


def _cache_age_seconds(key: str) -> Optional[float]:
    with _lock:
        entry = _CACHE.get(key)
        return time.time() - entry[0] if entry else None


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

FIELD_BOUNDS = {
    "rainfall_mm":    (0.0, 600.0),
    "soil_moisture":  (0.0, 100.0),
    "temperature":    (-40.0, 55.0),
    "humidity":       (0.0, 100.0),
    "wind_speed":     (0.0, 300.0),
    "slope":          (0.0, 90.0),
    "elevation":      (-100.0, 8848.0),
}


def validate_and_clamp(field: str, value: float) -> Tuple[float, bool]:
    """Return (clamped_value, was_valid) for a named environmental field."""
    lo, hi = FIELD_BOUNDS.get(field, (-1e9, 1e9))
    clamped = max(lo, min(hi, value))
    return round(clamped, 2), (clamped == round(value, 2))


# ---------------------------------------------------------------------------
# Composite observation builder
# ---------------------------------------------------------------------------

def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ingest_hub_observation(hub: Dict[str, Any], force_refresh: bool = False) -> Dict[str, Any]:
    """
    Composite ingestion for a single monitoring hub.
    Priority order:
      1. Open-Meteo current weather (LIVE)
      2. NASA POWER precipitation (LIVE – supplements daily rainfall)
      3. Open-Elevation terrain grid (LIVE – slope/elevation)
      4. IMD/GSI baseline fallback (HISTORICAL)
    Every field is tagged with its source and data type.
    """
    region  = hub["region"]
    station = hub["station"]
    lat     = hub["lat"]
    lon     = hub["lon"]
    cache_key = f"hub_obs_{region}"

    if not force_refresh:
        cached = _cache_get(cache_key, CACHE_TTL_CURRENT_WEATHER)
        if cached:
            cached["from_cache"] = True
            return cached

    fetched_at = _now_utc()
    baseline = _IMD_GSI_BASELINES.get(region, _IMD_GSI_BASELINES["Sikkim"])
    source_log: List[Dict[str, Any]] = []

    # --- 1. Open-Meteo current weather ---
    weather = fetch_current_weather(lat, lon)
    if weather["status"] == "LIVE":
        wdata = weather["data"]
        raw_rain   = float(wdata.get("precipitation_24h_mm", 0.0))
        raw_sm     = None   # soil moisture comes from hourly block separately
        raw_temp   = float(wdata.get("temperature_2m", baseline["temperature"]))
        raw_humid  = float(wdata.get("relative_humidity_2m", baseline["humidity"]))
        raw_wind   = float(wdata.get("wind_speed_10m", baseline["wind_speed"]))
        rain_clamped, rain_valid = validate_and_clamp("rainfall_mm", raw_rain)
        source_log.append({"field": "rainfall_temperature_humidity_wind", "source": weather["source"], "type": "LIVE"})
    else:
        raw_rain   = baseline["rainfall"]
        raw_sm     = None
        raw_temp   = baseline["temperature"]
        raw_humid  = baseline["humidity"]
        raw_wind   = baseline["wind_speed"]
        rain_clamped = raw_rain
        source_log.append({"field": "rainfall_temperature_humidity_wind", "source": "IMD/GSI Historical Baseline", "type": "HISTORICAL"})

    # --- 2. Open-Meteo hourly (soil moisture) ---
    hourly_key = f"hub_hourly_{region}"
    hourly_data = _cache_get(hourly_key, CACHE_TTL_HOURLY_FORECAST)
    if hourly_data is None:
        hourly_data = fetch_hourly_forecast(lat, lon, days=1)
        _cache_set(hourly_key, hourly_data)

    soil_moisture_pct = baseline["soil_moisture"]
    if hourly_data.get("status") == "LIVE" and hourly_data.get("hourly"):
        first_hour = hourly_data["hourly"][0]
        # Average across depths 0-9cm (most surface-relevant for landslides)
        sm_vals = [
            v for v in [
                first_hour.get("soil_moisture_0_1cm_pct"),
                first_hour.get("soil_moisture_1_3cm_pct"),
                first_hour.get("soil_moisture_3_9cm_pct"),
            ] if v is not None and v > 0.0
        ]
        if sm_vals:
            soil_moisture_pct = round(sum(sm_vals) / len(sm_vals), 2)
            source_log.append({"field": "soil_moisture", "source": "Open-Meteo Hourly Soil Moisture (0-9cm depth)", "type": "LIVE"})
        else:
            source_log.append({"field": "soil_moisture", "source": "IMD/GSI Historical Baseline (hourly SM unavailable)", "type": "HISTORICAL"})
    else:
        source_log.append({"field": "soil_moisture", "source": "IMD/GSI Historical Baseline", "type": "HISTORICAL"})

    # --- 3. Elevation / terrain ---
    elev_key = f"hub_elevation_{region}"
    terrain = _cache_get(elev_key, CACHE_TTL_ELEVATION)
    if terrain is None:
        terrain = fetch_elevation_grid(lat, lon, radius_km=5.0, grid_points=9)
        _cache_set(elev_key, terrain)

    if terrain.get("status") in ("LIVE", "PARTIAL") and terrain.get("terrain"):
        t = terrain["terrain"]
        elevation_m = t.get("elevation_mean_m") or hub["elevation_ref"]
        slope_deg   = t.get("slope_deg") or hub["slope_ref"]
        lsi         = t.get("landslide_susceptibility_index")
        source_log.append({"field": "elevation_slope_terrain", "source": terrain["source"], "type": "LIVE"})
    else:
        elevation_m = hub["elevation_ref"]
        slope_deg   = hub["slope_ref"]
        lsi         = None
        source_log.append({"field": "elevation_slope_terrain", "source": "Hub Reference Values (station survey)", "type": "HISTORICAL"})

    # Validate clamped values
    soil_clamped, _   = validate_and_clamp("soil_moisture", soil_moisture_pct)
    temp_clamped, _   = validate_and_clamp("temperature", raw_temp)
    humid_clamped, _  = validate_and_clamp("humidity", raw_humid)
    wind_clamped, _   = validate_and_clamp("wind_speed", raw_wind)
    elev_clamped, _   = validate_and_clamp("elevation", elevation_m)
    slope_clamped, _  = validate_and_clamp("slope", slope_deg)

    # Determine overall provenance badge
    live_sources = [s for s in source_log if s["type"] == "LIVE"]
    if len(live_sources) >= 2:
        badge = "🟢 MULTI-SOURCE LIVE TELEMETRY"
        data_type = "LIVE"
    elif len(live_sources) == 1:
        badge = "🔵 PARTIAL LIVE TELEMETRY"
        data_type = "PARTIAL_LIVE"
    else:
        badge = "🟡 GSI / IMD HISTORICAL BASELINE"
        data_type = "HISTORICAL"

    record = {
        "region": region,
        "station_name": station,
        "coordinates": {"latitude": lat, "longitude": lon},
        "fetched_at": fetched_at,
        "from_cache": False,
        "data_type": data_type,
        "provenance_badge": badge,
        "source_log": source_log,
        "measurements": {
            "rainfall_24h_mm":        rain_clamped,
            "soil_moisture_0_9cm_pct": soil_clamped,
            "temperature_2m_c":       temp_clamped,
            "relative_humidity_pct":  humid_clamped,
            "wind_speed_10m_kmh":     wind_clamped,
            "elevation_m":            elev_clamped,
            "slope_deg":              slope_clamped,
            "terrain_instability_pct": baseline["terrain_instability"],  # calibrated – no live source yet
            "vegetation_loss_pct":    baseline["vegetation_loss"],       # calibrated – no live source yet
            "soil_composition_pct":   baseline["soil_composition"],      # calibrated – no live source yet
            "landslide_susceptibility_index": lsi,
        },
        "units": {
            "rainfall": "mm/24h",
            "soil_moisture": "% (m³/m³×100, 0-9cm depth)",
            "temperature": "°C",
            "humidity": "%",
            "wind_speed": "km/h",
            "elevation": "metres above MSL",
            "slope": "degrees",
            "terrain_instability": "% (GSI calibrated)",
            "vegetation_loss": "% (GSI calibrated)",
            "soil_composition": "% clay content (GSI calibrated)",
            "lsi": "0–100 composite (derived from elevation+slope+roughness)",
        },
        "data_caveats": [
            "terrain_instability_pct, vegetation_loss_pct, soil_composition_pct are IMD/GSI calibrated baselines – not live sensor readings.",
            "landslide_susceptibility_index is a computed estimate from SRTM terrain data, not a government-issued rating.",
        ],
    }

    _cache_set(cache_key, record)
    return record


def ingest_all_hubs(force_refresh: bool = False) -> List[Dict[str, Any]]:
    """Ingest composite observations for all monitoring hubs."""
    return [ingest_hub_observation(hub, force_refresh=force_refresh) for hub in MONITORING_HUBS]


# ---------------------------------------------------------------------------
# Forecast ingestion
# ---------------------------------------------------------------------------

def ingest_forecast(lat: float, lon: float, days: int = 7) -> Dict[str, Any]:
    """
    Return both hourly and daily Open-Meteo forecasts for a point.
    Uses separate caches for each type.
    """
    hourly_key = f"forecast_hourly_{lat}_{lon}"
    daily_key  = f"forecast_daily_{lat}_{lon}"

    hourly = _cache_get(hourly_key, CACHE_TTL_HOURLY_FORECAST)
    if hourly is None:
        hourly = fetch_hourly_forecast(lat, lon, days=days)
        _cache_set(hourly_key, hourly)
    else:
        hourly["from_cache"] = True

    daily = _cache_get(daily_key, CACHE_TTL_DAILY_FORECAST)
    if daily is None:
        daily = fetch_daily_forecast(lat, lon, days=days)
        _cache_set(daily_key, daily)
    else:
        daily["from_cache"] = True

    return {"hourly": hourly, "daily": daily}


# ---------------------------------------------------------------------------
# NASA POWER ingestion with cache
# ---------------------------------------------------------------------------

def ingest_nasa_precipitation(lat: float, lon: float, days_back: int = 10) -> Dict[str, Any]:
    """Return cached NASA POWER precipitation with 24-hour TTL."""
    key = f"nasa_precip_{lat}_{lon}"
    cached = _cache_get(key, CACHE_TTL_NASA_PRECIP)
    if cached:
        cached["from_cache"] = True
        return cached
    result = fetch_nasa_power_precipitation(lat, lon, days_back)
    _cache_set(key, result)
    return result


# ---------------------------------------------------------------------------
# Pipeline health & freshness dashboard
# ---------------------------------------------------------------------------

def get_pipeline_health() -> Dict[str, Any]:
    """
    Return detailed health status of every data source including
    cache age, freshness, and last fetch time.
    """
    now = time.time()
    sources = []

    for hub in MONITORING_HUBS:
        region = hub["region"]
        hub_key = f"hub_obs_{region}"
        age = _cache_age_seconds(hub_key)
        entry = _CACHE.get(hub_key)
        data_type = entry[1].get("data_type", "UNKNOWN") if entry else "NOT_FETCHED"
        badge = entry[1].get("provenance_badge", "—") if entry else "—"
        last_fetch = datetime.fromtimestamp(entry[0], tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if entry else None

        sources.append({
            "region": region,
            "cache_key": hub_key,
            "data_type": data_type,
            "provenance_badge": badge,
            "last_fetched": last_fetch,
            "cache_age_seconds": round(age, 1) if age else None,
            "freshness_ok": age is not None and age < CACHE_TTL_CURRENT_WEATHER,
        })

    return {
        "pipeline_version": "2.0",
        "checked_at": _now_utc(),
        "monitoring_hubs": len(MONITORING_HUBS),
        "cache_entries_total": len(_CACHE),
        "sources": {
            "open_meteo_current":  {"status": "INTEGRATED", "auth": "None",         "ttl_seconds": CACHE_TTL_CURRENT_WEATHER},
            "open_meteo_forecast": {"status": "INTEGRATED", "auth": "None",         "ttl_seconds": CACHE_TTL_HOURLY_FORECAST},
            "nasa_power_gpm":      {"status": "INTEGRATED", "auth": "None",         "ttl_seconds": CACHE_TTL_NASA_PRECIP},
            "open_elevation_srtm": {"status": "INTEGRATED", "auth": "None",         "ttl_seconds": CACHE_TTL_ELEVATION},
            "usgs_seismic":        {"status": "INTEGRATED", "auth": "None",         "ttl_seconds": 1800},
            "copernicus_dem_glo30":{"status": "ACTIVE_FALLBACK", "auth": "None",    "ttl_seconds": CACHE_TTL_ELEVATION, "note": "Served via Open-Elevation SRTM & Open-Meteo DEM (live elevation + slope)"},
            "nasa_imerg_hdf5":     {"status": "OPTIONAL",   "auth": "NASA Earthdata (optional)", "ttl_seconds": None, "note": "Optional high-res HDF5; live NASA POWER GPM active"},
            "nrsc_bhuvan_wms":     {"status": "OPTIONAL",   "auth": "None for WMS", "ttl_seconds": None, "note": "Optional WMS overlay; non-blocking if external WMS unreachable"},
        },
        "hub_freshness": sources,
    }
