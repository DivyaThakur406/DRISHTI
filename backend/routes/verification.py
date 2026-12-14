from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from ..database import get_db
from ..models import Incident, IncidentAuditLog, User
from ..schemas import IncidentResponse, VerificationAction
from .auth import require_roles

router = APIRouter(
    prefix="/verification",
    tags=["Incident Verification Center"]
)


@router.get("/queue", response_model=List[IncidentResponse])
def get_verification_queue(db: Session = Depends(get_db)):
    """Fetch all incidents pending or under verification."""
    return db.query(Incident).filter(
        Incident.verification_status.in_(["PENDING", "CORROBORATED", "CONFLICTING", "UNDER_VERIFICATION"])
    ).order_by(Incident.created_at.desc()).all()


@router.post("/{incident_id}/action", response_model=IncidentResponse)
def execute_verification_action(
    incident_id: int,
    action: VerificationAction,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator", "Emergency Responder"]))
):
    incident = db.query(Incident).filter(Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    old_verif = incident.verification_status
    old_status = incident.status
    new_verif = action.new_status.upper()
    
    valid_verif = ["VERIFIED", "CORROBORATED", "DUPLICATE", "CONFLICTING", "REJECTED", "FALSE_ALARM", "RESOLVED", "PENDING"]
    if new_verif not in valid_verif:
        raise HTTPException(status_code=400, detail=f"Invalid verification status. Must be one of: {valid_verif}")

    incident.verification_status = new_verif
    if action.confidence_delta:
        incident.verification_confidence = min(100.0, max(0.0, incident.verification_confidence + action.confidence_delta))

    # Advance incident lifecycle according to verification outcome
    new_status = old_status
    if new_verif == "VERIFIED":
        if incident.status in ["REPORTED", "ANALYZED", "UNDER_VERIFICATION"]:
            incident.status = "VERIFIED"
            new_status = "VERIFIED"
        incident.verification_confidence = max(incident.verification_confidence, 85.0)
        incident.verified_by = current_user.username
        incident.verified_at = datetime.utcnow()
    elif new_verif == "CORROBORATED":
        incident.verification_confidence = max(incident.verification_confidence, 75.0)
        incident.evidence_count += 1
    elif new_verif in ("REJECTED", "FALSE_ALARM"):
        incident.status = "ARCHIVED"
        new_status = "ARCHIVED"
        incident.verification_confidence = 10.0
        incident.verified_by = current_user.username
        incident.verified_at = datetime.utcnow()
    elif new_verif == "RESOLVED":
        incident.status = "RESOLVED"
        new_status = "RESOLVED"
        incident.verified_by = current_user.username
        incident.verified_at = datetime.utcnow()
    elif new_verif == "DUPLICATE":
        incident.status = "ARCHIVED"
        new_status = "ARCHIVED"
        incident.verified_by = current_user.username
        incident.verified_at = datetime.utcnow()

    incident.updated_at = datetime.utcnow()
    db.commit()

    # Log audit entry
    audit = IncidentAuditLog(
        incident_id=incident.id,
        action=f"VERIFICATION_{new_verif}",
        old_status=old_status,
        new_status=new_status,
        actor_name=action.verifier_name,
        notes=f"Verification status transitioned from {old_verif} to {new_verif}. Notes: {action.notes or 'No notes provided'}",
        timestamp=datetime.utcnow()
    )
    db.add(audit)
    db.commit()
    db.refresh(incident)

    return incident
