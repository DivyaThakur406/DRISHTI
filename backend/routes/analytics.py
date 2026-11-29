from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from ..database import get_db
from ..models import Incident, Resource, EarlyWarningAlert

router = APIRouter(
    prefix="/analytics",
    tags=["Disaster Analytics"]
)


@router.get("/summary")
def get_analytics_summary(db: Session = Depends(get_db)):
    total_incidents = db.query(Incident).count()
    
    active_statuses = [
        "REPORTED", "ANALYZED", "UNDER_VERIFICATION", "VERIFIED",
        "PRIORITIZED", "RESOURCE_ASSIGNED", "DISPATCHED", "RESPONSE_IN_PROGRESS"
    ]
    active_incidents = db.query(Incident).filter(Incident.status.in_(active_statuses)).count()
    critical_incidents = db.query(Incident).filter(Incident.severity == "CRITICAL").count()
    resolved_incidents = db.query(Incident).filter(Incident.status.in_(["RESOLVED", "ARCHIVED"])).count()
    
    # Aggregated human impact
    total_affected = db.query(func.sum(Incident.affected_people)).scalar() or 0
    total_casualties = db.query(func.sum(Incident.casualties)).scalar() or 0
    total_injuries = db.query(func.sum(Incident.injuries)).scalar() or 0

    # Disaster type distribution
    disaster_dist = (
        db.query(Incident.disaster_type, func.count(Incident.id))
        .group_by(Incident.disaster_type)
        .all()
    )
    disaster_type_breakdown = {dtype: count for dtype, count in disaster_dist}

    # Regional distribution
    region_dist = (
        db.query(Incident.location, func.count(Incident.id))
        .group_by(Incident.location)
        .all()
    )
    regional_breakdown = {loc: count for loc, count in region_dist}

    # Severity distribution
    severity_dist = (
        db.query(Incident.severity, func.count(Incident.id))
        .group_by(Incident.severity)
        .all()
    )
    severity_breakdown = {sev: count for sev, count in severity_dist}

    # Verification distribution
    verif_dist = (
        db.query(Incident.verification_status, func.count(Incident.id))
        .group_by(Incident.verification_status)
        .all()
    )
    verification_breakdown = {vstat: count for vstat, count in verif_dist}

    # Resource Utilization
    total_resources = db.query(Resource).count()
    available_resources = db.query(Resource).filter(Resource.status == "AVAILABLE").count()
    dispatched_resources = db.query(Resource).filter(Resource.status.in_(["DISPATCHED", "ON_MISSION"])).count()
    
    active_alerts = db.query(EarlyWarningAlert).filter(EarlyWarningAlert.status.in_(["BROADCAST", "APPROVED"])).count()

    return {
        "total_incidents": total_incidents,
        "active_incidents": active_incidents,
        "critical_incidents": critical_incidents,
        "resolved_incidents": resolved_incidents,
        "total_affected": int(total_affected),
        "total_casualties": int(total_casualties),
        "total_injuries": int(total_injuries),
        "disaster_distribution": disaster_type_breakdown,
        "regional_distribution": regional_breakdown,
        "severity_distribution": severity_breakdown,
        "verification_distribution": verification_breakdown,
        "resources": {
            "total": total_resources,
            "available": available_resources,
            "dispatched": dispatched_resources,
            "utilization_pct": round((dispatched_resources / total_resources * 100), 1) if total_resources > 0 else 0.0
        },
        "active_alerts": active_alerts
    }
