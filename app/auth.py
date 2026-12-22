"""Authentication and RBAC for OpsPilot AI — Phase 6.

Provides:
- API key authentication middleware
- Role-Based Access Control (RBAC)
- User context injection

Roles:
- ADMIN: Full access — manage users, settings, all operations
- OPERATOR: Investigate, submit feedback, manage alerts, view all
- VIEWER: Read-only access to investigations, history, runbooks
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader


class Role(str, Enum):
    ADMIN = "ADMIN"
    OPERATOR = "OPERATOR"
    VIEWER = "VIEWER"


# Permissions per role
ROLE_PERMISSIONS: dict[Role, set[str]] = {
    Role.ADMIN: {
        "investigate",
        "investigate:batch",
        "investigations:read",
        "history:read",
        "feedback:read",
        "feedback:write",
        "feedback:stats",
        "alerts:read",
        "alerts:write",
        "correlations:read",
        "correlations:write",
        "runbooks:read",
        "metrics:read",
        "settings:read",
        "settings:write",
        "users:manage",
    },
    Role.OPERATOR: {
        "investigate",
        "investigate:batch",
        "investigations:read",
        "history:read",
        "feedback:read",
        "feedback:write",
        "feedback:stats",
        "alerts:read",
        "alerts:write",
        "correlations:read",
        "correlations:write",
        "runbooks:read",
        "metrics:read",
        "settings:read",
    },
    Role.VIEWER: {
        "investigations:read",
        "history:read",
        "feedback:read",
        "feedback:stats",
        "alerts:read",
        "correlations:read",
        "runbooks:read",
        "metrics:read",
    },
}


@dataclass
class User:
    user_id: str
    name: str
    role: Role
    api_key_hash: str  # SHA-256 of the API key
    is_active: bool = True


@dataclass
class UserContext:
    """Injected into request state after authentication."""
    user_id: str
    name: str
    role: Role
    permissions: set[str] = field(default_factory=set)


class AuthManager:
    """Manages API key authentication and user lookup.

    In production this would use a database. For Phase 6 we use
    an in-memory store seeded from environment variables.
    """

    def __init__(self):
        self._users: dict[str, User] = {}
        self._key_index: dict[str, str] = {}  # key_hash -> user_id
        self._auth_enabled = os.environ.get("OPSPILOT_AUTH_ENABLED", "false").lower() == "true"
        self._setup_default_users()

    def _setup_default_users(self):
        """Create default admin user from env or generate one."""
        admin_key = os.environ.get("OPSPILOT_ADMIN_API_KEY", "")
        if admin_key:
            self.create_user("admin", "Admin", Role.ADMIN, admin_key)

    @property
    def auth_enabled(self) -> bool:
        return self._auth_enabled

    def _hash_key(self, api_key: str) -> str:
        return hashlib.sha256(api_key.encode()).hexdigest()

    def create_user(self, user_id: str, name: str, role: Role, api_key: str) -> User:
        key_hash = self._hash_key(api_key)
        user = User(
            user_id=user_id,
            name=name,
            role=role,
            api_key_hash=key_hash,
        )
        self._users[user_id] = user
        self._key_index[key_hash] = user_id
        return user

    def generate_api_key(self) -> str:
        """Generate a secure random API key."""
        return f"opspilot_{secrets.token_urlsafe(32)}"

    def authenticate(self, api_key: str) -> Optional[UserContext]:
        """Validate an API key and return the user context."""
        key_hash = self._hash_key(api_key)
        user_id = self._key_index.get(key_hash)
        if user_id is None:
            return None

        user = self._users.get(user_id)
        if user is None or not user.is_active:
            return None

        return UserContext(
            user_id=user.user_id,
            name=user.name,
            role=user.role,
            permissions=ROLE_PERMISSIONS.get(user.role, set()),
        )

    def get_user(self, user_id: str) -> Optional[User]:
        return self._users.get(user_id)

    def list_users(self) -> list[dict]:
        return [
            {
                "user_id": u.user_id,
                "name": u.name,
                "role": u.role.value,
                "is_active": u.is_active,
            }
            for u in self._users.values()
        ]

    def deactivate_user(self, user_id: str) -> bool:
        user = self._users.get(user_id)
        if user is None:
            return False
        user.is_active = False
        return True


# Singleton
_auth_manager: Optional[AuthManager] = None


def get_auth_manager() -> AuthManager:
    global _auth_manager
    if _auth_manager is None:
        _auth_manager = AuthManager()
    return _auth_manager


def reset_auth_manager():
    global _auth_manager
    _auth_manager = None


# FastAPI dependency
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


async def get_current_user(
    request: Request,
    api_key: Optional[str] = Security(api_key_header),
) -> Optional[UserContext]:
    """FastAPI dependency: authenticate and return user context.

    When auth is disabled, returns None (all endpoints remain open).
    When auth is enabled, requires a valid API key.
    """
    auth = get_auth_manager()
    if not auth.auth_enabled:
        return None  # Auth disabled, all access granted

    if not api_key:
        raise HTTPException(
            status_code=401,
            detail="Missing API key. Set X-API-Key header.",
        )

    user_ctx = auth.authenticate(api_key)
    if user_ctx is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or inactive API key.",
        )

    return user_ctx


def require_permission(permission: str):
    """Factory for FastAPI dependencies that check a specific permission."""
    async def _check(user: Optional[UserContext] = Depends(get_current_user)):
        if user is None:
            return  # Auth disabled
        if permission not in user.permissions:
            raise HTTPException(
                status_code=403,
                detail=f"Insufficient permissions. Required: {permission}",
            )
    return _check
