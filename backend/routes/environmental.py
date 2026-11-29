from fastapi import APIRouter, Query
from ..services.environmental import get_regional_environmental_data, get_all_regional_assessments

router = APIRouter(
    prefix="/environmental",
    tags=["Real Environmental Intelligence"]
)


@router.get("/regional")
def get_regional_data(region: str = Query("sikkim", description="State/Region name")):
    return get_regional_environmental_data(region)


@router.get("/all")
def get_all_regions():
    return get_all_regional_assessments()
