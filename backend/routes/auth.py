import hmac
import os
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from typing import Optional, List

from ..database import get_db
from ..models import User
from ..schemas import UserCreate, UserLogin, UserResponse, TokenResponse, PasswordChangeRequest
from ..security import (
    hash_password,
    verify_password,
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

router = APIRouter(
    prefix="/auth",
    tags=["Authentication & Users"]
)


def _extract_token_and_user(
    authorization: Optional[str],
    db: Session
) -> tuple[dict, User]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authentication header"
        )
    token = authorization.split("Bearer ", 1)[1].strip()
    payload = verify_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=401,
            detail="Session token expired or invalid"
        )
    user = db.query(User).filter(User.id == payload.get("sub")).first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="User account is inactive or not found"
        )
    return payload, user


def get_current_user_allow_pending_change(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
) -> User:
    """Dependency for endpoints allowed before mandatory password change (/me, /change-password, /logout)."""
    _, user = _extract_token_and_user(authorization, db)
    return user


def get_current_user(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
) -> User:
    """Dependency to get authenticated user; blocks access if password change is pending."""
    _, user = _extract_token_and_user(authorization, db)
    if user.must_change_password:
        raise HTTPException(
            status_code=403,
            detail="Password change required before accessing this resource. Please call POST /auth/change-password."
        )
    return user


def require_roles(allowed_roles: List[str]):
    """Enforce role-based access control (RBAC) on route handlers."""
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Access denied: Role '{current_user.role}' lacks required permissions ({', '.join(allowed_roles)})."
            )
        return current_user
    return role_checker


@router.get("/setup-status")
def check_setup_status(db: Session = Depends(get_db)):
    """Check if an administrator account is configured."""
    admin_exists = db.query(User).filter(User.role == "Administrator", User.is_active == True).first() is not None
    return {"admin_configured": admin_exists}


