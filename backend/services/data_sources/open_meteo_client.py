"""GEOSHIELD – Open-Meteo API Client
Covers:
  • Current weather observations   (no-auth, free tier)
  • 7-day hourly forecast           (no-auth, free tier)
  • Soil-moisture variables         (via hourly block)
  • Precipitation probability       (via hourly block)
API base: https://api.open-meteo.com/v1/forecast
Docs:     https://open-meteo.com/en/docs
License:  CC BY 4.0 – attribution required; no commercial restrictions for public safety use.
"""
import copy
import time
import requests
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

REQUEST_TIMEOUT = 6.0  # seconds
CACHE_TTL_SECONDS = 900  # 15 minutes
_OPEN_METEO_CACHE: Dict[str, tuple[float, Dict[str, Any]]] = {}


def _cache_lookup(key: str, allow_stale: bool = False) -> Optional[Dict[str, Any]]:
    entry = _OPEN_METEO_CACHE.get(key)
    if not entry:
        return None
    ts, payload = entry
    if allow_stale or (time.time() - ts) < CACHE_TTL_SECONDS:
        return copy.deepcopy(payload)
    return None


def _cache_store(key: str, payload: Dict[str, Any]) -> None:
    _OPEN_METEO_CACHE[key] = (time.time(), copy.deepcopy(payload))


def _get_with_retry(url: str, params: Dict[str, Any]) -> requests.Response:
    """Perform GET with single backoff retry on HTTP 429 Too Many Requests."""
    resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    if resp.status_code == 429:
        time.sleep(0.8)
        resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Current weather
# ---------------------------------------------------------------------------

def fetch_current_weather(lat: float, lon: float) -> Dict[str, Any]:
    """
    Fetch current weather conditions from Open-Meteo.
    Returns a standardised dict with provenance fields.
    Always returns a dict – falls back to UNAVAILABLE on network error.
    """
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": [
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation",
            "rain",
            "wind_speed_10m",
            "wind_direction_10m",
            "apparent_temperature",
            "weather_code",
        ],
        "daily": ["precipitation_sum", "precipitation_hours"],
        "timezone": "auto",
        "forecast_days": 1,
    }
    cache_key = f"current:{round(lat, 3)}:{round(lon, 3)}"
    cached = _cache_lookup(cache_key, allow_stale=False)
    if cached is not None:
        cached["from_cache"] = True
        return cached

    fetched_at = _now_utc()
    try:
        resp = _get_with_retry(url, params)
        data = resp.json()

        cur = data.get("current", {})
        daily = data.get("daily", {})

        # 24-hour precipitation: prefer daily sum, fall back to current reading
        precip_daily = daily.get("precipitation_sum", [None])[0]
        precip_24h = _safe_float(precip_daily) if precip_daily is not None \
            else _safe_float(cur.get("rain", cur.get("precipitation", 0.0))) * 12.0

        payload = {
            "status": "LIVE",
            "source": "Open-Meteo Current Weather API (ECMWF / ICON)",
            "source_url": "https://api.open-meteo.com",
            "license": "CC BY 4.0",
            "fetched_at": fetched_at,
            "observation_time": cur.get("time", fetched_at),
            "coordinates": {"latitude": lat, "longitude": lon},
            "units": {
                "temperature": "°C",
                "precipitation": "mm/24h",
                "humidity": "%",
                "wind_speed": "km/h",
                "wind_direction": "degrees",
            },
            "data": {
                "temperature_2m": _safe_float(cur.get("temperature_2m"), 20.0),
                "apparent_temperature": _safe_float(cur.get("apparent_temperature"), 20.0),
                "relative_humidity_2m": _safe_float(cur.get("relative_humidity_2m"), 70.0),
                "precipitation_24h_mm": round(precip_24h, 2),
                "rain_mm": _safe_float(cur.get("rain", 0.0)),
                "wind_speed_10m": _safe_float(cur.get("wind_speed_10m"), 0.0),
                "wind_direction_10m": _safe_float(cur.get("wind_direction_10m"), 0.0),
                "weather_code": cur.get("weather_code"),
                "precipitation_hours_today": _safe_float(
                    (daily.get("precipitation_hours") or [None])[0], 0.0
                ),
            },
        }
        _cache_store(cache_key, payload)
        return payload
    except requests.exceptions.HTTPError as exc:
        stale = _cache_lookup(cache_key, allow_stale=True)
        is_429 = exc.response is not None and exc.response.status_code == 429
        if stale is not None:
            stale["status"] = "CACHED"
            stale["stale"] = True
            stale["rate_limit_notice"] = (
                f"Open-Meteo rate limit (HTTP 429); serving cached observation from {stale.get('fetched_at')}."
                if is_429 else f"Open-Meteo HTTP error ({exc}); serving cached observation."
            )
            return stale
        return {
            "status": "RATE_LIMITED" if is_429 else "UNAVAILABLE",
            "error": "Open-Meteo rate-limited (HTTP 429 Too Many Requests). Try again in a few minutes." if is_429 else str(exc),
            "fetched_at": fetched_at,
            "source": "Open-Meteo Current Weather API",
            "coordinates": {"latitude": lat, "longitude": lon},
        }
    except requests.exceptions.Timeout:
        stale = _cache_lookup(cache_key, allow_stale=True)
        if stale is not None:
            stale["status"] = "CACHED"
            stale["stale"] = True
            stale["rate_limit_notice"] = "Open-Meteo request timed out; serving cached observation."
            return stale
        return {"status": "UNAVAILABLE", "error": "Request timed out", "fetched_at": fetched_at,
                "source": "Open-Meteo Current Weather API", "coordinates": {"latitude": lat, "longitude": lon}}
    except requests.exceptions.ConnectionError:
        stale = _cache_lookup(cache_key, allow_stale=True)
        if stale is not None:
            stale["status"] = "CACHED"
            stale["stale"] = True
            stale["rate_limit_notice"] = "Open-Meteo network unreachable; serving cached observation."
            return stale
        return {"status": "UNAVAILABLE", "error": "Network unreachable", "fetched_at": fetched_at,
                "source": "Open-Meteo Current Weather API", "coordinates": {"latitude": lat, "longitude": lon}}
    except Exception as exc:
        return {"status": "UNAVAILABLE", "error": str(exc), "fetched_at": fetched_at,
                "source": "Open-Meteo Current Weather API", "coordinates": {"latitude": lat, "longitude": lon}}


