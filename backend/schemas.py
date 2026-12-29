from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


# -------------------------------------------------------------
# User & Auth Schemas
# -------------------------------------------------------------
class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=8)
    role: str = Field(..., description="Administrator, Emergency Responder, or Citizen")
    full_name: Optional[str] = ""
    email: Optional[str] = ""
    organization: Optional[str] = ""
    duty_id: Optional[str] = ""
    invite_token: Optional[str] = ""


class UserLogin(BaseModel):
    username: str
    password: str
    role: Optional[str] = None


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8)


class UserResponse(BaseModel):
    id: int
    username: str
    role: str
    full_name: str
    email: str
    organization: str
    duty_id: str = ""
    approval_status: str = "APPROVED"
    is_active: bool
    must_change_password: bool = False
    created_at: datetime

    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# -------------------------------------------------------------
# Resource Schemas
# -------------------------------------------------------------
class ResourceCreate(BaseModel):
    resource_code: Optional[str] = None
    name: str
    resource_type: str
    specialization: Optional[str] = "General Disaster Response"
    location: str
    latitude: float
    longitude: float
    location_source: Optional[str] = "manual"
    location_accuracy_m: Optional[float] = None
    total_capacity: int = 10
    available_capacity: Optional[int] = None
    status: str = "AVAILABLE"
    contact_person: Optional[str] = ""
    contact_phone: Optional[str] = ""


class ResourceUpdate(BaseModel):
    name: Optional[str] = None
    resource_type: Optional[str] = None
    specialization: Optional[str] = None
    location: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    total_capacity: Optional[int] = None
    available_capacity: Optional[int] = None
    status: Optional[str] = None
    contact_person: Optional[str] = None
    contact_phone: Optional[str] = None
    assigned_incident_id: Optional[int] = None


class ResourceResponse(BaseModel):
    id: int
    resource_code: str
    name: str
    resource_type: str
    specialization: str
    location: str
    latitude: float
    longitude: float
    location_source: Optional[str] = "manual"
    location_accuracy_m: Optional[float] = None
    total_capacity: int
    available_capacity: int
    status: str
    contact_person: str
    contact_phone: str
    assigned_incident_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ResourceDispatchAction(BaseModel):
    incident_id: int
    notes: Optional[str] = "Dispatched via Emergency Command System"
    assigned_capacity: Optional[int] = 1


# -------------------------------------------------------------
# Incident Schemas
# -------------------------------------------------------------
class IncidentCreate(BaseModel):
    title: str
    description: str
    disaster_type: str
    location: str
    latitude: Optional[float] = 0.0
    longitude: Optional[float] = 0.0
    location_source: Optional[str] = "manual"
    location_accuracy_m: Optional[float] = None
    severity: Optional[str] = "MODERATE"
    priority: Optional[str] = "Normal"
    affected_people: Optional[int] = 0
    casualties: Optional[int] = 0
    injuries: Optional[int] = 0
    infrastructure_damage: Optional[str] = ""
    emergency_needs: Optional[str] = ""
    source: Optional[str] = "AI Incident Analyzer"
    reporter_name: Optional[str] = "Anonymous"
    reporter_contact: Optional[str] = ""
    photo_path: Optional[str] = None


class IncidentUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    disaster_type: Optional[str] = None
    location: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    severity: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    affected_people: Optional[int] = None
    casualties: Optional[int] = None
    injuries: Optional[int] = None
    infrastructure_damage: Optional[str] = None
    emergency_needs: Optional[str] = None
    verification_status: Optional[str] = None
    verification_confidence: Optional[float] = None
    assigned_resource_id: Optional[int] = None
    action_notes: Optional[str] = None
    actor_name: Optional[str] = "User"


class IncidentAuditLogResponse(BaseModel):
    id: int
    incident_id: int
    action: str
    old_status: str
    new_status: str
    actor_name: str
    notes: str
    timestamp: datetime

    class Config:
        from_attributes = True


class IncidentResponse(BaseModel):
    id: int
    incident_code: str
    title: str
    description: str
    disaster_type: str
    location: str
    latitude: float
    longitude: float
    location_source: Optional[str] = "manual"
    location_accuracy_m: Optional[float] = None
    severity: str
    priority: str
    status: str
    affected_people: int
    casualties: int
    injuries: int
    infrastructure_damage: str
    emergency_needs: str
    source: str
    reporter_name: str
    reporter_contact: str
    photo_path: Optional[str] = None
    verification_status: str
    verification_confidence: float
    evidence_count: int
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None
    assigned_resource_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class IncidentDetailResponse(IncidentResponse):
    assigned_resource: Optional[ResourceResponse] = None
    audit_logs: List[IncidentAuditLogResponse] = []


