"""MediTrace API entry point.

Run locally from ``backend/``::

    uvicorn app.main:app --reload

or with PostgreSQL through ``docker compose up`` (repository root).
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from argon2 import PasswordHasher
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.alarm.service import install_alarm_service
from app.audit.log import AuditLog
from app.audit.router import router as audit_router
from app.auth.log_redaction import install_token_redaction
from app.auth.passwords import Passwords, default_password_hasher
from app.auth.router import router as auth_router
from app.auth.service import AuthService
from app.config import Settings
from app.db import Database
from app.ingestion.router import AlarmSink, router as ingestion_router
from app.storage.crypto import DecryptionError, FieldCipher
from app.storage.repository import StoredReading, open_repository

API_VERSION = "0.3.0"
logger = logging.getLogger("meditrace.api")


# Controls RISK-007
async def _decryption_failed(request: Request, exc: DecryptionError) -> JSONResponse:
    """Stored data failed GCM authentication: never return it, answer with a clear 500.

    Causes: modified ciphertext (tampering) or a different DATA_KEY than the one
    used to write the data. The failed access is audited with outcome FAILED
    (REQ-011; open point of Report 2).
    """
    logger.error("decryption failed on %s %s: %s", request.method, request.url.path, exc)
    user = getattr(request.state, "user", None)
    request.app.state.audit_log.write(
        actor=user.username if user else "anonymous",
        role=user.role if user else None,
        action="data.decrypt",
        resource=f"{request.method} {request.url.path}",
        outcome="FAILED",
        detail="stored data could not be decrypted (GCM authentication failed)",
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "stored data could not be decrypted (wrong DATA_KEY or tampered data)"},
    )


def _no_alarm_engine(_reading: StoredReading) -> None:
    """Default sink for valid readings; the alarm service (ARC-003) replaces it."""


def _no_data_loss_registration(_patient_id: str, _device_id: str) -> None:
    """Default pairing hook (A6.5); the alarm service replaces it (REQ-003)."""


def create_app(
    settings: Settings | None = None,
    alarm_sink: AlarmSink | None = None,
    *,
    password_hasher: PasswordHasher | None = None,
) -> FastAPI:
    """Build the FastAPI application (tests pass their own settings, sink and fast hasher)."""
    settings = settings or Settings.from_env()
    install_token_redaction()  # uvicorn logs WS /ws/alarms?token=<jwt> otherwise (ADR-002 §5)
    database = Database(settings.database_url)
    cipher = FieldCipher(settings.data_key)
    auth_service = AuthService(Passwords(password_hasher or default_password_hasher()))

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        database.create_all()
        if settings.demo_users:
            assert settings.demo_password is not None  # checked by Settings
            with open_repository(database, cipher, settings.index_key) as repo:
                created = auth_service.ensure_demo_users(repo, settings.demo_password)
            if created:
                logger.warning("demo users created: %s (DEMO_USERS, never in production)", created)
        yield
        database.dispose()

    app = FastAPI(title="MediTrace", version=API_VERSION, lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database
    app.state.cipher = cipher
    app.state.auth_service = auth_service
    app.state.audit_log = AuditLog(database, cipher, settings.index_key)
    app.state.alarm_sink = alarm_sink or _no_alarm_engine
    app.state.on_device_paired = _no_data_loss_registration
    app.add_exception_handler(DecryptionError, _decryption_failed)

    @app.get("/health")
    def health() -> dict:
        """Liveness check used by CI and Docker (public)."""
        return {"status": "ok"}

    app.include_router(auth_router)
    app.include_router(ingestion_router)
    app.include_router(audit_router)
    install_alarm_service(app, sink_override=alarm_sink)  # ARC-003 wiring, A6.5 (PLN-09)
    return app


app = create_app()
