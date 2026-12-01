from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Text, DateTime, ForeignKey, Boolean
from sqlalchemy.orm import relationship

from .database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(30), nullable=False)  # Administrator, Emergency Responder, Citizen
    full_name = Column(String(100), default="")
    email = Column(String(100), default="")
    organization = Column(String(100), default="")
    is_active = Column(Boolean, default=True)
    must_change_password = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class Resource(Base):
    __tablename__ = "resources"

    id = Column(Integer, primary_key=True, index=True)
    resource_code = Column(String(30), unique=True, index=True)
    name = Column(String(100), nullable=False)
    resource_type = Column(String(50), nullable=False)  # Rescue Team, Medical Unit, Shelter, Fire Unit, etc.
    specialization = Column(String(100), default="General Disaster Response")
    location = Column(String(100), nullable=False)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    total_capacity = Column(Integer, default=10)
    available_capacity = Column(Integer, default=10)
    status = Column(String(30), default="AVAILABLE")  # AVAILABLE, RESERVED, DISPATCHED, ON_MISSION, UNAVAILABLE
    contact_person = Column(String(100), default="")
    contact_phone = Column(String(50), default="")
    assigned_incident_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    incidents = relationship("Incident", back_populates="assigned_resource")


class Incident(Base):
    __tablename__ = "incidents"

    id = Column(Integer, primary_key=True, index=True)
    incident_code = Column(String(30), unique=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    disaster_type = Column(String(50), nullable=False)  # Landslide, Flood, Earthquake, Fire, Cyclone, Other
    location = Column(String(100), nullable=False)
    latitude = Column(Float, default=0.0)
    longitude = Column(Float, default=0.0)
    severity = Column(String(30), default="MODERATE")  # LOW, MODERATE, HIGH, CRITICAL
    priority = Column(String(30), default="Normal")    # Routine, Normal, High, Immediate
    # Complete Lifecycle status:
    # REPORTED -> ANALYZED -> UNDER_VERIFICATION -> VERIFIED -> PRIORITIZED ->
    # RESOURCE_ASSIGNED -> DISPATCHED -> RESPONSE_IN_PROGRESS -> RESOLVED -> ARCHIVED
    status = Column(String(40), default="REPORTED", index=True)
    affected_people = Column(Integer, default=0)
    casualties = Column(Integer, default=0)
    injuries = Column(Integer, default=0)
    infrastructure_damage = Column(Text, default="")
    emergency_needs = Column(Text, default="")
    source = Column(String(100), default="AI Incident Analyzer")
    reporter_name = Column(String(100), default="Anonymous")
    reporter_contact = Column(String(50), default="")
    photo_path = Column(String(255), nullable=True)
    
    # Verification details
    verification_status = Column(String(30), default="PENDING")  # PENDING, CORROBORATED, VERIFIED, DUPLICATE, CONFLICTING, REJECTED
    verification_confidence = Column(Float, default=50.0)
    evidence_count = Column(Integer, default=1)
    
    # Resource assignment
    assigned_resource_id = Column(Integer, ForeignKey("resources.id"), nullable=True)
    assigned_resource = relationship("Resource", back_populates="incidents")
    
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    audit_logs = relationship("IncidentAuditLog", back_populates="incident", cascade="all, delete-orphan")


class IncidentAuditLog(Base):
    __tablename__ = "incident_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    incident_id = Column(Integer, ForeignKey("incidents.id"), nullable=False)
    action = Column(String(50), nullable=False)
    old_status = Column(String(40), default="")
    new_status = Column(String(40), default="")
    actor_name = Column(String(100), default="System")
    notes = Column(Text, default="")
    timestamp = Column(DateTime, default=datetime.utcnow)

    incident = relationship("Incident", back_populates="audit_logs")


class EarlyWarningAlert(Base):
    __tablename__ = "early_warning_alerts"

    id = Column(Integer, primary_key=True, index=True)
    alert_code = Column(String(30), unique=True, index=True)
    title = Column(String(200), nullable=False)
    disaster_type = Column(String(50), nullable=False)
    risk_level = Column(String(30), nullable=False)  # LOW, MODERATE, HIGH, CRITICAL
    location = Column(String(100), nullable=False)
    latitude = Column(Float, default=0.0)
    longitude = Column(Float, default=0.0)
    affected_population = Column(Integer, default=0)
    message = Column(Text, nullable=False)
    target_audience = Column(String(100), default="Emergency Responders")
    channels = Column(String(100), default="In-App Notification")
    status = Column(String(30), default="BROADCAST")  # DRAFT, APPROVED, BROADCAST, ACKNOWLEDGED, RESOLVED
    approved_by = Column(String(100), nullable=True)
    acknowledged_by = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
