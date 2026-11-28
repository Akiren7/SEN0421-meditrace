"""FastAPI dependencies of the single auth gateway (ARC-005) - A6.4 interface.

Usage in a router::

    user: CurrentUser = Depends(require_roles("Doctor", "Nurse"))
    ...
    audit(request, user, "alarm.ack", f"alarm/{alarm_id}")

Denied calls are audited here (outcome ``DENIED``), so every router gets it
for free: no/invalid/expired token -> 401, wrong role -> 403 (REQ-009, REQ-011).
For the WebSocket query token use :func:`decode_token` directly.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, NoReturn

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.audit.log import audit
from app.auth.identity import ROLES, CurrentUser, Role
from app.auth.tokens import InvalidToken, decode_token

__all__ = [
    "ROLES",
    "CurrentUser",
    "InvalidToken",
    "Role",
    "decode_token",
    "get_current_user",
    "require_roles",
]

DENIED_ACTION = "access.denied"
_bearer = HTTPBearer(auto_error=False, description="Access token from POST /auth/login")


def _resource(request: Request) -> str:
    return f"{request.method} {request.url.path}"


def _deny_unauthenticated(request: Request, reason: str) -> NoReturn:
    audit(request, None, DENIED_ACTION, _resource(request), "DENIED", reason)
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


# Implements REQ-009
# Controls RISK-006
def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    """The user of the ``Authorization: Bearer <token>`` header; 401 if missing/invalid/expired."""
    if credentials is None:
        _deny_unauthenticated(request, "missing bearer token")
    try:
        user = decode_token(credentials.credentials, request.app.state.settings)
    except InvalidToken:
        _deny_unauthenticated(request, "invalid or expired token")
    request.state.user = user  # read by the decryption-failure handler (audit FAILED)
    return user


# Implements REQ-009
# Controls RISK-006
def require_roles(*roles: Role) -> Callable[..., CurrentUser]:
    """Dependency factory: the current user must have one of ``roles``, else 403 + audit."""
    unknown = set(roles) - set(ROLES)
    if not roles or unknown:
        raise ValueError(f"require_roles needs roles from {ROLES}, got {roles}")
    allowed = frozenset(roles)

    def dependency(
        request: Request, user: Annotated[CurrentUser, Depends(get_current_user)]
    ) -> CurrentUser:
        if user.role not in allowed:
            audit(
                request,
                user,
                DENIED_ACTION,
                _resource(request),
                "DENIED",
                f"role {user.role} not in {sorted(allowed)}",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=f"forbidden for role {user.role}"
            )
        return user

    dependency.allowed_roles = allowed  # type: ignore[attr-defined]  # introspection only
    return dependency
