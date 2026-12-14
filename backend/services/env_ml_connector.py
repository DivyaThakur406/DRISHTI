"""GEOSHIELD – Environmental Data → ML Pipeline Connector
Bridges the ingestion engine (ingestion_v2.py) with the ML predictor (ml_predictor.py).

Design principles:
  - Only feeds validated, non-None values to the model.
  - Explicitly labels each feature's data source (LIVE / HISTORICAL / MISSING).
  - Refuses to run prediction if critical features (rainfall, slope, elevation) are absent.
  - Returns a detailed provenance map alongside the prediction so the caller (UI/API)
    can display exactly which inputs were real vs. calibrated.
"""
from typing import Any, Dict, List, Optional, Tuple
from .ingestion_v2 import ingest_hub_observation, MONITORING_HUBS, _IMD_GSI_BASELINES
from .data_sources.open_meteo_client import fetch_hourly_forecast

CRITICAL_FEATURES = {"rainfall", "slope", "elevation"}
OPTIONAL_FEATURES  = {"soil_moisture", "vegetation_loss", "terrain_instability", "soil_composition"}


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _build_feature_provenance(obs: Dict[str, Any]) -> Dict[str, str]:
    """
    Map every ML feature to its provenance type (LIVE / HISTORICAL / COMPUTED).
    """
    source_log = obs.get("source_log", [])
    prov: Dict[str, str] = {}

    for entry in source_log:
        fields = entry.get("field", "").split("_")
        src_type = entry.get("type", "UNKNOWN")
        # rough keyword mapping
        if "rainfall" in entry["field"] or "temperature" in entry["field"]:
            prov["rainfall"] = src_type
        if "soil" in entry["field"] and "moisture" in entry["field"]:
            prov["soil_moisture"] = src_type
        if "elevation" in entry["field"] or "slope" in entry["field"]:
            prov["slope"] = src_type
            prov["elevation"] = src_type

    # Defaults for calibrated fields
    for f in ("vegetation_loss", "terrain_instability", "soil_composition"):
        prov.setdefault(f, "HISTORICAL")

    return prov


def prepare_ml_features_from_hub(region_name: str) -> Dict[str, Any]:
    """
    Fetch composite observation for a hub and prepare ML-ready feature vector.
    Returns:
      {
        "features": {rainfall, soil_moisture, slope, elevation, ...},
        "feature_provenance": {feature_name: "LIVE"|"HISTORICAL"|"MISSING"},
        "ready": bool,                   # False if any CRITICAL feature is missing
        "missing_critical": [str],       # list of missing critical feature names
        "data_type": "LIVE|PARTIAL_LIVE|HISTORICAL",
        "region": str,
        "observation": full ingestion record (for reference),
      }
    """
    # Find hub
    hub = next((h for h in MONITORING_HUBS if h["region"].lower() == region_name.lower()), None)
    if hub is None:
        return {
            "ready": False,
            "error": f"Region '{region_name}' not found in monitoring hub registry.",
            "features": {},
            "feature_provenance": {},
            "missing_critical": list(CRITICAL_FEATURES),
        }

    obs = ingest_hub_observation(hub)
    meas = obs.get("measurements", {})
    provenance = _build_feature_provenance(obs)

    def _get(key_in_meas: str, default: Optional[float] = None) -> Optional[float]:
        v = meas.get(key_in_meas)
        return float(v) if v is not None else default

    features: Dict[str, Any] = {
        "rainfall":            _get("rainfall_24h_mm"),
        "soil_moisture":       _get("soil_moisture_0_9cm_pct"),
        "slope":               _get("slope_deg"),
        "elevation":           _get("elevation_m"),
        "vegetation_loss":     _get("vegetation_loss_pct"),
        "terrain_instability": _get("terrain_instability_pct"),
        "soil_composition":    _get("soil_composition_pct"),
    }

    # Identify missing critical features
    missing_critical = [f for f in CRITICAL_FEATURES if features.get(f) is None]

    # For optional features, fall back to IMD/GSI baselines rather than leaving None
    baseline = _IMD_GSI_BASELINES.get(hub["region"], {})
    if features["soil_moisture"] is None:
        features["soil_moisture"] = baseline.get("soil_moisture", 55.0)
        provenance["soil_moisture"] = "HISTORICAL_FALLBACK"
    if features["vegetation_loss"] is None:
        features["vegetation_loss"] = baseline.get("vegetation_loss", 35.0)
        provenance["vegetation_loss"] = "HISTORICAL_FALLBACK"
    if features["terrain_instability"] is None:
        features["terrain_instability"] = baseline.get("terrain_instability", 50.0)
        provenance["terrain_instability"] = "HISTORICAL_FALLBACK"
    if features["soil_composition"] is None:
        features["soil_composition"] = baseline.get("soil_composition", 55.0)
        provenance["soil_composition"] = "HISTORICAL_FALLBACK"

    # Clamp all present values
    bounds = {
        "rainfall":            (0.0, 500.0),
        "soil_moisture":       (0.0, 100.0),
        "slope":               (0.0, 90.0),
        "elevation":           (0.0, 8848.0),
        "vegetation_loss":     (0.0, 100.0),
        "terrain_instability": (0.0, 100.0),
        "soil_composition":    (0.0, 100.0),
    }
    for feat, (lo, hi) in bounds.items():
        if features.get(feat) is not None:
            features[feat] = round(_clamp(float(features[feat]), lo, hi), 2)

    return {
        "ready": len(missing_critical) == 0,
        "missing_critical": missing_critical,
        "region": hub["region"],
        "data_type": obs.get("data_type", "UNKNOWN"),
        "features": features,
        "feature_provenance": provenance,
        "observation": obs,
    }


def run_live_prediction(region_name: str) -> Dict[str, Any]:
    """
    End-to-end: ingest live data for a hub → prepare features → run ML prediction.
    Returns prediction dict merged with provenance metadata.
    Refuses to predict if critical features are unavailable.
    """
    from ..ml.ml_predictor import predict_landslide_risk  # local import to avoid circular

    prep = prepare_ml_features_from_hub(region_name)

    if not prep["ready"]:
        return {
            "status": "PREDICTION_SKIPPED",
            "reason": f"Critical features missing: {prep['missing_critical']}",
            "region": region_name,
            "feature_provenance": prep.get("feature_provenance", {}),
            "data_type": prep.get("data_type", "UNKNOWN"),
        }

    feats = prep["features"]
    prediction = predict_landslide_risk(
        rainfall=feats["rainfall"],
        soil_moisture=feats["soil_moisture"],
        slope=feats["slope"],
        elevation=feats["elevation"],
        vegetation_loss=feats["vegetation_loss"],
        terrain_instability=feats["terrain_instability"],
        soil_composition=feats["soil_composition"],
    )

    prediction["status"] = "PREDICTED"
    prediction["region"] = prep["region"]
    prediction["data_type"] = prep["data_type"]
    prediction["feature_provenance"] = prep["feature_provenance"]
    prediction["data_caveats"] = prep["observation"].get("data_caveats", [])
    prediction["fetched_at"] = prep["observation"].get("fetched_at")

    return prediction


def run_all_hub_predictions() -> List[Dict[str, Any]]:
    """Run ML predictions for all monitoring hubs using live environmental data."""
    results = []
    for hub in MONITORING_HUBS:
        result = run_live_prediction(hub["region"])
        results.append(result)
    return results
