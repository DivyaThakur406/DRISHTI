"""DRISHTI 2.0 Landslide ML Predictor & Explainable AI (XAI) Engine
Features:
- Robust input validation and boundary clamping
- Multi-class calibrated probability prediction
- Local feature contribution attribution (XAI)
- Responder-grade natural language explanation
- Context-sensitive preventative emergency action recommendation
"""
import os
import json
import joblib
import pandas as pd
import numpy as np
from typing import Dict, Any, List

ML_DIR = os.path.dirname(__file__)
MODEL_PATH = os.path.join(ML_DIR, "landslide_model.pkl")
META_PATH = os.path.join(ML_DIR, "model_meta.json")

FEATURES = [
    "rainfall",
    "soil_moisture",
    "slope",
    "elevation",
    "vegetation_loss",
    "terrain_instability",
    "soil_composition"
]

CLASS_WEIGHTS = {
    "LOW": 20.0,
    "MODERATE": 50.0,
    "HIGH": 75.0,
    "CRITICAL": 95.0
}

# Empirical baselines (means) for local XAI comparison
BASELINE_MEANS = {
    "rainfall": 65.0,
    "soil_moisture": 50.0,
    "slope": 28.0,
    "elevation": 1200.0,
    "vegetation_loss": 35.0,
    "terrain_instability": 45.0,
    "soil_composition": 50.0
}

FEATURE_SCALES = {
    "rainfall": 150.0,
    "soil_moisture": 100.0,
    "slope": 60.0,
    "elevation": 3000.0,
    "vegetation_loss": 100.0,
    "terrain_instability": 100.0,
    "soil_composition": 100.0
}


def load_model_and_meta():
    if not os.path.exists(MODEL_PATH):
        from .train_model import train_and_compare_models
        train_and_compare_models()
    model = joblib.load(MODEL_PATH)
    meta = {}
    if os.path.exists(META_PATH):
        with open(META_PATH, "r") as f:
            meta = json.load(f)
    return model, meta


# Cache model in memory
_model, _meta = load_model_and_meta()


def validate_inputs(
    rainfall: float,
    soil_moisture: float,
    slope: float,
    elevation: float,
    vegetation_loss: float,
    terrain_instability: float,
    soil_composition: float = 50.0
) -> Dict[str, float]:
    """Validate and sanitize environmental geotechnical parameters."""
    return {
        "rainfall": float(max(0.0, min(500.0, rainfall))),
        "soil_moisture": float(max(0.0, min(100.0, soil_moisture))),
        "slope": float(max(0.0, min(90.0, slope))),
        "elevation": float(max(0.0, min(8848.0, elevation))),
        "vegetation_loss": float(max(0.0, min(100.0, vegetation_loss))),
        "terrain_instability": float(max(0.0, min(100.0, terrain_instability))),
        "soil_composition": float(max(0.0, min(100.0, soil_composition)))
    }


def compute_feature_contributions(inputs: Dict[str, float]) -> List[Dict[str, Any]]:
    """Explainable AI (XAI): Calculate relative marginal feature contributions."""
    importances = {
        item["feature"]: item["importance"]
        for item in _meta.get("feature_importances", [
            {"feature": "rainfall", "importance": 0.35},
            {"feature": "slope", "importance": 0.20},
            {"feature": "soil_moisture", "importance": 0.18},
            {"feature": "terrain_instability", "importance": 0.10},
            {"feature": "vegetation_loss", "importance": 0.08},
            {"feature": "soil_composition", "importance": 0.05},
            {"feature": "elevation", "importance": 0.04}
        ])
    }

    contributions = []
    for feat in FEATURES:
        val = inputs[feat]
        base = BASELINE_MEANS[feat]
        scale = FEATURE_SCALES[feat]
        imp = importances.get(feat, 0.1)

        # Deviation relative to normal condition scaled by importance
        delta = (val - base) / scale
        impact_pct = round(float(delta * imp * 100), 1)

        direction = "INCREASED RISK" if impact_pct > 0 else "REDUCED RISK" if impact_pct < 0 else "NEUTRAL"
        contributions.append({
            "feature": feat,
            "value": val,
            "impact_percentage": impact_pct,
            "direction": direction,
            "importance_weight": round(float(imp), 3)
        })

    # Sort by absolute impact
    contributions.sort(key=lambda x: abs(x["impact_percentage"]), reverse=True)
    return contributions



