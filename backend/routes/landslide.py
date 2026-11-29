import os
import json
from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional

from ..ml.ml_predictor import predict_landslide_risk, META_PATH

router = APIRouter(
    prefix="/risk",
    tags=["Landslide Risk Engine & Explainable AI"]
)


class LandslideRiskInput(BaseModel):
    rainfall: float
    soil_moisture: float
    slope: float
    elevation: float
    vegetation_loss: float
    terrain_instability: float
    soil_composition: Optional[float] = 50.0


@router.post("/predict")
def predict_landslide_risk_api(data: LandslideRiskInput):
    return predict_landslide_risk(
        rainfall=data.rainfall,
        soil_moisture=data.soil_moisture,
        slope=data.slope,
        elevation=data.elevation,
        vegetation_loss=data.vegetation_loss,
        terrain_instability=data.terrain_instability,
        soil_composition=data.soil_composition or 50.0
    )


@router.get("/model-info")
def get_model_info():
    """Retrieve active ML model version, comparison metrics, and feature importances."""
    if os.path.exists(META_PATH):
        with open(META_PATH, "r") as f:
            return json.load(f)
    return {
        "model_version": "v2.1.0",
        "status": "active",
        "description": "DRISHTI multi-model calibrated landslide susceptibility classifier"
    }
