import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta
from typing import Optional

SECRET_KEY = os.getenv("SECRET_KEY", "drishti-secret-key-change-in-production-2026")
TOKEN_EXPIRY_HOURS = 24


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a unique random salt."""
    salt = secrets.token_hex(16)
    key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        100_000
    )
    return f"{salt}${key.hex()}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against stored salt$hash."""
    if not hashed_password or "$" not in hashed_password:
        return False
    try:
        salt, stored_hash = hashed_password.split("$", 1)
        computed = hashlib.pbkdf2_hmac(
            "sha256",
            plain_password.encode("utf-8"),
            salt.encode("utf-8"),
            100_000
        ).hex()
        return hmac.compare_digest(stored_hash, computed)
    except Exception:
        return False


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a tamper-evident signed token with timestamp and role."""
    import json
    import base64
    
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(hours=TOKEN_EXPIRY_HOURS)
    
    payload = {
        **data,
        "exp": expire.isoformat()
    }
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")
    
    signature = hmac.new(
        SECRET_KEY.encode("utf-8"),
        b64_payload.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()
    
    return f"{b64_payload}.{signature}"


def verify_access_token(token: str) -> Optional[dict]:
    """Verify a signed token and return its payload if valid and unexpired."""
    import json
    import base64
    
    if not token or "." not in token:
        return None
    try:
        b64_payload, signature = token.split(".", 1)
        expected_sig = hmac.new(
            SECRET_KEY.encode("utf-8"),
            b64_payload.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        
        if not hmac.compare_digest(signature, expected_sig):
            return None
        
        # Add padding back if necessary
        padded = b64_payload + "=" * (-len(b64_payload) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("utf-8"))
        payload = json.loads(raw.decode("utf-8"))
        
        exp = datetime.fromisoformat(payload["exp"])
        if datetime.utcnow() > exp:
            return None
            
        return payload
    except Exception:
        return None


# -----------------------------------------------------------------
# Rate Limiting & Account Protection (Brute-Force Defense)
# -----------------------------------------------------------------
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 10
_FAILED_LOGINS: dict = {}  # {identifier: [datetime, datetime, ...]}


def is_rate_limited(identifier: str) -> tuple[bool, int]:
    """Check if identifier (username or IP) is locked out.
    Returns (is_locked, remaining_minutes).
    """
    clean_id = identifier.strip().lower()
    now = datetime.utcnow()
    attempts = _FAILED_LOGINS.get(clean_id, [])

    # Filter attempts within the lockout window
    recent_attempts = [t for t in attempts if now - t < timedelta(minutes=LOCKOUT_MINUTES)]
    _FAILED_LOGINS[clean_id] = recent_attempts

    if len(recent_attempts) >= MAX_FAILED_ATTEMPTS:
        oldest_relevant = recent_attempts[0]
        remaining = int(LOCKOUT_MINUTES - (now - oldest_relevant).total_seconds() / 60)
        return True, max(1, remaining)

    return False, 0


def record_failed_login(identifier: str) -> int:
    """Record a failed login attempt and return total recent attempts."""
    clean_id = identifier.strip().lower()
    now = datetime.utcnow()
    attempts = _FAILED_LOGINS.get(clean_id, [])
    recent_attempts = [t for t in attempts if now - t < timedelta(minutes=LOCKOUT_MINUTES)]
    recent_attempts.append(now)
    _FAILED_LOGINS[clean_id] = recent_attempts
    return len(recent_attempts)


def clear_failed_logins(identifier: str) -> None:
    """Clear failed login history on successful authentication."""
    clean_id = identifier.strip().lower()
    if clean_id in _FAILED_LOGINS:
        del _FAILED_LOGINS[clean_id]


# -----------------------------------------------------------------
# Password Reset Tokens (Cryptographically Signed)
# -----------------------------------------------------------------
def create_password_reset_token(username: str, expires_minutes: int = 15) -> str:
    """Generate a tamper-evident 15-minute token for password recovery."""
    return create_access_token(
        data={"sub_action": "password_reset", "username": username.strip().lower()},
        expires_delta=timedelta(minutes=expires_minutes)
    )


def verify_password_reset_token(token: str) -> Optional[str]:
    """Verify password recovery token and return username if valid."""
    payload = verify_access_token(token)
    if not payload:
        return None
    if payload.get("sub_action") != "password_reset":
        return None
    return payload.get("username")