def generate_explanation_and_actions(
    risk_level: str,
    risk_score: float,
    top_factors: List[Dict[str, Any]]
) -> tuple:
    """Generate human-understandable explanation and actionable emergency procedures."""
    primary = top_factors[0] if top_factors else {"feature": "rainfall", "value": 50.0}
    secondary = top_factors[1] if len(top_factors) > 1 else {"feature": "slope", "value": 30.0}

    factor_names = {
        "rainfall": "Cumulative Rainfall",
        "soil_moisture": "Soil Saturation",
        "slope": "Terrain Slope Incline",
        "terrain_instability": "Geological Instability Index",
        "vegetation_loss": "Vegetation / Canopy Degradation",
        "soil_composition": "Soil Permeability & Composition",
        "elevation": "Topographic Elevation"
    }

    f1_name = factor_names.get(primary["feature"], primary["feature"])
    f2_name = factor_names.get(secondary["feature"], secondary["feature"])

    # Explanation text
    if risk_level == "CRITICAL":
        explanation = (
            f"CRITICAL LANDSLIDE SUSCEPTIBILITY (Risk Index: {risk_score:.1f}/100). "
            f"The primary hazard driver is {f1_name} (measured at {primary['value']}), "
            f"heavily exacerbated by {f2_name} (measured at {secondary['value']}). "
            f"Geotechnical conditions exceed the structural threshold of slope stability."
        )
        actions = [
            "🚨 Issue immediate evacuation order for settlements in high-hazard slope zones.",
            "🚧 Close vulnerable arterial roads and highways (divert heavy vehicular traffic).",
            "🚑 Pre-position NDRF / SDRF high-altitude rescue teams with earthmovers.",
            "📡 Activate real-time acoustic/crack extensometer sensors on critical slopes."
        ]
    elif risk_level == "HIGH":
        explanation = (
            f"HIGH LANDSLIDE RISK (Risk Index: {risk_score:.1f}/100). "
            f"Elevated risk driven by {f1_name} ({primary['value']}) and {f2_name} ({secondary['value']}). "
            f"The probability of mudflows, rockfalls, or road blockages is significant."
        )
        actions = [
            "⚠️ Issue public cautionary advisories for mountain highways.",
            "🚜 Place municipal dewatering pumps and clearance bulldozers on 30-min standby.",
            "🏕️ Prepare community emergency shelters for potential intake.",
            "👁️ Dispatch local field observers to monitor slope creep and seepage."
        ]
    elif risk_level == "MODERATE":
        explanation = (
            f"MODERATE LANDSLIDE SUSCEPTIBILITY (Risk Index: {risk_score:.1f}/100). "
            f"Conditions are approaching active monitoring thresholds, influenced primarily by {f1_name} ({primary['value']})."
        )
        actions = [
            "📋 Continue routine environmental telemetry monitoring.",
            "📢 Inform local emergency wardens to verify drainage channels.",
            "🚙 Restrict night travel on unpaved mountain access roads."
        ]
    else:
        explanation = (
            f"LOW LANDSLIDE RISK (Risk Index: {risk_score:.1f}/100). "
            f"Current geotechnical and meteorological parameters are within acceptable safe margins."
        )
        actions = [
            "✓ Maintain standard baseline automated telemetry monitoring.",
            "🌿 Continue routine watershed and slope vegetation conservation."
        ]

    return explanation, actions


def predict_landslide_risk(
    rainfall: float,
    soil_moisture: float,
    slope: float,
    elevation: float,
    vegetation_loss: float,
    terrain_instability: float,
    soil_composition: float = 50.0
) -> Dict[str, Any]:
    """Execute end-to-end landslide risk prediction with Explainable AI."""
    global _model, _meta
    if _model is None:
        _model, _meta = load_model_and_meta()

    clean_inputs = validate_inputs(
        rainfall=rainfall,
        soil_moisture=soil_moisture,
        slope=slope,
        elevation=elevation,
        vegetation_loss=vegetation_loss,
        terrain_instability=terrain_instability,
        soil_composition=soil_composition
    )

    sample_df = pd.DataFrame([clean_inputs])[FEATURES]

    # Predict class & calibrated probabilities
    pred_class = _model.predict(sample_df)[0]
    probabilities = _model.predict_proba(sample_df)[0]
    class_probs = dict(zip(_model.classes_, probabilities))

    # Calculate continuous calibrated risk score (0-100)
    risk_score = sum(class_probs.get(cls, 0.0) * CLASS_WEIGHTS.get(cls, 50.0) for cls in CLASS_WEIGHTS)
    confidence = float(max(probabilities) * 100.0)

    # Compute Explainable AI feature contributions
    contributions = compute_feature_contributions(clean_inputs)
    explanation, actions = generate_explanation_and_actions(pred_class, risk_score, contributions)

    return {
        "risk_score": round(float(risk_score), 1),
        "risk_level": pred_class,
        "confidence": round(float(confidence), 1),
        "early_warning": pred_class in ["HIGH", "CRITICAL"],
        "explanation": explanation,
        "preventive_actions": actions,
        "feature_contributions": contributions,
        "class_probabilities": {k: round(float(v * 100), 1) for k, v in class_probs.items()},
        "model_architecture": _meta.get("best_model_architecture", "HistGradientBoosting"),
        "model_version": _meta.get("model_version", "v2.1.0"),
        "validated_inputs": clean_inputs
    }
