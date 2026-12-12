"""TC-023 / TC-014: seed 24 h of 1-Hz readings for one simulated patient through the API.

Pairs ``SIM-DEV-900`` with ``SIM-P900`` ("Chart Test Patient", synthetic) and sends one valid
reading per second with ``POST /readings`` for ``--seconds`` seconds ending just before the start
time (default 86 400 + 600: the extra 10 min lie *outside* the 24-h window by the time the chart is
opened, so the dashboard's window filter is exercised, not only the API limit).

Writes ``--out`` (JSON): first/last timestamp and the list-free summary needed to compute the
expected number of readings in [now - 24 h, now] at any later moment.

Usage (backend running, demo users enabled):
    python tools/demo/seed_24h.py --url http://localhost:8000 --password dev-demo
"""
from __future__ import annotations

import argparse
import json
import math
import time
from datetime import UTC, datetime, timedelta

import httpx

PATIENT = "SIM-P900"
DEVICE = "SIM-DEV-900"


def vitals(i: int) -> dict[str, int]:
    """Deterministic normal values with a slow daily wave (no alarm thresholds crossed)."""
    phase = 2 * math.pi * i / 86_400
    return {
        "hr": round(75 + 8 * math.sin(phase) + (i % 7) - 3),
        "sys_bp": round(122 + 6 * math.sin(phase + 1)),
        "dia_bp": round(78 + 4 * math.sin(phase + 2)),
        "spo2": 96 + (i % 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", required=True)
    parser.add_argument("--seconds", type=int, default=86_400 + 600)
    parser.add_argument("--out", default="tc023-seed.json")
    args = parser.parse_args()

    end = datetime.now(UTC).replace(microsecond=0) - timedelta(seconds=1)
    first = end - timedelta(seconds=args.seconds - 1)
    with httpx.Client(base_url=args.url, timeout=30) as client:
        token = client.post("/auth/login", json={"username": args.username, "password": args.password})
        token.raise_for_status()
        headers = {"Authorization": f"Bearer {token.json()['access_token']}"}
        pair = client.post(
            "/devices/pair",
            json={"device_id": DEVICE, "patient_id": PATIENT, "patient_name": "Chart Test Patient"},
            headers=headers,
        )
        print("pair:", pair.status_code, pair.text[:120])
        started = time.perf_counter()
        errors = 0
        for i in range(args.seconds):
            ts = first + timedelta(seconds=i)
            body = {"device_id": DEVICE, "timestamp": ts.isoformat().replace("+00:00", "Z"), **vitals(i)}
            response = client.post("/readings", json=body)
            if response.status_code != 201:
                errors += 1
            if i % 10_000 == 0:
                print(f"{i:>6} sent, {time.perf_counter() - started:7.1f} s, errors {errors}", flush=True)
        took = time.perf_counter() - started

    summary = {
        "patient_id": PATIENT,
        "device_id": DEVICE,
        "readings_sent": args.seconds,
        "errors": errors,
        "first_timestamp": first.isoformat(),
        "last_timestamp": end.isoformat(),
        "interval_s": 1,
        "seed_duration_s": round(took, 1),
    }
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
