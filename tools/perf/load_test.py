"""MediTrace load harness (PLN-17): TC-018 ingestion latency and TC-004 server-side alarm latency.

Runs against an already running backend (``uvicorn app.main:app`` **without**
``--reload``, or ``docker compose up``)::

    python tools/perf/load_test.py --url http://localhost:8000 --patients 20 --rate 1 \
        --duration 600 --password <DEMO_PASSWORD> --label postgres

What it does (SRS v2.1 REQ-018, REQ-004; test plan §9):

1. Logs in as ``admin`` and pairs ``--patients`` simulated devices (the IDs and
   the ``normal`` profile of ``simulator/simulator.py``, synthetic data only).
2. Logs in as ``nurse`` and opens ``WS /ws/alarms`` (the dashboard's network
   layer; the browser render time is Mert's TC-004 browser record).
3. Every device sends ``--rate`` readings/s to ``POST /readings`` (device
   endpoint without a user token, D-05). Sending is **open loop**: each
   request is started on schedule even if an earlier one is still running, so
   a slow server cannot lower the offered load (no coordinated omission).
   The HTTP round trip of every request is recorded (TC-018).
4. At planned times one patient's reading carries a critical SpO2
   (``--critical-spo2``, default 84 = REQ-015 critical limit, a drop of at
   most 15 points from the normal profile, so no RCM-002b artefact alarm is
   mixed in). ``--alarms`` of them are spread evenly over the patients.
5. For each critical reading the harness records ``t_sent``, the alarm's
   server ``timestamp`` and the receive time of the matching WebSocket
   ``alarm`` message (TC-004 server side). The alarm is matched by patient and
   reading timestamp (the engine copies the reading timestamp into the
   alarm). Every HIGH alarm is then acknowledged with
   ``POST /alarms/{id}/ack`` as the nurse, and the device's next (normal)
   reading clears the condition, so the patient can raise a new episode.
6. Writes raw data (``.csv``) and a summary (``.json``) to ``--out-dir``.

Latencies are measured with ``time.perf_counter()`` in the client process. The
alarm latency starts *before* the HTTP request is sent, so it includes the
request transfer and the validation: it is an upper bound of the REQ-004 clock
("validation complete" -> WebSocket message received). The HTTP round trip is
likewise an upper bound of the REQ-018 server time (receipt -> hand-over).

This tool never runs in CI; ``tests/test_perf_harness.py`` checks its helpers.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import importlib.util
import json
import math
import os
import platform
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Iterable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = ROOT / "docs" / "test" / "results"

ALARM_DEADLINE_S = 3.0  # REQ-004: >= 99 % of alarms within 3 s
ALARM_REQUIRED_SHARE = 0.99
INGEST_P95_LIMIT_MS = 200.0  # REQ-018: p95 <= 200 ms
CRITICAL_SPO2 = 84  # REQ-015: SpO2 84 is critical (85 is not)
WARMUP_S = 10.0  # no critical readings in the first seconds
COOLDOWN_S = 15.0  # nor in the last seconds (time to receive and acknowledge)
ALARM_WAIT_S = 10.0  # after the last reading: wait this long for missing alarms
MIN_EPISODE_TICKS = 5  # readings between two critical readings of the same patient
HTTP_TIMEOUT_S = 10.0
ERROR_SAMPLES = 20


# ---------------------------------------------------------------------------
# Pure helpers (unit-tested in tests/test_perf_harness.py)
# ---------------------------------------------------------------------------


def percentile(values: Sequence[float], q: float) -> float | None:
    """Nearest-rank percentile (``q`` in 0..100); ``None`` for no values.

    Nearest rank returns a measured value (never an interpolated one) and is
    never lower than the interpolated percentile, so a pass is not flattered.
    """
    if not 0 <= q <= 100:
        raise ValueError("q must be between 0 and 100")
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[rank - 1]


def summarize(values: Sequence[float]) -> dict[str, float | int | None]:
    """Count, mean, p50/p95/p99 and max of ``values`` (milliseconds), rounded to 0.01."""

    def r(value: float | None) -> float | None:
        return None if value is None else round(value, 2)

    return {
        "count": len(values),
        "mean": r(sum(values) / len(values)) if values else None,
        "p50": r(percentile(values, 50)),
        "p95": r(percentile(values, 95)),
        "p99": r(percentile(values, 99)),
        "max": r(max(values)) if values else None,
    }


def share_within(latencies: Iterable[float | None], limit: float, total: int) -> float | None:
    """Share of ``total`` events with a latency <= ``limit``; a missing (``None``) one counts as late."""
    if total <= 0:
        return None
    on_time = sum(1 for value in latencies if value is not None and value <= limit)
    return on_time / total


def parse_timestamp(text: str) -> datetime:
    """Parse an ISO 8601 timestamp of the API (``...Z`` or ``+00:00``) as aware UTC."""
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError(f"timestamp without time zone: {text!r}")
    return value.astimezone(UTC)


def format_timestamp(value: datetime) -> str:
    """Reading timestamp with millisecond precision, as the simulator sends it (``...Z``)."""
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class AlarmSeen:
    """The fields of a WebSocket ``alarm`` message the harness needs."""

    alarm_id: str
    patient_id: str
    timestamp: datetime
    raw_timestamp: str


def parse_alarm_message(message: Any, vital: str = "spo2") -> AlarmSeen | None:
    """Return the alarm of a ``{"type": "alarm"}`` message if it is a new critical alarm.

    Only ``THRESHOLD`` / ``HIGH`` / ``ACTIVE`` alarms of ``vital`` that are not
    escalation updates count; snapshots, acknowledgements, resolutions and
    other alarm kinds give ``None``.
    """
    if not isinstance(message, dict) or message.get("type") != "alarm":
        return None
    alarm = message.get("alarm")
    if not isinstance(alarm, dict):
        return None
    if (
        alarm.get("kind") != "THRESHOLD"
        or alarm.get("priority") != "HIGH"
        or alarm.get("state") != "ACTIVE"
        or alarm.get("vital") != vital
        or alarm.get("escalated")
    ):
        return None
    try:
        return AlarmSeen(
            alarm_id=str(alarm["id"]),
            patient_id=str(alarm["patient_id"]),
            timestamp=parse_timestamp(alarm["timestamp"]),
            raw_timestamp=alarm["timestamp"],
        )
    except (KeyError, TypeError, ValueError):
        return None


def plan_critical_readings(
    *,
    patients: int,
    duration: float,
    rate: float,
    alarms: int,
    warmup: float = WARMUP_S,
    cooldown: float = COOLDOWN_S,
) -> set[tuple[int, int]]:
    """Plan ``alarms`` critical readings as ``(patient_index, tick)`` pairs.

    Evenly spaced between ``warmup`` and ``duration - cooldown``, round robin
    over the patients. Raises ``ValueError`` when the run is too short for a
    patient to return to normal between two critical readings.
    """
    if patients < 1 or rate <= 0 or alarms < 0:
        raise ValueError("patients >= 1, rate > 0 and alarms >= 0 are required")
    if alarms == 0:
        return set()
    window = duration - warmup - cooldown
    if window <= 0:
        raise ValueError(f"duration must be longer than warmup + cooldown ({warmup + cooldown:g} s)")
    interval = window / alarms
    if interval * patients * rate < MIN_EPISODE_TICKS:
        raise ValueError(
            f"{alarms} alarms are too many for {patients} patients in {window:g} s: "
            f"each patient needs >= {MIN_EPISODE_TICKS} readings between two critical readings"
        )
    return {(j % patients, round((warmup + j * interval) * rate)) for j in range(alarms)}


def ws_url(http_url: str, token: str, path: str = "/ws/alarms") -> str:
    """``http://host:port`` -> ``ws://host:port/ws/alarms?token=...`` (``https`` -> ``wss``)."""
    parts = urlsplit(http_url)
    scheme = {"http": "ws", "https": "wss"}.get(parts.scheme)
    if scheme is None:
        raise ValueError(f"URL must start with http:// or https://, got {http_url!r}")
    return urlunsplit((scheme, parts.netloc, path, f"token={quote(token, safe='')}", ""))


