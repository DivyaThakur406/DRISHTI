from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional, List

from ..database import get_db
from ..models import Resource, Incident, IncidentAuditLog, User
from ..schemas import (
    ResourceCreate, ResourceUpdate, ResourceResponse, ResourceDispatchAction
)
from .auth import require_roles

router = APIRouter(
    prefix="/resources",
    tags=["Resource Management & Allocation"]
)


@router.get("/", response_model=List[ResourceResponse])
def get_resources(
    status: Optional[str] = Query(None, description="AVAILABLE, RESERVED, DISPATCHED, ON_MISSION, UNAVAILABLE"),
    resource_type: Optional[str] = Query(None, description="Filter by resource type"),
    location: Optional[str] = Query(None, description="Filter by location"),
    db: Session = Depends(get_db)
):
    query = db.query(Resource)
    if status:
        query = query.filter(Resource.status == status.upper())
    if resource_type:
        query = query.filter(Resource.resource_type.ilike(f"%{resource_type}%"))
    if location:
        query = query.filter(Resource.location.ilike(f"%{location}%"))
    return query.order_by(Resource.id.asc()).all()


@router.get("/{resource_id}", response_model=ResourceResponse)
def get_resource(resource_id: int, db: Session = Depends(get_db)):
    resource = db.query(Resource).filter(Resource.id == resource_id).first()
    if not resource:
        raise HTTPException(
            status_code=404,
            detail=f"Resource with ID {resource_id} not found"
        )
    return resource


@router.post("/", response_model=ResourceResponse)
def create_resource(
    data: ResourceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator"]))
):
    count = db.query(Resource).count()
    code = data.resource_code or f"RES-{100 + count}"
    
    avail = data.available_capacity if data.available_capacity is not None else data.total_capacity
    new_res = Resource(
        resource_code=code,
        name=data.name,
        resource_type=data.resource_type,
        specialization=data.specialization or "General Response",
        location=data.location,
        latitude=data.latitude,
        longitude=data.longitude,
        total_capacity=data.total_capacity,
        available_capacity=avail,
        status=data.status.upper(),
        contact_person=data.contact_person or "",
        contact_phone=data.contact_phone or ""
    )
    db.add(new_res)
    db.commit()
    db.refresh(new_res)
    return new_res


@router.patch("/{resource_id}", response_model=ResourceResponse)
def update_resource(
    resource_id: int,
    data: ResourceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator", "Emergency Responder"]))
):
    res = db.query(Resource).filter(Resource.id == resource_id).first()
    if not res:
        raise HTTPException(status_code=404, detail="Resource not found")
    
    fields = data.model_dump(exclude_unset=True)
    for k, v in fields.items():
        if v is not None and hasattr(res, k):
            if k == "status":
                v = v.upper()
            setattr(res, k, v)
            
    res.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(res)
    return res


@router.post("/{resource_id}/dispatch")
def dispatch_resource(
    resource_id: int,
    action: ResourceDispatchAction,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator", "Emergency Responder"]))
):
    resource = db.query(Resource).filter(Resource.id == resource_id).first()
    if not resource:
        raise HTTPException(status_code=404, detail="Resource not found")
    
    incident = db.query(Incident).filter(Incident.id == action.incident_id).first()
    if not incident:
        raise HTTPException(status_code=404, detail=f"Incident {action.incident_id} not found")

    if resource.status in ["UNAVAILABLE"]:
        raise HTTPException(status_code=400, detail=f"Resource '{resource.name}' is currently UNAVAILABLE")

    # Update Resource
    resource.status = "DISPATCHED"
    resource.assigned_incident_id = incident.id
    if resource.available_capacity > 0:
        resource.available_capacity = max(0, resource.available_capacity - action.assigned_capacity)
    resource.updated_at = datetime.utcnow()

    # Update Incident lifecycle
    old_incident_status = incident.status
    incident.assigned_resource_id = resource.id
    incident.status = "DISPATCHED"
    incident.updated_at = datetime.utcnow()

    # Audit log
    audit = IncidentAuditLog(
        incident_id=incident.id,
        action="RESOURCE_DISPATCHED",
        old_status=old_incident_status,
        new_status="DISPATCHED",
        actor_name="Command Dispatcher",
        notes=f"Dispatched unit '{resource.name}' ({resource.resource_type}) to incident site. {action.notes}",
        timestamp=datetime.utcnow()
    )
    db.add(audit)
    db.commit()
    db.refresh(resource)
    db.refresh(incident)

    return {
        "message": f"Successfully dispatched {resource.name} to {incident.incident_code}",
        "resource": ResourceResponse.model_validate(resource),
        "incident_code": incident.incident_code,
        "incident_status": incident.status
    }


@router.post("/{resource_id}/release")
def release_resource(
    resource_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator", "Emergency Responder"]))
):
    resource = db.query(Resource).filter(Resource.id == resource_id).first()
    if not resource:
        raise HTTPException(status_code=404, detail="Resource not found")
    
    assigned_inc_id = resource.assigned_incident_id
    resource.status = "AVAILABLE"
    resource.available_capacity = resource.total_capacity
    resource.assigned_incident_id = None
    resource.updated_at = datetime.utcnow()

    if assigned_inc_id:
        incident = db.query(Incident).filter(Incident.id == assigned_inc_id).first()
        if incident:
            audit = IncidentAuditLog(
                incident_id=incident.id,
                action="RESOURCE_RELEASED",
                old_status=incident.status,
                new_status=incident.status,
                actor_name="Command Dispatcher",
                notes=f"Resource '{resource.name}' was released back to active pool.",
                timestamp=datetime.utcnow()
            )
            db.add(audit)

    db.commit()
    db.refresh(resource)
    return {
        "message": f"Resource {resource.name} released and is now AVAILABLE",
        "resource": ResourceResponse.model_validate(resource)
    }
