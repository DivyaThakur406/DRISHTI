from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional, List

from ..database import get_db
from ..models import EarlyWarningAlert, User
from ..schemas import EarlyWarningAlertCreate, EarlyWarningAlertResponse
from .auth import require_roles

router = APIRouter(
    prefix="/alerts",
    tags=["Early Warning System"]
)


@router.get("/", response_model=List[EarlyWarningAlertResponse])
def get_alerts(
    risk_level: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    query = db.query(EarlyWarningAlert)
    if risk_level:
        query = query.filter(EarlyWarningAlert.risk_level == risk_level.upper())
    if status:
        query = query.filter(EarlyWarningAlert.status == status.upper())
    return query.order_by(EarlyWarningAlert.created_at.desc()).all()


@router.post("/", response_model=EarlyWarningAlertResponse)
def create_alert(
    alert_in: EarlyWarningAlertCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator", "Emergency Responder"]))
):
    count = db.query(EarlyWarningAlert).count()
    alert_code = f"WRN-{datetime.utcnow().year}-{100 + count}"

    # Critical alerts require human supervisor approval before public broadcast
    initial_status = "DRAFT" if alert_in.risk_level.upper() == "CRITICAL" else "BROADCAST"

    new_alert = EarlyWarningAlert(
        alert_code=alert_code,
        title=alert_in.title,
        disaster_type=alert_in.disaster_type,
        risk_level=alert_in.risk_level.upper(),
        location=alert_in.location,
        latitude=alert_in.latitude,
        longitude=alert_in.longitude,
        affected_population=alert_in.affected_population,
        message=alert_in.message,
        target_audience=alert_in.target_audience or "Responders",
        channels=alert_in.channels or "In-App Notification",
        status=initial_status
    )
    db.add(new_alert)
    db.commit()
    db.refresh(new_alert)
    return new_alert


@router.post("/{alert_id}/approve", response_model=EarlyWarningAlertResponse)
def approve_alert(
    alert_id: int,
    approver_name: str = Query(..., description="Name/Role of approving officer"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator"]))
):
    alert = db.query(EarlyWarningAlert).filter(EarlyWarningAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    alert.status = "APPROVED"
    alert.approved_by = approver_name
    db.commit()
    db.refresh(alert)
    return alert


@router.post("/{alert_id}/acknowledge", response_model=EarlyWarningAlertResponse)
def acknowledge_alert(
    alert_id: int,
    acknowledged_by: str = Query(..., description="Name of acknowledging responder"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator", "Emergency Responder"]))
):
    alert = db.query(EarlyWarningAlert).filter(EarlyWarningAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    alert.status = "ACKNOWLEDGED"
    alert.acknowledged_by = acknowledged_by
    db.commit()
    db.refresh(alert)
    return alert