# ---------------------------------------------------------------------------
# Run state
# ---------------------------------------------------------------------------


@dataclass
class ReadingSample:
    t_s: float  # send time relative to the start of the run
    patient_id: str
    critical: bool
    status: str  # HTTP status code or exception name
    rtt_ms: float
    lag_ms: float  # how late the request started compared to its schedule


@dataclass
class AlarmProbe:
    t_s: float
    patient_id: str
    reading_timestamp: str
    t_sent: float  # perf_counter before the request was sent
    http_status: str = ""
    http_rtt_ms: float | None = None
    alarm_id: str = ""
    server_timestamp: str = ""
    t_ws: float | None = None
    ack_status: str = ""
    ack_ms: float | None = None

    @property
    def latency_s(self) -> float | None:
        return None if self.t_ws is None else self.t_ws - self.t_sent


@dataclass
class Run:
    url: str
    t0: float = 0.0
    readings: list[ReadingSample] = field(default_factory=list)
    probes: dict[tuple[str, datetime], AlarmProbe] = field(default_factory=dict)
    unmatched_high: int = 0
    ws_reconnects: int = 0
    errors: list[str] = field(default_factory=list)
    acks: set[asyncio.Task] = field(default_factory=set)

    def error(self, text: str) -> None:
        if len(self.errors) < ERROR_SAMPLES:
            self.errors.append(text)

    def pending(self) -> int:
        return sum(1 for probe in self.probes.values() if probe.t_ws is None)


