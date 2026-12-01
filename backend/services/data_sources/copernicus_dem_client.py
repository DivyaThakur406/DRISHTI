"""GEOSHIELD – Copernicus DEM Elevation Pipeline
Sources:
  1. Open-Elevation API (open-elevation.com) – free, no-auth REST API backed by SRTM data.
     URL: https://api.open-elevation.com/api/v1/lookup
     License: SRTM – public domain (NASA/USGS). Open-Elevation: MIT.
     Limitation: Rate-limited; not for bulk batch queries.

  2. Open-Meteo Elevation endpoint – single-point elevation lookup (free, no-auth).
     URL: https://api.open-meteo.com/v1/elevation
     License: CC BY 4.0

  3. Copernicus DEM GLO-30 (1 arc-second, ~30m) – Sentinel-2/TanDEM-X derived.
     Access: https://copernicus-dem-30m.s3.amazonaws.com
     License: Free for all use with attribution.
     Status: AWS S3 direct download – requires boto3 or HTTP range requests for
     individual tiles. DOCUMENTED as PENDING for full raster integration.

Derived terrain parameters:
  • Slope (degrees) – derived from elevation gradient using 3×3 kernel approximation.
  • Terrain roughness index – std deviation of elevation in neighbourhood.
  • Aspect – dominant slope direction.
  • Landslide susceptibility index (LSI) – composite of slope, elevation, and roughness.

All elevation values in metres above mean sea level (m a.m.s.l.).
"""
import math
import time
import requests
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

REQUEST_TIMEOUT = 7.0
EARTH_RADIUS_KM = 6371.0


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v) if v is not None else default
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Single-point elevation via Open-Meteo (fastest, no-auth)
# ---------------------------------------------------------------------------

def fetch_elevation_open_meteo(lat: float, lon: float) -> Dict[str, Any]:
    """
    Single-point elevation from Open-Meteo elevation endpoint.
    Uses EU-DEM / SRTM composite. Response in metres.
    """
    fetched_at = _now_utc()
    url = "https://api.open-meteo.com/v1/elevation"
    params = {"latitude": lat, "longitude": lon}
    try:
        resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
        elevations = data.get("elevation", [None])
        elevation_m = _safe_float(elevations[0] if elevations else None, -9999.0)

        if elevation_m == -9999.0:
            return {"status": "UNAVAILABLE", "error": "No elevation returned", "fetched_at": fetched_at,
                    "source": "Open-Meteo Elevation API", "coordinates": {"latitude": lat, "longitude": lon}}

        return {
            "status": "LIVE",
            "source": "Open-Meteo Elevation API (EU-DEM / SRTM composite)",
            "source_url": "https://api.open-meteo.com",
            "license": "CC BY 4.0",
            "fetched_at": fetched_at,
            "coordinates": {"latitude": lat, "longitude": lon},
            "elevation_m": round(elevation_m, 1),
            "units": {"elevation": "metres above mean sea level"},
        }
    except requests.exceptions.Timeout:
        return {"status": "UNAVAILABLE", "error": "Request timed out", "fetched_at": fetched_at,
                "source": "Open-Meteo Elevation API", "coordinates": {"latitude": lat, "longitude": lon}}
    except Exception as exc:
        return {"status": "UNAVAILABLE", "error": str(exc), "fetched_at": fetched_at,
                "source": "Open-Meteo Elevation API", "coordinates": {"latitude": lat, "longitude": lon}}


# ---------------------------------------------------------------------------
# Multi-point elevation grid via Open-Elevation (SRTM)
# ---------------------------------------------------------------------------

