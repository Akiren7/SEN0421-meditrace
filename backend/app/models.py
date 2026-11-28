"""ORM models (database schema v2): Patient, Device, Reading, HazardEvent, User, AuditEntry.

Columns ending in ``_enc`` hold AES-256-GCM ciphertext (``nonce || ciphertext
|| tag``) produced by ``app.storage.crypto`` (REQ-010). Only identifiers,
timestamps and the ``valid`` flag are stored in clear so that they can be
queried. Description and rationale: docs/architecture/database-schema.md.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    DDL,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    event,
)
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

ID_LENGTH = 64


def utc_now() -> datetime:
    """Current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Timestamp column that only accepts aware datetimes and always returns UTC.

    PostgreSQL stores ``timestamptz``; SQLite has no time zones and returns
    naive values, which are interpreted as UTC here. Naive input is rejected
    so that a local time can never be stored by mistake.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"naive datetime {value!r} cannot be stored; use UTC")
        value = value.astimezone(UTC)
        if dialect.name == "sqlite":
            return value.replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class Base(DeclarativeBase):
    """Declarative base of all MediTrace tables."""


class Patient(Base):
    """A ward patient. The name is encrypted; ``name_index`` is the HMAC blind index."""

    __tablename__ = "patients"

    id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    name_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    name_index: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)


class Device(Base):
    """A bedside device. ``patient_id`` is unique: one device <-> one patient (REQ-013)."""

    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    patient_id: Mapped[str] = mapped_column(
        String(ID_LENGTH), ForeignKey("patients.id"), nullable=False, unique=True
    )
    paired_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)


class Reading(Base):
    """One vital-sign reading. HR/BP/SpO2 are stored as one encrypted JSON blob."""

    __tablename__ = "readings"
    __table_args__ = (Index("ix_readings_patient_time", "patient_id", "timestamp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(
        String(ID_LENGTH), ForeignKey("patients.id"), nullable=False
    )
    device_id: Mapped[str] = mapped_column(
        String(ID_LENGTH), ForeignKey("devices.id"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    vitals_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class HazardEvent(Base):
    """Hazard log entry (ARC-004 v0). Field names follow the shared data contract.

    ``device_id`` has no foreign key on purpose: UNPAIRED_DEVICE events refer
    to devices that are not in the ``devices`` table. ``detail`` never contains
    vital-sign values (they stay encrypted in ``readings``).
    """

    __tablename__ = "hazard_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    patient_id: Mapped[str | None] = mapped_column(
        String(ID_LENGTH), ForeignKey("patients.id"), nullable=True
    )
    device_id: Mapped[str | None] = mapped_column(String(ID_LENGTH), nullable=True)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    risk_id: Mapped[str] = mapped_column(String(16), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")


ROLES: tuple[str, ...] = ("Admin", "Doctor", "Nurse", "Auditor")  # REQ-009, role matrix A6.7
AUDIT_OUTCOMES: tuple[str, ...] = ("OK", "DENIED", "FAILED")


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


class User(Base):
    """A login account (ARC-005). Usernames are not health data and stay in clear.

    ``password_hash`` is an Argon2id hash (``$argon2id$...``), never a password
    (REQ-008). ``failed_attempts`` counts consecutive failed logins;
    ``locked_until`` is set for 15 min by the 5th one.
    """

    __tablename__ = "users"
    __table_args__ = (CheckConstraint(_in_list("role", ROLES), name="ck_users_role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(ID_LENGTH), nullable=False, unique=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)


class AuditEntry(Base):
    """Append-only audit log entry (ARC-006, REQ-011); fields of the AuditEntry contract.

    ``actor`` is the username (``anonymous`` without a valid token), ``role``
    is ``null`` when unknown. ``detail`` never contains vital values or
    patient names. ``entry_hash = SHA-256(prev_hash + canonical entry)`` links
    every entry to the one before it (hash chain, ``app.audit.log.verify_chain``);
    database triggers reject ``UPDATE`` and ``DELETE`` (see below).
    """

    __tablename__ = "audit_log"
    __table_args__ = (
        CheckConstraint(_in_list("outcome", AUDIT_OUTCOMES), name="ck_audit_log_outcome"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False, default=utc_now)
    actor: Mapped[str] = mapped_column(String(ID_LENGTH), nullable=False, index=True)
    role: Mapped[str | None] = mapped_column(String(16), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource: Mapped[str] = mapped_column(String(200), nullable=False)
    outcome: Mapped[str] = mapped_column(String(8), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)


# --- append-only enforcement (REQ-011 acceptance criterion 2, RCM-007) -----------------
# Created together with the table (``after_create``), so every new database has them.
APPEND_ONLY_MESSAGE = "audit_log is append-only"

_SQLITE_TRIGGERS = [
    DDL(
        f"CREATE TRIGGER IF NOT EXISTS audit_log_no_{op.lower()} BEFORE {op} ON audit_log "
        f"BEGIN SELECT RAISE(ABORT, '{APPEND_ONLY_MESSAGE}'); END"
    )
    for op in ("UPDATE", "DELETE")
]
_POSTGRES_TRIGGERS = [
    DDL(
        "CREATE OR REPLACE FUNCTION audit_log_append_only() RETURNS trigger "
        "LANGUAGE plpgsql AS $$ BEGIN "
        f"RAISE EXCEPTION '{APPEND_ONLY_MESSAGE}' USING ERRCODE = 'insufficient_privilege'; "
        "END; $$"
    ),
    DDL(
        "CREATE OR REPLACE TRIGGER audit_log_no_update_delete BEFORE UPDATE OR DELETE "
        "ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_append_only()"
    ),
    # TRUNCATE bypasses row triggers in PostgreSQL, so it gets a statement trigger.
    DDL(
        "CREATE OR REPLACE TRIGGER audit_log_no_truncate BEFORE TRUNCATE "
        "ON audit_log FOR EACH STATEMENT EXECUTE FUNCTION audit_log_append_only()"
    ),
]
for _ddl in _SQLITE_TRIGGERS:
    event.listen(AuditEntry.__table__, "after_create", _ddl.execute_if(dialect="sqlite"))
for _ddl in _POSTGRES_TRIGGERS:
    event.listen(AuditEntry.__table__, "after_create", _ddl.execute_if(dialect="postgresql"))
