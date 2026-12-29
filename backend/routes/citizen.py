"""Citizen-centric disaster assistance, SOS, resource requests, profile, alerts, and nearby services APIs."""
import io
import math
import os
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from PIL import Image
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    AlertReadState,
    CitizenProfile,
    EarlyWarningAlert,
    Incident,
    IncidentAuditLog,
    Resource,
    ResourceRequest,
    SOSRequest,
    User,
)
from ..schemas import (
    CitizenProfileResponse,
    CitizenProfileUpdate,
    IncidentCreate,
    IncidentDetailResponse,
    IncidentResponse,
    ResourceRequestCreate,
    ResourceRequestResponse,
    ResourceRequestUpdate,
    SOSRequestCreate,
    SOSRequestResponse,
    SOSRequestUpdate,
)
from ..services.ai_analyzer import analyze_incident
from .auth import get_current_user, require_roles

router = APIRouter(
    prefix="/citizen",
    tags=["Citizen Disaster Assistance"],
)

UPLOAD_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "uploads"))
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}

# Verified regional emergency services directory (supplements live PostgreSQL resources)
VERIFIED_EMERGENCY_DIRECTORY = [
    {
        "service_id": "DIR-HOSP-SRN",
        "name": "SMHS Government Medical College Hospital",
        "category": "Hospital",
        "location": "Srinagar",
        "address": "Karan Nagar, Srinagar, Jammu & Kashmir 190010",
        "latitude": 34.0837,
        "longitude": 74.7973,
        "phone": "108 / 0194-2452052",
        "hours": "24x7 Emergency & Trauma",
        "source": "Verified Public Health Directory",
    },
    {
        "service_id": "DIR-HOSP-GUW",
        "name": "Gauhati Medical College & Hospital (GMCH)",
        "category": "Hospital",
        "location": "Guwahati",
        "address": "Bhangagarh, Guwahati, Assam 781032",
        "latitude": 26.1538,
        "longitude": 91.7715,
        "phone": "108 / 0361-2529457",
        "hours": "24x7 Emergency & Trauma",
        "source": "Verified Public Health Directory",
    },
    {
        "service_id": "DIR-HOSP-GANG",
        "name": "STNM Multi-Specialty Hospital",
        "category": "Hospital",
        "location": "Gangtok",
        "address": "Sochakgang, Gangtok, Sikkim 737101",
        "latitude": 27.3389,
        "longitude": 88.6065,
        "phone": "108 / 03592-202944",
        "hours": "24x7 Emergency",
        "source": "Verified Public Health Directory",
    },
    {
        "service_id": "DIR-AMB-NAT",
        "name": "National Emergency Ambulance Service (108 / 102)",
        "category": "Ambulance Service",
        "location": "National / All Districts",
        "address": "Dispatched to caller GPS / reported address",
        "latitude": 26.1445,
        "longitude": 91.7362,
        "phone": "108",
        "hours": "24x7 Toll-Free Dispatch",
        "source": "National Emergency Helpline",
    },
    {
        "service_id": "DIR-FIRE-NAT",
        "name": "Fire & Emergency Services Control Room",
        "category": "Fire Station",
        "location": "Regional Fire Command",
        "address": "Nearest Municipal Fire Station Dispatch",
        "latitude": 25.5788,
        "longitude": 91.8933,
        "phone": "101",
        "hours": "24x7 Fire & Rescue",
        "source": "National Emergency Helpline",
    },
    {
        "service_id": "DIR-POL-NAT",
        "name": "Integrated Emergency Response Support System (ERSS)",
        "category": "Police Station",
        "location": "All Districts",
        "address": "District Police Control Room",
        "latitude": 27.0844,
        "longitude": 93.6053,
        "phone": "112",
        "hours": "24x7 Unified Police / Rescue",
        "source": "Ministry of Home Affairs ERSS",
    },
    {
        "service_id": "DIR-REL-GUW",
        "name": "Kamrup Metropolitan Disaster Relief & Food Center",
        "category": "Food Distribution Center",
        "location": "Guwahati",
        "address": "DC Office Relief Complex, Guwahati, Assam",
        "latitude": 26.1850,
        "longitude": 91.7450,
        "phone": "1077",
        "hours": "06:00 - 22:00 (24x7 during Red Alert)",
        "source": "District Disaster Management Authority (DDMA)",
    },
    {
        "service_id": "DIR-WAT-SHL",
        "name": "East Khasi Hills Safe Drinking Water & Relief Point",
        "category": "Drinking Water Facility",
        "location": "Shillong",
        "address": "Polo Grounds Relief Depot, Shillong, Meghalaya",
        "latitude": 25.5810,
        "longitude": 91.8960,
        "phone": "1077",
        "hours": "06:00 - 21:00",
        "source": "District Disaster Management Authority (DDMA)",
    },
    {
        "service_id": "DIR-NDRF-NER",
        "name": "NDRF 1st Battalion Rescue Command",
        "category": "Rescue Center",
        "location": "Guwahati",
        "address": "Patgaon, Azara, Guwahati, Assam 781017",
        "latitude": 26.1061,
        "longitude": 91.5859,
        "phone": "011-24363260 / 1078",
        "hours": "24x7 Rapid Disaster Response",
        "source": "National Disaster Response Force",
    },
]


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def _map_citizen_stage(incident: Incident) -> str:
    """Map internal lifecycle/verification status to clear citizen tracking stages."""
    v = (incident.verification_status or "").upper()
    s = (incident.status or "").upper()
    if v == "REJECTED":
        return "Rejected"
    if v == "CONFLICTING":
        return "Additional Information Required"
    if s == "RESOLVED" or s == "ARCHIVED":
        return "Resolved"
    if s == "RESPONSE_IN_PROGRESS":
        return "In Progress"
    if s in ("RESOURCE_ASSIGNED", "DISPATCHED"):
        return "Assigned"
    if s in ("VERIFIED", "PRIORITIZED") or v == "VERIFIED":
        return "Verified"
    if s in ("ANALYZED", "UNDER_VERIFICATION") or v in ("PENDING", "CORROBORATED"):
        return "Pending Verification"
    return "Submitted"


