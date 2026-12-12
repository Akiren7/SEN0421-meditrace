"""Audit hash anchor (PLN-22, ADR-002 §4): ``python -m app.audit.verify``.

The hash chain of the audit log (ARC-006) proves integrity only to someone who
trusts the newest hash: an attacker with database access could rewrite the
whole chain from an edited entry onwards. The newest ``entry_hash`` is
therefore written down **outside** the database (the *anchor*: release notes,
a daily operations note). A later check with ``--anchor ID:HASH`` proves that
everything up to that entry is unchanged.

Run it in the same environment as the API (``DATABASE_URL``, ``DATA_KEY``,
``INDEX_KEY``, ``JWT_SECRET``)::

    docker compose exec api python -m app.audit.verify
    docker compose exec api python -m app.audit.verify --anchor 1234:9f2c...e1

Exit codes: 0 chain intact (and the anchor matches), 1 chain broken or anchor
mismatch, 2 configuration or database error. Only IDs, times and hashes are
printed - never entry details, keys or the database password.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import TextIO

from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.audit.log import verify_chain
from app.config import ConfigError, Settings, is_in_memory_sqlite
from app.db import Database
from app.storage.crypto import FieldCipher
from app.storage.repository import AuditRecord, Repository, open_repository

EXIT_OK = 0
EXIT_BROKEN = 1
EXIT_ERROR = 2


@dataclass(frozen=True)
class Anchor:
    """An ``ID:HASH`` pair written down outside the database."""

    entry_id: int
    entry_hash: str

    @classmethod
    def parse(cls, text: str) -> Anchor:
        """Parse ``"1234:<64 hex digits>"``; raise ``ValueError`` otherwise."""
        entry_id, sep, entry_hash = text.strip().partition(":")
        entry_hash = entry_hash.lower()
        if not sep or not entry_id.isdigit() or len(entry_hash) != 64:
            raise ValueError("anchor must look like ID:HASH (entry id, 64 hex digits)")
        int(entry_hash, 16)  # ValueError for non-hex digits
        return cls(int(entry_id), entry_hash)


class _ChainRecorder:
    """Passes the chain through to :func:`verify_chain` and remembers the head and the anchor entry."""

    def __init__(self, repo: Repository, anchor_id: int | None) -> None:
        self._repo = repo
        self._anchor_id = anchor_id
        self.head: AuditRecord | None = None
        self.anchor_entry: AuditRecord | None = None

    def iter_audit_chain(self) -> Iterator[AuditRecord]:
        for entry in self._repo.iter_audit_chain():
            self.head = entry
            if entry.id == self._anchor_id:
                self.anchor_entry = entry
            yield entry


# Implements REQ-011
# Controls RISK-007
def check(repo: Repository, anchor: Anchor | None = None) -> dict:
    """Verify the chain in one pass; return the result as a JSON-ready dict."""
    recorder = _ChainRecorder(repo, anchor.entry_id if anchor else None)
    result = verify_chain(recorder)  # type: ignore[arg-type]  # only iter_audit_chain() is used
    head = recorder.head if result.ok else None
    report: dict = {
        "ok": result.ok,
        "entries": result.entries,
        "first_broken_id": result.first_broken_id,
        "reason": result.reason,
        "head": None
        if head is None
        else {
            "id": head.id,
            "timestamp": head.timestamp.isoformat().replace("+00:00", "Z"),
            "entry_hash": head.entry_hash,
        },
    }
    if anchor is not None:
        found = recorder.anchor_entry
        matches = result.ok and found is not None and found.entry_hash == anchor.entry_hash
        report["anchor"] = {"id": anchor.entry_id, "entry_hash": anchor.entry_hash, "matches": matches}
        if not matches:
            report["ok"] = False
            if result.ok:
                report["reason"] = (
                    "anchored entry not found" if found is None else "anchored entry has a different hash"
                )
    return report


def _print_text(report: dict, database: str, out: TextIO) -> None:
    print("MediTrace audit log check (REQ-011, ADR-002)", file=out)
    print(f"database: {database}", file=out)
    if report["first_broken_id"] is not None:
        print(f"chain:    BROKEN at entry id={report['first_broken_id']}: {report['reason']}", file=out)
        print(f"          ({report['entries']} entries checked)", file=out)
    else:
        print(f"chain:    OK, {report['entries']} entries verified", file=out)
    head = report["head"]
    if head is None and report["first_broken_id"] is None:
        print("head:     - (empty log)", file=out)
    elif head is not None:
        print(f"head:     id={head['id']} timestamp={head['timestamp']}", file=out)
        print(f"          entry_hash={head['entry_hash']}", file=out)
        print(f"anchor:   write down {head['id']}:{head['entry_hash']} outside the database", file=out)
    anchor = report.get("anchor")
    if anchor is not None:
        verdict = "matches" if anchor["matches"] else f"DOES NOT MATCH ({report['reason']})"
        print(f"check:    anchor {anchor['id']}:{anchor['entry_hash'][:12]}... {verdict}", file=out)


def main(
    argv: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.audit.verify",
        description="Verify the audit hash chain and print its head (the hash anchor).",
    )
    parser.add_argument("--anchor", metavar="ID:HASH", help="also check an anchor written down earlier")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)

    try:
        anchor = Anchor.parse(args.anchor) if args.anchor else None
        settings = Settings.from_env(environ)
    except (ValueError, ConfigError) as exc:
        print(f"error: {exc}", file=err)
        return EXIT_ERROR
    if is_in_memory_sqlite(settings.database_url):
        print("error: in-memory database - nothing to verify; set DATABASE_URL like the API", file=err)
        return EXIT_ERROR

    database_label = make_url(settings.database_url).render_as_string(hide_password=True)
    database = Database(settings.database_url)
    try:
        with open_repository(database, FieldCipher(settings.data_key), settings.index_key) as repo:
            report = check(repo, anchor)
    except SQLAlchemyError as exc:
        print(f"error: cannot read audit_log: {type(exc).__name__}", file=err)
        return EXIT_ERROR
    finally:
        database.dispose()

    if args.json:
        print(json.dumps({"database": database_label, **report}, indent=2), file=out)
    else:
        _print_text(report, database_label, out)
    return EXIT_OK if report["ok"] else EXIT_BROKEN


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
