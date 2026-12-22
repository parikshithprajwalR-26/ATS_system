import os
import hmac
import hashlib
import secrets
import json
import base64
import time
from typing import Optional, Dict, Any

_ENV_SECRET = os.getenv("AUTH_SECRET_KEY", "").strip()
if not _ENV_SECRET:
    raise RuntimeError(
        "AUTH_SECRET_KEY environment variable must be set before starting the application."
    )
SECRET_KEY = _ENV_SECRET

def hash_password(password: str) -> str:
    """Secure PBKDF2-HMAC-SHA256 password hashing with random 16-byte salt (NIST compliant)."""
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000)
    return f"{salt}${dk.hex()}"

def verify_password(password: str, hashed: str) -> bool:
    """Verifies candidate/recruiter password against stored hash using constant-time comparison."""
    try:
        if not hashed or "$" not in hashed:
            return False
        salt, expected_hash = hashed.split("$", 1)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100000)
        return hmac.compare_digest(dk.hex(), expected_hash)
    except Exception:
        return False

def generate_auth_token(user_id: int, email: str, role: str) -> str:
    """Generates an HMAC-SHA256 signed bearer token with expiration payload."""
    payload = {
        "uid": user_id,
        "email": email,
        "role": role,
        "exp": int(time.time()) + (86400 * 7), # 7 days validity
        "rnd": secrets.token_hex(8)
    }
    payload_bytes = json.dumps(payload).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("utf-8").rstrip("=")
    
    signature = hmac.new(SECRET_KEY.encode("utf-8"), payload_b64.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"ats_{payload_b64}.{signature}"

def verify_auth_token(token: str) -> Optional[Dict[str, Any]]:
    """Validates signature and expiration of bearer token."""
    try:
        if not token or not token.startswith("ats_") or "." not in token:
            return None
        token_body = token[4:]
        payload_b64, signature = token_body.split(".", 1)
        
        expected_sig = hmac.new(SECRET_KEY.encode("utf-8"), payload_b64.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected_sig):
            return None
        
        # Add padding back
        rem = len(payload_b64) % 4
        if rem > 0:
            payload_b64 += "=" * (4 - rem)
        
        payload = json.loads(base64.urlsafe_b64decode(payload_b64.encode("utf-8")).decode("utf-8"))
        if payload.get("exp", 0) < int(time.time()):
            return None # Expired
        
        return payload
    except Exception:
        return None
