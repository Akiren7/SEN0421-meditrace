"""HS256 access tokens (PyJWT), ADR-002.

Claims: ``iss`` (``meditrace``), ``sub`` (username), ``role``, ``iat``,
``exp`` (8 h, one shift). ``decode_token`` accepts only HS256 tokens signed
with ``JWT_SECRET``: ``alg: none``, other algorithms, a wrong signature, a
missing claim, an unknown role or an expired token raise :class:`InvalidToken`.
"""
from __future__ import annotations

from datetime import datetime

import jwt
from pydantic import ValidationError

from app.auth.identity import CurrentUser, Role
from app.config import Settings
from app.models import utc_now

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "meditrace"
REQUIRED_CLAIMS = ["iss", "sub", "role", "iat", "exp"]


class InvalidToken(Exception):
    """The token is missing, malformed, tampered with, expired or has an unknown role."""


# Implements REQ-008, REQ-009
def create_access_token(
    username: str, role: Role, settings: Settings, *, now: datetime | None = None
) -> tuple[str, int]:
    """Return ``(token, expires_in_seconds)`` for a successfully logged-in user."""
    issued = now or utc_now()
    lifetime = int(settings.token_lifetime.total_seconds())
    claims = {
        "iss": JWT_ISSUER,
        "sub": username,
        "role": role,
        "iat": int(issued.timestamp()),
        "exp": int(issued.timestamp()) + lifetime,
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=JWT_ALGORITHM), lifetime


# Implements REQ-009
# Controls RISK-006
def decode_token(token: str, settings: Settings) -> CurrentUser:
    """Validate a token (signature, issuer, expiry, claims) and return its user."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            options={"require": REQUIRED_CLAIMS},
        )
        return CurrentUser(username=claims["sub"], role=claims["role"])
    except (jwt.InvalidTokenError, ValidationError, TypeError) as exc:
        raise InvalidToken(type(exc).__name__) from exc
