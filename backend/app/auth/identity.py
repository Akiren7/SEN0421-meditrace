"""Roles and the authenticated user (shared by ARC-005 and ARC-006).

Kept in its own module so that the audit log can use :class:`CurrentUser`
without importing the FastAPI dependencies (which themselves write audit
entries).
"""
from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict

from app.models import ROLES as _DB_ROLES

Role = Literal["Admin", "Doctor", "Nurse", "Auditor"]
ROLES: tuple[Role, ...] = get_args(Role)
assert ROLES == _DB_ROLES, "role list in app.models and app.auth.identity must match"


class CurrentUser(BaseModel):
    """The user behind a valid access token."""

    model_config = ConfigDict(frozen=True)

    username: str
    role: Role
