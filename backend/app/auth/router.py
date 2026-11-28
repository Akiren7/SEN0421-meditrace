"""``POST /auth/login`` and ``GET /auth/me`` (ARC-005, REQ-008).

Every login attempt is audited (``auth.login``: OK / FAILED / DENIED while
locked). Every failed attempt also writes an ``AUTH_FAILURE`` hazard event
(RISK-006, SRS REQ-008 acceptance criterion 2). Unknown user and wrong
password give the same 401 answer (no user enumeration).
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.auth.deps import CurrentUser, get_current_user
from app.auth.service import LOCK_DURATION, MAX_FAILED_ATTEMPTS, AuthService, LoginStatus
from app.auth.tokens import create_access_token
from app.hazard.log import HazardEventType, HazardLog
from app.ingestion.router import RepositoryDep
from app.schemas import LoginRequest, MeResponse, TokenResponse

router = APIRouter(tags=["auth"])

INVALID_CREDENTIALS = "invalid username or password"
LOCKED_MESSAGE = (
    f"account locked for {int(LOCK_DURATION.total_seconds() // 60)} minutes after "
    f"{MAX_FAILED_ATTEMPTS} failed login attempts"
)


# Implements REQ-008, REQ-012
# Controls RISK-006
@router.post(
    "/auth/login",
    response_model=TokenResponse,
    responses={401: {"description": INVALID_CREDENTIALS}, 423: {"description": "account locked"}},
)
def login(body: LoginRequest, request: Request, repo: RepositoryDep) -> TokenResponse:
    """Exchange username and password for an 8-hour bearer token."""
    service: AuthService = request.app.state.auth_service
    result = service.authenticate(repo, body.username, body.password)
    audit_log = request.app.state.audit_log
    resource = f"user/{body.username}"

    if result.status is LoginStatus.OK:
        assert result.user is not None
        token, expires_in = create_access_token(
            result.user.username, result.user.role, request.app.state.settings
        )
        audit_log.write(
            actor=result.user.username, role=result.user.role, action="auth.login",
            resource=resource, outcome="OK",
        )
        return TokenResponse(
            access_token=token,
            token_type="bearer",
            expires_in=expires_in,
            username=result.user.username,
            role=result.user.role,
        )

    role = result.user.role if result.user else None
    if result.status is LoginStatus.LOCKED and not result.just_locked:
        detail, outcome = "attempt while the account is locked", "DENIED"
    elif result.just_locked:
        detail, outcome = f"failed login {result.failed_attempts}/{MAX_FAILED_ATTEMPTS}: account locked", "FAILED"
    elif result.user is None:
        detail, outcome = "failed login: unknown username", "FAILED"
    else:
        detail, outcome = f"failed login {result.failed_attempts}/{MAX_FAILED_ATTEMPTS}", "FAILED"

    HazardLog(repo).record(HazardEventType.AUTH_FAILURE, detail=detail)
    repo.commit()
    audit_log.write(
        actor=body.username, role=role, action="auth.login", resource=resource,
        outcome=outcome, detail=detail,
    )
    if result.status is LoginStatus.LOCKED:
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail=LOCKED_MESSAGE)
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=INVALID_CREDENTIALS,
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.get("/auth/me", response_model=MeResponse)
def me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> MeResponse:
    """The user and role of the presented token (any logged-in role)."""
    return MeResponse(username=user.username, role=user.role)