# ---------------------------------------------------------------------------
# Hourly forecast (7 days)
# ---------------------------------------------------------------------------

def fetch_hourly_forecast(lat: float, lon: float, days: int = 7) -> Dict[str, Any]:
    """
    Retrieve hourly forecast for `days` days (max 16).
    Includes rainfall, precipitation probability, temperature, humidity,
    wind, and soil moisture at multiple depths.
    """
    days = max(1, min(days, 16))
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "hourly": [
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation_probability",
            "precipitation",
            "rain",
            "wind_speed_10m",
            "wind_direction_10m",
            "soil_moisture_0_to_1cm",
            "soil_moisture_1_to_3cm",
            "soil_moisture_3_to_9cm",
            "soil_moisture_9_to_27cm",
            "soil_temperature_0cm",
        ],
        "timezone": "auto",
        "forecast_days": days,
    }
    cache_key = f"hourly:{round(lat, 3)}:{round(lon, 3)}:{days}"
    cached = _cache_lookup(cache_key, allow_stale=False)
    if cached is not None:
        cached["from_cache"] = True
        return cached

    fetched_at = _now_utc()
    try:
        resp = _get_with_retry(url, params)
        data = resp.json()
        hourly = data.get("hourly", {})
        times: List[str] = hourly.get("time", [])

        # Build structured hourly records
        records: List[Dict[str, Any]] = []
        for i, t in enumerate(times):
            def _h(key: str, default: float = 0.0) -> float:
                val = hourly.get(key)
                return _safe_float(val[i] if val and i < len(val) else None, default)

            # soil moisture m³/m³ → % (multiply by 100)
            sm_0_1   = round(_h("soil_moisture_0_to_1cm",   0.0) * 100.0, 2)
            sm_1_3   = round(_h("soil_moisture_1_to_3cm",   0.0) * 100.0, 2)
            sm_3_9   = round(_h("soil_moisture_3_to_9cm",   0.0) * 100.0, 2)
            sm_9_27  = round(_h("soil_moisture_9_to_27cm",  0.0) * 100.0, 2)

            records.append({
                "time": t,
                "temperature_2m": round(_h("temperature_2m", 20.0), 1),
                "relative_humidity_2m": round(_h("relative_humidity_2m", 70.0), 1),
                "precipitation_mm": round(_h("precipitation", 0.0), 2),
                "rain_mm": round(_h("rain", 0.0), 2),
                "precipitation_probability_pct": round(_h("precipitation_probability", 0.0), 1),
                "wind_speed_10m_kmh": round(_h("wind_speed_10m", 0.0), 1),
                "wind_direction_10m_deg": round(_h("wind_direction_10m", 0.0), 1),
                "soil_moisture_0_1cm_pct": sm_0_1,
                "soil_moisture_1_3cm_pct": sm_1_3,
                "soil_moisture_3_9cm_pct": sm_3_9,
                "soil_moisture_9_27cm_pct": sm_9_27,
                "soil_temperature_0cm_c": round(_h("soil_temperature_0cm", 15.0), 1),
            })

        payload = {
            "status": "LIVE",
            "source": "Open-Meteo Hourly Forecast API (ECMWF / ICON)",
            "source_url": "https://api.open-meteo.com",
            "license": "CC BY 4.0",
            "fetched_at": fetched_at,
            "coordinates": {"latitude": lat, "longitude": lon},
            "forecast_days": days,
            "hourly_count": len(records),
            "units": {
                "temperature": "°C",
                "precipitation": "mm/h",
                "humidity": "%",
                "wind_speed": "km/h",
                "wind_direction": "degrees",
                "soil_moisture": "% (m³/m³ × 100)",
                "soil_temperature": "°C",
                "precipitation_probability": "%",
            },
            "hourly": records,
        }
        _cache_store(cache_key, payload)
        return payload
    except requests.exceptions.HTTPError as exc:
        stale = _cache_lookup(cache_key, allow_stale=True)
        is_429 = exc.response is not None and exc.response.status_code == 429
        if stale is not None:
            stale["status"] = "CACHED"
            stale["stale"] = True
            stale["rate_limit_notice"] = (
                f"Open-Meteo rate limit (HTTP 429); serving cached hourly forecast from {stale.get('fetched_at')}."
                if is_429 else f"Open-Meteo HTTP error ({exc}); serving cached hourly forecast."
            )
            return stale
        return {
            "status": "RATE_LIMITED" if is_429 else "UNAVAILABLE",
            "error": "Open-Meteo rate-limited (HTTP 429 Too Many Requests). Try again in a few minutes." if is_429 else str(exc),
            "fetched_at": fetched_at,
            "source": "Open-Meteo Hourly Forecast API",
            "coordinates": {"latitude": lat, "longitude": lon},
        }
    except requests.exceptions.Timeout:
        stale = _cache_lookup(cache_key, allow_stale=True)
        if stale is not None:
            stale["status"] = "CACHED"
            stale["stale"] = True
            stale["rate_limit_notice"] = "Open-Meteo request timed out; serving cached hourly forecast."
            return stale
        return {"status": "UNAVAILABLE", "error": "Request timed out", "fetched_at": fetched_at,
                "source": "Open-Meteo Hourly Forecast API", "coordinates": {"latitude": lat, "longitude": lon}}
    except requests.exceptions.ConnectionError:
        stale = _cache_lookup(cache_key, allow_stale=True)
        if stale is not None:
            stale["status"] = "CACHED"
            stale["stale"] = True
            stale["rate_limit_notice"] = "Open-Meteo network unreachable; serving cached hourly forecast."
            return stale
        return {"status": "UNAVAILABLE", "error": "Network unreachable", "fetched_at": fetched_at,
                "source": "Open-Meteo Hourly Forecast API", "coordinates": {"latitude": lat, "longitude": lon}}
    except Exception as exc:
        return {"status": "UNAVAILABLE", "error": str(exc), "fetched_at": fetched_at,
                "source": "Open-Meteo Hourly Forecast API", "coordinates": {"latitude": lat, "longitude": lon}}


