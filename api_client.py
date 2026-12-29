"""DRISHTI 2.0 Unified API & Data Access Layer
Handles dual-mode operation:
1. REST API Mode (connects to FastAPI backend over HTTP/HTTPS)
2. Direct Database Fallback Mode (transparently persists to SQLite when backend is offline)
Ensures zero broken buttons and reliable persistence in both standalone and client-server deployments.
"""
import logging
import os
import time
import requests
from datetime import datetime
from typing import List, Dict, Any, Optional
from urllib.parse import urlparse
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("geoshield.api_client")

# Read backend URL from environment or fallback
DEFAULT_BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")

# Import local models for isolated local development/test fallback only
from backend.models import User, Incident, Resource, IncidentAuditLog, EarlyWarningAlert
from backend.security import (
    verify_password,
    hash_password,
    validate_password_strength,
    create_access_token,
    verify_access_token,
    revoke_token,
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
        self.last_error: Optional[str] = None

    def _is_remote_backend(self) -> bool:
        app_env = os.getenv("APP_ENV", "development").strip().lower()
        if app_env in ("production", "prod"):
            return True
        host = (urlparse(self.backend_url).hostname or "").lower()
        return host not in ("127.0.0.1", "localhost", "0.0.0.0", "")

    def _allow_direct_db_fallback(self) -> bool:
        return not self._is_remote_backend()

    def _get_direct_db_session(self):
        if not self._allow_direct_db_fallback():
            raise RuntimeError(
                "Direct database fallback is disabled in remote/production mode."
            )
        from backend.database import SessionLocal
        return SessionLocal()

    def _http_timeout(self, default_local: float = 4.0, default_remote: float = 25.0) -> float:
        return default_remote if self._is_remote_backend() else default_local

    def _request(
        self,
        method: str,
        path: str,
        timeout: Optional[float] = None,
        retries: Optional[int] = None,
        **kwargs,
    ) -> Optional[requests.Response]:
        """Execute an HTTP request to the FastAPI backend with cold-start retries in remote mode."""
        url = f"{self.backend_url}{path}"
        eff_timeout = timeout if timeout is not None else self._http_timeout()
        max_attempts = (retries if retries is not None else (2 if self._is_remote_backend() else 1))

        for attempt in range(1, max_attempts + 1):
            try:
                resp = requests.request(method, url, timeout=eff_timeout, **kwargs)
                if resp.status_code in (502, 503, 504) and attempt < max_attempts:
                    logger.warning("Backend %s %s returned HTTP %s; retrying...", method, path, resp.status_code)
                    time.sleep(1.5)
                    continue
                self.last_error = None
                return resp
            except requests.exceptions.RequestException as exc:
                self.last_error = f"Backend {method} {path} failed: {type(exc).__name__}"
                logger.warning("Backend %s %s request error (attempt %d/%d): %s", method, path, attempt, max_attempts, type(exc).__name__)
                if attempt < max_attempts:
                    time.sleep(1.5)
        return None

    def set_token(self, token: Optional[str]) -> None:
        self._auth_token = token

    def _auth_headers(self, token: Optional[str] = None) -> Dict[str, str]:
        tok = token or self._auth_token
        return {"Authorization": f"Bearer {tok}"} if tok else {}

    def _authorize_direct_db(
        self,
        db,
        allowed_roles: Optional[List[str]] = None,
        token: Optional[str] = None,
        allow_pending_change: bool = False,
    ) -> tuple[Optional[User], Optional[str]]:
        """Enforce token, session expiration, must_change_password, and RBAC in direct-DB fallback."""
        tok = token or self._auth_token
        if not tok:
            return None, "Authentication required."
        payload = verify_access_token(tok)
        if not payload:
            return None, "Session token expired or invalid."
        user = db.query(User).filter(User.id == payload.get("sub")).first()
        if not user or not user.is_active:
            return None, "User account is inactive or not found."
        if not allow_pending_change and getattr(user, "must_change_password", False):
            return None, "Password change required before accessing this resource."
        if allowed_roles and user.role not in allowed_roles:
            return None, f"Access denied: Role '{user.role}' lacks required permissions."
        return user, None

    def check_health(self) -> Dict[str, Any]:
        """Check if FastAPI backend is reachable."""
        resp = self._request("GET", "/health", timeout=self._http_timeout(default_local=2.5, default_remote=25.0))
        if resp is not None and resp.status_code == 200:
            self._is_online = True
            return {"online": True, "mode": "REST_API", "data": resp.json()}
        self._is_online = False
        if not self._allow_direct_db_fallback():
            return {
                "online": False,
                "mode": "REST_API_UNAVAILABLE",
                "message": self.last_error or "Production FastAPI backend is temporarily unreachable."
            }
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
                timeout=self._http_timeout()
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
        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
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
            signed_token = create_access_token({
                "sub": user.id,
                "username": user.username,
                "role": user.role
            })
            self._auth_token = signed_token
            return {
                "success": True,
                "token": signed_token,
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "role": user.role,
                    "full_name": user.full_name,
                    "email": user.email,
                    "organization": user.organization,
                    "is_active": user.is_active,
                    "must_change_password": bool(getattr(user, "must_change_password", False)),
                }
            }
        finally:
            db.close()

    def logout(self, token: Optional[str] = None) -> Dict[str, Any]:
        """Log out and revoke the active bearer token."""
        tok = token or self._auth_token
        try:
            if tok:
                resp = requests.post(
                    f"{self.backend_url}/auth/logout",
                    headers=self._auth_headers(tok),
                    timeout=self._http_timeout()
                )
                if resp.status_code == 200:
                    self._auth_token = None
                    return resp.json()
        except Exception:
            pass

        if tok:
            payload = verify_access_token(tok)
            if payload:
                exp_str = payload.get("exp")
                exp_dt = datetime.fromisoformat(exp_str) if exp_str else None
                revoke_token(payload.get("jti"), exp=exp_dt)
        self._auth_token = None
        return {"success": True, "message": "Logged out successfully."}

    def validate_session(self, token: Optional[str] = None) -> Dict[str, Any]:
        """Validate current session token and return fresh user profile or error."""
        tok = token or self._auth_token
        if not tok:
            return {"valid": False, "error": "No session token."}
        try:
            resp = requests.get(
                f"{self.backend_url}/auth/me",
                headers=self._auth_headers(tok),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                self._auth_token = tok
                return {"valid": True, "user": resp.json()}
            if resp.status_code in (401, 403):
                return {"valid": False, "error": resp.json().get("detail", "Session expired.")}
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            user, err = self._authorize_direct_db(db, token=tok, allow_pending_change=True)
            if err or not user:
                return {"valid": False, "error": err or "Session expired."}
            self._auth_token = tok
            return {
                "valid": True,
                "user": {
                    "id": user.id,
                    "username": user.username,
                    "role": user.role,
                    "full_name": user.full_name,
                    "email": user.email,
                    "organization": user.organization,
                    "is_active": user.is_active,
                    "must_change_password": bool(getattr(user, "must_change_password", False)),
                }
            }
        finally:
            db.close()

    def change_password(
        self,
        current_password: str,
        new_password: str,
        token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Change authenticated user's password and clear must_change_password."""
        tok = token or self._auth_token
        try:
            resp = requests.post(
                f"{self.backend_url}/auth/change-password",
                headers=self._auth_headers(tok),
                json={"current_password": current_password, "new_password": new_password},
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (400, 401, 403):
                return {"success": False, "error": resp.json().get("detail", "Password change failed.")}
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            user, err = self._authorize_direct_db(db, token=tok, allow_pending_change=True)
            if err or not user:
                return {"success": False, "error": err or "Authentication required."}
            if not verify_password(current_password, user.password_hash):
                return {"success": False, "error": "Current password is incorrect."}
            if current_password == new_password:
                return {"success": False, "error": "New password must be different from current password."}
            try:
                validate_password_strength(new_password, role=user.role, username=user.username)
            except ValueError as e:
                return {"success": False, "error": str(e)}

            user.password_hash = hash_password(new_password)
            user.must_change_password = False
            db.commit()
            return {"success": True, "message": "Password changed successfully.", "must_change_password": False}
        finally:
            db.close()

    def register_account(self, user_data: Dict[str, Any]) -> Dict[str, Any]:
        """Register Citizen (immediate) or Responder/Administrator (gated/pending approval)."""
        role = user_data.get("role", "Citizen")
        payload = {**user_data, "role": role}
        try:
            resp = requests.post(f"{self.backend_url}/auth/register", json=payload, timeout=self._http_timeout())
            if resp.status_code == 200:
                return {"success": True, "user": resp.json()}
            if resp.status_code in (400, 403, 422):
                return {"success": False, "error": resp.json().get("detail", "Registration failed.")}
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            uname = (user_data.get("username") or "").strip().lower()
            pwd = user_data.get("password") or ""
            if len(uname) < 3:
                return {"success": False, "error": "Username must be at least 3 characters."}
            if db.query(User).filter(User.username == uname).first():
                return {"success": False, "error": "Username is already registered."}
            try:
                validate_password_strength(pwd, role=role, username=uname)
            except ValueError as e:
                return {"success": False, "error": str(e)}

            is_active = True
            approval_status = "APPROVED"
            if role == "Emergency Responder":
                if not (user_data.get("organization") or "").strip() or not (user_data.get("duty_id") or "").strip():
                    return {"success": False, "error": "Emergency Responder registration requires Organization and Duty ID."}
                is_active = False
                approval_status = "PENDING_APPROVAL"
            elif role == "Administrator":
                is_active = False
                approval_status = "PENDING_APPROVAL"

            new_u = User(
                username=uname,
                password_hash=hash_password(pwd),
                role=role,
                full_name=user_data.get("full_name") or uname,
                email=user_data.get("email") or "",
                organization=user_data.get("organization") or "Community Observer Network",
                duty_id=(user_data.get("duty_id") or "").strip(),
                approval_status=approval_status,
                is_active=is_active,
                must_change_password=False
            )
            db.add(new_u)
            db.commit()
            db.refresh(new_u)
            return {
                "success": True,
                "user": {
                    "id": new_u.id,
                    "username": new_u.username,
                    "role": new_u.role,
                    "approval_status": new_u.approval_status,
                    "is_active": new_u.is_active,
                }
            }
        finally:
            db.close()

    def register_citizen(self, user_data: Dict[str, Any]) -> Dict[str, Any]:
        """Public self-registration for Citizen accounts."""
        return self.register_account({**user_data, "role": "Citizen"})

    def check_setup_status(self) -> Dict[str, Any]:
        """Check if an administrator account is initialized."""
        try:
            resp = requests.get(f"{self.backend_url}/auth/setup-status", timeout=self._http_timeout())
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return {'admin_configured': True, 'error': self.last_error or 'Backend unavailable'}
        db = self._get_direct_db_session()
        try:
            admin_exists = db.query(User).filter(User.role == "Administrator", User.is_active == True).first() is not None
            return {"admin_configured": admin_exists}
        finally:
            db.close()

    def setup_initial_admin(self, admin_data: Dict[str, Any]) -> Dict[str, Any]:
        """Provision the primary administrator."""
        payload = {**admin_data, "role": "Administrator"}
        try:
            resp = requests.post(f"{self.backend_url}/auth/setup-initial-admin", json=payload, timeout=self._http_timeout())
            if resp.status_code == 200:
                return {"success": True, "user": resp.json()}
            if resp.status_code in (400, 422):
                return {"success": False, "error": resp.json().get("detail", "Invalid administrator configuration.")}
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            admin_exists = db.query(User).filter(User.role == "Administrator", User.is_active == True).first() is not None
            if admin_exists:
                return {"success": False, "error": "Administrator account already exists."}

            uname = (admin_data.get("username") or "").strip().lower()
            pwd = admin_data.get("password") or ""
            if len(uname) < 3:
                return {"success": False, "error": "Username must be at least 3 characters."}
            try:
                validate_password_strength(pwd, role="Administrator", username=uname)
            except ValueError as e:
                return {"success": False, "error": str(e)}

            new_admin = User(
                username=uname,
                password_hash=hash_password(pwd),
                role="Administrator",
                full_name=admin_data.get("full_name") or "Primary EOC Administrator",
                email=admin_data.get("email") or f"{uname}@geoshield.gov.in",
                organization=admin_data.get("organization") or "GEOSHIELD Command Authority",
                is_active=True,
                must_change_password=False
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
            resp = requests.post(f"{self.backend_url}/auth/forgot-password", params={"username": clean_u}, timeout=self._http_timeout())
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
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
                timeout=self._http_timeout()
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

        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            u = db.query(User).filter(User.username == uname).first()
            if not u:
                return {"success": False, "error": "User not found."}
            try:
                validate_password_strength(new_password, role=u.role, username=u.username)
            except ValueError as e:
                return {"success": False, "error": str(e)}
            u.password_hash = hash_password(new_password)
            u.must_change_password = False
            db.commit()
            clear_failed_logins(uname)
            return {"success": True, "message": f"Password for '{uname}' updated successfully."}
        finally:
            db.close()

    def get_users(self, token: Optional[str] = None) -> List[Dict[str, Any]]:
        """List registered users (Administrator only)."""
        try:
            resp = requests.get(
                f"{self.backend_url}/auth/users",
                headers=self._auth_headers(token),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                return []
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return []
        db = self._get_direct_db_session()
        try:
            _, err = self._authorize_direct_db(db, allowed_roles=["Administrator"], token=token)
            if err:
                return []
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
                    "must_change_password": bool(getattr(u, "must_change_password", False)),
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
        organization: str = "",
        token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Create a new user (Administrator-enforced for privileged roles)."""
        payload = {
            "username": username.strip().lower(),
            "password": password,
            "role": role,
            "full_name": full_name or username.capitalize(),
            "email": email or f"{username.strip().lower()}@geoshield.gov.in",
            "organization": organization or "GEOSHIELD Operations",
        }
        try:
            resp = requests.post(
                f"{self.backend_url}/auth/register",
                json=payload,
                headers=self._auth_headers(token),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                u = resp.json()
                return {"success": True, "id": u.get("id"), "username": u.get("username"), "role": u.get("role")}
            if resp.status_code in (400, 401, 403, 422):
                return {"success": False, "error": resp.json().get("detail", "User creation failed.")}
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            if role in ("Administrator", "Emergency Responder"):
                _, err = self._authorize_direct_db(db, allowed_roles=["Administrator"], token=token)
                if err:
                    return {"success": False, "error": err}

            uname = username.strip().lower()
            existing = db.query(User).filter(User.username == uname).first()
            if existing:
                return {"success": False, "error": f"Username '{uname}' already exists."}
            try:
                validate_password_strength(password, role=role, username=uname)
            except ValueError as e:
                return {"success": False, "error": str(e)}

            new_u = User(
                username=uname,
                password_hash=hash_password(password),
                role=role,
                full_name=full_name or uname.capitalize(),
                email=email or f"{uname}@geoshield.gov.in",
                organization=organization or "GEOSHIELD Operations",
                is_active=True,
                must_change_password=False
            )
            db.add(new_u)
            db.commit()
            db.refresh(new_u)
            return {"success": True, "id": new_u.id, "username": new_u.username, "role": new_u.role}
        finally:
            db.close()

    def toggle_user_status(
        self,
        user_id: int,
        is_active: bool,
        token: Optional[str] = None,
        approval_status: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Activate, deactivate, approve, or reject a user account (Administrator only)."""
        try:
            params: Dict[str, Any] = {"is_active": is_active}
            if approval_status:
                params["approval_status"] = approval_status
            resp = requests.patch(
                f"{self.backend_url}/auth/users/{user_id}/status",
                params=params,
                headers=self._auth_headers(token),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                return {"success": True, "user": resp.json()}
            if resp.status_code in (400, 401, 403, 404):
                return {"success": False, "error": resp.json().get("detail", "Failed to update user status.")}
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            actor, err = self._authorize_direct_db(db, allowed_roles=["Administrator"], token=token)
            if err or not actor:
                return {"success": False, "error": err or "Administrator access required."}
            target = db.query(User).filter(User.id == user_id).first()
            if not target:
                return {"success": False, "error": "User not found."}
            if target.id == actor.id and not is_active:
                return {"success": False, "error": "Cannot deactivate your own active administrator account."}
            target.is_active = is_active
            if approval_status and approval_status.upper() in ("APPROVED", "PENDING_APPROVAL", "REJECTED"):
                target.approval_status = approval_status.upper()
            elif is_active and getattr(target, "approval_status", "") == "PENDING_APPROVAL":
                target.approval_status = "APPROVED"
            db.commit()
            return {"success": True, "id": target.id, "is_active": target.is_active, "approval_status": target.approval_status}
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
        """Retrieve incidents from FastAPI backend (or local DB in dev-only offline mode)."""
        params = {}
        if status: params["status"] = status
        if disaster_type: params["disaster_type"] = disaster_type
        if severity: params["severity"] = severity
        if verification_status: params["verification_status"] = verification_status

        resp = self._request("GET", "/incidents/", params=params, headers=self._auth_headers())
        if resp is not None:
            if resp.status_code == 200:
                return resp.json()
            self.last_error = f"GET /incidents/ returned HTTP {resp.status_code}"
            logger.warning("GET /incidents/ returned HTTP %s", resp.status_code)

        if not self._allow_direct_db_fallback():
            return []

        # Local development fallback to direct DB
        db = self._get_direct_db_session()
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
            resp = requests.post(f"{self.backend_url}/incidents/", json=incident_data, timeout=self._http_timeout())
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback to direct DB
        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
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
                headers=self._auth_headers(),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                return {"error": resp.json().get("detail", "Unauthorized")}
        except Exception:
            pass

        # Fallback to direct DB
        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            _, err = self._authorize_direct_db(db, allowed_roles=["Administrator", "Emergency Responder"])
            if err:
                return {"error": err}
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
        resp = self._request("GET", f"/incidents/{incident_id}", headers=self._auth_headers())
        if resp is not None:
            if resp.status_code == 200:
                logs = resp.json().get("audit_logs", [])
                return [
                    {
                        "id": l.get("id"),
                        "action": l.get("action"),
                        "old_status": l.get("old_status"),
                        "new_status": l.get("new_status"),
                        "actor_name": l.get("actor_name"),
                        "notes": l.get("notes"),
                        "timestamp": str(l.get("timestamp", ""))[:16].replace("T", " "),
                    }
                    for l in logs
                ]
            self.last_error = f"GET /incidents/{incident_id} returned HTTP {resp.status_code}"

        if not self._allow_direct_db_fallback():
            return []

        db = self._get_direct_db_session()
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
            resp = requests.get(f"{self.backend_url}/resources/", params=params, timeout=self._http_timeout())
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        if not self._allow_direct_db_fallback():
            return []
        db = self._get_direct_db_session()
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
                headers=self._auth_headers(),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                return {"error": resp.json().get("detail", "Unauthorized")}
        except Exception:
            pass

        # Fallback to direct DB
        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            _, err = self._authorize_direct_db(db, allowed_roles=["Administrator", "Emergency Responder"])
            if err:
                return {"error": err}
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
                headers=self._auth_headers(),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                return {"error": resp.json().get("detail", "Unauthorized")}
        except Exception:
            pass

        # Fallback DB
        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            _, err = self._authorize_direct_db(db, allowed_roles=["Administrator", "Emergency Responder"])
            if err:
                return {"error": err}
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
            resp = requests.get(f"{self.backend_url}/analytics/summary", timeout=self._http_timeout())
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback DB
        from backend.routes.analytics import get_analytics_summary
        if not self._allow_direct_db_fallback():
            return {}
        db = self._get_direct_db_session()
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
            resp = requests.get(f"{self.backend_url}/alerts/", params=params, timeout=self._http_timeout())
            if resp.status_code == 200:
                return resp.json()
        except Exception:
            pass

        # Fallback direct DB
        if not self._allow_direct_db_fallback():
            return []
        db = self._get_direct_db_session()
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
            resp = requests.post(
                f"{self.backend_url}/alerts/",
                json=alert_data,
                headers=self._auth_headers(),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                return {"error": resp.json().get("detail", "Unauthorized")}
        except Exception:
            pass

        # Fallback direct DB
        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            _, err = self._authorize_direct_db(db, allowed_roles=["Administrator", "Emergency Responder"])
            if err:
                return {"error": err}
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
            resp = requests.post(
                f"{self.backend_url}/alerts/{alert_id}/approve",
                params={"approver_name": approver_name},
                headers=self._auth_headers(),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                return {"error": resp.json().get("detail", "Unauthorized")}
        except Exception:
            pass

        # Fallback direct DB
        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            _, err = self._authorize_direct_db(db, allowed_roles=["Administrator"])
            if err:
                return {"error": err}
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
            resp = requests.post(
                f"{self.backend_url}/alerts/{alert_id}/acknowledge",
                params={"acknowledged_by": responder_name},
                headers=self._auth_headers(),
                timeout=self._http_timeout()
            )
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                return {"error": resp.json().get("detail", "Unauthorized")}
        except Exception:
            pass

        # Fallback direct DB
        if not self._allow_direct_db_fallback():
            return {'success': False, 'error': self.last_error or 'Production backend is temporarily unavailable. Please retry in a few seconds.'}
        db = self._get_direct_db_session()
        try:
            _, err = self._authorize_direct_db(db, allowed_roles=["Administrator", "Emergency Responder"])
            if err:
                return {"error": err}
            a = db.query(EarlyWarningAlert).filter(EarlyWarningAlert.id == alert_id).first()
            if not a:
                return {"error": "Alert not found"}
            a.status = "ACKNOWLEDGED"
            a.acknowledged_by = responder_name
            db.commit()
            return {"id": a.id, "status": "ACKNOWLEDGED", "acknowledged_by": responder_name}
        finally:
            db.close()

    # -------------------------------------------------------------
    # Citizen Disaster Assistance Platform
    # -------------------------------------------------------------
    def _parse_api_response(self, resp: Optional[requests.Response], fallback_err: str) -> Dict[str, Any]:
        if resp is None:
            return {"success": False, "error": self.last_error or fallback_err}
        try:
            data = resp.json()
        except Exception:
            data = {}
        if 200 <= resp.status_code < 300:
            if isinstance(data, dict):
                data.setdefault("success", True)
                return data
            return {"success": True, "data": data}
        detail = data.get("detail") if isinstance(data, dict) else None
        return {"success": False, "error": detail or f"HTTP {resp.status_code}"}

    def get_citizen_profile(self) -> Dict[str, Any]:
        resp = self._request("GET", "/citizen/profile", headers=self._auth_headers())
        if resp is not None and resp.status_code == 200:
            return resp.json()
        return {}

    def update_citizen_profile(self, profile_data: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._request("PUT", "/citizen/profile", json=profile_data, headers=self._auth_headers())
        return self._parse_api_response(resp, "Unable to update profile.")

    def upload_citizen_evidence(self, filename: str, file_bytes: bytes, content_type: str = "image/jpeg") -> Dict[str, Any]:
        files = {"file": (filename, file_bytes, content_type)}
        resp = self._request("POST", "/citizen/upload-evidence", files=files, headers=self._auth_headers())
        return self._parse_api_response(resp, "Unable to upload evidence photo.")

    def submit_citizen_incident(self, incident_data: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._request("POST", "/citizen/incidents", json=incident_data, headers=self._auth_headers())
        return self._parse_api_response(resp, "Unable to submit incident report.")

    def add_citizen_incident_followup(
        self, incident_id: int, notes: str, photo_path: Optional[str] = None
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {"notes": notes}
        if photo_path:
            params["photo_path"] = photo_path
        resp = self._request(
            "POST",
            f"/citizen/incidents/{incident_id}/followup",
            params=params,
            headers=self._auth_headers(),
        )
        return self._parse_api_response(resp, "Unable to add follow-up update.")

    def get_hub_risk_summary(self, region: str) -> Optional[Dict[str, Any]]:
        resp = self._request("GET", f"/environmental/predict/{region}")
        if resp is not None and resp.status_code == 200:
            return resp.json()
        return None

    def get_my_incidents(self) -> List[Dict[str, Any]]:
        resp = self._request("GET", "/citizen/my-incidents", headers=self._auth_headers())
        if resp is not None and resp.status_code == 200:
            return resp.json()
        return []

    def create_sos_request(self, sos_data: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._request("POST", "/citizen/sos", json=sos_data, headers=self._auth_headers())
        return self._parse_api_response(resp, "Unable to submit SOS request.")

    def get_sos_requests(self) -> List[Dict[str, Any]]:
        resp = self._request("GET", "/citizen/sos", headers=self._auth_headers())
        if resp is not None and resp.status_code == 200:
            return resp.json()
        return []

    def update_sos_request(self, sos_id: int, update_data: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._request("PATCH", f"/citizen/sos/{sos_id}", json=update_data, headers=self._auth_headers())
        return self._parse_api_response(resp, "Unable to update SOS request.")

    def create_resource_request(self, req_data: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._request("POST", "/citizen/resource-requests", json=req_data, headers=self._auth_headers())
        return self._parse_api_response(resp, "Unable to submit resource request.")

    def get_resource_requests(self) -> List[Dict[str, Any]]:
        resp = self._request("GET", "/citizen/resource-requests", headers=self._auth_headers())
        if resp is not None and resp.status_code == 200:
            return resp.json()
        return []

    def update_resource_request(self, req_id: int, update_data: Dict[str, Any]) -> Dict[str, Any]:
        resp = self._request("PATCH", f"/citizen/resource-requests/{req_id}", json=update_data, headers=self._auth_headers())
        return self._parse_api_response(resp, "Unable to update resource request.")

    def get_citizen_alerts(self) -> List[Dict[str, Any]]:
        resp = self._request("GET", "/citizen/alerts", headers=self._auth_headers())
        if resp is not None and resp.status_code == 200:
            return resp.json()
        return []

    def set_alert_read_state(self, alert_id: int, is_read: bool = True) -> Dict[str, Any]:
        resp = self._request(
            "POST",
            f"/citizen/alerts/{alert_id}/read",
            params={"is_read": is_read},
            headers=self._auth_headers(),
        )
        return self._parse_api_response(resp, "Unable to update alert read status.")

    def get_nearby_services(
        self,
        lat: Optional[float] = None,
        lon: Optional[float] = None,
        category: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {}
        if lat is not None:
            params["lat"] = lat
        if lon is not None:
            params["lon"] = lon
        if category:
            params["category"] = category
        resp = self._request("GET", "/citizen/nearby-services", params=params, headers=self._auth_headers())
        if resp is not None and resp.status_code == 200:
            return resp.json()
        return []


# Singleton client instance
api_client = DrishtiClient()