@router.post("/setup-initial-admin", response_model=UserResponse)
def setup_initial_admin(user_in: UserCreate, db: Session = Depends(get_db)):
    """Provision the primary administrator if no active administrator exists."""
    admin_exists = db.query(User).filter(User.role == "Administrator", User.is_active == True).first() is not None
    if admin_exists:
        raise HTTPException(
            status_code=400,
            detail="Administrator account is already initialized."
        )

    clean_username = user_in.username.strip().lower()
    try:
        validate_password_strength(user_in.password, role="Administrator", username=clean_username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    new_admin = User(
        username=clean_username,
        password_hash=hash_password(user_in.password),
        role="Administrator",
        full_name=user_in.full_name or "Primary EOC Administrator",
        email=user_in.email or f"{clean_username}@geoshield.gov.in",
        organization=user_in.organization or "GEOSHIELD Command Authority",
        is_active=True,
        must_change_password=False
    )
    db.add(new_admin)
    db.commit()
    db.refresh(new_admin)
    return new_admin


@router.post("/register", response_model=UserResponse)
def register(
    user_in: UserCreate,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    clean_username = user_in.username.strip().lower()
    existing = db.query(User).filter(User.username == clean_username).first()
    if existing:
        raise HTTPException(
            status_code=400,
            detail="Username is already registered"
        )

    valid_roles = ["Administrator", "Emergency Responder", "Citizen"]
    if user_in.role not in valid_roles:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role. Must be one of: {', '.join(valid_roles)}"
        )

    try:
        validate_password_strength(user_in.password, role=user_in.role, username=clean_username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    is_active = True
    approval_status = "APPROVED"

    # Privileged roles: either provisioned by an authenticated Administrator,
    # gated by a valid ADMIN_INVITE_TOKEN (for Administrator), or placed in PENDING_APPROVAL.
    if user_in.role in ("Administrator", "Emergency Responder"):
        actor = None
        if authorization and authorization.startswith("Bearer "):
            _, actor = _extract_token_and_user(authorization, db)
            if actor.must_change_password:
                raise HTTPException(
                    status_code=403,
                    detail="Password change required before provisioning privileged accounts."
                )
            if actor.role != "Administrator":
                raise HTTPException(
                    status_code=403,
                    detail="Only an Administrator can directly provision privileged accounts."
                )

        if actor is None:
            if user_in.role == "Emergency Responder":
                if not (user_in.organization or "").strip() or not (user_in.duty_id or "").strip():
                    raise HTTPException(
                        status_code=400,
                        detail="Emergency Responder registration requires both Organization/Agency and Duty ID."
                    )
                is_active = False
                approval_status = "PENDING_APPROVAL"
            elif user_in.role == "Administrator":
                expected_invite = os.getenv("ADMIN_INVITE_TOKEN", "").strip()
                provided_invite = (user_in.invite_token or "").strip()
                if expected_invite and provided_invite and hmac.compare_digest(expected_invite, provided_invite):
                    is_active = True
                    approval_status = "APPROVED"
                else:
                    is_active = False
                    approval_status = "PENDING_APPROVAL"

    new_user = User(
        username=clean_username,
        password_hash=hash_password(user_in.password),
        role=user_in.role,
        full_name=user_in.full_name or user_in.username,
        email=user_in.email or "",
        organization=user_in.organization or "",
        duty_id=(user_in.duty_id or "").strip(),
        approval_status=approval_status,
        is_active=is_active,
        must_change_password=False
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@router.post("/login", response_model=TokenResponse)
def login(credentials: UserLogin, db: Session = Depends(get_db)):
    username = credentials.username.strip().lower()

    locked, rem_mins = is_rate_limited(username)
    if locked:
        raise HTTPException(
            status_code=429,
            detail=f"Security lockout: Too many failed login attempts. Try again in {rem_mins} minutes."
        )

    user = db.query(User).filter(User.username == username).first()

    if not user or not verify_password(credentials.password, user.password_hash):
        attempts = record_failed_login(username)
        remaining_attempts = max(0, 5 - attempts)
        raise HTTPException(
            status_code=401,
            detail=f"Invalid credentials. ({remaining_attempts} attempts remaining before temporary lockout)."
        )

    if getattr(user, "approval_status", "APPROVED") == "PENDING_APPROVAL":
        raise HTTPException(
            status_code=403,
            detail="Your account is pending Administrator approval."
        )
    if getattr(user, "approval_status", "APPROVED") == "REJECTED":
        raise HTTPException(
            status_code=403,
            detail="Your registration request was declined by an Administrator."
        )
    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="This account has been deactivated."
        )

    clear_failed_logins(username)

    token = create_access_token({
        "sub": user.id,
        "username": user.username,
        "role": user.role
    })

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserResponse.model_validate(user)
    )


@router.post("/logout")
def logout(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """Revoke the current bearer token."""
    payload, _ = _extract_token_and_user(authorization, db)
    exp_str = payload.get("exp")
    exp_dt = datetime.fromisoformat(exp_str) if exp_str else None
    revoke_token(payload.get("jti"), exp=exp_dt)
    return {"success": True, "message": "Logged out successfully."}


@router.post("/change-password")
def change_password(
    req: PasswordChangeRequest,
    current_user: User = Depends(get_current_user_allow_pending_change),
    db: Session = Depends(get_db)
):
    """Change password for authenticated user and clear must_change_password flag."""
    if not verify_password(req.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Current password is incorrect."
        )
    if req.current_password == req.new_password:
        raise HTTPException(
            status_code=400,
            detail="New password must be different from current password."
        )
    try:
        validate_password_strength(
            req.new_password,
            role=current_user.role,
            username=current_user.username
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    current_user.password_hash = hash_password(req.new_password)
    current_user.must_change_password = False
    db.commit()
    return {
        "success": True,
        "message": "Password changed successfully.",
        "must_change_password": False
    }


@router.post("/forgot-password")
def forgot_password(username: str, db: Session = Depends(get_db)):
    """Request a password reset token for an account."""
    clean_u = username.strip().lower()
    user = db.query(User).filter(User.username == clean_u).first()
    if not user:
        return {"message": "If this account exists, a recovery token has been generated."}

    token = create_password_reset_token(user.username)
    return {
        "success": True,
        "message": "Password recovery token issued.",
        "reset_token": token,
        "expires_in_minutes": 15
    }


@router.post("/reset-password")
def reset_password(token: str, new_password: str, db: Session = Depends(get_db)):
    """Reset password using a cryptographically signed recovery token."""
    username = verify_password_reset_token(token)
    if not username:
        raise HTTPException(
            status_code=400,
            detail="Invalid or expired password reset token."
        )

    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    try:
        validate_password_strength(new_password, role=user.role, username=user.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    user.password_hash = hash_password(new_password)
    user.must_change_password = False
    db.commit()
    clear_failed_logins(username)
    return {"success": True, "message": f"Password for '{username}' updated successfully."}


@router.get("/me", response_model=UserResponse)
def get_profile(current_user: User = Depends(get_current_user_allow_pending_change)):
    return current_user


@router.get("/users", response_model=List[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator"]))
):
    return db.query(User).all()


@router.patch("/users/{user_id}/status", response_model=UserResponse)
def update_user_status(
    user_id: int,
    is_active: bool,
    approval_status: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(["Administrator"]))
):
    """Activate, deactivate, approve, or reject a user account (Administrator only)."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_user.id and not is_active:
        raise HTTPException(status_code=400, detail="Cannot deactivate your own active administrator account.")
    user.is_active = is_active
    if approval_status and approval_status.upper() in ("APPROVED", "PENDING_APPROVAL", "REJECTED"):
        user.approval_status = approval_status.upper()
    elif is_active and getattr(user, "approval_status", "") == "PENDING_APPROVAL":
        user.approval_status = "APPROVED"
    db.commit()
    db.refresh(user)
    return user