# -------------------------------------------------------------
# Citizen Profile & Preferences
# -------------------------------------------------------------
@router.get("/profile", response_model=CitizenProfileResponse)
def get_citizen_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(CitizenProfile).filter(CitizenProfile.user_id == current_user.id).first()
    if not profile:
        profile = CitizenProfile(user_id=current_user.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)

    return CitizenProfileResponse(
        user_id=current_user.id,
        username=current_user.username,
        full_name=current_user.full_name or "",
        email=current_user.email or "",
        phone=profile.phone or "",
        address=profile.address or "",
        saved_location=profile.saved_location or "",
        saved_latitude=profile.saved_latitude or 0.0,
        saved_longitude=profile.saved_longitude or 0.0,
        emergency_contact_name=profile.emergency_contact_name or "",
        emergency_contact_phone=profile.emergency_contact_phone or "",
        emergency_contact_relation=profile.emergency_contact_relation or "",
        preferred_language=profile.preferred_language or "English",
        notify_critical_alerts=bool(profile.notify_critical_alerts),
        notify_local_warnings=bool(profile.notify_local_warnings),
        notify_incident_updates=bool(profile.notify_incident_updates),
        location_permission=bool(profile.location_permission),
        share_location_on_sos=bool(profile.share_location_on_sos),
        hide_personal_details_publicly=bool(profile.hide_personal_details_publicly),
    )