# ---------------------------------------------------------------------------
# Daily forecast summary
# ---------------------------------------------------------------------------

def fetch_daily_forecast(lat: float, lon: float, days: int = 7) -> Dict[str, Any]:
    """
    Retrieve daily aggregated forecast for `days` days.
    Includes max/min temperature, total precipitation, max precipitation probability,
    dominant wind direction and sunrise/sunset.
    """
    days = max(1, min(days, 16))
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": [
            "temperature_2m_max",
            "temperature_2m_min",
            "precipitation_sum",
            "rain_sum",
            "precipitation_hours",
            "precipitation_probability_max",
            "wind_speed_10m_max",
            "wind_direction_10m_dominant",
            "sunrise",
            "sunset",
        ],
        "timezone": "auto",
        "forecast_days": days,
    }
    cache_key = f"daily:{round(lat, 3)}:{round(lon, 3)}:{days}"
    cached = _cache_lookup(cache_key, allow_stale=False)
    if cached is not None:
        cached["from_cache"] = True
        return cached

    fetched_at = _now_utc()
    try:
        resp = _get_with_retry(url, params)
        data = resp.json()
        daily = data.get("daily", {})
        times: List[str] = daily.get("time", [])

        records: List[Dict[str, Any]] = []
        for i, t in enumerate(times):
            def _d(key: str, default: float = 0.0):
                val = daily.get(key)
                v = val[i] if val and i < len(val) else None
                return _safe_float(v, default) if v is not None else default

            def _ds(key: str) -> Optional[str]:
                val = daily.get(key)
                return val[i] if val and i < len(val) else None

            records.append({
                "date": t,
                "temperature_max_c": round(_d("temperature_2m_max", 20.0), 1),
                "temperature_min_c": round(_d("temperature_2m_min", 10.0), 1),
                "precipitation_total_mm": round(_d("precipitation_sum", 0.0), 2),
                "rain_total_mm": round(_d("rain_sum", 0.0), 2),
                "precipitation_hours": round(_d("precipitation_hours", 0.0), 1),
                "precipitation_probability_max_pct": round(_d("precipitation_probability_max", 0.0), 1),
                "wind_speed_max_kmh": round(_d("wind_speed_10m_max", 0.0), 1),
                "wind_direction_dominant_deg": round(_d("wind_direction_10m_dominant", 0.0), 1),
                "sunrise": _ds("sunrise"),
                "sunset": _ds("sunset"),
            })

        payload = {
            "status": "LIVE",
            "source": "Open-Meteo Daily Forecast API (ECMWF / ICON)",
            "source_url": "https://api.open-meteo.com",
            "license": "CC BY 4.0",
            "fetched_at": fetched_at,
            "coordinates": {"latitude": lat, "longitude": lon},
            "forecast_days": days,
            "units": {
                "temperature": "°C",
                "precipitation": "mm/day",
                "wind_speed": "km/h",
                "wind_direction": "degrees",
                "precipitation_probability": "%",
            },
            "daily": records,
        }
        _cache_store(cache_key, payload)
        return payload
    except requests.exceptions.HTTPError as exc:
        stale = _cache_lookup(cache_key, allow_stale=True)
        is_429 = exc.response is not None and exc.response.status_code == 429
        if stale is not None:
            stale["status"] = "CACHED"
            stale["stale"] = True
            stale["rate_limit_notice"] = (
                f"Open-Meteo rate limit (HTTP 429); serving cached 7-day forecast from {stale.get('fetched_at')}."
                if is_429 else f"Open-Meteo HTTP error ({exc}); serving cached 7-day forecast."
            )
            return stale
        return {
            "status": "RATE_LIMITED" if is_429 else "UNAVAILABLE",
            "error": "Open-Meteo rate-limited (HTTP 429 Too Many Requests). Try again in a few minutes." if is_429 else str(exc),
            "fetched_at": fetched_at,
            "source": "Open-Meteo Daily Forecast API",
            "coordinates": {"latitude": lat, "longitude": lon},
        }
    except requests.exceptions.Timeout:
        stale = _cache_lookup(cache_key, allow_stale=True)
        if stale is not None:
            stale["status"] = "CACHED"
            stale["stale"] = True
            stale["rate_limit_notice"] = "Open-Meteo request timed out; serving cached 7-day forecast."
            return stale
        return {"status": "UNAVAILABLE", "error": "Request timed out", "fetched_at": fetched_at,
                "source": "Open-Meteo Daily Forecast API", "coordinates": {"latitude": lat, "longitude": lon}}
    except requests.exceptions.ConnectionError:
        stale = _cache_lookup(cache_key, allow_stale=True)
        if stale is not None:
            stale["status"] = "CACHED"
            stale["stale"] = True
            stale["rate_limit_notice"] = "Open-Meteo network unreachable; serving cached 7-day forecast."
            return stale
        return {"status": "UNAVAILABLE", "error": "Network unreachable", "fetched_at": fetched_at,
                "source": "Open-Meteo Daily Forecast API", "coordinates": {"latitude": lat, "longitude": lon}}
    except Exception as exc:
        return {"status": "UNAVAILABLE", "error": str(exc), "fetched_at": fetched_at,
                "source": "Open-Meteo Daily Forecast API", "coordinates": {"latitude": lat, "longitude": lon}}
