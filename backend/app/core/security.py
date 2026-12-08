"""API key generation, HMAC verification, and signed browser session primitives."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from dataclasses import dataclass

API_KEY_PREFIX = "mx_"
_DISPLAY_PREFIX_LENGTH = len(API_KEY_PREFIX) + 8

SESSION_COOKIE_NAME = "memorax_session"
CSRF_COOKIE_NAME = "memorax_csrf"


@dataclass(frozen=True)
class SessionClaims:
    """Verified claims stored inside the server-signed HttpOnly session cookie."""

    workspace_id: uuid.UUID
    api_key_id: uuid.UUID
    key_prefix: str
    role: str
    csrf_token: str
    expires_at: int


def generate_api_key() -> tuple[str, str]:
    """Return ``(plaintext_key, display_prefix)``.

    The plaintext key is shown to the caller exactly once and is never stored.
    The display prefix lets humans tell keys apart without revealing the secret.
    """
    plaintext = f"{API_KEY_PREFIX}{secrets.token_urlsafe(32)}"
    return plaintext, plaintext[:_DISPLAY_PREFIX_LENGTH]


def hash_api_key(plaintext: str, pepper: str) -> str:
    """HMAC-SHA256 of the key using the server secret as pepper."""
    return hmac.new(pepper.encode("utf-8"), plaintext.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_bootstrap_token(provided: str | None, expected: str | None) -> bool:
    """Constant-time comparison of the bootstrap token."""
    if not provided or not expected:
        return False
    provided_digest = hashlib.sha256(provided.encode("utf-8")).digest()
    expected_digest = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(provided_digest, expected_digest)


def generate_csrf_token() -> str:
    """Generate a high-entropy anti-CSRF token bound to the HttpOnly session."""
    return secrets.token_urlsafe(24)


def create_session_token(
    *,
    workspace_id: uuid.UUID,
    api_key_id: uuid.UUID,
    key_prefix: str,
    role: str,
    csrf_token: str,
    secret_key: str,
    ttl_seconds: int = 28_800,
) -> tuple[str, int]:
    """Sign a compact session token (never containing the raw API key)."""
    expires_at = int(time.time()) + ttl_seconds
    payload = {
        "wid": str(workspace_id),
        "aid": str(api_key_id),
        "pfx": key_prefix,
        "role": role,
        "csrf": csrf_token,
        "exp": expires_at,
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body_b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret_key.encode("utf-8"), body_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body_b64}.{sig}", expires_at


def verify_session_token(token: str, secret_key: str) -> SessionClaims | None:
    """Verify HMAC signature and expiry on a browser session cookie."""
    if not token or "." not in token:
        return None
    body_b64, sig = token.split(".", 1)
    expected_sig = hmac.new(
        secret_key.encode("utf-8"), body_b64.encode("ascii"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    try:
        padded = body_b64 + "=" * (-len(body_b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        exp = int(data["exp"])
        if exp <= int(time.time()):
            return None
        return SessionClaims(
            workspace_id=uuid.UUID(data["wid"]),
            api_key_id=uuid.UUID(data["aid"]),
            key_prefix=str(data["pfx"]),
            role=str(data["role"]),
            csrf_token=str(data["csrf"]),
            expires_at=exp,
        )
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None