def load_simulator() -> ModuleType:
    """Import ``simulator/simulator.py`` (not a package) to reuse IDs and the normal profile."""
    spec = importlib.util.spec_from_file_location("meditrace_simulator", ROOT / "simulator" / "simulator.py")
    if spec is None or spec.loader is None:  # pragma: no cover - file is part of the repo
        raise RuntimeError("simulator/simulator.py not found")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses with string annotations look the module up
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Network part (needs a running backend)
# ---------------------------------------------------------------------------


async def login(client: Any, username: str, password: str) -> str:
    response = await client.post("/auth/login", json={"username": username, "password": password})
    if response.status_code != 200:
        raise RuntimeError(f"login as {username} failed: HTTP {response.status_code} {response.text}")
    return response.json()["access_token"]


async def send_reading(run: Run, client: Any, body: dict, sample: ReadingSample, probe: AlarmProbe | None) -> None:
    started = time.perf_counter()
    if probe is not None:
        probe.t_sent = started  # the WebSocket message may arrive before the HTTP response
    try:
        response = await client.post("/readings", json=body)
        status = str(response.status_code)
        if response.status_code != 201:
            run.error(f"POST /readings {sample.patient_id}: HTTP {status} {response.text[:200]}")
    except Exception as exc:  # noqa: BLE001 - every failure is counted, the run goes on
        status = type(exc).__name__
        run.error(f"POST /readings {sample.patient_id}: {status} {exc}")
    sample.rtt_ms = (time.perf_counter() - started) * 1000
    sample.status = status
    if probe is not None:
        probe.http_status = status
        probe.http_rtt_ms = sample.rtt_ms


async def device_loop(
    run: Run, client: Any, sim: ModuleType, state: Any, index: int, ticks: int, rate: float,
    critical: set[tuple[int, int]], critical_spo2: int, in_flight: set[asyncio.Task],
) -> None:
    period = 1.0 / rate
    for tick in range(ticks):
        delay = run.t0 + tick * period - time.perf_counter()
        if delay > 0:
            await asyncio.sleep(delay)
        now = time.perf_counter()
        reading = sim.generate_reading(state, "normal", tick)
        is_critical = (index, tick) in critical
        if is_critical:
            reading["spo2"] = critical_spo2
        sent_at = datetime.now(UTC)
        reading["timestamp"] = format_timestamp(sent_at)
        sample = ReadingSample(
            t_s=now - run.t0, patient_id=state.patient_id, critical=is_critical,
            status="", rtt_ms=0.0, lag_ms=(now - (run.t0 + tick * period)) * 1000,
        )
        run.readings.append(sample)
        probe = None
        if is_critical:
            key = (state.patient_id, parse_timestamp(reading["timestamp"]))
            probe = AlarmProbe(t_s=sample.t_s, patient_id=state.patient_id,
                               reading_timestamp=reading["timestamp"], t_sent=now)
            run.probes[key] = probe
        task = asyncio.create_task(send_reading(run, client, reading, sample, probe))
        in_flight.add(task)
        task.add_done_callback(in_flight.discard)


