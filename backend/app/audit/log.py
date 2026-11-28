"""Append-only audit log writer and hash-chain check (ARC-006, REQ-011).

Every entry is written in its **own** session and committed at once, so a
request that fails later (or is denied) is still audited. Two independent
protections make the log append-only (ADR-002):

1. database triggers reject ``UPDATE`` and ``DELETE`` (``app.models``);
2. a hash chain, ``entry_hash = SHA-256(prev_hash + canonical entry)``, makes
   an edit visible even if somebody drops the triggers and changes the
   database file directly: :func:`verify_chain` reports the first broken entry.

``detail`` texts never contain vital values or patient names (A6.2, KVKK):
only rule names, counts and IDs.
"""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from app.auth.identity import CurrentUser
from app.models import utc_now
from app.storage.repository import AuditRecord, Repository, open_repository

if TYPE_CHECKING:  # pragma: no cover
    from fastapi import Request

    from app.db import Database
    from app.storage.crypto import FieldCipher

Outcome = Literal["OK", "DENIED", "FAILED"]
OUTCOMES: tuple[Outcome, ...] = ("OK", "DENIED", "FAILED")
GENESIS_HASH = "0" * 64  # prev_hash of the first entry
ANONYMOUS = "anonymous"  # actor of a request without a valid token
MAX_DETAIL = 500


def canonical_entry(
    *,
    timestamp: datetime,
    actor: str,
    role: str | None,
    action: str,
    resource: str,
    outcome: str,
    detail: str,
) -> str:
    """Deterministic JSON of the hashed fields (sorted keys, UTC with microseconds)."""
    return json.dumps(
        {
            "timestamp": timestamp.astimezone(UTC).isoformat(timespec="microseconds"),
            "actor": actor,
            "role": role,
            "action": action,
            "resource": resource,
            "outcome": outcome,
            "detail": detail,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def chain_hash(prev_hash: str, canonical: str) -> str:
    """``SHA-256(prev_hash + canonical entry)`` as 64 hex characters."""
    return hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()


# Implements REQ-011
# Controls RISK-007
class AuditLog:
    """Writes audit entries through the Encrypted Data Layer (ARC-007)."""

    def __init__(self, database: Database, cipher: FieldCipher, index_key: bytes) -> None:
        self._database = database
        self._cipher = cipher
        self._index_key = index_key
        # Appends must be serialised, otherwise two entries could get the same prev_hash:
        # in-process lock (FastAPI thread pool) + PostgreSQL advisory lock (several processes).
        self._lock = threading.Lock()

    def write(
        self,
        *,
        actor: str,
        role: str | None,
        action: str,
        resource: str,
        outcome: Outcome = "OK",
        detail: str = "",
    ) -> AuditRecord:
        """Append one entry and commit it in its own transaction."""
        if outcome not in OUTCOMES:
            raise ValueError(f"unknown audit outcome {outcome!r}")
        fields = {
            "timestamp": utc_now(),
            "actor": actor[:64] or ANONYMOUS,
            "role": role,
            "action": action[:64],
            "resource": resource[:200],
            "outcome": outcome,
            "detail": detail[:MAX_DETAIL],
        }
        with self._lock, open_repository(self._database, self._cipher, self._index_key) as repo:
            repo.lock_audit_chain()
            prev_hash = repo.last_audit_hash() or GENESIS_HASH
            entry_hash = chain_hash(prev_hash, canonical_entry(**fields))
            record = repo.add_audit_entry(**fields, prev_hash=prev_hash, entry_hash=entry_hash)
            repo.commit()
        return record


def audit(
    request: Request,
    user: CurrentUser | None,
    action: str,
    resource: str,
    outcome: Outcome = "OK",
    detail: str = "",
) -> None:
    """Write one append-only entry for this request (A6.4 interface).

    ``user=None`` records the actor ``anonymous``. Call it only after the unit
    of work of the request is committed (or before its first write): the entry
    is committed in a separate session. With an uncommitted write still open,
    in-memory SQLite (one shared connection) would commit that write too, and a
    SQLite file fails with "database is locked" (PostgreSQL is not affected).
    """
    log: AuditLog = request.app.state.audit_log
    log.write(
        actor=user.username if user else ANONYMOUS,
        role=user.role if user else None,
        action=action,
        resource=resource,
        outcome=outcome,
        detail=detail,
    )


@dataclass(frozen=True)
class ChainCheck:
    """Result of :func:`verify_chain`."""

    ok: bool
    entries: int  # entries checked (up to and including the first broken one)
    first_broken_id: int | None = None
    reason: str = ""


# Implements REQ-011
# Controls RISK-007
def verify_chain(repo: Repository) -> ChainCheck:
    """Recompute the hash chain from the first entry; report the first broken entry.

    Detects a changed field (hash mismatch), a deleted or re-ordered entry
    (``prev_hash`` does not point to the entry before it) and a forged entry.
    """
    expected_prev = GENESIS_HASH
    count = 0
    for entry in repo.iter_audit_chain():
        count += 1
        if entry.prev_hash != expected_prev:
            return ChainCheck(False, count, entry.id, "prev_hash does not match the previous entry")
        recomputed = chain_hash(
            entry.prev_hash,
            canonical_entry(
                timestamp=entry.timestamp,
                actor=entry.actor,
                role=entry.role,
                action=entry.action,
                resource=entry.resource,
                outcome=entry.outcome,
                detail=entry.detail,
            ),
        )
        if recomputed != entry.entry_hash:
            return ChainCheck(False, count, entry.id, "entry content does not match entry_hash")
        expected_prev = entry.entry_hash
    return ChainCheck(True, count)
