"""``GET /audit`` - read the audit log (Auditor only, REQ-011 acceptance criterion 3)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.audit.log import audit
from app.auth.deps import CurrentUser, require_roles
from app.ingestion.router import RepositoryDep
from app.schemas import AuditEntryOut

router = APIRouter(tags=["audit"])

MAX_AUDIT_LIMIT = 1000


# Implements REQ-011
# Controls RISK-007
@router.get("/audit", response_model=list[AuditEntryOut])
def list_audit(
    request: Request,
    repo: RepositoryDep,
    user: Annotated[CurrentUser, Depends(require_roles("Auditor"))],
    limit: Annotated[int, Query(ge=1, le=MAX_AUDIT_LIMIT)] = 100,
    actor: Annotated[str | None, Query(max_length=64)] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
) -> list[AuditEntryOut]:
    """Audit entries, newest first, optionally filtered by exact actor / action."""
    entries = repo.list_audit_entries(limit=limit, actor=actor, action=action)
    filters = ", ".join(f"{k}={v}" for k, v in (("actor", actor), ("action", action)) if v)
    audit(request, user, "audit.read", "audit_log", detail=f"{len(entries)} entries {filters}".strip())
    return [
        AuditEntryOut(
            id=e.id,
            timestamp=e.timestamp,
            actor=e.actor,
            role=e.role,
            action=e.action,
            resource=e.resource,
            outcome=e.outcome,
            detail=e.detail,
        )
        for e in entries
    ]
