from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Header, Query
from sqlalchemy.orm import Session
from typing import Optional, List

from ..database import get_db
from ..models import Incident, IncidentAuditLog, Resource, User
from ..schemas import (
    IncidentCreate, IncidentUpdate, IncidentResponse,
    IncidentDetailResponse, IncidentAuditLogResponse
)
from ..services.ai_analyzer import analyze_incident
from .auth import require_roles, _extract_token_and_user

router = APIRouter(
    prefix="/incidents",
    tags=["Incidents"]
)


@router.post("/", response_model=IncidentResponse)
def create_incident(
    incident: IncidentCreate,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    reporter_uid = None
    if authorization and authorization.startswith("Bearer "):
        try:
            _, auth_user = _extract_token_and_user(authorization, db)
            reporter_uid = auth_user.id
        except HTTPException:
            pass

    # Determine next incident code
    count = db.query(Incident).count()
    incident_code = f"INC-{2043 + count}"

    # Analyze if severity or priority not fully populated
    if not incident.severity or incident.severity == "MODERATE":
        analysis = analyze_incident(f"{incident.title} {incident.description}")
        computed_severity = analysis.get("severity", "MODERATE").upper()
        computed_priority = analysis.get("priority", "Normal")
    else:
        computed_severity = incident.severity.upper()
        computed_priority = incident.priority or "Normal"

    new_incident = Incident(
        incident_code=incident_code,
        title=incident.title,
        description=incident.description,
        disaster_type=incident.disaster_type,
        location=incident.location,
        latitude=incident.latitude or 0.0,
        longitude=incident.longitude or 0.0,
        location_source=(incident.location_source or "manual").lower(),
        location_accuracy_m=incident.location_accuracy_m,
        severity=computed_severity,
        priority=computed_priority,
        status="REPORTED",
        affected_people=incident.affected_people or 0,
        casualties=incident.casualties or 0,
        injuries=incident.injuries or 0,
        infrastructure_damage=incident.infrastructure_damage or "",
        emergency_needs=incident.emergency_needs or "",
        source=incident.source or "Citizen Report",
        reporter_name=incident.reporter_name or "Anonymous",
        reporter_contact=incident.reporter_contact or "",
        reporter_user_id=reporter_uid,
        photo_path=incident.photo_path,
        verification_status="PENDING",
        verification_confidence=60.0,
        evidence_count=1
    )

    db.add(new_incident)
    db.commit()
    db.refresh(new_incident)

    # Create initial audit log
    audit = IncidentAuditLog(
        incident_id=new_incident.id,
        action="INCIDENT_REPORTED",
        old_status="",
        new_status="REPORTED",
        actor_name=new_incident.reporter_name or "Reporter",
        notes=f"New incident report submitted from {new_incident.location} ({new_incident.disaster_type}).",
        timestamp=datetime.utcnow()
    )
    db.add(audit)
    db.commit()

    return new_incident


@router.get("/", response_model=List[IncidentResponse])
def get_incidents(
    status: Optional[str] = Query(None, description="Filter by lifecycle status"),
    disaster_type: Optional[str] = Query(None, description="Filter by disaster type"),
    severity: Optional[str] = Query(None, description="Filter by severity"),
    verification_status: Optional[str] = Query(None, description="Filter by verification"),
    db: Session = Depends(get_db)
):
    query = db.query(Incident)
    if status:
        query = query.filter(Incident.status == status)
    if disaster_type:
        query = query.filter(Incident.disaster_type.ilike(f"%{disaster_type}%"))
    if severity:
        query = query.filter(Incident.severity == severity.upper())
    if verification_status:
        query = query.filter(Incident.verification_status == verification_status.upper())
    
    return query.order_by(Incident.created_at.desc()).all()


@router.get("/{incident_id}", response_model=IncidentDetailResponse)
def get_incident(
    incident_id: int,
    db: Session = Depends(get_db)
):
    incident = db.query(Incident).filter(Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=404,
            detail=f"Incident with ID {incident_id} not found"
        )
    return incident


@router.patch("/{incident_id}", response_model=IncidentResponse)
def update_incident(
    incident_id: int,
    update_data: IncidentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator", "Emergency Responder"]))
):
    incident = db.query(Incident).filter(Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=404,
            detail=f"Incident with ID {incident_id} not found"
        )

    old_status = incident.status
    fields = update_data.model_dump(exclude_unset=True)
    actor_name = fields.pop("actor_name", "Responder")
    action_notes = fields.pop("action_notes", "Incident updated")

    status_changed = False
    new_status = old_status

    for key, value in fields.items():
        if value is not None and hasattr(incident, key):
            if key == "status" and value != old_status:
                status_changed = True
                new_status = value
            setattr(incident, key, value)

    incident.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(incident)

    if status_changed:
        audit = IncidentAuditLog(
            incident_id=incident.id,
            action="STATUS_CHANGE",
            old_status=old_status,
            new_status=new_status,
            actor_name=actor_name,
            notes=action_notes,
            timestamp=datetime.utcnow()
        )
        db.add(audit)
        db.commit()

    return incident


@router.post("/{incident_id}/analyze")
def analyze_incident_api(
    incident_id: int,
    db: Session = Depends(get_db)
):
    incident = db.query(Incident).filter(Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=404,
            detail="Incident not found"
        )

    result = analyze_incident(f"{incident.title} {incident.description}")

    old_status = incident.status
    incident.disaster_type = result.get("disaster_type", incident.disaster_type)
    incident.severity = result.get("severity", incident.severity).upper()
    incident.priority = result.get("priority", incident.priority)
    
    if incident.status == "REPORTED":
        incident.status = "ANALYZED"
        audit = IncidentAuditLog(
            incident_id=incident.id,
            action="AI_ANALYZED",
            old_status=old_status,
            new_status="ANALYZED",
            actor_name="DRISHTI AI Engine",
            notes=f"AI Incident Analysis completed. Severity assessed as {incident.severity}.",
            timestamp=datetime.utcnow()
        )
        db.add(audit)

    incident.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(incident)

    return {
        "incident_id": incident.id,
        "incident_code": incident.incident_code,
        "status": incident.status,
        "analysis": result
    }


@router.post("/check-duplicate")
def check_duplicate_api(
    description: str = Query(...),
    latitude: float = Query(0.0),
    longitude: float = Query(0.0),
    db: Session = Depends(get_db)
):
    from ..services.nlp_analyzer import check_potential_duplicate
    active_incidents = db.query(Incident).filter(Incident.status != "ARCHIVED").all()
    inc_list = [
        {"id": inc.id, "incident_code": inc.incident_code, "title": inc.title, "description": inc.description, "latitude": inc.latitude, "longitude": inc.longitude}
        for inc in active_incidents
    ]
    duplicate_info = check_potential_duplicate(
        new_text=description,
        new_lat=latitude,
        new_lon=longitude,
        existing_incidents=inc_list
    )
    return {
        "is_potential_duplicate": duplicate_info is not None,
        "match_details": duplicate_info
    }
