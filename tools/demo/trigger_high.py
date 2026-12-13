"""Raise one HIGH alarm on demand (TC-022 walkthrough, demo): one critical reading for a patient.

Sends ``SpO2 84`` (REQ-015 critical limit) for ``SIM-DEV-<n>`` with the current time. The
simulator's next normal reading ends the episode, so the same patient can raise another HIGH
alarm after it was acknowledged.

    python tools/demo/trigger_high.py 3        # HIGH alarm for SIM-P003 (simulator must run)
"""
from __future__ import annotations

import argparse
from datetime import UTC, datetime

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("patient", type=int, help="patient number n of SIM-P00n")
    parser.add_argument("--url", default="http://localhost:8000")
    args = parser.parse_args()
    device = f"SIM-DEV-{args.patient:03d}"
    now = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    body = {"device_id": device, "timestamp": now, "hr": 80, "sys_bp": 120, "dia_bp": 78, "spo2": 84}
    response = httpx.post(f"{args.url}/readings", json=body, timeout=10)
    print(f"{now} {device} -> HTTP {response.status_code} {response.text}")


if __name__ == "__main__":
    main()