async def acknowledge(run: Run, client: Any, probe: AlarmProbe) -> None:
    started = time.perf_counter()
    try:
        response = await client.post(f"/alarms/{probe.alarm_id}/ack")
        probe.ack_status = str(response.status_code)
        if response.status_code != 200:
            run.error(f"POST /alarms/{probe.alarm_id}/ack: HTTP {probe.ack_status} {response.text[:200]}")
    except Exception as exc:  # noqa: BLE001
        probe.ack_status = type(exc).__name__
        run.error(f"POST /alarms/{probe.alarm_id}/ack: {probe.ack_status} {exc}")
    probe.ack_ms = (time.perf_counter() - started) * 1000


async def alarm_listener(run: Run, nurse: Any, token: str, connected: asyncio.Event, stop: asyncio.Event) -> None:
    """Receive ``WS /ws/alarms`` messages; reconnect (and count it) if the connection drops."""
    from websockets.asyncio.client import connect

    url = ws_url(run.url, token)
    first = True
    while not stop.is_set():
        try:
            async with connect(url, max_size=None, open_timeout=10) as websocket:
                json.loads(await websocket.recv())  # snapshot
                if not first:
                    run.ws_reconnects += 1
                first = False
                connected.set()
                async for raw in websocket:
                    received = time.perf_counter()
                    seen = parse_alarm_message(json.loads(raw))
                    if seen is None:
                        continue
                    probe = run.probes.get((seen.patient_id, seen.timestamp))
                    if probe is None:
                        run.unmatched_high += 1
                        continue
                    if probe.t_ws is not None:
                        continue  # duplicate (snapshot/event overlap is allowed by the contract)
                    probe.t_ws = received
                    probe.alarm_id = seen.alarm_id
                    probe.server_timestamp = seen.raw_timestamp
                    task = asyncio.create_task(acknowledge(run, nurse, probe))
                    run.acks.add(task)
                    task.add_done_callback(run.acks.discard)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            run.error(f"WS /ws/alarms: {type(exc).__name__} {exc}")
            if stop.is_set():
                break
            await asyncio.sleep(1)


async def execute(args: argparse.Namespace) -> tuple[dict[str, Any], Run]:
    import httpx

    sim = load_simulator()
    states = sim.build_states(args.patients, "normal", seed=args.seed)
    ticks = int(args.duration * args.rate)
    critical = plan_critical_readings(
        patients=args.patients, duration=args.duration, rate=args.rate, alarms=args.alarms,
        warmup=args.warmup, cooldown=args.cooldown,
    )
    run = Run(url=args.url.rstrip("/"))
    limits = httpx.Limits(max_connections=200, max_keepalive_connections=100)
    async with (
        httpx.AsyncClient(base_url=run.url, timeout=HTTP_TIMEOUT_S, limits=limits) as devices,
        httpx.AsyncClient(base_url=run.url, timeout=HTTP_TIMEOUT_S) as nurse,
    ):
        health = await devices.get("/health")
        health.raise_for_status()
        admin_token = await login(devices, args.admin_user, args.password)
        admin = {"Authorization": f"Bearer {admin_token}"}
        for state in states:
            response = await devices.post(
                "/devices/pair",
                json={"device_id": state.device_id, "patient_id": state.patient_id,
                      "patient_name": state.patient_name},
                headers=admin,
            )
            if response.status_code not in (200, 201):
                raise RuntimeError(f"pairing {state.device_id} failed: HTTP {response.status_code} {response.text}")
        nurse_token = await login(nurse, args.nurse_user, args.password)
        nurse.headers["Authorization"] = f"Bearer {nurse_token}"

        stop, connected = asyncio.Event(), asyncio.Event()
        listener = asyncio.create_task(alarm_listener(run, nurse, nurse_token, connected, stop))
        await asyncio.wait_for(connected.wait(), timeout=15)

        started_at = datetime.now(UTC)
        print(f"{started_at:%H:%M:%S} sending {ticks * len(states)} readings "
              f"({len(states)} x {args.rate:g}/s for {args.duration:g} s), {len(critical)} critical", flush=True)
        run.t0 = time.perf_counter() + 0.5
        in_flight: set[asyncio.Task] = set()
        progress = asyncio.create_task(report_progress(run, args.duration))
        await asyncio.gather(*(
            device_loop(run, devices, sim, state, index, ticks, args.rate, critical, args.critical_spo2, in_flight)
            for index, state in enumerate(states)
        ))
        if in_flight:
            await asyncio.wait(in_flight)
        deadline = time.perf_counter() + ALARM_WAIT_S
        while run.pending() and time.perf_counter() < deadline:
            await asyncio.sleep(0.2)
        if run.acks:
            await asyncio.wait(run.acks)
        finished_at = datetime.now(UTC)
        progress.cancel()
        stop.set()
        listener.cancel()
        with suppress(asyncio.CancelledError):
            await listener
    return build_summary(args, run, started_at, finished_at), run


