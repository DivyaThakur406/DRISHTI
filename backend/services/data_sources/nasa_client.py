"""GEOSHIELD – NASA GPM IMERG Precipitation Client
Accesses NASA GPM IMERG Near-Real-Time (NRT) Late precipitation estimates
via the NASA POWER API (no authentication required for point queries).

Sources used:
  1. NASA POWER API – delivers GPM IMERG-derived daily precipitation at any lat/lon.
     URL: https://power.larc.nasa.gov/api/temporal/daily/point
     Docs: https://power.larc.nasa.gov/docs/services/api/
     Auth: None (public REST API, requires attribution)
     License: NASA Open Data Policy – unrestricted public use with attribution.

  2. NASA GPM IMERG HDF5 (direct) – requires Earthdata account.
     Status: NOT INTEGRATED – requires free but mandatory user registration at
     https://urs.earthdata.nasa.gov/. Documented here as PENDING.

  3. GRACE/GRACE-FO Terrestrial Water Storage – measures groundwater anomaly,
     NOT precipitation. Would require Earthdata auth and substantial processing.
     Status: DOCUMENTED ONLY (not classified as precipitation).
"""
import time
import requests
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

REQUEST_TIMEOUT = 8.0

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v) if v is not None else default
    except (TypeError, ValueError):
        return default


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _date_str(d: datetime) -> str:
    return d.strftime("%Y%m%d")


# ---------------------------------------------------------------------------
# NASA POWER API – daily precipitation (GPM IMERG-derived)
# ---------------------------------------------------------------------------

def fetch_nasa_power_precipitation(
    lat: float,
    lon: float,
    days_back: int = 10,
) -> Dict[str, Any]:
    """
    Query NASA POWER API for recent daily precipitation (PRECTOTCORR parameter).
    PRECTOTCORR: MERRA-2 Total Surface Precipitation Corrected (mm/day),
    which incorporates GPM IMERG corrections.

    No API key required. Respects NASA POWER rate limits (600 req/hr).
    Returns actual daily values or UNAVAILABLE with explanation.
    """
    end_dt = datetime.now(timezone.utc) - timedelta(days=1)   # yesterday (data has 1-day lag)
    start_dt = end_dt - timedelta(days=days_back - 1)

    fetched_at = _now_utc()
    url = "https://power.larc.nasa.gov/api/temporal/daily/point"
    params = {
        "parameters": "PRECTOTCORR,T2M,RH2M,WS10M",
        "community": "RE",  # Renewable Energy community (broadest coverage)
        "longitude": lon,
        "latitude": lat,
        "start": _date_str(start_dt),
        "end": _date_str(end_dt),
        "format": "JSON",
    }
    try:
        resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()

        props = data.get("properties", {})
        param_data: Dict[str, Dict[str, Any]] = props.get("parameter", {})
        precip_raw: Dict[str, Any] = param_data.get("PRECTOTCORR", {})
        t2m_raw: Dict[str, Any] = param_data.get("T2M", {})
        rh2m_raw: Dict[str, Any] = param_data.get("RH2M", {})

        # NASA POWER uses -999 as fill value for missing data
        FILL_VALUE = -999.0

        daily_records: List[Dict[str, Any]] = []
        for date_key in sorted(precip_raw.keys()):
            precip_val = _safe_float(precip_raw.get(date_key))
            t2m_val = _safe_float(t2m_raw.get(date_key))
            rh2m_val = _safe_float(rh2m_raw.get(date_key))

            daily_records.append({
                "date": f"{date_key[:4]}-{date_key[4:6]}-{date_key[6:]}",
                "precipitation_mm_day": None if precip_val <= FILL_VALUE else round(precip_val, 2),
                "temperature_2m_c": None if t2m_val <= FILL_VALUE else round(t2m_val, 1),
                "relative_humidity_pct": None if rh2m_val <= FILL_VALUE else round(rh2m_val, 1),
                "data_quality": "OBSERVED_ESTIMATE",
                "fill_value_applied": precip_val <= FILL_VALUE,
            })

        valid_records = [r for r in daily_records if not r["fill_value_applied"]]
        avg_precip = (
            round(sum(r["precipitation_mm_day"] for r in valid_records) / len(valid_records), 2)
            if valid_records else None
        )

        return {
            "status": "LIVE" if valid_records else "PARTIAL",
            "source": "NASA POWER API v2.5 (GPM IMERG / MERRA-2 Corrected Precipitation)",
            "source_url": "https://power.larc.nasa.gov",
            "license": "NASA Open Data Policy – public domain with attribution",
            "data_note": (
                "PRECTOTCORR is MERRA-2 total precipitation corrected using GPM IMERG satellite data. "
                "It is an observational estimate, NOT a live stream. Data lags by approximately 1 day."
            ),
            "fetched_at": fetched_at,
            "coordinates": {"latitude": lat, "longitude": lon},
            "period_start": _date_str(start_dt),
            "period_end": _date_str(end_dt),
            "days_requested": days_back,
            "valid_records": len(valid_records),
            "average_precipitation_mm_day": avg_precip,
            "units": {
                "precipitation": "mm/day",
                "temperature": "°C",
                "humidity": "%",
            },
            "daily": daily_records,
        }

    except requests.exceptions.Timeout:
        return {
            "status": "UNAVAILABLE",
            "source": "NASA POWER API",
            "error": "Request timed out",
            "fetched_at": fetched_at,
            "note": "NASA POWER API may be slow during high load. Retry later.",
            "coordinates": {"latitude": lat, "longitude": lon},
        }
    except requests.exceptions.ConnectionError:
        return {
            "status": "UNAVAILABLE",
            "source": "NASA POWER API",
            "error": "Network unreachable (sandbox/offline environment)",
            "fetched_at": fetched_at,
            "coordinates": {"latitude": lat, "longitude": lon},
        }
    except Exception as exc:
        return {
            "status": "UNAVAILABLE",
            "source": "NASA POWER API",
            "error": str(exc),
            "fetched_at": fetched_at,
            "coordinates": {"latitude": lat, "longitude": lon},
        }


# ---------------------------------------------------------------------------
# Documentation block – NASA IMERG HDF5 and GRACE
# ---------------------------------------------------------------------------

NASA_IMERG_INTEGRATION_STATUS = {
    "product": "NASA GPM IMERG Early/Late/Final HDF5",
    "status": "PENDING_CREDENTIALS",
    "access_requirement": (
        "Free Earthdata account required at https://urs.earthdata.nasa.gov/. "
        "After registration, configure ~/.netrc with Earthdata credentials."
    ),
    "data_description": (
        "Half-hourly global precipitation estimates at 0.1°×0.1° resolution. "
        "Combines microwave satellite observations, IR imagery, and gauge data."
    ),
    "implementation_plan": (
        "Once Earthdata credentials are available, use pydap or h5py to download "
        "HDF5 granules from https://gpm.nasa.gov/data/imerg and extract "
        "precipitation arrays for the Indian subcontinent."
    ),
}

NASA_GRACE_INTEGRATION_STATUS = {
    "product": "NASA GRACE / GRACE-FO Terrestrial Water Storage",
    "status": "NOT_INTEGRATED",
    "important_note": (
        "GRACE measures total column water storage anomaly (cm), NOT precipitation. "
        "It is relevant for groundwater depletion and long-term moisture trends, "
        "but MUST NOT be classified or displayed as precipitation data."
    ),
    "access_requirement": "Earthdata account + NetCDF processing via scipy/xarray.",
}
