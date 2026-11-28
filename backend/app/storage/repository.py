"""Encrypted Data Layer (ARC-007) - the ONLY code that writes to the database.

Design decision 2 (A6): every other component (ingestion, hazard log, later
auth/audit) calls this repository instead of touching SQLAlchemy sessions, so
encryption cannot be bypassed. The repository encrypts on write, decrypts on
read and returns plain dataclasses, never ORM objects with ciphertext.

Transactions: methods only ``flush``; the caller ends the unit of work with
:meth:`Repository.commit` (or the session is rolled back when it is closed).
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AuditEntry, Device, HazardEvent, Patient, Reading, User, utc_now
from app.storage.crypto import FieldCipher, blind_index

if TYPE_CHECKING:  # pragma: no cover
    from app.db import Database

# Key of the PostgreSQL advisory lock that serialises audit-log appends (hash chain).
AUDIT_CHAIN_LOCK_KEY = 62304

VITAL_FIELDS: tuple[str, ...] = ("hr", "sys_bp", "dia_bp", "spo2")


class PairingConflict(Exception):
    """Pairing would break the 1:1 device-patient rule (REQ-013) -> HTTP 409."""


class PairOutcome(StrEnum):
    """Result of :meth:`Repository.pair_device`."""

    PAIRED = "paired"
    ALREADY_PAIRED = "already_paired"


@dataclass(frozen=True)
class PatientRecord:
    """Decrypted patient."""

    id: str
    name: str


@dataclass(frozen=True)
class StoredReading:
    """Decrypted reading; field names follow the shared data contract (A6)."""

    id: int
    patient_id: str
    device_id: str
    timestamp: datetime
    hr: int
    sys_bp: int
    dia_bp: int
    spo2: int
    valid: bool


@dataclass(frozen=True)
class HazardEventRecord:
    """Hazard log entry as stored (contract: HazardEvent, A6)."""

    id: int
    timestamp: datetime
    patient_id: str | None
    device_id: str | None
    event_type: str
    risk_id: str
    detail: str


@dataclass(frozen=True)
class UserRecord:
    """A login account. The hash never leaves ARC-005 and is hidden in ``repr``."""

    username: str
    role: str
    password_hash: str = field(repr=False)
    failed_attempts: int
    locked_until: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class AuditRecord:
    """Audit log entry as stored (contract: AuditEntry + hash chain fields)."""

    id: int
    timestamp: datetime
    actor: str
    role: str | None
    action: str
    resource: str
    outcome: str
    detail: str
    prev_hash: str
    entry_hash: str


@dataclass(frozen=True)
class PatientSummaryRecord:
    """Decrypted patient with its paired device and newest reading (``GET /patients``)."""

    patient_id: str
    name: str
    device_id: str | None
    last_reading: StoredReading | None


@contextmanager
def open_repository(database: Database, cipher: FieldCipher, index_key: bytes) -> Iterator[Repository]:
    """A repository over a new session; uncommitted work is rolled back on exit."""
    session = database.session()
    try:
        yield Repository(session, cipher, index_key)
    finally:
        session.close()


def _name_aad(patient_id: str) -> bytes:
    """Associated data binding an encrypted name to its patient row."""
    return f"patients.name|{patient_id}".encode()


def _vitals_aad(patient_id: str, device_id: str) -> bytes:
    """Associated data binding encrypted vitals to their patient and device."""
    return f"readings.vitals|{patient_id}|{device_id}".encode()


# Implements REQ-010
# Controls RISK-007
class Repository:
    """Encrypting repository over one SQLAlchemy session."""

    def __init__(self, session: Session, cipher: FieldCipher, index_key: bytes) -> None:
        self._session = session
        self._cipher = cipher
        self._index_key = index_key

    # -- transactions -----------------------------------------------------
    def commit(self) -> None:
        """Commit the current unit of work."""
        self._session.commit()

    def rollback(self) -> None:
        """Discard the current unit of work."""
        self._session.rollback()

    # -- patients and devices ---------------------------------------------
    def _to_patient_record(self, patient: Patient) -> PatientRecord:
        name = self._cipher.decrypt_text(patient.name_enc, _name_aad(patient.id))
        return PatientRecord(id=patient.id, name=name)

    def patient_exists(self, patient_id: str) -> bool:
        """True if the patient is registered (no decryption needed)."""
        return self._session.get(Patient, patient_id) is not None

    def get_patient(self, patient_id: str) -> PatientRecord | None:
        """Return the decrypted patient or ``None``."""
        patient = self._session.get(Patient, patient_id)
        return None if patient is None else self._to_patient_record(patient)

    # Implements REQ-010
    def find_patient_by_name(self, name: str) -> list[PatientRecord]:
        """Exact-match search through the HMAC blind index (ADR-001, closes RSK-06).

        Only rows whose index equals ``HMAC(INDEX_KEY, normalize_name(name))``
        are read and decrypted; partial names do not match.
        """
        index = blind_index(self._index_key, name)
        rows = self._session.scalars(
            select(Patient).where(Patient.name_index == index).order_by(Patient.id)
        )
        return [self._to_patient_record(row) for row in rows]

    def get_device_patient(self, device_id: str) -> str | None:
        """Return the patient ID paired with ``device_id`` or ``None`` if unpaired."""
        device = self._session.get(Device, device_id)
        return None if device is None else device.patient_id

    # Implements REQ-013
    # Controls RISK-008
    def pair_device(self, device_id: str, patient_id: str, patient_name: str) -> PairOutcome:
        """Pair ``device_id`` with ``patient_id`` (1:1), creating the patient if needed.

        Raises :class:`PairingConflict` when the device is paired with another
        patient, the patient already has another device, or ``patient_id`` is
        registered under a different name. Pairing the same device with the
        same patient again is idempotent.
        """
        name_index = blind_index(self._index_key, patient_name)
        patient = self._session.get(Patient, patient_id)
        if patient is not None and patient.name_index != name_index:
            raise PairingConflict(f"patient {patient_id} is registered with a different name")

        device = self._session.get(Device, device_id)
        if device is not None:
            if device.patient_id == patient_id:
                return PairOutcome.ALREADY_PAIRED
            raise PairingConflict(f"device {device_id} is already paired with another patient")

        other_device = self._session.scalar(select(Device).where(Device.patient_id == patient_id))
        if other_device is not None:
            raise PairingConflict(
                f"patient {patient_id} already has device {other_device.id} (1:1 pairing)"
            )

        try:
            if patient is None:
                self._session.add(
                    Patient(
                        id=patient_id,
                        name_enc=self._cipher.encrypt_text(patient_name, _name_aad(patient_id)),
                        name_index=name_index,
                    )
                )
                # The models define no relationship(), so the unit of work does not
                # order INSERTs by foreign key: flush the patient before its device.
                self._session.flush()
            self._session.add(Device(id=device_id, patient_id=patient_id))
            self._session.flush()
        except IntegrityError as exc:
            # Only a concurrent request pairing the same device/patient can get here,
            # because all conflicts were checked above.
            self._session.rollback()
            raise PairingConflict("pairing conflicts with a concurrent pairing") from exc
        return PairOutcome.PAIRED

    # -- readings -----------------------------------------------------------
    def add_reading(
        self,
        *,
        patient_id: str,
        device_id: str,
        timestamp: datetime,
        vitals: Mapping[str, int],
        valid: bool,
    ) -> int:
        """Store one reading with encrypted vitals; return its database ID."""
        payload = {name: vitals[name] for name in VITAL_FIELDS}
        row = Reading(
            patient_id=patient_id,
            device_id=device_id,
            timestamp=timestamp,
            valid=valid,
            vitals_enc=self._cipher.encrypt_json(payload, _vitals_aad(patient_id, device_id)),
        )
        self._session.add(row)
        self._session.flush()
        return row.id

    def list_readings(self, patient_id: str, limit: int) -> list[StoredReading]:
        """Return the newest ``limit`` readings of a patient, decrypted, newest first."""
        rows = self._session.scalars(
            select(Reading)
            .where(Reading.patient_id == patient_id)
            .order_by(Reading.timestamp.desc(), Reading.id.desc())
            .limit(limit)
        )
        return [self._to_stored_reading(row) for row in rows]

    def _to_stored_reading(self, row: Reading) -> StoredReading:
        vitals = self._cipher.decrypt_json(row.vitals_enc, _vitals_aad(row.patient_id, row.device_id))
        return StoredReading(
            id=row.id,
            patient_id=row.patient_id,
            device_id=row.device_id,
            timestamp=row.timestamp,
            valid=row.valid,
            **{name: vitals[name] for name in VITAL_FIELDS},
        )

    # Implements REQ-010
    def list_patient_summaries(self) -> list[PatientSummaryRecord]:
        """All patients sorted by ID, decrypted, with paired device and newest reading."""
        devices = {d.patient_id: d.id for d in self._session.scalars(select(Device))}
        summaries = []
        for patient in self._session.scalars(select(Patient).order_by(Patient.id)):
            newest = self._session.scalars(
                select(Reading)
                .where(Reading.patient_id == patient.id)
                .order_by(Reading.timestamp.desc(), Reading.id.desc())
                .limit(1)
            ).first()
            summaries.append(
                PatientSummaryRecord(
                    patient_id=patient.id,
                    name=self._to_patient_record(patient).name,
                    device_id=devices.get(patient.id),
                    last_reading=None if newest is None else self._to_stored_reading(newest),
                )
            )
        return summaries

    def count_readings(self) -> int:
        """Number of stored readings (used by tests and the simulator summary)."""
        return self._session.scalar(select(func.count()).select_from(Reading)) or 0

    # -- hazard log ---------------------------------------------------------
    def add_hazard_event(
        self,
        *,
        event_type: str,
        risk_id: str,
        detail: str,
        patient_id: str | None = None,
        device_id: str | None = None,
        timestamp: datetime | None = None,
    ) -> HazardEventRecord:
        """Append a hazard event (written by ``app.hazard.log`` only)."""
        row = HazardEvent(
            timestamp=timestamp or utc_now(),
            patient_id=patient_id,
            device_id=device_id,
            event_type=event_type,
            risk_id=risk_id,
            detail=detail,
        )
        self._session.add(row)
        self._session.flush()
        return self._to_hazard_record(row)

    def list_hazard_events(self) -> list[HazardEventRecord]:
        """All hazard events in insertion order (GET /hazards follows in Sprint 3)."""
        rows = self._session.scalars(select(HazardEvent).order_by(HazardEvent.id))
        return [self._to_hazard_record(row) for row in rows]

    @staticmethod
    def _to_hazard_record(row: HazardEvent) -> HazardEventRecord:
        return HazardEventRecord(
            id=row.id,
            timestamp=row.timestamp,
            patient_id=row.patient_id,
            device_id=row.device_id,
            event_type=row.event_type,
            risk_id=row.risk_id,
            detail=row.detail,
        )

    # -- users (ARC-005) ----------------------------------------------------------
    @staticmethod
    def _to_user_record(row: User) -> UserRecord:
        return UserRecord(
            username=row.username,
            role=row.role,
            password_hash=row.password_hash,
            failed_attempts=row.failed_attempts,
            locked_until=row.locked_until,
            created_at=row.created_at,
        )

    def _user_row(self, username: str, *, for_update: bool = False) -> User | None:
        query = select(User).where(User.username == username)
        if for_update:  # PostgreSQL: SELECT ... FOR UPDATE (SQLite serialises writers anyway)
            query = query.with_for_update()
        return self._session.scalars(query).first()

    def get_user(self, username: str, *, for_update: bool = False) -> UserRecord | None:
        """Return the account or ``None``; ``for_update`` locks the row until commit."""
        row = self._user_row(username, for_update=for_update)
        return None if row is None else self._to_user_record(row)

    def add_user(self, username: str, role: str, password_hash: str) -> UserRecord:
        """Create an account (the caller hashes the password with Argon2id)."""
        row = User(username=username, role=role, password_hash=password_hash, failed_attempts=0)
        self._session.add(row)
        self._session.flush()
        return self._to_user_record(row)

    # Implements REQ-008
    def set_login_state(
        self, username: str, *, failed_attempts: int, locked_until: datetime | None
    ) -> None:
        """Store the failed-login counter and the lock time of an account."""
        row = self._user_row(username)
        if row is None:
            raise KeyError(username)
        row.failed_attempts = failed_attempts
        row.locked_until = locked_until
        self._session.flush()

    def set_password_hash(self, username: str, password_hash: str) -> None:
        """Replace a hash (re-hash with new Argon2 parameters after a successful login)."""
        row = self._user_row(username)
        if row is None:
            raise KeyError(username)
        row.password_hash = password_hash
        self._session.flush()

    # -- audit log (ARC-006) ---------------------------------------------------------
    @staticmethod
    def _to_audit_record(row: AuditEntry) -> AuditRecord:
        return AuditRecord(
            id=row.id,
            timestamp=row.timestamp,
            actor=row.actor,
            role=row.role,
            action=row.action,
            resource=row.resource,
            outcome=row.outcome,
            detail=row.detail,
            prev_hash=row.prev_hash,
            entry_hash=row.entry_hash,
        )

    def lock_audit_chain(self) -> None:
        """Serialise appends across processes (PostgreSQL advisory lock until commit)."""
        if self._session.get_bind().dialect.name == "postgresql":
            self._session.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": AUDIT_CHAIN_LOCK_KEY}
            )

    def last_audit_hash(self) -> str | None:
        """``entry_hash`` of the newest entry, ``None`` for an empty log."""
        return self._session.scalar(
            select(AuditEntry.entry_hash).order_by(AuditEntry.id.desc()).limit(1)
        )

    # Implements REQ-011
    # Controls RISK-007
    def add_audit_entry(
        self,
        *,
        timestamp: datetime,
        actor: str,
        role: str | None,
        action: str,
        resource: str,
        outcome: str,
        detail: str,
        prev_hash: str,
        entry_hash: str,
    ) -> AuditRecord:
        """Append one entry (written by ``app.audit.log`` only; never updated or deleted)."""
        row = AuditEntry(
            timestamp=timestamp,
            actor=actor,
            role=role,
            action=action,
            resource=resource,
            outcome=outcome,
            detail=detail,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        self._session.add(row)
        self._session.flush()
        return self._to_audit_record(row)

    def list_audit_entries(
        self, *, limit: int, actor: str | None = None, action: str | None = None
    ) -> list[AuditRecord]:
        """Newest first, optionally filtered by exact ``actor`` / ``action``."""
        query = select(AuditEntry)
        if actor is not None:
            query = query.where(AuditEntry.actor == actor)
        if action is not None:
            query = query.where(AuditEntry.action == action)
        rows = self._session.scalars(query.order_by(AuditEntry.id.desc()).limit(limit))
        return [self._to_audit_record(row) for row in rows]

    def iter_audit_chain(self) -> Iterator[AuditRecord]:
        """All entries in insertion order (for the hash-chain check)."""
        for row in self._session.scalars(select(AuditEntry).order_by(AuditEntry.id)):
            yield self._to_audit_record(row)
