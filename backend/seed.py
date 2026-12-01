"""Database seed script for DRISHTI 2.0.
Populates initial secure credentials, base emergency resources, and benchmark incidents.
"""
import os
import secrets
from datetime import datetime, timedelta
from .database import engine, Base, SessionLocal
from .models import User, Resource, Incident, IncidentAuditLog, EarlyWarningAlert
from .security import hash_password, is_production_env, validate_password_strength


def _resolve_dev_seed_password(env_var: str, role: str) -> str:
    """Resolve a strong development-only seed password from env or runtime CSPRNG.
    Never uses hardcoded weak passwords like '1234' and never logs generated secrets.
    """
    val = os.getenv(env_var, "").strip()
    if val:
        validate_password_strength(val, role=role)
        return val
    # Generate a strong random per-run secret in memory for non-production environments
    return f"Dev!{secrets.token_urlsafe(12)}9a"


def seed_database(reset: bool = True):
    if reset:
        print("[DRISHTI SEED] Re-initializing database schema...")
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    try:
        # 1. Seed Users ONLY in non-production environments when explicitly enabled
        enable_dev_seed = os.getenv("ENABLE_DEV_SEED", "true").strip().lower() == "true"
        if not is_production_env() and enable_dev_seed and db.query(User).count() == 0:
            print("[DRISHTI SEED] Seeding development accounts (must_change_password=True)...")
            users = [
                User(
                    username="admin",
                    password_hash=hash_password(_resolve_dev_seed_password("DEV_ADMIN_PASSWORD", "Administrator")),
                    role="Administrator",
                    full_name="Chief Disaster Operations Officer",
                    email="admin@drishti.gov.in",
                    organization="National Disaster Management Command",
                    is_active=True,
                    must_change_password=True,
                ),
                User(
                    username="responder",
                    password_hash=hash_password(_resolve_dev_seed_password("DEV_RESPONDER_PASSWORD", "Emergency Responder")),
                    role="Emergency Responder",
                    full_name="Regional Response Coordinator",
                    email="responder@drishti.gov.in",
                    organization="NDRF / SDRF Rapid Deployment",
                    is_active=True,
                    must_change_password=True,
                ),
                User(
                    username="citizen",
                    password_hash=hash_password(_resolve_dev_seed_password("DEV_CITIZEN_PASSWORD", "Citizen")),
                    role="Citizen",
                    full_name="Verified Citizen Reporter",
                    email="citizen@drishti.community",
                    organization="Community Observer Network",
                    is_active=True,
                    must_change_password=True,
                )
            ]
            db.add_all(users)
            db.commit()
            print("[DRISHTI SEED] Development users seeded successfully.")

        # 2. Seed Resources if not present
        if db.query(Resource).count() == 0:
            print("[DRISHTI SEED] Seeding emergency response resources...")
            resources = [
                Resource(
                    resource_code="RES-NER-01",
                    name="NER Mountain Rescue Team Alpha",
                    resource_type="Rescue Team",
                    specialization="High-Altitude & Landslide Rescue",
                    location="Sikkim",
                    latitude=27.5330,
                    longitude=88.5122,
                    total_capacity=15,
                    available_capacity=15,
                    status="AVAILABLE",
                    contact_person="Capt. T. Dorjee",
                    contact_phone="+91-3592-200101"
                ),
                Resource(
                    resource_code="RES-NER-02",
                    name="Arunachal Rapid Response Unit",
                    resource_type="Rescue Team",
                    specialization="Torrential Flood & Debris Rescue",
                    location="Arunachal Pradesh",
                    latitude=28.2180,
                    longitude=94.7278,
                    total_capacity=12,
                    available_capacity=12,
                    status="AVAILABLE",
                    contact_person="Maj. R. Tasso",
                    contact_phone="+91-360-221234"
                ),
                Resource(
                    resource_code="RES-NER-03",
                    name="Meghalaya Trauma & Medical Mobile Unit",
                    resource_type="Medical Unit",
                    specialization="Emergency Triage & Trauma Care",
                    location="Meghalaya",
                    latitude=25.4670,
                    longitude=91.3662,
                    total_capacity=45,
                    available_capacity=45,
                    status="AVAILABLE",
                    contact_person="Dr. P. Lyngdoh",
                    contact_phone="+91-364-250999"
                ),
                Resource(
                    resource_code="RES-NER-04",
                    name="Mizoram Community Evacuation Shelter 01",
                    resource_type="Shelter",
                    specialization="Temporary Inhabitant Relief & Supplies",
                    location="Mizoram",
                    latitude=23.1645,
                    longitude=92.9376,
                    total_capacity=300,
                    available_capacity=300,
                    status="AVAILABLE",
                    contact_person="Officer L. Ralte",
                    contact_phone="+91-389-231122"
                ),
                Resource(
                    resource_code="RES-NER-05",
                    name="Manipur Specialized Rescue Unit",
                    resource_type="Rescue Team",
                    specialization="Urban & Rural Flood Extraction",
                    location="Manipur",
                    latitude=24.6637,
                    longitude=93.9063,
                    total_capacity=10,
                    available_capacity=3,
                    status="DISPATCHED",
                    contact_person="Commander N. Singh",
                    contact_phone="+91-385-245110"
                ),
                Resource(
                    resource_code="RES-JK-01",
                    name="Jammu & Kashmir Alpine Disaster Force",
                    resource_type="Rescue Team",
                    specialization="Avalanche & Slope Failure Rescue",
                    location="Jammu & Kashmir",
                    latitude=33.7782,
                    longitude=76.5762,
                    total_capacity=20,
                    available_capacity=20,
                    status="AVAILABLE",
                    contact_person="Col. A. Bhat",
                    contact_phone="+91-194-245678"
                ),
                Resource(
                    resource_code="RES-ASM-01",
                    name="Assam Riverine Flood Battalion",
                    resource_type="Rescue Team",
                    specialization="Brahmaputra Basin Water Inundation",
                    location="Assam",
                    latitude=26.2006,
                    longitude=92.9376,
                    total_capacity=25,
                    available_capacity=25,
                    status="AVAILABLE",
                    contact_person="Lt. Col. D. Baruah",
                    contact_phone="+91-361-267890"
                )
            ]
            db.add_all(resources)
            db.commit()
            print("[DRISHTI SEED] Resources seeded successfully.")

        # 3. Seed Incidents with proper status and audit history if empty
        if db.query(Incident).count() == 0:
            print("[DRISHTI SEED] Seeding initial disaster incidents...")
            incidents = [
                Incident(
                    incident_code="INC-2042",
                    title="North Sikkim Slope Failure & Road Disruption",
                    description="Heavy rainfall triggered significant slope failure near Mangan highway. Potential road blockage and secondary landslide hazard.",
                    disaster_type="Landslide",
                    location="Sikkim",
                    latitude=27.5330,
                    longitude=88.5122,
                    severity="CRITICAL",
                    priority="Immediate",
                    status="PRIORITIZED",
                    affected_people=65,
                    casualties=0,
                    injuries=4,
                    infrastructure_damage="National Highway blocked at KM 42, electrical poles tilted.",
                    emergency_needs="Heavy earthmovers, medical evacuation, drone reconnaissance.",
                    source="Field Sensor & Citizen Multi-Report",
                    verification_status="VERIFIED",
                    verification_confidence=92.0,
                    evidence_count=3,
                    created_at=datetime.utcnow() - timedelta(minutes=45)
                ),
                Incident(
                    incident_code="INC-2041",
                    title="Siang River Valley Landslide Warning",
                    description="Continuous torrential rainfall has saturated upper slope soils, causing minor mudslides and rockfalls toward riverbed.",
                    disaster_type="Landslide",
                    location="Arunachal Pradesh",
                    latitude=28.2180,
                    longitude=94.7278,
                    severity="HIGH",
                    priority="High",
                    status="UNDER_VERIFICATION",
                    affected_people=42,
                    casualties=0,
                    injuries=1,
                    infrastructure_damage="Secondary village access road cracked.",
                    emergency_needs="Slope stabilization barriers, traffic diversion.",
                    source="AI Incident Analyzer",
                    verification_status="CORROBORATED",
                    verification_confidence=87.0,
                    evidence_count=2,
                    created_at=datetime.utcnow() - timedelta(minutes=90)
                ),
                Incident(
                    incident_code="INC-2040",
                    title="East Khasi Hills Waterlogging & Soil Inundation",
                    description="Flash precipitation exceeding 180mm recorded over 6 hours. High runoff leading to localized land slips and structural risk.",
                    disaster_type="Flood",
                    location="Meghalaya",
                    latitude=25.4670,
                    longitude=91.3662,
                    severity="HIGH",
                    priority="High",
                    status="RESOURCE_ASSIGNED",
                    affected_people=85,
                    casualties=0,
                    injuries=2,
                    infrastructure_damage="Culvert overflow, 2 rural dwellings partially flooded.",
                    emergency_needs="Dewatering pumps, emergency rations, shelter support.",
                    source="Disaster Monitoring Station",
                    verification_status="VERIFIED",
                    verification_confidence=94.0,
                    evidence_count=4,
                    assigned_resource_id=3,
                    created_at=datetime.utcnow() - timedelta(hours=3)
                ),
                Incident(
                    incident_code="INC-2039",
                    title="Ramban Highway Debris Flow Alert",
                    description="Severe hillside instability along Jammu-Srinagar national highway corridor following unseasonal downpour.",
                    disaster_type="Landslide",
                    location="Jammu & Kashmir",
                    latitude=33.2420,
                    longitude=75.1950,
                    severity="HIGH",
                    priority="Immediate",
                    status="DISPATCHED",
                    affected_people=120,
                    casualties=0,
                    injuries=3,
                    infrastructure_damage="Major national supply artery blocked for 3km.",
                    emergency_needs="Bulldozers, emergency transit camps, police escort.",
                    source="Official Highway Traffic Authority",
                    verification_status="VERIFIED",
                    verification_confidence=98.0,
                    evidence_count=5,
                    assigned_resource_id=6,
                    created_at=datetime.utcnow() - timedelta(hours=4)
                )
            ]
            db.add_all(incidents)
            db.commit()

            # Add audit logs for seeded incidents
            for inc in incidents:
                audit = IncidentAuditLog(
                    incident_id=inc.id,
                    action="INCIDENT_INITIALIZED",
                    old_status="REPORTED",
                    new_status=inc.status,
                    actor_name="DRISHTI System",
                    notes=f"Initial ingestion and verified lifecycle initialization ({inc.incident_code}).",
                    timestamp=inc.created_at
                )
                db.add(audit)
            db.commit()
            print("[DRISHTI SEED] Incidents and audit records seeded successfully.")

        # 4. Seed Early Warning Alerts if empty
        if db.query(EarlyWarningAlert).count() == 0:
            alerts = [
                EarlyWarningAlert(
                    alert_code="WRN-2026-001",
                    title="High Landslide Alert - North Sikkim & Teesta Basin",
                    disaster_type="Landslide",
                    risk_level="HIGH",
                    location="Sikkim",
                    latitude=27.5330,
                    longitude=88.5122,
                    affected_population=5000,
                    message="Soil moisture saturation exceeds 82% with forecast rainfall of 65mm/hr. High vulnerability to slope destabilization.",
                    target_audience="Emergency Responders & District Magistrates",
                    channels="In-App Notification, SMS, Emergency Portal",
                    status="BROADCAST",
                    approved_by="Chief Operations Officer"
                ),
                EarlyWarningAlert(
                    alert_code="WRN-2026-002",
                    title="Critical Flash Flood Warning - East Khasi Hills",
                    disaster_type="Flood",
                    risk_level="CRITICAL",
                    location="Meghalaya",
                    latitude=25.4670,
                    longitude=91.3662,
                    affected_population=8500,
                    message="Runoff volume critical. Evacuation to higher designated emergency shelters advised immediately.",
                    target_audience="All Responders & General Public",
                    channels="Public Broadcast, In-App Notification, Cell Broadcast",
                    status="APPROVED",
                    approved_by="State Disaster Authority"
                )
            ]
            db.add_all(alerts)
            db.commit()
            print("[DRISHTI SEED] Early Warning alerts seeded successfully.")

    except Exception as e:
        db.rollback()
        print(f"[DRISHTI SEED ERROR] {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    seed_database()
