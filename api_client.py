"""DRISHTI 2.0 Unified API & Data Access Layer
Handles dual-mode operation:
1. REST API Mode (connects to FastAPI backend over HTTP/HTTPS)
2. Direct Database Fallback Mode (transparently persists to SQLite when backend is offline)
Ensures zero broken buttons and reliable persistence in both standalone and client-server deployments.
"""
import os
import requests
from datetime import datetime
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv

load_dotenv()

# Read backend URL from environment or fallback
DEFAULT_BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")

# Import local models for direct DB fallback
from backend.database import SessionLocal
from backend.models import User, Incident, Resource, IncidentAuditLog, EarlyWarningAlert
from backend.security import (
    verify_password,
    hash_password,
    is_rate_limited,
    record_failed_login,
    clear_failed_logins,
    create_password_reset_token,
    verify_password_reset_token
)
from backend.services.ai_analyzer import analyze_incident


class DrishtiClient:
    def __init__(self, backend_url: str = DEFAULT_BACKEND_URL):
        self.backend_url = backend_url.rstrip("/")
        self._auth_token: Optional[str] = None
        self._is_online = None

    def check_health(self) -> Dict[str, Any]:
        """Check if FastAPI backend is reachable."""
        try:
            resp = requests.get(f"{self.backend_url}/health", timeout=2.5)
            if resp.status_code == 200:
                self._is_online = True
                return {"online": True, "mode": "REST_API", "data": resp.json()}
        except Exception:
            pass
        self._is_online = False
        return {"online": False, "mode": "DIRECT_DB", "message": "Backend offline, utilizing persistent local database."}

    @property
    def is_api_online(self) -> bool:
        health = self.check_health()
        return health["online"]

    # -------------------------------------------------------------
    # Authentication & Access Control
    # -------------------------------------------------------------
    def login(self, username: str, password: str, role: Optional[str] = None) -> Dict[str, Any]:
        """Authenticate user against backend or direct database.
        Always retrieves the true account role from the database.
        """
        username_clean = username.strip().lower()

        # Rate limiting check
        locked, rem_mins = is_rate_limited(username_clean)
        if locked:
            return {
                "success": False,
                "error": f"Security Lockout: Too many failed login attempts. Please wait {rem_mins} minutes before trying again."
            }
        
        # 1. Try REST API
        try:
            payload = {"username": username_clean, "password": password}
            if role:
                payload["role"] = role
            resp = requests.post(
                f"{self.backend_url}/auth/login",
                json=payload,
                timeout=4.0
            )
            if resp.status_code == 200:
                data = resp.json()
                self._auth_token = data.get("access_token")
                clear_failed_logins(username_clean)
                return {"success": True, "token": self._auth_token, "user": data.get("user")}
            elif resp.status_code == 429:
                return {"success": False, "error": resp.json().get("detail", "Rate limit exceeded")}
            elif resp.status_code in [401, 403]:
                record_failed_login(username_clean)
                return {"success": False, "error": resp.json().get("detail", "Authentication failed")}
        except Exception:
            pass

        # 2. Fallback to direct DB
        db = SessionLocal()
        try:
            user = db.query(User).filter(User.username == username_clean).first()
            if not user or not verify_password(password, user.password_hash):
                attempts = record_failed_login(username_clean)
                remaining = max(0, 5 - attempts)
                return {
                    "success": False,
                    "error": f"Invalid username or password. ({remaining} attempts remaining before temporary lockout)."
                }
            if not user.is_active:
                return {"success": False, "error": "This account has been deactivated."}
            
            clear_failed_logins(username_clean)
            return {
                "success": True,
                "token": f"local-session-{user.id}",
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "role": user.role,
                    "full_name": user.full_name,
                    "email": user.email,
                    "organization": user.organization
                }
            }
        finally:
            db.close()

    def check_setup_status(self) -> Dict[str, Any]:
        """Check if an administrator account is initialized."""
        try:
            resp = requests.get(f"{self.backend_url}/auth/setup-status", timeout=2.5)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        db = SessionLocal()
        try:
            admin_exists = db.query(User).filter(User.role == "Administrator", User.is_active == True).first() is not None
            return {"admin_configured": admin_exists}
        finally:
            db.close()

    def setup_initial_admin(self, admin_data: Dict[str, Any]) -> Dict[str, Any]:
        """Provision the primary administrator."""
        try:
            resp = requests.post(f"{self.backend_url}/auth/setup-initial-admin", json=admin_data, timeout=4.0)
            if resp.status_code == 200:
                return {"success": True, "user": resp.json()}
        except Exception:
            pass

        db = SessionLocal()
        try:
            admin_exists = db.query(User).filter(User.role == "Administrator", User.is_active == True).first() is not None
            if admin_exists:
                return {"success": False, "error": "Administrator account already exists."}
            
            uname = admin_data.get("username", "admin").strip().lower()
            pwd_hash = hash_password(admin_data.get("password", "1234"))
            new_admin = User(
                username=uname,
                password_hash=pwd_hash,
                role="Administrator",
                full_name=admin_data.get("full_name") or "Primary EOC Administrator",
                email=admin_data.get("email") or f"{uname}@geoshield.gov.in",
                organization=admin_data.get("organization") or "GEOSHIELD Command Authority",
                is_active=True
            )
            db.add(new_admin)
            db.commit()
            return {"success": True, "username": new_admin.username, "role": new_admin.role}
        finally:
            db.close()

    def forgot_password(self, username: str) -> Dict[str, Any]:
        """Issue password recovery token for an account."""
        clean_u = username.strip().lower()
        try:
            resp = requests.post(f"{self.backend_url}/auth/forgot-password", params={"username": clean_u}, timeout=4.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        db = SessionLocal()
        try:
            u = db.query(User).filter(User.username == clean_u).first()
            if not u:
                return {"success": False, "message": "If this account exists, a recovery token has been generated."}
            token = create_password_reset_token(u.username)
            return {"success": True, "message": "Recovery token issued.", "reset_token": token}
        finally:
            db.close()

    def reset_password(self, token: str, new_password: str) -> Dict[str, Any]:
        """Reset password using recovery token."""
        try:
            resp = requests.post(
                f"{self.backend_url}/auth/reset-password",
                params={"token": token, "new_password": new_password},
                timeout=4.0
            )
            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code in [400, 404]:
                return {"success": False, "error": resp.json().get("detail")}
        except Exception:
            pass

        uname = verify_password_reset_token(token)
        if not uname:
            return {"success": False, "error": "Invalid or expired recovery token."}
        if len(new_password) < 4:
            return {"success": False, "error": "Password must be at least 4 characters long."}

        db = SessionLocal()
        try:
            u = db.query(User).filter(User.username == uname).first()
            if not u:
                return {"success": False, "error": "User not found."}
            u.password_hash = hash_password(new_password)
            db.commit()
            clear_failed_logins(uname)
            return {"success": True, "message": f"Password for '{uname}' updated successfully."}
        finally:
            db.close()

    def get_users(self) -> List[Dict[str, Any]]:
        """List registered users (Admin function)."""
        db = SessionLocal()
        try:
            users = db.query(User).all()
            return [
                {
                    "id": u.id,
                    "username": u.username,
                    "role": u.role,
                    "full_name": u.full_name,
                    "email": u.email,
                    "organization": u.organization,
                    "is_active": u.is_active,
                    "created_at": u.created_at.strftime("%Y-%m-%d %H:%M") if u.created_at else ""
                }
                for u in users
            ]
        finally:
            db.close()

    def create_user(
        self,
        username: str,
        password: str,
        role: str = "Emergency Responder",
        full_name: str = "",
        email: str = "",
        organization: str = ""
    ) -> Dict[str, Any]:
        """Create a new user with PBKDF2 password hashing."""
        db = SessionLocal()
        try:
            uname = username.strip().lower()
            existing = db.query(User).filter(User.username == uname).first()
            if existing:
                return {"success": False, "error": f"Username '{uname}' already exists."}
            
            pwd_hash = hash_password(password)
            new_u = User(
                username=uname,
                password_hash=pwd_hash,
                role=role,
                full_name=full_name or uname.capitalize(),
                email=email or f"{uname}@drishti.gov.in",
                organization=organization or "DRISHTI Operations",
                is_active=True
            )
            db.add(new_u)
            db.commit()
            db.refresh(new_u)
            return {"success": True, "id": new_u.id, "username": new_u.username, "role": new_u.role}
        finally:
            db.close()

    # -------------------------------------------------------------
    # Incidents
    # -------------------------------------------------------------
    def get_incidents(
        self,
        status: Optional[str] = None,
        disaster_type: Optional[str] = None,
        severity: Optional[str] = None,
        verification_status: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Retrieve incidents from API or fallback DB."""
        try:
            params = {}
            if status: params["status"] = status
            if disaster_type: params["disaster_type"] = disaster_type
            if severity: params["severity"] = severity
            if verification_status: params["verification_status"] = verification_status
            
            resp = requests.get(f"{self.backend_url}/incidents/", params=params, timeout=4.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback to direct DB
        db = SessionLocal()
        try:
            query = db.query(Incident)
            if status:
                query = query.filter(Incident.status == status)
            if disaster_type:
                query = query.filter(Incident.disaster_type.ilike(f"%{disaster_type}%"))
            if severity:
                query = query.filter(Incident.severity == severity.upper())
            if verification_status:
                query = query.filter(Incident.verification_status == verification_status.upper())
            
            records = query.order_by(Incident.created_at.desc()).all()
            return [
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
                    "affected_people": inc.affected_people,
                    "casualties": inc.casualties,
                    "injuries": inc.injuries,
                    "infrastructure_damage": inc.infrastructure_damage,
                    "emergency_needs": inc.emergency_needs,
                    "source": inc.source,
                    "reporter_name": inc.reporter_name,
                    "reporter_contact": inc.reporter_contact,
                    "photo_path": inc.photo_path,
                    "verification_status": inc.verification_status,
                    "verification_confidence": inc.verification_confidence,
                    "evidence_count": inc.evidence_count,
                    "assigned_resource_id": inc.assigned_resource_id,
                    "created_at": inc.created_at.isoformat() if inc.created_at else "",
                    "updated_at": inc.updated_at.isoformat() if inc.updated_at else ""
                }
                for inc in records
            ]
        finally:
            db.close()

    def create_incident(self, incident_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create new incident with audit logging."""
        try:
            resp = requests.post(f"{self.backend_url}/incidents/", json=incident_data, timeout=4.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback to direct DB
        db = SessionLocal()
        try:
            count = db.query(Incident).count()
            incident_code = f"INC-{2043 + count}"

            # Calculate severity if not explicit
            desc = incident_data.get("description", "")
            title = incident_data.get("title", "")
            analysis = analyze_incident(f"{title} {desc}")
            sev = incident_data.get("severity") or analysis.get("severity", "MODERATE")
            prio = incident_data.get("priority") or analysis.get("priority", "Normal")

            new_inc = Incident(
                incident_code=incident_code,
                title=title,
                description=desc,
                disaster_type=incident_data.get("disaster_type", analysis.get("disaster_type", "Other")),
                location=incident_data.get("location", "Unknown"),
                latitude=float(incident_data.get("latitude", 0.0) or 0.0),
                longitude=float(incident_data.get("longitude", 0.0) or 0.0),
                severity=sev.upper(),
                priority=prio,
                status="REPORTED",
                affected_people=int(incident_data.get("affected_people", 0) or 0),
                casualties=int(incident_data.get("casualties", 0) or 0),
                injuries=int(incident_data.get("injuries", 0) or 0),
                infrastructure_damage=incident_data.get("infrastructure_damage", ""),
                emergency_needs=incident_data.get("emergency_needs", ""),
                source=incident_data.get("source", "Citizen Report"),
                reporter_name=incident_data.get("reporter_name", "Anonymous"),
                reporter_contact=incident_data.get("reporter_contact", ""),
                photo_path=incident_data.get("photo_path"),
                verification_status="PENDING",
                verification_confidence=60.0,
                evidence_count=1,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow()
            )
            db.add(new_inc)
            db.commit()
            db.refresh(new_inc)

            audit = IncidentAuditLog(
                incident_id=new_inc.id,
                action="INCIDENT_REPORTED",
                old_status="",
                new_status="REPORTED",
                actor_name=new_inc.reporter_name or "Reporter",
                notes=f"Reported incident: {new_inc.title}",
                timestamp=datetime.utcnow()
            )
            db.add(audit)
            db.commit()

            return {
                "id": new_inc.id,
                "incident_code": new_inc.incident_code,
                "title": new_inc.title,
                "description": new_inc.description,
                "disaster_type": new_inc.disaster_type,
                "location": new_inc.location,
                "latitude": new_inc.latitude,
                "longitude": new_inc.longitude,
                "severity": new_inc.severity,
                "priority": new_inc.priority,
                "status": new_inc.status,
                "affected_people": new_inc.affected_people,
                "source": new_inc.source,
                "verification_status": new_inc.verification_status,
                "created_at": new_inc.created_at.isoformat()
            }
        finally:
            db.close()

    def update_incident_status(
        self,
        incident_id: int,
        new_status: str,
        actor_name: str = "Responder",
        notes: str = ""
    ) -> Dict[str, Any]:
        """Update incident status and lifecycle."""
        try:
            resp = requests.patch(
                f"{self.backend_url}/incidents/{incident_id}",
                json={"status": new_status, "actor_name": actor_name, "action_notes": notes},
                timeout=4.0
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback to direct DB
        db = SessionLocal()
        try:
            inc = db.query(Incident).filter(Incident.id == incident_id).first()
            if not inc:
                return {"error": "Incident not found"}
            old_status = inc.status
            inc.status = new_status
            inc.updated_at = datetime.utcnow()
            
            audit = IncidentAuditLog(
                incident_id=inc.id,
                action="STATUS_CHANGE",
                old_status=old_status,
                new_status=new_status,
                actor_name=actor_name,
                notes=notes or f"Status changed to {new_status}",
                timestamp=datetime.utcnow()
            )
            db.add(audit)
            db.commit()
            db.refresh(inc)
            return {"id": inc.id, "incident_code": inc.incident_code, "status": inc.status}
        finally:
            db.close()

    def get_audit_logs(self, incident_id: int) -> List[Dict[str, Any]]:
        """Fetch audit log history for an incident."""
        db = SessionLocal()
        try:
            logs = db.query(IncidentAuditLog).filter(
                IncidentAuditLog.incident_id == incident_id
            ).order_by(IncidentAuditLog.timestamp.desc()).all()
            return [
                {
                    "id": l.id,
                    "action": l.action,
                    "old_status": l.old_status,
                    "new_status": l.new_status,
                    "actor_name": l.actor_name,
                    "notes": l.notes,
                    "timestamp": l.timestamp.strftime("%d %b %Y %H:%M") if l.timestamp else ""
                }
                for l in logs
            ]
        finally:
            db.close()

    # -------------------------------------------------------------
    # Resources & Dispatch
    # -------------------------------------------------------------
    def get_resources(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieve emergency resources."""
        try:
            params = {"status": status} if status else {}
            resp = requests.get(f"{self.backend_url}/resources/", params=params, timeout=4.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        db = SessionLocal()
        try:
            query = db.query(Resource)
            if status:
                query = query.filter(Resource.status == status.upper())
            records = query.order_by(Resource.id.asc()).all()
            return [
                {
                    "id": r.id,
                    "resource_code": r.resource_code,
                    "name": r.name,
                    "resource_type": r.resource_type,
                    "specialization": r.specialization,
                    "location": r.location,
                    "latitude": r.latitude,
                    "longitude": r.longitude,
                    "total_capacity": r.total_capacity,
                    "available_capacity": r.available_capacity,
                    "status": r.status,
                    "contact_person": r.contact_person,
                    "contact_phone": r.contact_phone,
                    "assigned_incident_id": r.assigned_incident_id
                }
                for r in records
            ]
        finally:
            db.close()

    def dispatch_resource(self, resource_id: int, incident_id: int, notes: str = "") -> Dict[str, Any]:
        """Dispatch a resource to an incident."""
        try:
            resp = requests.post(
                f"{self.backend_url}/resources/{resource_id}/dispatch",
                json={"incident_id": incident_id, "notes": notes},
                timeout=4.0
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback to direct DB
        db = SessionLocal()
        try:
            res = db.query(Resource).filter(Resource.id == resource_id).first()
            inc = db.query(Incident).filter(Incident.id == incident_id).first()
            if not res or not inc:
                return {"error": "Resource or Incident not found"}
            
            res.status = "DISPATCHED"
            res.assigned_incident_id = inc.id
            if res.available_capacity > 0:
                res.available_capacity = max(0, res.available_capacity - 1)
            
            old_status = inc.status
            inc.status = "DISPATCHED"
            inc.assigned_resource_id = res.id

            audit = IncidentAuditLog(
                incident_id=inc.id,
                action="RESOURCE_DISPATCHED",
                old_status=old_status,
                new_status="DISPATCHED",
                actor_name="Command Dispatcher",
                notes=f"Dispatched {res.name}. {notes}",
                timestamp=datetime.utcnow()
            )
            db.add(audit)
            db.commit()
            return {"success": True, "message": f"Successfully dispatched {res.name} to {inc.incident_code}"}
        finally:
            db.close()

    # -------------------------------------------------------------
    # Verification
    # -------------------------------------------------------------
    def verify_incident(self, incident_id: int, new_status: str, verifier: str, notes: str = "") -> Dict[str, Any]:
        """Perform incident verification action."""
        try:
            resp = requests.post(
                f"{self.backend_url}/verification/{incident_id}/action",
                json={"new_status": new_status, "verifier_name": verifier, "notes": notes},
                timeout=4.0
            )
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback DB
        db = SessionLocal()
        try:
            inc = db.query(Incident).filter(Incident.id == incident_id).first()
            if not inc:
                return {"error": "Incident not found"}
            
            old_verif = inc.verification_status
            old_status = inc.status
            inc.verification_status = new_status.upper()
            
            if new_status.upper() == "VERIFIED":
                if inc.status in ["REPORTED", "ANALYZED", "UNDER_VERIFICATION"]:
                    inc.status = "VERIFIED"
                inc.verification_confidence = max(inc.verification_confidence, 88.0)
            elif new_status.upper() == "CORROBORATED":
                inc.evidence_count += 1
                inc.verification_confidence = max(inc.verification_confidence, 78.0)
            elif new_status.upper() in ["REJECTED", "DUPLICATE"]:
                inc.status = "ARCHIVED"

            audit = IncidentAuditLog(
                incident_id=inc.id,
                action=f"VERIFICATION_{new_status.upper()}",
                old_status=old_status,
                new_status=inc.status,
                actor_name=verifier,
                notes=notes or f"Verification set to {new_status}",
                timestamp=datetime.utcnow()
            )
            db.add(audit)
            db.commit()
            db.refresh(inc)
            return {"id": inc.id, "verification_status": inc.verification_status, "status": inc.status}
        finally:
            db.close()

    # -------------------------------------------------------------
    # Analytics
    # -------------------------------------------------------------
    def get_analytics(self) -> Dict[str, Any]:
        """Get aggregated analytics summary."""
        try:
            resp = requests.get(f"{self.backend_url}/analytics/summary", timeout=4.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback DB
        from backend.routes.analytics import get_analytics_summary
        db = SessionLocal()
        try:
            return get_analytics_summary(db=db)
        finally:
            db.close()

    # -------------------------------------------------------------
    # Early Warnings & Alerts
    # -------------------------------------------------------------
    def get_alerts(self, risk_level: Optional[str] = None, status: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieve early warning alerts."""
        try:
            params = {}
            if risk_level:
                params["risk_level"] = risk_level
            if status:
                params["status"] = status
            resp = requests.get(f"{self.backend_url}/alerts/", params=params, timeout=4.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback direct DB
        db = SessionLocal()
        try:
            q = db.query(EarlyWarningAlert)
            if risk_level:
                q = q.filter(EarlyWarningAlert.risk_level == risk_level.upper())
            if status:
                q = q.filter(EarlyWarningAlert.status == status.upper())
            alerts = q.order_by(EarlyWarningAlert.created_at.desc()).all()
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
                    "approved_by": a.approved_by,
                    "acknowledged_by": a.acknowledged_by,
                    "created_at": a.created_at.strftime("%Y-%m-%d %H:%M:%S") if a.created_at else ""
                }
                for a in alerts
            ]
        finally:
            db.close()

    def create_alert(self, alert_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new early warning alert."""
        try:
            resp = requests.post(f"{self.backend_url}/alerts/", json=alert_data, timeout=4.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback direct DB
        db = SessionLocal()
        try:
            count = db.query(EarlyWarningAlert).count()
            alert_code = f"WRN-{datetime.utcnow().year}-{100 + count + 1}"
            r_level = alert_data.get("risk_level", "MODERATE").upper()
            initial_status = "DRAFT" if r_level == "CRITICAL" else "BROADCAST"

            new_alert = EarlyWarningAlert(
                alert_code=alert_code,
                title=alert_data.get("title", f"{r_level} Early Warning"),
                disaster_type=alert_data.get("disaster_type", "General"),
                risk_level=r_level,
                location=alert_data.get("location", "Regional"),
                latitude=float(alert_data.get("latitude") or 0.0),
                longitude=float(alert_data.get("longitude") or 0.0),
                affected_population=int(alert_data.get("affected_population") or 0),
                message=alert_data.get("message", ""),
                target_audience=alert_data.get("target_audience", "Emergency Responders"),
                channels=alert_data.get("channels", "In-App Notification, SMS"),
                status=initial_status
            )
            db.add(new_alert)
            db.commit()
            db.refresh(new_alert)
            return {
                "id": new_alert.id,
                "alert_code": new_alert.alert_code,
                "title": new_alert.title,
                "status": new_alert.status,
                "message": "Alert created successfully"
            }
        finally:
            db.close()

    def approve_alert(self, alert_id: int, approver_name: str = "Command Supervisor") -> Dict[str, Any]:
        """Authorize a draft / critical alert for broadcast."""
        try:
            resp = requests.post(f"{self.backend_url}/alerts/{alert_id}/approve", params={"approver_name": approver_name}, timeout=4.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback direct DB
        db = SessionLocal()
        try:
            a = db.query(EarlyWarningAlert).filter(EarlyWarningAlert.id == alert_id).first()
            if not a:
                return {"error": "Alert not found"}
            a.status = "APPROVED"
            a.approved_by = approver_name
            db.commit()
            return {"id": a.id, "status": "APPROVED", "approved_by": approver_name}
        finally:
            db.close()

    def acknowledge_alert(self, alert_id: int, responder_name: str = "Duty Responder") -> Dict[str, Any]:
        """Acknowledge an alert."""
        try:
            resp = requests.post(f"{self.backend_url}/alerts/{alert_id}/acknowledge", params={"acknowledged_by": responder_name}, timeout=4.0)
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback direct DB
        db = SessionLocal()
        try:
            a = db.query(EarlyWarningAlert).filter(EarlyWarningAlert.id == alert_id).first()
            if not a:
                return {"error": "Alert not found"}
            a.status = "ACKNOWLEDGED"
            a.acknowledged_by = responder_name
            db.commit()
            return {"id": a.id, "status": "ACKNOWLEDGED", "acknowledged_by": responder_name}
        finally:
            db.close()


# Singleton client instance
api_client = DrishtiClient()