async def report_progress(run: Run, duration: float) -> None:
    while True:
        await asyncio.sleep(60)
        elapsed = time.perf_counter() - run.t0
        received = sum(1 for p in run.probes.values() if p.t_ws is not None)
        print(f"  {elapsed:5.0f}/{duration:g} s: {len(run.readings)} readings, "
              f"{received}/{len(run.probes)} alarms received", flush=True)


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


def environment() -> dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    return {
        "commit": commit,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "python": platform.python_version(),
    }


def build_summary(args: argparse.Namespace, run: Run, started_at: datetime, finished_at: datetime) -> dict[str, Any]:
    statuses = Counter(sample.status for sample in run.readings)
    ok_rtts = [s.rtt_ms for s in run.readings if s.status == "201"]
    all_rtts = [s.rtt_ms for s in run.readings]
    send_span = max((s.t_s for s in run.readings), default=0.0)
    probes = list(run.probes.values())
    latencies_ms = [p.latency_s * 1000 for p in probes if p.latency_s is not None]
    share = share_within((p.latency_s for p in probes), ALARM_DEADLINE_S, len(probes))
    ingest_p95 = percentile(all_rtts, 95)
    ack_ms = [p.ack_ms for p in probes if p.ack_ms is not None]
    return {
        "tool": "tools/perf/load_test.py",
        "label": args.label,
        "database": args.database,
        "started_at": started_at.isoformat(timespec="seconds"),
        "finished_at": finished_at.isoformat(timespec="seconds"),
        "config": {
            "url": args.url, "patients": args.patients, "rate_per_patient_hz": args.rate,
            "duration_s": args.duration, "alarms_planned": args.alarms,
            "critical_spo2": args.critical_spo2, "warmup_s": args.warmup, "cooldown_s": args.cooldown,
            "percentile_method": "nearest rank",
        },
        "environment": environment(),
        "readings": {
            "sent": len(run.readings),
            "status_counts": dict(sorted(statuses.items())),
            "offered_rate_per_s": round(len(run.readings) / send_span, 2) if send_span else None,
            "rtt_ms_all": summarize(all_rtts),
            "rtt_ms_201": summarize(ok_rtts),
            "schedule_lag_ms": summarize([s.lag_ms for s in run.readings]),
            "criterion": "REQ-018: p95 <= 200 ms (HTTP round trip of every POST /readings)",
            "pass": ingest_p95 is not None and ingest_p95 <= INGEST_P95_LIMIT_MS
            and statuses.get("201", 0) == len(run.readings),
        },
        "alarms": {
            "injected": len(probes),
            "received": len(latencies_ms),
            "missing": len(probes) - len(latencies_ms),
            "unmatched_high_messages": run.unmatched_high,
            "latency_ms": summarize(latencies_ms),
            "within_3s": sum(1 for v in latencies_ms if v <= ALARM_DEADLINE_S * 1000),
            "share_within_3s": None if share is None else round(share, 4),
            "criterion": "REQ-004 (server side): >= 99 % of alarms received on WS /ws/alarms <= 3 s after t_sent",
            "pass": share is not None and share >= ALARM_REQUIRED_SHARE and len(probes) >= 200,
            "ack_status_counts": dict(sorted(Counter(p.ack_status or "none" for p in probes).items())),
            "ack_ms": summarize(ack_ms),
            "ws_reconnects": run.ws_reconnects,
        },
        "errors": run.errors,
    }