# -------------------------------------------------------------
# Verification Action Schemas
# -------------------------------------------------------------
class VerificationAction(BaseModel):
    new_status: str = Field(..., description="VERIFIED, CORROBORATED, DUPLICATE, CONFLICTING, REJECTED, PENDING")
    verifier_name: str
    notes: Optional[str] = ""
    confidence_delta: Optional[float] = 0.0


# -------------------------------------------------------------
# Early Warning Alert Schemas
# -------------------------------------------------------------
class EarlyWarningAlertCreate(BaseModel):
    title: str
    disaster_type: str
    risk_level: str
    location: str
    latitude: float = 0.0
    longitude: float = 0.0
    affected_population: int = 0
    message: str
    target_audience: Optional[str] = "Emergency Responders"
    channels: Optional[str] = "In-App Notification"


class EarlyWarningAlertResponse(BaseModel):
    id: int
    alert_code: str
    title: str
    disaster_type: str
    risk_level: str
    location: str
    latitude: float
    longitude: float
    location_source: Optional[str] = "manual"
    location_accuracy_m: Optional[float] = None
    affected_population: int
    message: str
    target_audience: str
    channels: str
    status: str
    approved_by: Optional[str] = None
    acknowledged_by: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


# -------------------------------------------------------------
# Risk Prediction Schemas
# -------------------------------------------------------------
class LandslideRiskInput(BaseModel):
    rainfall: float
    soil_moisture: float
    slope: float
    elevation: float
    vegetation_loss: float
    terrain_instability: float
    soil_composition: Optional[float] = 50.0


class LandslideRiskOutput(BaseModel):
    risk_score: float
    risk_level: str
    confidence: float
    early_warning: bool
    explanation: Optional[str] = ""
    top_factors: Optional[List[dict]] = []
    model_version: Optional[str] = "v2.0"


# -------------------------------------------------------------
# Citizen Platform Schemas
# -------------------------------------------------------------
class CitizenProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = ""
    address: Optional[str] = ""
    saved_location: Optional[str] = ""
    saved_latitude: Optional[float] = 0.0
    saved_longitude: Optional[float] = 0.0
    emergency_contact_name: Optional[str] = ""
    emergency_contact_phone: Optional[str] = ""
    emergency_contact_relation: Optional[str] = ""
    preferred_language: Optional[str] = "English"
    notify_critical_alerts: Optional[bool] = True
    notify_local_warnings: Optional[bool] = True
    notify_incident_updates: Optional[bool] = True
    location_permission: Optional[bool] = False
    share_location_on_sos: Optional[bool] = True
    hide_personal_details_publicly: Optional[bool] = True


class CitizenProfileResponse(BaseModel):
    user_id: int
    username: str
    full_name: str
    email: str
    phone: str = ""
    address: str = ""
    saved_location: str = ""
    saved_latitude: float = 0.0
    saved_longitude: float = 0.0
    emergency_contact_name: str = ""
    emergency_contact_phone: str = ""
    emergency_contact_relation: str = ""
    preferred_language: str = "English"
    notify_critical_alerts: bool = True
    notify_local_warnings: bool = True
    notify_incident_updates: bool = True
    location_permission: bool = False
    share_location_on_sos: bool = True
    hide_personal_details_publicly: bool = True


class SOSRequestCreate(BaseModel):
    category: str = Field(..., min_length=2, max_length=60)
    description: Optional[str] = ""
    location: str = Field(..., min_length=2, max_length=150)
    latitude: float = 0.0
    longitude: float = 0.0
    contact_phone: Optional[str] = ""


class SOSRequestUpdate(BaseModel):
    status: str
    assigned_resource_id: Optional[int] = None
    responder_notes: Optional[str] = ""


class SOSRequestResponse(BaseModel):
    id: int
    sos_code: str
    user_id: int
    category: str
    description: str
    location: str
    latitude: float
    longitude: float
    location_source: Optional[str] = "manual"
    location_accuracy_m: Optional[float] = None
    contact_phone: str
    status: str
    linked_incident_id: Optional[int] = None
    assigned_resource_id: Optional[int] = None
    responder_notes: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ResourceRequestCreate(BaseModel):
    category: str = Field(..., min_length=2, max_length=60)
    quantity_or_people: int = Field(1, ge=1, le=10000)
    urgency: str = "HIGH"
    location: str = Field(..., min_length=2, max_length=150)
    latitude: float = 0.0
    longitude: float = 0.0
    contact_phone: Optional[str] = ""
    details: Optional[str] = ""


class ResourceRequestUpdate(BaseModel):
    status: str
    assigned_resource_id: Optional[int] = None
    admin_notes: Optional[str] = ""


class ResourceRequestResponse(BaseModel):
    id: int
    request_code: str
    user_id: int
    category: str
    quantity_or_people: int
    urgency: str
    location: str
    latitude: float
    longitude: float
    location_source: Optional[str] = "manual"
    location_accuracy_m: Optional[float] = None
    contact_phone: str
    details: str
    status: str
    assigned_resource_id: Optional[int] = None
    admin_notes: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
