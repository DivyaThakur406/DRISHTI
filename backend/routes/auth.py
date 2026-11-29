from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy.orm import Session
from typing import Optional, List

from ..database import get_db
from ..models import User
from ..schemas import UserCreate, UserLogin, UserResponse, TokenResponse
from ..security import hash_password, verify_password, create_access_token, verify_access_token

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


@router.post("/register", response_model=UserResponse)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.username == user_in.username).first()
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
    user = db.query(User).filter(User.username == username).first()
    
    if not user or not verify_password(credentials.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password"
        )
    
    # Optional role check if role was selected on UI
    if credentials.role and credentials.role != user.role:
        raise HTTPException(
            status_code=403,
            detail=f"Account '{username}' does not have the '{credentials.role}' role"
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="This account has been deactivated"
        )
    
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
