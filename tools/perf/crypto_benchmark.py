"""TC-020 / REQ-020 benchmark: overhead of the Encrypted Data Layer (ARC-007), PLN-17.

    python tools/perf/crypto_benchmark.py --ops 10000

SRS v2.1 REQ-020: "Benchmark of 10 000 single-reading writes and 10 000 reads
with and without encryption: the difference between encrypted and plaintext
operation is <= 20 ms at p95 for both reads and writes."

Three measurements, each op timed with ``time.perf_counter_ns()``:

Encrypted and plaintext alternate op by op, and their order flips every
iteration (the side that runs first is slightly slower). Results are in
microseconds; the criterion difference is reported in milliseconds.

1. ``FieldCipher`` alone: ``encrypt_json`` and ``decrypt_json`` of one
   reading's vital-sign blob with its associated data (what ARC-007 does per
   reading).
2. Repository writes: ``Repository.add_reading`` + ``commit`` of one reading,
   once with the real ``FieldCipher`` and once with ``PlaintextCipher`` (same
   interface, no encryption - exists only in this benchmark).
3. Repository reads: ``Repository.list_readings(patient, limit=1)`` (query +
   decryption of one reading), with both ciphers.

Encrypted and plaintext operations alternate op by op on two separate
databases, so warm-up, CPU frequency changes or background load hit both
sides equally. Database: in-memory SQLite (one per side), so the database
itself adds as little and as stable a cost as possible.

Writes ``TC-020-encryption-benchmark.json`` (summary) and
``TC-020-encryption-benchmark.csv`` (every timing in microseconds) to
``--out-dir``. Synthetic values only; the keys are random per run.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from load_test import percentile, summarize  # noqa: E402

from app.db import Database  # noqa: E402
from app.storage.crypto import FieldCipher  # noqa: E402
from app.storage.repository import Repository  # noqa: E402

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy.orm import Session

LIMIT_MS = 20.0  # REQ-020: p95 difference <= 20 ms
DEFAULT_OUT_DIR = ROOT / "docs" / "test" / "results"
WARMUP_OPS = 200
PATIENT_ID = "BENCH-P001"
DEVICE_ID = "BENCH-DEV-001"


class PlaintextCipher(FieldCipher):
    """Benchmark baseline: the ``FieldCipher`` interface without encryption (never used by the app)."""

    def __init__(self) -> None:  # no key
        pass

    def encrypt(self, plaintext: bytes, associated_data: bytes | None = None) -> bytes:
        return plaintext

    def decrypt(self, blob: bytes, associated_data: bytes | None = None) -> bytes:
        return blob


def _vitals(i: int) -> dict[str, int]:
    return {"hr": 60 + i % 40, "sys_bp": 110 + i % 30, "dia_bp": 70 + i % 15, "spo2": 94 + i % 6}


def _setup(url: str, cipher: FieldCipher) -> tuple[Database, Session, Repository]:
    database = Database(url)
    database.create_all()
    session = database.session()
    repo = Repository(session, cipher, os.urandom(32))
    repo.pair_device(DEVICE_ID, PATIENT_ID, "Benchmark Patient")
    session.commit()
    return database, session, repo


def _timed_us(action: Any) -> float:
    started = time.perf_counter_ns()
    action()
    return (time.perf_counter_ns() - started) / 1000


def run(ops: int, url: str) -> tuple[dict[str, Any], dict[str, list[float]]]:
    key = os.urandom(32)
    cipher = FieldCipher(key)
    aad = f"readings.vitals|{PATIENT_ID}|{DEVICE_ID}".encode()  # as the repository binds a reading
    timings: dict[str, list[float]] = {
        name: [] for name in ("encrypt_us", "decrypt_us", "write_plain_us", "write_enc_us",
                              "read_plain_us", "read_enc_us")
    }

    # 1. FieldCipher alone
    blob = cipher.encrypt_json(_vitals(0), aad)
    for i in range(WARMUP_OPS + ops):
        e = _timed_us(lambda i=i: cipher.encrypt_json(_vitals(i), aad))
        d = _timed_us(lambda: cipher.decrypt_json(blob, aad))
        if i >= WARMUP_OPS:
            timings["encrypt_us"].append(e)
            timings["decrypt_us"].append(d)

    # 2./3. Repository with and without encryption, alternating op by op
    plain_db, plain_session, plain = _setup(url, PlaintextCipher())
    enc_db, enc_session, enc = _setup(url, cipher)
    start = datetime.now(UTC)
    try:
        for i in range(WARMUP_OPS + ops):
            ts = start + timedelta(seconds=i)

            def write(repo: Repository, i: int = i, ts: datetime = ts) -> None:
                repo.add_reading(patient_id=PATIENT_ID, device_id=DEVICE_ID, timestamp=ts,
                                 vitals=_vitals(i), valid=True)
                repo.commit()

            # The side that runs first in an iteration is systematically a little slower
            # (found in the first run: "encrypted faster than plaintext"), so the order
            # alternates every iteration and the bias cancels out.
            if i % 2 == 0:
                wp, we = _timed_us(lambda: write(plain)), _timed_us(lambda: write(enc))
                rp = _timed_us(lambda: plain.list_readings(PATIENT_ID, 1))
                re_ = _timed_us(lambda: enc.list_readings(PATIENT_ID, 1))
            else:
                we, wp = _timed_us(lambda: write(enc)), _timed_us(lambda: write(plain))
                re_ = _timed_us(lambda: enc.list_readings(PATIENT_ID, 1))
                rp = _timed_us(lambda: plain.list_readings(PATIENT_ID, 1))
            if i >= WARMUP_OPS:
                timings["write_plain_us"].append(wp)
                timings["write_enc_us"].append(we)
                timings["read_plain_us"].append(rp)
                timings["read_enc_us"].append(re_)
        assert enc.list_readings(PATIENT_ID, 1)[0].spo2 == _vitals(WARMUP_OPS + ops - 1)["spo2"]
    finally:
        for session, db in ((plain_session, plain_db), (enc_session, enc_db)):
            session.close()
            db.dispose()

    def us(name: str) -> dict[str, float | int | None]:
        return summarize(timings[name])  # microseconds, 0.01 us resolution

    def p95_ms(name: str) -> float:
        value = percentile(timings[name], 95)
        assert value is not None
        return value / 1000

    write_diff = p95_ms("write_enc_us") - p95_ms("write_plain_us")
    read_diff = p95_ms("read_enc_us") - p95_ms("read_plain_us")
    summary = {
        "tool": "tools/perf/crypto_benchmark.py",
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "ops": ops,
        "warmup_ops": WARMUP_OPS,
        "database": "SQLite in-memory, one database per side" if url == "sqlite://" else url,
        "percentile_method": "nearest rank",
        "environment": _environment(),
        "unit": "microseconds (us) per operation, except p95_difference_ms",
        "field_cipher_us": {"encrypt_json": us("encrypt_us"), "decrypt_json": us("decrypt_us")},
        "write_us": {"plaintext": us("write_plain_us"), "encrypted": us("write_enc_us")},
        "read_us": {"plaintext": us("read_plain_us"), "encrypted": us("read_enc_us")},
        "p95_difference_ms": {"write": round(write_diff, 4), "read": round(read_diff, 4)},
        "criterion": "REQ-020: p95(encrypted) - p95(plaintext) <= 20 ms for writes and for reads",
        "pass": write_diff <= LIMIT_MS and read_diff <= LIMIT_MS,
    }
    return summary, timings


def _environment() -> dict[str, Any]:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    import cryptography
    import sqlalchemy

    return {
        "commit": commit,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "python": platform.python_version(),
        "cryptography": cryptography.__version__,
        "openssl": _openssl_version(),
        "sqlalchemy": sqlalchemy.__version__,
    }


def _openssl_version() -> str:
    from cryptography.hazmat.backends.openssl.backend import backend

    return backend.openssl_version_text()


def write_results(out_dir: Path, summary: dict[str, Any], timings: dict[str, list[float]]) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "TC-020-encryption-benchmark.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    csv_path = out_dir / "TC-020-encryption-benchmark.csv"
    names = list(timings)
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["op", *names])
        for i, row in enumerate(zip(*(timings[n] for n in names), strict=True)):
            writer.writerow([i, *(f"{v:.1f}" for v in row)])
    return [json_path, csv_path]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TC-020 encryption overhead benchmark (REQ-020)")
    parser.add_argument("--ops", type=int, default=10_000)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args(argv)
    summary, timings = run(args.ops, "sqlite://")
    paths = write_results(args.out_dir, summary, timings)
    print(json.dumps({k: summary[k] for k in ("field_cipher_us", "write_us", "read_us", "p95_difference_ms", "pass")},
                     indent=2))
    for path in paths:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
