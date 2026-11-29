from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from typing import Optional, List

from ..database import get_db
from ..models import User
from ..schemas import UserCreate, UserLogin, UserResponse, TokenResponse
from ..security import (
    hash_password,
    verify_password,
    create_access_token,
    verify_access_token,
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


def get_current_user(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
) -> User:
    """Dependency to get authenticated user from Authorization header."""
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
    return user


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
    
    new_admin = User(
        username=user_in.username.strip().lower(),
        password_hash=hash_password(user_in.password),
        role="Administrator",
        full_name=user_in.full_name or "Primary EOC Administrator",
        email=user_in.email or f"{user_in.username}@geoshield.gov.in",
        organization=user_in.organization or "GEOSHIELD Command Authority",
        is_active=True
    )
    db.add(new_admin)
    db.commit()
    db.refresh(new_admin)
    return new_admin


@router.post("/register", response_model=UserResponse)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.username == user_in.username.strip().lower()).first()
    if existing:
        raise HTTPException(
            status_code=400,
            detail="Username is already registered"
        )
    
    # Valid roles
    valid_roles = ["Administrator", "Emergency Responder", "Citizen"]
    if user_in.role not in valid_roles:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid role. Must be one of: {', '.join(valid_roles)}"
        )

    new_user = User(
        username=user_in.username.strip().lower(),
        password_hash=hash_password(user_in.password),
        role=user_in.role,
        full_name=user_in.full_name or user_in.username,
        email=user_in.email or "",
        organization=user_in.organization or "",
        is_active=True
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@router.post("/login", response_model=TokenResponse)
def login(credentials: UserLogin, db: Session = Depends(get_db)):
    username = credentials.username.strip().lower()

    # Rate limiting check (Brute-force protection)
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
    
    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="This account has been deactivated."
        )
    
    # Clear rate limit counter on valid authentication
    clear_failed_logins(username)
    
    # Generate token with user's verified database role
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


@router.post("/forgot-password")
def forgot_password(username: str, db: Session = Depends(get_db)):
    """Request a password reset token for an account."""
    clean_u = username.strip().lower()
    user = db.query(User).filter(User.username == clean_u).first()
    if not user:
        # Avoid user enumeration by returning standard receipt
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
    if len(new_password) < 4:
        raise HTTPException(
            status_code=400,
            detail="Password must be at least 4 characters long."
        )
    
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    
    user.password_hash = hash_password(new_password)
    db.commit()
    clear_failed_logins(username)
    return {"success": True, "message": f"Password for '{username}' updated successfully."}


@router.get("/me", response_model=UserResponse)
def get_profile(current_user: User = Depends(get_current_user)):
    return current_user


@router.get("/users", response_model=List[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.role != "Administrator":
        raise HTTPException(
            status_code=403,
            detail="Admin access required to view all users"
        )
    return db.query(User).all()
