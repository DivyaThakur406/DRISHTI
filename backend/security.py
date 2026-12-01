import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta
from typing import Optional

APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
IS_PRODUCTION = APP_ENV in ("production", "prod")

_INSECURE_SECRET_KEYS = {
    "",
    "drishti-secret-key-change-in-production-2026",
    "changeme",
    "secret",
    "default",
    "test",
    "dev-secret",
}

COMMON_WEAK_PASSWORDS = {
    "1234",
    "12345",
    "123456",
    "12345678",
    "123456789",
    "1234567890",
    "password",
    "password123",
    "password1234",
    "admin",
    "admin123",
    "admin1234",
    "qwerty",
    "letmein",
    "welcome",
    "geoshield",
    "drishti",
    "root",
    "test",
    "pass1234",
}

TOKEN_EXPIRY_HOURS = 24
_EPHEMERAL_DEV_SECRET: Optional[str] = None


def get_app_env() -> str:
    return os.getenv("APP_ENV", "development").strip().lower()


def is_production_env() -> bool:
    return get_app_env() in ("production", "prod")


def get_secret_key() -> str:
    """Return the signing key.

    In production, SECRET_KEY must be explicitly configured, non-default,
    and at least 32 characters long. In development/test, uses SECRET_KEY if set
    or generates an ephemeral per-process secret (never a hardcoded static fallback).
    """
    global _EPHEMERAL_DEV_SECRET
    env_key = os.getenv("SECRET_KEY", "").strip()

    if is_production_env():
        if not env_key or env_key.lower() in _INSECURE_SECRET_KEYS or len(env_key) < 32:
            raise RuntimeError(
                "SECURITY ERROR: SECRET_KEY must be set to a persistent, non-default "
                "secret of at least 32 characters in production."
            )
        return env_key

    if env_key:
        return env_key

    if _EPHEMERAL_DEV_SECRET is None:
        _EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)
    return _EPHEMERAL_DEV_SECRET


def validate_security_config() -> None:
    """Validate startup security configuration (fails fast in production)."""
    get_secret_key()


def validate_password_strength(password: str, role: str = "Citizen", username: str = "") -> None:
    """Validate password complexity by role. Raises ValueError if weak."""
    if not password or not isinstance(password, str):
        raise ValueError("Password is required.")

    lowered = password.strip().lower()
    if lowered in COMMON_WEAK_PASSWORDS:
        raise ValueError("Password is too common or weak. Please choose a stronger password.")

    if username and lowered == username.strip().lower():
        raise ValueError("Password cannot be the same as the username.")

    privileged_roles = {"Administrator", "Emergency Responder"}
    if role in privileged_roles:
        if len(password) < 12:
            raise ValueError(
                f"{role} passwords must be at least 12 characters long."
            )
        if not re.search(r"[A-Z]", password):
            raise ValueError(f"{role} passwords must include at least one uppercase letter.")
        if not re.search(r"[a-z]", password):
            raise ValueError(f"{role} passwords must include at least one lowercase letter.")
        if not re.search(r"[0-9]", password):
            raise ValueError(f"{role} passwords must include at least one digit.")
        if not re.search(r"[!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>/?~`]", password):
            raise ValueError(
                f"{role} passwords must include at least one special character."
            )
    else:
        if len(password) < 8:
            raise ValueError("Citizen passwords must be at least 8 characters long.")
        if not re.search(r"[A-Za-z]", password) or not re.search(r"[0-9]", password):
            raise ValueError(
                "Citizen passwords must include at least one letter and one digit."
            )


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


# -----------------------------------------------------------------
# Token Revocation Store (Logout support)
# -----------------------------------------------------------------
_REVOKED_TOKENS: dict = {}  # {jti: exp_datetime}


def revoke_token(jti: str, exp: Optional[datetime] = None) -> None:
    """Revoke a token JTI until its expiration."""
    if not jti:
        return
    _REVOKED_TOKENS[jti] = exp or (datetime.utcnow() + timedelta(hours=TOKEN_EXPIRY_HOURS))
    # Prune expired entries
    now = datetime.utcnow()
    expired = [k for k, v in _REVOKED_TOKENS.items() if v < now]
    for k in expired:
        del _REVOKED_TOKENS[k]


def is_token_revoked(jti: Optional[str]) -> bool:
    if not jti:
        return False
    exp = _REVOKED_TOKENS.get(jti)
    if exp is None:
        return False
    if exp < datetime.utcnow():
        del _REVOKED_TOKENS[jti]
        return False
    return True


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Create a tamper-evident signed token with timestamp, jti, and role."""
    import json
    import base64

    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(hours=TOKEN_EXPIRY_HOURS)

    payload = {
        **data,
        "jti": secrets.token_hex(16),
        "exp": expire.isoformat()
    }
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    b64_payload = base64.urlsafe_b64encode(raw).decode("utf-8").rstrip("=")

    secret_key = get_secret_key()
    signature = hmac.new(
        secret_key.encode("utf-8"),
        b64_payload.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    return f"{b64_payload}.{signature}"


def verify_access_token(token: str) -> Optional[dict]:
    """Verify a signed token and return its payload if valid, unrevoked, and unexpired."""
    import json
    import base64

    if not token or "." not in token:
        return None
    try:
        b64_payload, signature = token.split(".", 1)
        secret_key = get_secret_key()
        expected_sig = hmac.new(
            secret_key.encode("utf-8"),
            b64_payload.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(signature, expected_sig):
            return None

        padded = b64_payload + "=" * (-len(b64_payload) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("utf-8"))
        payload = json.loads(raw.decode("utf-8"))

        exp = datetime.fromisoformat(payload["exp"])
        if datetime.utcnow() > exp:
            return None

        if is_token_revoked(payload.get("jti")):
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
