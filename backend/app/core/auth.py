"""Authentication, PBKDF2 password hashing, HMAC-SHA256 bearer tokens, and RBAC."""

import base64
from dataclasses import dataclass
from enum import Enum
import hashlib
import hmac
import json
import secrets
import time
from typing import Dict, Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_PBKDF2_ITERATIONS = 120_000
_BEARER_SCHEME = HTTPBearer(auto_error=False)
_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(32)


class UserRole(str, Enum):
    """Role-based access control roles."""

    ADMIN = "admin"
    VIEWER = "viewer"


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified API caller identity."""

    username: str
    role: UserRole


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte hex salt."""
    salt_hex = salt or secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_hex.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt_hex}${derived.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Constant-time verification of a password against a stored PBKDF2 hash."""
    try:
        scheme, iter_str, salt_hex, expected_hex = encoded_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        derived = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt_hex.encode("utf-8"),
            iterations,
        )
        return hmac.compare_digest(derived.hex(), expected_hex)
    except Exception:
        return False


class AuthManager:
    """Manages local credential verification and signed bearer token issuance."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        if settings.auth_secret_key:
            self._secret = settings.auth_secret_key.encode("utf-8")
        elif settings.app_env == "local":
            self._secret = _EPHEMERAL_DEV_SECRET.encode("utf-8")
            logger.warning("auth_ephemeral_dev_secret_in_use")
        else:
            raise RuntimeError("AUTH_SECRET_KEY must be set in non-local environments.")

        self._users: Dict[str, tuple[str, UserRole]] = {}
        if settings.auth_admin_password:
            self._users[settings.auth_admin_username] = (
                hash_password(settings.auth_admin_password),
                UserRole.ADMIN,
            )
        if settings.auth_viewer_password:
            self._users[settings.auth_viewer_username] = (
                hash_password(settings.auth_viewer_password),
                UserRole.VIEWER,
            )

    def authenticate(self, username: str, password: str) -> Optional[AuthenticatedUser]:
        entry = self._users.get(username)
        if not entry:
            return None
        pw_hash, role = entry
        if not verify_password(password, pw_hash):
            return None
        return AuthenticatedUser(username=username, role=role)

    def issue_token(self, user: AuthenticatedUser) -> str:
        now = int(time.time())
        payload = {
            "sub": user.username,
            "role": user.role.value,
            "iat": now,
            "exp": now + self.settings.auth_token_ttl_seconds,
        }
        payload_b64 = base64.urlsafe_b64encode(
            json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        ).decode("ascii").rstrip("=")
        sig = hmac.new(self._secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
        return f"{payload_b64}.{sig_b64}"

    def verify_token(self, token: str) -> Optional[AuthenticatedUser]:
        try:
            payload_b64, sig_b64 = token.split(".", 1)
            expected_sig = hmac.new(
                self._secret, payload_b64.encode("ascii"), hashlib.sha256
            ).digest()
            expected_sig_b64 = base64.urlsafe_b64encode(expected_sig).decode("ascii").rstrip("=")
            if not hmac.compare_digest(sig_b64, expected_sig_b64):
                return None

            padded = payload_b64 + "=" * (-len(payload_b64) % 4)
            data = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
            if int(data.get("exp", 0)) < int(time.time()):
                return None
            return AuthenticatedUser(
                username=str(data["sub"]),
                role=UserRole(str(data["role"])),
            )
        except Exception:
            return None


def get_auth_manager(request: Request) -> AuthManager:
    manager = getattr(request.app.state, "auth_manager", None)
    if manager is None:
        manager = AuthManager(get_settings())
        request.app.state.auth_manager = manager
    return manager


async def require_authenticated(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_BEARER_SCHEME),
) -> AuthenticatedUser:
    """Dependency enforcing a valid Bearer token (401 on missing/invalid)."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    manager = get_auth_manager(request)
    user = manager.verify_token(credentials.credentials)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def require_admin(
    user: AuthenticatedUser = Depends(require_authenticated),
) -> AuthenticatedUser:
    """Dependency enforcing administrator role (403 for read-only viewers)."""
    if user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges required for this operation.",
        )
    return user