def write_results(out_dir: Path, label: str, run_summary: dict[str, Any], run: Run | None = None) -> list[Path]:
    """Write the summary JSON (and the raw CSV files when ``run`` is given); return the paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    if run is not None:
        readings_path = out_dir / f"TC-018-readings-{label}.csv"
        with readings_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["t_s", "patient", "critical", "status", "rtt_ms", "lag_ms"])
            for s in sorted(run.readings, key=lambda s: s.t_s):
                writer.writerow([f"{s.t_s:.3f}", s.patient_id, int(s.critical), s.status,
                                 f"{s.rtt_ms:.2f}", f"{s.lag_ms:.2f}"])
        alarms_path = out_dir / f"TC-004-server-alarms-{label}.csv"
        with alarms_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["t_s", "patient", "reading_timestamp", "http_status", "http_rtt_ms",
                             "alarm_id", "alarm_timestamp", "ws_latency_ms", "ack_status", "ack_ms"])
            for p in sorted(run.probes.values(), key=lambda p: p.t_s):
                writer.writerow([
                    f"{p.t_s:.3f}", p.patient_id, p.reading_timestamp, p.http_status,
                    "" if p.http_rtt_ms is None else f"{p.http_rtt_ms:.2f}", p.alarm_id, p.server_timestamp,
                    "" if p.latency_s is None else f"{p.latency_s * 1000:.2f}", p.ack_status,
                    "" if p.ack_ms is None else f"{p.ack_ms:.2f}",
                ])
        paths += [readings_path, alarms_path]
    summary_path = out_dir / f"TC-018-TC-004-summary-{label}.json"
    summary_path.write_text(json.dumps(run_summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    paths.append(summary_path)
    return paths


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--patients", type=int, default=20)
    parser.add_argument("--rate", type=float, default=1.0, help="readings per second per patient")
    parser.add_argument("--duration", type=float, default=600.0, help="seconds of sending")
    parser.add_argument("--alarms", type=int, default=240, help="critical readings over the run (>= 200 for TC-004)")
    parser.add_argument("--critical-spo2", type=int, default=CRITICAL_SPO2)
    parser.add_argument("--warmup", type=float, default=WARMUP_S)
    parser.add_argument("--cooldown", type=float, default=COOLDOWN_S)
    parser.add_argument("--admin-user", default="admin")
    parser.add_argument("--nurse-user", default="nurse")
    parser.add_argument("--password", default=os.environ.get("DEMO_PASSWORD", ""),
                        help="demo password (default: $DEMO_PASSWORD)")
    parser.add_argument("--label", default="run", help="file name suffix, e.g. postgres or inmemory")
    parser.add_argument("--database", default="unknown", help="free text for the summary, e.g. 'PostgreSQL 16 (Docker)'")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    if not args.password:
        parser.error("a password is required: --password or DEMO_PASSWORD")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    summary, run = asyncio.run(execute(args))
    paths = write_results(args.out_dir, args.label, summary, run)
    r, a = summary["readings"], summary["alarms"]
    print(f"readings: {r['sent']} sent, status {r['status_counts']}, rtt p95 {r['rtt_ms_all']['p95']} ms "
          f"-> TC-018 {'PASS' if r['pass'] else 'FAIL'}")
    print(f"alarms: {a['received']}/{a['injected']} received, p99 {a['latency_ms']['p99']} ms, "
          f"share <= 3 s {a['share_within_3s']} -> TC-004 (server) {'PASS' if a['pass'] else 'FAIL'}")
    for path in paths:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
