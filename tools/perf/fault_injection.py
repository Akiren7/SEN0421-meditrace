"""TC-019 / REQ-019: fault-injection run (PLN-18).

Starts its own backend (like ``soak_test.py``; in-memory database by default)
and sends 20 devices x 1 reading/s for ``--minutes`` (default 60). In every
second exactly 2 of the 20 readings are faulty (exactly 10 %), cycling through
eight fault types:

=================  =============================================  =========================
fault type         example                                        expected (SRS / code)
=================  =============================================  =========================
out_of_range       HR 350, HR 15, SpO2 40                         201 ``invalid`` + IMPLAUSIBLE_VALUE
sys_le_dia         systolic 95, diastolic 100                     201 ``invalid`` + IMPLAUSIBLE_VALUE
wrong_type         ``"72"``, ``97.5``, ``true``                     422
missing_field      one vital or the timestamp left out            422
extra_field        ``patient_id`` / ``temperature`` added         422
unknown_device     a device that was never paired                 422 + UNPAIRED_DEVICE
broken_json        truncated JSON body                            422
duplicate_ts       valid values, timestamp of the previous one    not specified in the SRS
=================  =============================================  =========================

The out-of-range values are critical (HR > 150, HR < 41, SpO2 < 85): if one
of them ever reached the Alarm Engine it would raise an immediate HIGH alarm,
so "0 threshold alarms" shows that invalid readings are not forwarded.

Checks after the run: backend process alive and no traceback in its log, no
5xx answer, every valid reading accepted and stored (``GET
/patients/{id}/readings``), hazard events per type (``GET /hazards``), no
threshold or data-loss alarm (``GET /alarms``).

Output (default ``~/meditrace-fault/<time>``): ``minutes.csv`` (one row per
minute), ``summary.json``, ``backend.log``, ``env.json`` (throwaway keys).

Requests are sent in parallel by default (``--concurrency 20``: the 20
readings of one second are in flight at once, like 20 real devices). Use
``--database-url`` with PostgreSQL: the in-memory development mode shares one
SQLite connection between threads and is not safe for parallel requests
(found in the TC-018 load test, R4).

Usage::

    python tools/perf/fault_injection.py --port 8001 --database-url postgresql+psycopg://...  # 1 hour
    python tools/perf/fault_injection.py --port 8001 --minutes 1
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import random
import secrets
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from soak_test import Backend, ProcessMeter, environment_info, iso, utc_now  # noqa: E402

FAULT_TYPES = (
    "out_of_range", "sys_le_dia", "wrong_type", "missing_field",
    "extra_field", "unknown_device", "broken_json", "duplicate_ts",
)
EXPECTED = {
    "out_of_range": "201 invalid", "sys_le_dia": "201 invalid", "wrong_type": "422",
    "missing_field": "422", "extra_field": "422", "unknown_device": "422",
    "broken_json": "422", "duplicate_ts": "not specified",
}
OUT_OF_RANGE = ({"hr": 350}, {"hr": 15}, {"spo2": 40})
WRONG_TYPES = ({"hr": "72"}, {"spo2": 97.5}, {"sys_bp": True}, {"dia_bp": None})
MISSING = ("hr", "sys_bp", "dia_bp", "spo2", "timestamp")
EXTRA = ({"patient_id": "FI-P01"}, {"temperature": 37})
FAULTY_PER_SECOND = 2  # of 20 devices = 10 %


def normal(rng: random.Random) -> dict:
    return {"hr": 74 + rng.randint(-3, 3), "sys_bp": 120 + rng.randint(-4, 4),
            "dia_bp": 78 + rng.randint(-3, 3), "spo2": 97 + rng.randint(-1, 1)}


def build_fault(kind: str, device: str, n: int, rng: random.Random, last_ts: str | None) -> tuple[bytes | dict, str]:
    """Return ``(body, device_used)``; ``bytes`` means a raw (broken) body."""
    ts = iso(utc_now())
    body = {"device_id": device, "timestamp": ts, **normal(rng)}
    if kind == "out_of_range":
        body.update(OUT_OF_RANGE[n % len(OUT_OF_RANGE)])
    elif kind == "sys_le_dia":
        body.update({"sys_bp": 95, "dia_bp": 100})
    elif kind == "wrong_type":
        body.update(WRONG_TYPES[n % len(WRONG_TYPES)])
    elif kind == "missing_field":
        body.pop(MISSING[n % len(MISSING)])
    elif kind == "extra_field":
        body.update(EXTRA[n % len(EXTRA)])
    elif kind == "unknown_device":
        body["device_id"] = f"FI-UNKNOWN-{n % 5:02d}"
    elif kind == "broken_json":
        return json.dumps(body).encode()[:-7], device
    elif kind == "duplicate_ts":
        body["timestamp"] = last_ts or ts
    return body, body["device_id"]


def run(args: argparse.Namespace) -> int:  # noqa: C901, PLR0915 - one linear test procedure
    out = Path(args.out) if args.out else Path.home() / "meditrace-fault" / utc_now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)

    def log(message: str) -> None:
        line = f"{iso(utc_now())} {message}"
        print(line, flush=True)
        with open(out / "events.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")

    env = {"DEMO_USERS": "1", "DEMO_PASSWORD": secrets.token_urlsafe(16)}  # in-memory development mode
    if args.database_url:  # a persistent database needs fixed keys (throwaway, this run only)
        env.update({
            "DATABASE_URL": args.database_url,
            "DATA_KEY": base64.b64encode(os.urandom(32)).decode(),
            "INDEX_KEY": base64.b64encode(os.urandom(32)).decode(),
            "JWT_SECRET": secrets.token_urlsafe(48),
        })
    (out / "env.json").write_text(json.dumps(env, indent=2))
    environment = environment_info(args, env)  # at the start: the commit under test
    environment["database"] = "PostgreSQL (DATABASE_URL)" if args.database_url else "in-memory SQLite"
    environment["concurrency"] = args.concurrency
    backend = Backend(out, args.port, env, args.python, log)
    startup = backend.start()
    http = httpx.Client(base_url=backend.url, timeout=10,
                        limits=httpx.Limits(max_connections=args.concurrency + 5))
    pool = ThreadPoolExecutor(max_workers=args.concurrency) if args.concurrency > 1 else None

    def send(body: bytes | dict) -> tuple[str, int | None]:
        """One POST /readings; returns ``("201 accepted" | "422" | "error X", status)``."""
        try:
            if isinstance(body, bytes):
                r = http.post("/readings", content=body, headers={"Content-Type": "application/json"})
            else:
                r = http.post("/readings", json=body)
        except httpx.HTTPError as exc:
            return f"error {type(exc).__name__}", None
        label = str(r.status_code)
        if r.status_code == 201:
            label += " " + r.json().get("status", "?")
        return label, r.status_code

    def headers(user: str) -> dict:
        r = http.post("/auth/login", json={"username": user, "password": env["DEMO_PASSWORD"]})
        r.raise_for_status()
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    admin = headers("admin")
    devices = [f"FI-D{i:02d}" for i in range(1, args.patients + 1)]
    patients = [f"FI-P{i:02d}" for i in range(1, args.patients + 1)]
    for device, patient in zip(devices, patients, strict=True):
        r = http.post("/devices/pair", headers=admin,
                      json={"device_id": device, "patient_id": patient, "patient_name": f"Fault {patient}"})
        r.raise_for_status()
    log(f"backend ready in {startup:.1f} s, {len(devices)} devices paired; running {args.minutes} min")

    rng = random.Random(args.seed)
    meter = ProcessMeter(backend.proc.pid)
    meter.sample()
    statuses: dict[str, Counter] = defaultdict(Counter)  # kind -> "status body" counts
    sent: Counter = Counter()
    last_ts: dict[str, str] = {}
    five_xx = transport_errors = 0
    fault_counter = 0
    alive_checks_failed = 0
    minutes_file = open(out / "minutes.csv", "w", newline="", encoding="utf-8")  # noqa: SIM115
    writer = csv.writer(minutes_file)
    writer.writerow(["utc_time", "minute", "sent_total", "valid_sent", "faulty_sent", "valid_accepted",
                     "five_xx", "transport_errors", "alive", "rss_mb", "cpu_percent"])
    start = time.monotonic()
    end = start + args.minutes * 60
    next_tick = start
    next_minute = start + 60

    def minute_row() -> None:
        rss, cpu = meter.sample() if backend.alive() else (None, None)
        faulty = sum(v for k, v in sent.items() if k != "valid")
        writer.writerow([iso(utc_now()), round((time.monotonic() - start) / 60, 1), sum(sent.values()),
                         sent["valid"], faulty, statuses["valid"]["201 accepted"], five_xx,
                         transport_errors, int(backend.alive()), rss, cpu])
        minutes_file.flush()

    while time.monotonic() < end:
        faulty_devices = set(rng.sample(range(len(devices)), FAULTY_PER_SECOND))
        batch = []
        for i, device in enumerate(devices):
            if i in faulty_devices:
                kind = FAULT_TYPES[fault_counter % len(FAULT_TYPES)]
                body, _ = build_fault(kind, device, fault_counter // len(FAULT_TYPES), rng, last_ts.get(device))
                fault_counter += 1
            else:
                kind = "valid"
                body = {"device_id": device, "timestamp": iso(utc_now()), **normal(rng)}
            sent[kind] += 1
            batch.append((kind, body, device))
        # --concurrency 20: all devices of this second in flight at once, like 20 real devices.
        results = list(pool.map(lambda item: send(item[1]), batch)) if pool else [send(b) for _, b, _ in batch]
        for (kind, body, device), (label, code) in zip(batch, results, strict=True):
            statuses[kind][label] += 1
            if code is None:
                transport_errors += 1
            elif code >= 500:
                five_xx += 1
            if kind == "valid" and label == "201 accepted":
                last_ts[device] = body["timestamp"]
        if not backend.alive():
            alive_checks_failed += 1
            log(f"CRASH: backend exited with code {backend.proc.returncode}")
            break
        now = time.monotonic()
        if now >= next_minute:
            minute_row()
            next_minute += 60
        next_tick += 1
        time.sleep(max(0.0, next_tick - time.monotonic()))
    duration = time.monotonic() - start
    minute_row()
    if pool:
        pool.shutdown()
    log(f"sending finished after {duration / 60:.1f} min: {sum(sent.values())} readings")

    # --- checks (immediately, before a 10 s silence could raise DATA_LOSS) ---
    doctor = headers("doctor")
    alarms = http.get("/alarms", headers=doctor, params={"limit": 1000}).json()
    hazards = http.get("/hazards", headers=doctor, params={"limit": 10000}).json()
    hazard_counts = Counter(h["event_type"] for h in hazards)
    stored_valid = stored_invalid = 0
    for patient in patients:
        rows = http.get(f"/patients/{patient}/readings", headers=doctor, params={"limit": 86400}).json()
        stored_valid += sum(1 for row in rows if row["valid"])
        stored_invalid += sum(1 for row in rows if not row["valid"])
    alive_at_end = backend.alive()
    stop = backend.stop()
    log_text = (out / "backend.log").read_text(encoding="utf-8", errors="replace")
    tracebacks = log_text.count("Traceback")

    per_type = {}
    for kind in ("valid", *FAULT_TYPES):
        per_type[kind] = {"sent": sent[kind], "expected": EXPECTED.get(kind, "201 accepted"),
                          "responses": dict(statuses[kind])}
    accepted_duplicates = statuses["duplicate_ts"]["201 accepted"]
    implausible_sent = sent["out_of_range"] + sent["sys_le_dia"]
    checks = {
        "no_crash": alive_checks_failed == 0 and alive_at_end and tracebacks == 0,
        "no_5xx": five_xx == 0 and transport_errors == 0,
        "valid_all_accepted": statuses["valid"]["201 accepted"] == sent["valid"],
        "valid_all_stored": stored_valid == sent["valid"] + accepted_duplicates,
        "implausible_all_invalid": statuses["out_of_range"]["201 invalid"] + statuses["sys_le_dia"]["201 invalid"]
        == implausible_sent,
        "implausible_hazard_per_reading": hazard_counts["IMPLAUSIBLE_VALUE"] == implausible_sent,
        "malformed_all_4xx": all(
            sum(v for k, v in statuses[kind].items() if k.startswith("4")) == sent[kind]
            for kind in ("wrong_type", "missing_field", "extra_field", "unknown_device", "broken_json")
        ),
        "unpaired_hazard_per_reading": hazard_counts["UNPAIRED_DEVICE"] == sent["unknown_device"],
        "invalid_not_forwarded_no_threshold_alarm": not any(a["kind"] == "THRESHOLD" for a in alarms),
        "valid_forwarded_no_data_loss": not any(a["kind"] == "DATA_LOSS" for a in alarms),
    }
    summary = {
        "tc": "TC-019", "req": "REQ-019", "out": str(out), "environment": environment,
        "database": "PostgreSQL" if args.database_url else "in-memory SQLite (development mode)",
        "planned_minutes": args.minutes, "duration_s": round(duration, 1), "startup_s": round(startup, 2),
        "readings_sent": sum(sent.values()), "faulty_sent": sum(v for k, v in sent.items() if k != "valid"),
        "per_type": per_type, "five_xx": five_xx, "transport_errors": transport_errors,
        "tracebacks_in_backend_log": tracebacks, "alive_at_end": alive_at_end, "stop": stop,
        "stored_valid": stored_valid, "stored_invalid": stored_invalid,
        "hazard_events": dict(hazard_counts), "alarms": Counter(a["kind"] for a in alarms),
        "checks": checks, "verdict": "PASS" if all(checks.values()) else "FAIL",
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=dict))
    minutes_file.close()
    log(f"checks: {json.dumps(checks)}")
    log(f"TC-019 verdict: {summary['verdict']} - summary in {out / 'summary.json'}")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MediTrace TC-019 fault-injection run")
    parser.add_argument("--minutes", type=float, default=60.0)
    parser.add_argument("--patients", type=int, default=20)
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--seed", type=int, default=19)
    parser.add_argument("--concurrency", type=int, default=20,
                        help="requests in flight at once (20 = one per device, like real devices; 1 = sequential)")
    parser.add_argument("--out", help="output folder (default ~/meditrace-fault/<time>)")
    parser.add_argument("--database-url", help="optional persistent database (default: in-memory)")
    parser.add_argument("--python", default=sys.executable)
    return parser.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run(parse_args()))