@router.put("/profile", response_model=CitizenProfileResponse)
def update_citizen_profile(
    data: CitizenProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(CitizenProfile).filter(CitizenProfile.user_id == current_user.id).first()
    if not profile:
        profile = CitizenProfile(user_id=current_user.id)
        db.add(profile)

    if data.full_name is not None:
        current_user.full_name = data.full_name.strip()[:100]
    if data.email is not None:
        current_user.email = data.email.strip()[:100]

    for field in (
        "phone",
        "address",
        "saved_location",
        "saved_latitude",
        "saved_longitude",
        "emergency_contact_name",
        "emergency_contact_phone",
        "emergency_contact_relation",
        "preferred_language",
        "notify_critical_alerts",
        "notify_local_warnings",
        "notify_incident_updates",
        "location_permission",
        "share_location_on_sos",
        "hide_personal_details_publicly",
    ):
        val = getattr(data, field)
        if val is not None:
            setattr(profile, field, val)

    profile.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(profile)
    return get_citizen_profile(current_user=current_user, db=db)


# -------------------------------------------------------------
# Evidence Photo Upload (Validated)
# -------------------------------------------------------------
@router.post("/upload-evidence")
async def upload_citizen_evidence(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    """Validate image extension, size (<=5MB), and image headers before saving."""
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Allowed formats: JPG, JPEG, PNG, WEBP.",
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="File exceeds maximum allowed size of 5 MB.")

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        fmt = (img.format or "").upper()
        exif_raw = img.getexif() if hasattr(img, "getexif") else None
        has_exif = bool(exif_raw and len(exif_raw) > 0)
        has_gps = bool(exif_raw and 34853 in exif_raw)
        img.verify()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid or corrupted image file.")

    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise HTTPException(status_code=400, detail="File content is not a valid JPG, PNG, or WEBP image.")

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    safe_name = f"ev_{current_user.id}_{uuid.uuid4().hex[:12]}{ext}"
    dest = os.path.join(UPLOAD_DIR, safe_name)
    with open(dest, "wb") as f:
        f.write(raw_bytes)

    return {
        "success": True,
        "photo_path": f"uploads/{safe_name}",
        "size_bytes": len(raw_bytes),
        "metadata": {
            "format": fmt,
            "has_exif": has_exif,
            "has_gps_exif": has_gps,
            "spoofing_flag": "VERIFIED_CAMERA_EXIF" if has_exif else "NO_EXIF_REVIEW_REQUIRED",
        },
    }


# -------------------------------------------------------------
# Citizen Incident Reporting & Ownership-Enforced Tracking
# -------------------------------------------------------------
@router.post("/incidents", response_model=IncidentResponse)
def submit_citizen_incident(
    incident: IncidentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    count = db.query(Incident).count()
    incident_code = f"INC-{2043 + count}"

    analysis = analyze_incident(f"{incident.title} {incident.description}")
    computed_severity = (incident.severity or analysis.get("severity", "MODERATE")).upper()
    computed_priority = incident.priority or analysis.get("priority", "Normal")

    profile = db.query(CitizenProfile).filter(CitizenProfile.user_id == current_user.id).first()
    hide_personal = bool(profile.hide_personal_details_publicly) if profile else True
    display_reporter = (
        f"Citizen #{current_user.id}" if hide_personal else (current_user.full_name or current_user.username)
    )

    new_inc = Incident(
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
        affected_people=incident.affected_people or 1,
        casualties=incident.casualties or 0,
        injuries=incident.injuries or 0,
        infrastructure_damage=incident.infrastructure_damage or "",
        emergency_needs=incident.emergency_needs or "",
        source="Citizen Emergency Report",
        reporter_name=display_reporter,
        reporter_contact=incident.reporter_contact or "",
        reporter_user_id=current_user.id,
        photo_path=incident.photo_path,
        verification_status="PENDING",
        verification_confidence=62.0,
        evidence_count=1,
    )
    db.add(new_inc)
    db.commit()
    db.refresh(new_inc)

    db.add(
        IncidentAuditLog(
            incident_id=new_inc.id,
            action="INCIDENT_REPORTED",
            old_status="",
            new_status="REPORTED",
            actor_name=display_reporter,
            notes=f"Citizen report submitted for {new_inc.location} ({new_inc.disaster_type}).",
            timestamp=datetime.utcnow(),
        )
    )
    db.commit()
    return new_inc


@router.post("/incidents/{incident_id}/followup")
def add_citizen_incident_followup(
    incident_id: int,
    notes: str = Query(..., min_length=2, max_length=1000),
    photo_path: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Allow a citizen to append follow-up notes or photo evidence to their own incident."""
    inc = db.query(Incident).filter(
        Incident.id == incident_id,
        Incident.reporter_user_id == current_user.id,
    ).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found or not owned by your account.")

    if photo_path:
        inc.photo_path = photo_path
        inc.evidence_count = (inc.evidence_count or 1) + 1
    inc.updated_at = datetime.utcnow()
    db.add(
        IncidentAuditLog(
            incident_id=inc.id,
            action="CITIZEN_FOLLOWUP",
            old_status=inc.status,
            new_status=inc.status,
            actor_name=f"Citizen #{current_user.id}",
            notes=notes.strip() + (f" [Photo attached: {photo_path}]" if photo_path else ""),
            timestamp=datetime.utcnow(),
        )
    )
    db.commit()
    return {"success": True, "incident_id": inc.id, "evidence_count": inc.evidence_count}


@router.get("/my-incidents")
def list_my_incidents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return ONLY incidents owned by the authenticated user."""
    records = (
        db.query(Incident)
        .filter(Incident.reporter_user_id == current_user.id)
        .order_by(Incident.created_at.desc())
        .all()
    )
    results = []
    for inc in records:
        logs = (
            db.query(IncidentAuditLog)
            .filter(IncidentAuditLog.incident_id == inc.id)
            .order_by(IncidentAuditLog.timestamp.desc())
            .all()
        )
        results.append(
            {
                "id": inc.id,
                "incident_code": inc.incident_code,
                "title": inc.title,
                "description": inc.description,
                "disaster_type": inc.disaster_type,
                "location": inc.location,
                "latitude": inc.latitude,
                "longitude": inc.longitude,
                "severity": inc.severity,
                "priority": inc.priority,
                "status": inc.status,
                "citizen_stage": _map_citizen_stage(inc),
                "verification_status": inc.verification_status,
                "verification_confidence": inc.verification_confidence,
                "affected_people": inc.affected_people,
                "assigned_resource_id": inc.assigned_resource_id,
                "photo_path": inc.photo_path,
                "created_at": inc.created_at.isoformat() if inc.created_at else "",
                "updated_at": inc.updated_at.isoformat() if inc.updated_at else "",
                "latest_update": logs[0].notes if logs else "Report submitted and queued for verification.",
                "audit_logs": [
                    {
                        "id": l.id,
                        "action": l.action,
                        "old_status": l.old_status,
                        "new_status": l.new_status,
                        "actor_name": l.actor_name,
                        "notes": l.notes,
                        "timestamp": l.timestamp.isoformat() if l.timestamp else "",
                    }
                    for l in logs
                ],
            }
        )
    return results


# -------------------------------------------------------------
# Emergency SOS (Integrated with Responder/Admin Incident Queue)
# -------------------------------------------------------------
@router.post("/sos", response_model=SOSRequestResponse)
def create_sos_request(
    req: SOSRequestCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sos_count = db.query(SOSRequest).count()
    sos_code = f"SOS-{datetime.utcnow().year}-{100 + sos_count}"

    inc_count = db.query(Incident).count()
    inc_code = f"INC-{2043 + inc_count}"
    linked_inc = Incident(
        incident_code=inc_code,
        title=f"EMERGENCY SOS: {req.category} at {req.location}",
        description=req.description or f"Urgent SOS rescue request ({req.category}) from {req.location}.",
        disaster_type=req.category if req.category in ("Flood", "Fire", "Landslide", "Earthquake", "Cyclone") else "Other",
        location=req.location,
        latitude=req.latitude,
        longitude=req.longitude,
        severity="CRITICAL",
        priority="Immediate",
        status="REPORTED",
        affected_people=1,
        source="Citizen Emergency SOS",
        reporter_name=f"Citizen #{current_user.id}",
        reporter_contact=req.contact_phone or "",
        reporter_user_id=current_user.id,
        verification_status="PENDING",
        verification_confidence=75.0,
        evidence_count=1,
    )
    db.add(linked_inc)
    db.commit()
    db.refresh(linked_inc)

    db.add(
        IncidentAuditLog(
            incident_id=linked_inc.id,
            action="SOS_DISPATCH_REQUESTED",
            old_status="",
            new_status="REPORTED",
            actor_name=f"Citizen #{current_user.id}",
            notes=f"SOS ({sos_code}) submitted for {req.category} at {req.location}. Queued for immediate responder review.",
            timestamp=datetime.utcnow(),
        )
    )

    sos = SOSRequest(
        sos_code=sos_code,
        user_id=current_user.id,
        category=req.category,
        description=req.description or "",
        location=req.location,
        latitude=req.latitude,
        longitude=req.longitude,
        contact_phone=req.contact_phone or "",
        status="DISPATCH_REQUESTED",
        linked_incident_id=linked_inc.id,
        responder_notes="Received by GEOSHIELD Emergency Command queue; awaiting responder acknowledgement.",
    )
    db.add(sos)
    db.commit()
    db.refresh(sos)
    return sos


@router.get("/sos", response_model=List[SOSRequestResponse])
def list_sos_requests(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(SOSRequest)
    if current_user.role not in ("Administrator", "Emergency Responder"):
        query = query.filter(SOSRequest.user_id == current_user.id)
    return query.order_by(SOSRequest.created_at.desc()).all()


@router.patch("/sos/{sos_id}", response_model=SOSRequestResponse)
def update_sos_request(
    sos_id: int,
    upd: SOSRequestUpdate,
    current_user: User = Depends(require_roles(["Administrator", "Emergency Responder"])),
    db: Session = Depends(get_db),
):
    sos = db.query(SOSRequest).filter(SOSRequest.id == sos_id).first()
    if not sos:
        raise HTTPException(status_code=404, detail="SOS request not found")

    sos.status = upd.status.upper()
    if upd.assigned_resource_id is not None:
        sos.assigned_resource_id = upd.assigned_resource_id
    if upd.responder_notes is not None:
        sos.responder_notes = upd.responder_notes
    sos.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(sos)
    return sos


# -------------------------------------------------------------
# Emergency Resource Requests (Citizen -> Responder/Admin)
# -------------------------------------------------------------
@router.post("/resource-requests", response_model=ResourceRequestResponse)
def create_resource_request(
    req: ResourceRequestCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cnt = db.query(ResourceRequest).count()
    code = f"REQ-{datetime.utcnow().year}-{100 + cnt}"
    item = ResourceRequest(
        request_code=code,
        user_id=current_user.id,
        category=req.category,
        quantity_or_people=req.quantity_or_people,
        urgency=req.urgency.upper(),
        location=req.location,
        latitude=req.latitude,
        longitude=req.longitude,
        contact_phone=req.contact_phone or "",
        details=req.details or "",
        status="SUBMITTED",
        admin_notes="Submitted to GEOSHIELD Relief & Resource Coordination Desk.",
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("/resource-requests", response_model=List[ResourceRequestResponse])
def list_resource_requests(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(ResourceRequest)
    if current_user.role not in ("Administrator", "Emergency Responder"):
        query = query.filter(ResourceRequest.user_id == current_user.id)
    return query.order_by(ResourceRequest.created_at.desc()).all()


@router.patch("/resource-requests/{req_id}", response_model=ResourceRequestResponse)
def update_resource_request(
    req_id: int,
    upd: ResourceRequestUpdate,
    current_user: User = Depends(require_roles(["Administrator", "Emergency Responder"])),
    db: Session = Depends(get_db),
):
    item = db.query(ResourceRequest).filter(ResourceRequest.id == req_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Resource request not found")

    item.status = upd.status.upper()
    if upd.assigned_resource_id is not None:
        item.assigned_resource_id = upd.assigned_resource_id
    if upd.admin_notes is not None:
        item.admin_notes = upd.admin_notes
    item.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(item)
    return item


# -------------------------------------------------------------
# Citizen Alerts with Per-User Read/Unread Tracking
# -------------------------------------------------------------
@router.get("/alerts")
def get_citizen_alerts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alerts = (
        db.query(EarlyWarningAlert)
        .filter(EarlyWarningAlert.status != "DRAFT")
        .order_by(EarlyWarningAlert.created_at.desc())
        .all()
    )
    read_rows = (
        db.query(AlertReadState)
        .filter(AlertReadState.user_id == current_user.id)
        .all()
    )
    read_map = {r.alert_id: bool(r.is_read) for r in read_rows}

    return [
        {
            "id": a.id,
            "alert_code": a.alert_code,
            "title": a.title,
            "disaster_type": a.disaster_type,
            "risk_level": a.risk_level,
            "location": a.location,
            "latitude": a.latitude,
            "longitude": a.longitude,
            "affected_population": a.affected_population,
            "message": a.message,
            "target_audience": a.target_audience,
            "channels": a.channels,
            "status": a.status,
            "created_at": a.created_at.isoformat() if a.created_at else "",
            "is_read": read_map.get(a.id, False),
        }
        for a in alerts
    ]


@router.post("/alerts/{alert_id}/read")
def set_alert_read_state(
    alert_id: int,
    is_read: bool = Query(True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = db.query(EarlyWarningAlert).filter(EarlyWarningAlert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    state = (
        db.query(AlertReadState)
        .filter(AlertReadState.user_id == current_user.id, AlertReadState.alert_id == alert_id)
        .first()
    )
    if not state:
        state = AlertReadState(user_id=current_user.id, alert_id=alert_id, is_read=is_read, read_at=datetime.utcnow())
        db.add(state)
    else:
        state.is_read = is_read
        state.read_at = datetime.utcnow()
    db.commit()
    return {"success": True, "alert_id": alert_id, "is_read": is_read}


# -------------------------------------------------------------
# Nearby Verified Emergency Services Directory
# -------------------------------------------------------------
@router.get("/nearby-services")
def get_nearby_emergency_services(
    lat: Optional[float] = Query(None),
    lon: Optional[float] = Query(None),
    category: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Combine live PostgreSQL emergency resources with verified regional emergency services."""
    services = []
    db_resources = db.query(Resource).all()
    for r in db_resources:
        services.append(
            {
                "service_id": r.resource_code,
                "name": r.name,
                "category": r.resource_type,
                "location": r.location,
                "address": f"{r.location} ({r.specialization})",
                "latitude": float(r.latitude or 0.0),
                "longitude": float(r.longitude or 0.0),
                "phone": r.contact_phone or "112",
                "hours": f"Status: {r.status} (Capacity: {r.available_capacity}/{r.total_capacity})",
                "source": "Live GEOSHIELD Resource Registry",
            }
        )

    for entry in VERIFIED_EMERGENCY_DIRECTORY:
        services.append(dict(entry))

    if category and category.lower() != "all":
        cat_l = category.lower()
        services = [s for s in services if cat_l in s["category"].lower()]

    if lat is not None and lon is not None and (lat != 0.0 or lon != 0.0):
        for s in services:
            s["distance_km"] = _haversine_km(lat, lon, s["latitude"], s["longitude"])
        services.sort(key=lambda x: x.get("distance_km", 99999.0))
    else:
        for s in services:
            s["distance_km"] = None

    return services