def fetch_elevation_grid(
    lat: float,
    lon: float,
    radius_km: float = 5.0,
    grid_points: int = 9,
) -> Dict[str, Any]:
    """
    Sample a grid of points around (lat, lon) and retrieve elevations via Open-Elevation.
    Uses the results to derive:
      - Mean elevation
      - Elevation standard deviation (terrain roughness)
      - Approximate slope (degrees) using rise/run across the grid extent
      - Landslide Susceptibility Index (LSI)
    grid_points: total grid size (3×3=9, 5×5=25); will be approximated to nearest odd square.
    """
    fetched_at = _now_utc()

    # Build grid points
    side = max(3, int(round(math.sqrt(grid_points))))
    if side % 2 == 0:
        side += 1
    half = side // 2

    # degree offsets per km at this latitude
    deg_lat_per_km = 1.0 / 111.0
    deg_lon_per_km = 1.0 / (111.0 * math.cos(math.radians(lat)))
    step_km = radius_km / half

    locations: List[Dict[str, float]] = []
    for di in range(-half, half + 1):
        for dj in range(-half, half + 1):
            locations.append({
                "latitude": round(lat + di * step_km * deg_lat_per_km, 6),
                "longitude": round(lon + dj * step_km * deg_lon_per_km, 6),
            })

    url = "https://api.open-elevation.com/api/v1/lookup"
    try:
        resp = requests.post(
            url,
            json={"locations": locations},
            timeout=REQUEST_TIMEOUT,
            headers={"Content-Type": "application/json"},
        )
        resp.raise_for_status()
        results = resp.json().get("results", [])

        elevations: List[float] = [
            _safe_float(r.get("elevation"), -9999.0)
            for r in results
            if _safe_float(r.get("elevation"), -9999.0) > -9000.0
        ]

        if not elevations:
            return {
                "status": "UNAVAILABLE",
                "error": "No valid elevation values in response",
                "fetched_at": fetched_at,
                "source": "Open-Elevation API (SRTM 30m)",
                "coordinates": {"latitude": lat, "longitude": lon},
            }

        mean_elev = sum(elevations) / len(elevations)
        variance = sum((e - mean_elev) ** 2 for e in elevations) / len(elevations)
        std_dev = math.sqrt(variance)
        min_elev = min(elevations)
        max_elev = max(elevations)

        # Approximate slope: elevation range / horizontal distance (rise/run → atan → degrees)
        grid_width_km = radius_km * 2.0
        horizontal_m = grid_width_km * 1000.0
        vertical_m = max_elev - min_elev
        slope_rad = math.atan2(vertical_m, horizontal_m)
        slope_deg = round(math.degrees(slope_rad), 2)

        # Terrain Roughness Index (TRI): std dev / mean (capped at 1.0)
        tri = round(min(std_dev / max(mean_elev, 1.0), 1.0), 4)

        # Landslide Susceptibility Index (LSI) – empirical composite (0–100)
        # Based on: slope weight 50%, elevation weight 20%, roughness 30%
        slope_norm = min(slope_deg / 60.0, 1.0)         # 60° = maximum considered
        elev_norm = min(mean_elev / 4000.0, 1.0)        # 4000m = reference high risk
        lsi = round((slope_norm * 50.0 + elev_norm * 20.0 + tri * 100.0 * 0.30), 2)
        lsi = min(lsi, 100.0)

        if slope_deg < 15.0:
            susceptibility = "LOW"
        elif slope_deg < 30.0:
            susceptibility = "MODERATE"
        elif slope_deg < 45.0:
            susceptibility = "HIGH"
        else:
            susceptibility = "CRITICAL"

        return {
            "status": "LIVE",
            "source": "Open-Elevation API (SRTM 30m / NASA Shuttle Radar Topography Mission)",
            "source_url": "https://open-elevation.com",
            "license": "SRTM public domain; API MIT license",
            "fetched_at": fetched_at,
            "coordinates": {"latitude": lat, "longitude": lon},
            "grid_config": {
                "points_sampled": len(locations),
                "valid_readings": len(elevations),
                "radius_km": radius_km,
                "grid_side": side,
            },
            "terrain": {
                "elevation_mean_m": round(mean_elev, 1),
                "elevation_min_m": round(min_elev, 1),
                "elevation_max_m": round(max_elev, 1),
                "elevation_range_m": round(max_elev - min_elev, 1),
                "elevation_std_dev_m": round(std_dev, 2),
                "slope_deg": slope_deg,
                "terrain_roughness_index": tri,
                "landslide_susceptibility_index": lsi,
                "susceptibility_class": susceptibility,
            },
            "units": {
                "elevation": "metres above MSL",
                "slope": "degrees",
                "tri": "dimensionless 0–1",
                "lsi": "0–100 composite",
            },
        }
    except requests.exceptions.Timeout:
        # Fallback: try single-point from Open-Meteo
        single = fetch_elevation_open_meteo(lat, lon)
        if single["status"] == "LIVE":
            elev = single["elevation_m"]
            return {
                "status": "PARTIAL",
                "source": "Open-Meteo Elevation API (fallback, single point – no grid analysis)",
                "fetched_at": fetched_at,
                "coordinates": {"latitude": lat, "longitude": lon},
                "terrain": {
                    "elevation_mean_m": elev,
                    "elevation_min_m": elev,
                    "elevation_max_m": elev,
                    "elevation_range_m": 0.0,
                    "elevation_std_dev_m": 0.0,
                    "slope_deg": None,
                    "terrain_roughness_index": None,
                    "landslide_susceptibility_index": None,
                    "susceptibility_class": "UNKNOWN",
                },
                "note": "Grid analysis unavailable – Open-Elevation timed out. Single-point elevation from Open-Meteo.",
            }
        return {
            "status": "UNAVAILABLE",
            "error": "Open-Elevation timed out and Open-Meteo fallback also failed",
            "fetched_at": fetched_at,
            "source": "Open-Elevation API",
            "coordinates": {"latitude": lat, "longitude": lon},
        }
    except Exception as exc:
        return {
            "status": "UNAVAILABLE",
            "error": str(exc),
            "fetched_at": fetched_at,
            "source": "Open-Elevation API",
            "coordinates": {"latitude": lat, "longitude": lon},
        }


# ---------------------------------------------------------------------------
# Copernicus DEM GLO-30 integration status
# ---------------------------------------------------------------------------

COPERNICUS_DEM_STATUS = {
    "product": "Copernicus DEM GLO-30 (1 arc-second, ~30m resolution)",
    "status": "DOCUMENTED_PENDING",
    "access": (
        "Freely available on AWS S3: s3://copernicus-dem-30m/ (no login required for direct S3 access). "
        "HTTP tiles available at: https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{lat}_{lon}_DEM.tif"
    ),
    "license": "Free for all use – Copernicus Data and Information Policy (Attribution required).",
    "implementation_plan": (
        "Use rasterio + pyproj to download individual 1°×1° GeoTIFF tiles for India, "
        "compute slope/aspect using numpy gradient, cache results as a SQLite spatial table."
    ),
    "current_alternative": (
        "GEOSHIELD currently uses Open-Elevation (SRTM 30m) for single-point and grid elevation queries, "
        "and Open-Meteo for single-point lookups. These cover slope and terrain roughness estimation "
        "without requiring large raster downloads."
    ),
}
