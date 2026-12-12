"""TC-024 / REQ-024: 8-hour soak test with restart check (PLN-18).

The script starts the backend itself (``uvicorn``, no ``--reload``), so it can
measure the backend process and restart it at the end without manual steps:

1. **Soak** for ``--hours`` (default 8): 20 simulated patients x 1 reading/s,
   a critical episode (SpO2 82 %) every ``--critical-every`` minutes so HIGH
   alarms exist, a simulated nurse acknowledging HIGH alarms that are older
   than 5 minutes, and one WebSocket client (Nurse) that reconnects when the
   connection drops. Every minute one row is written to ``samples.csv``:
   backend RSS and CPU, open alarms, readings sent, HTTP errors, WebSocket
   messages and reconnects, crashes, loop lateness (laptop sleep shows up here).
2. **Restart:** at least three HIGH alarms are left open (ACTIVE and
   ACKNOWLEDGED), the backend is stopped (Ctrl+Break on Windows, SIGINT
   elsewhere = Ctrl+C) and started again on the same database. The script then
   checks with ``GET /alarms`` that every open alarm is back with the same ID,
   state and ``acknowledged_by``, that no alarm is raised twice, and that data
   loss is detected again (one patient stays silent after the restart).

Everything is written to the output folder (default ``~/meditrace-soak/<time>``,
outside the repository): ``samples.csv``, ``events.log``, ``summary.json``,
``backend.log`` and ``env.json`` (throwaway keys of this run - never commit it).

Usage (repository root, Python 3.12 venv with ``backend/requirements.txt``)::

    python tools/perf/soak_test.py                 # 8 h, then restart check
    python tools/perf/soak_test.py --minutes 4     # dry run (4 min + restart)

Only the standard library plus ``httpx`` and ``websockets`` (both pinned in
``backend/requirements.txt``). Simulated data only.
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import platform
import random
import secrets
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[2]
NORMAL_BASE = {"hr": 76, "sys_bp": 122, "dia_bp": 78, "spo2": 97}
ACK_AFTER_S = 300  # the simulated nurse acknowledges HIGH alarms older than 5 min
EPISODE_S = 30  # length of a critical episode
FINAL_PHASE_S = 180  # last 3 min: set up the open alarms for the restart check
SILENT_PATIENT = 20  # this patient sends nothing after the restart (data-loss check)


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso(ts: datetime) -> str:
    return ts.isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Process metrics without extra packages (psutil is used if it is installed)
# ---------------------------------------------------------------------------


class ProcessMeter:
    """RSS (MB) and CPU (% of one core since the last sample) of one process."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self._last_cpu: float | None = None
        self._last_wall: float | None = None
        try:
            import psutil  # type: ignore[import-not-found]

            self._ps = psutil.Process(pid)
        except Exception:  # noqa: BLE001 - optional dependency
            self._ps = None

    def sample(self) -> tuple[float | None, float | None]:
        rss, cpu_s = self._read()
        now = time.monotonic()
        cpu_pct = None
        if cpu_s is not None and self._last_cpu is not None and self._last_wall is not None:
            wall = now - self._last_wall
            if wall > 0:
                cpu_pct = round(100.0 * (cpu_s - self._last_cpu) / wall, 1)
        self._last_cpu, self._last_wall = cpu_s, now
        return (round(rss / 1_048_576, 1) if rss is not None else None), cpu_pct

    def _read(self) -> tuple[int | None, float | None]:
        try:
            if self._ps is not None:
                times = self._ps.cpu_times()
                return self._ps.memory_info().rss, times.user + times.system
            if sys.platform.startswith("linux"):
                return self._read_linux()
            if sys.platform == "win32":
                return self._read_windows()
        except Exception:  # noqa: BLE001 - a missing metric must never stop the soak
            pass
        return None, None

    def _read_linux(self) -> tuple[int | None, float | None]:
        rss = None
        for line in Path(f"/proc/{self.pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                rss = int(line.split()[1]) * 1024
        fields = Path(f"/proc/{self.pid}/stat").read_text().rsplit(")", 1)[1].split()
        ticks = os.sysconf("SC_CLK_TCK")
        return rss, (int(fields[11]) + int(fields[12])) / ticks

    def _read_windows(self) -> tuple[int | None, float | None]:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        handle = kernel32.OpenProcess(0x1000 | 0x0010, False, self.pid)
        if not handle:
            return None, None
        try:
            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            kernel32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
            ok = kernel32.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
            rss = counters.WorkingSetSize if ok else None
            created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
            kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.c_void_p] * 4
            cpu = None
            if kernel32.GetProcessTimes(
                handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)
            ):
                def seconds(ft: wintypes.FILETIME) -> float:
                    return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7

                cpu = seconds(kernel) + seconds(user)
            return rss, cpu
        finally:
            kernel32.CloseHandle(handle)


# ---------------------------------------------------------------------------
# Backend process
# ---------------------------------------------------------------------------


class Backend:
    """Starts / stops ``uvicorn app.main:app`` on one database with fixed keys."""

    def __init__(self, out: Path, port: int, env: dict[str, str], python: str, log) -> None:  # noqa: ANN001
        self.out, self.port, self.env, self.python, self.log = out, port, env, python, log
        self.proc: subprocess.Popen | None = None
        self._logfile = None

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self, timeout: float = 90) -> float:
        """Start the backend and wait for ``/health``; return the start-up time in seconds."""
        self._logfile = open(self.out / "backend.log", "ab")  # noqa: SIM115 - kept open while running
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        cmd = [self.python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
               "--port", str(self.port), "--no-access-log"]
        started = time.monotonic()
        self.proc = subprocess.Popen(
            cmd, cwd=REPO / "backend", env={**os.environ, **self.env},
            stdout=self._logfile, stderr=subprocess.STDOUT, creationflags=flags,
        )
        self.log(f"backend started: pid {self.proc.pid}, port {self.port}")
        while time.monotonic() - started < timeout:
            if self.proc.poll() is not None:
                raise RuntimeError(f"backend exited during start-up (code {self.proc.returncode}), see backend.log")
            try:
                if httpx.get(self.url + "/health", timeout=2).status_code == 200:
                    return time.monotonic() - started
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
        raise RuntimeError("backend did not answer /health in time, see backend.log")

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self, timeout: float = 30) -> dict:
        """Graceful stop like Ctrl+C (Ctrl+Break on Windows); hard kill only after ``timeout``."""
        assert self.proc is not None
        method = "CTRL_BREAK_EVENT" if sys.platform == "win32" else "SIGINT"
        started = time.monotonic()
        self.proc.send_signal(signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGINT)
        try:
            code = self.proc.wait(timeout=timeout)
            graceful = True
        except subprocess.TimeoutExpired:
            self.proc.kill()
            code = self.proc.wait()
            graceful = False
        if self._logfile:
            self._logfile.close()
        return {"method": method, "graceful": graceful, "exit_code": code,
                "stop_seconds": round(time.monotonic() - started, 2)}


# ---------------------------------------------------------------------------
# API client (tokens are refreshed; the token lifetime is 8 h = the soak length)
# ---------------------------------------------------------------------------


class Api:
    def __init__(self, base_url: str, password: str) -> None:
        self.base_url = base_url
        self.password = password
        self.http = httpx.Client(base_url=base_url, timeout=10)
        self._tokens: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def token(self, user: str, max_age_s: float = 3600) -> str:
        with self._lock:
            cached = self._tokens.get(user)
            if cached and time.monotonic() - cached[1] < max_age_s:
                return cached[0]
            response = self.http.post("/auth/login", json={"username": user, "password": self.password})
            response.raise_for_status()
            token = response.json()["access_token"]
            self._tokens[user] = (token, time.monotonic())
            return token

    def forget_tokens(self) -> None:
        with self._lock:
            self._tokens.clear()

    def headers(self, user: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token(user)}"}

    def open_alarms(self) -> list[dict]:
        alarms = []
        for state in ("ACTIVE", "ACKNOWLEDGED"):
            response = self.http.get("/alarms", params={"state": state, "limit": 1000}, headers=self.headers("nurse"))
            response.raise_for_status()
            alarms.extend(response.json())
        return alarms


# ---------------------------------------------------------------------------
# WebSocket client in a thread
# ---------------------------------------------------------------------------


@dataclass
class WsStats:
    messages: int = 0
    connects: int = 0
    reconnects: int = 0
    last_error: str = ""
    lock: threading.Lock = field(default_factory=threading.Lock)


def websocket_worker(api: Api, port: int, stats: WsStats, stop: threading.Event) -> None:
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.client import connect

    while not stop.is_set():
        try:
            url = f"ws://127.0.0.1:{port}/ws/alarms?token={api.token('nurse')}"
            with connect(url, open_timeout=10, close_timeout=2) as ws:
                with stats.lock:
                    if stats.connects:
                        stats.reconnects += 1
                    stats.connects += 1
                while not stop.is_set():
                    try:
                        ws.recv(timeout=1.0)
                    except TimeoutError:
                        continue
                    with stats.lock:
                        stats.messages += 1
        except (ConnectionClosed, OSError, httpx.HTTPError, Exception) as exc:  # noqa: BLE001
            with stats.lock:
                stats.last_error = f"{type(exc).__name__}: {exc}"[:200]
            stop.wait(1.0)


# ---------------------------------------------------------------------------
# Soak
# ---------------------------------------------------------------------------


def reading(device: str, rng: random.Random, critical: bool) -> dict:
    values = {
        "hr": NORMAL_BASE["hr"] + rng.randint(-3, 3),
        "sys_bp": NORMAL_BASE["sys_bp"] + rng.randint(-4, 4),
        "dia_bp": NORMAL_BASE["dia_bp"] + rng.randint(-3, 3),
        "spo2": 82 if critical else NORMAL_BASE["spo2"] + rng.randint(-1, 1),
    }
    return {"device_id": device, "timestamp": iso(utc_now()), **values}


def keep_awake(log) -> None:  # noqa: ANN001
    """Ask Windows not to sleep while the soak runs (closing the lid can still sleep)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        es_continuous, es_system_required = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | es_system_required)
        log("Windows: system sleep is blocked while the soak runs (do not close the lid)")
    except Exception as exc:  # noqa: BLE001
        log(f"WARNING could not block system sleep: {exc}")


def make_env(out: Path, args: argparse.Namespace) -> dict[str, str]:
    db = Path(args.db) if args.db else out / "soak.db"
    env = {
        "DATABASE_URL": args.database_url or f"sqlite:///{db.resolve().as_posix()}",
        "DATA_KEY": base64.b64encode(os.urandom(32)).decode(),
        "INDEX_KEY": base64.b64encode(os.urandom(32)).decode(),
        "JWT_SECRET": secrets.token_urlsafe(48),
        "DEMO_USERS": "1",
        "DEMO_PASSWORD": secrets.token_urlsafe(16),
    }
    (out / "env.json").write_text(json.dumps(env, indent=2))  # throwaway keys of this run
    return env


def environment_info(args: argparse.Namespace, env: dict[str, str]) -> dict:
    info = {
        "os": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "cpu_count": os.cpu_count(),
        "python": sys.version.split()[0],
        "database": "PostgreSQL (DATABASE_URL)" if args.database_url else "SQLite file",
        "patients": args.patients,
    }
    try:
        info["commit"] = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        info["commit"] = "unknown"
    return info


def run(args: argparse.Namespace) -> int:  # noqa: C901, PLR0912, PLR0915 - one linear test procedure
    out = Path(args.out) if args.out else Path.home() / "meditrace-soak" / utc_now().strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    events = open(out / "events.log", "a", encoding="utf-8")  # noqa: SIM115

    def log(message: str) -> None:
        line = f"{iso(utc_now())} {message}"
        print(line, flush=True)
        events.write(line + "\n")
        events.flush()

    duration_s = args.minutes * 60 if args.minutes else args.hours * 3600
    keep_awake(log)
    env = make_env(out, args)
    summary: dict = {"tc": "TC-024", "req": "REQ-024", "out": str(out),
                     "planned_duration_s": duration_s, "environment": environment_info(args, env),
                     "crashes": [], "time_gaps": []}
    log(f"output folder: {out}")
    log(f"planned soak duration: {duration_s / 3600:.2f} h, {args.patients} patients x 1 Hz")

    backend = Backend(out, args.port, env, args.python, log)
    summary["startup_s"] = round(backend.start(), 2)
    api = Api(backend.url, env["DEMO_PASSWORD"])
    devices = [f"SOAK-D{i:02d}" for i in range(1, args.patients + 1)]
    patients = [f"SOAK-P{i:02d}" for i in range(1, args.patients + 1)]
    for device, patient in zip(devices, patients, strict=True):
        response = api.http.post("/devices/pair", headers=api.headers("admin"),
                                 json={"device_id": device, "patient_id": patient, "patient_name": f"Soak {patient}"})
        if response.status_code not in (200, 201):
            raise RuntimeError(f"pairing {device} failed: {response.status_code} {response.text}")
    log(f"paired {len(devices)} devices")

    ws_stats, ws_stop = WsStats(), threading.Event()
    ws_thread = threading.Thread(target=websocket_worker, args=(api, args.port, ws_stats, ws_stop), daemon=True)
    ws_thread.start()

    csv_file = open(out / "samples.csv", "w", newline="", encoding="utf-8")  # noqa: SIM115
    writer = csv.writer(csv_file)
    writer.writerow(["utc_time", "elapsed_min", "alive", "rss_mb", "cpu_percent", "readings_sent",
                     "readings_ok", "http_errors_total", "http_errors_last_min", "open_active",
                     "open_acknowledged", "open_high", "acks_total", "ws_messages", "ws_reconnects",
                     "crashes", "max_loop_lag_s"])
    meter = ProcessMeter(backend.proc.pid)
    meter.sample()
    rng = random.Random(args.seed)
    sent = ok = errors = errors_at_last_sample = acks = 0
    episode: dict[int, float] = {}  # patient index -> episode end (monotonic)
    next_episode_idx = 0
    start = time.monotonic()
    next_tick = start
    next_sample = start + args.sample_every
    next_episode = start + args.critical_every * 60
    max_lag = 0.0
    soak_end = start + duration_s
    final_phase_at = soak_end - min(FINAL_PHASE_S, duration_s / 2)
    final_setup_done = False
    final_critical: set[int] = set()

    def sample_row() -> None:
        nonlocal errors_at_last_sample, max_lag, acks
        alive = backend.alive()
        rss, cpu = meter.sample() if alive else (None, None)
        active = acked = high = None
        try:
            alarms = api.open_alarms()
            active = sum(a["state"] == "ACTIVE" for a in alarms)
            acked = sum(a["state"] == "ACKNOWLEDGED" for a in alarms)
            high = sum(a["priority"] == "HIGH" for a in alarms)
            if time.monotonic() < final_phase_at:  # simulated nurse, not in the final phase
                for alarm in alarms:
                    raised = datetime.fromisoformat(alarm["timestamp"].replace("Z", "+00:00"))
                    if alarm["state"] == "ACTIVE" and alarm["priority"] == "HIGH" \
                            and (utc_now() - raised).total_seconds() > ACK_AFTER_S:
                        r = api.http.post(f"/alarms/{alarm['id']}/ack", headers=api.headers("nurse"))
                        acks += r.status_code == 200
        except httpx.HTTPError as exc:
            log(f"sample: alarm query failed: {exc}")
        with ws_stats.lock:
            ws_messages, ws_reconnects = ws_stats.messages, ws_stats.reconnects
        writer.writerow([iso(utc_now()), round((time.monotonic() - start) / 60, 2), int(alive), rss, cpu,
                         sent, ok, errors, errors - errors_at_last_sample, active, acked, high, acks,
                         ws_messages, ws_reconnects, len(summary["crashes"]), round(max_lag, 2)])
        csv_file.flush()
        errors_at_last_sample = errors
        max_lag = 0.0

    log("soak running")
    try:
        while time.monotonic() < soak_end:
            now = time.monotonic()
            lag = now - next_tick
            if lag > 30:  # the machine slept or hung: record it, do not hide it
                summary["time_gaps"].append({"at": iso(utc_now()), "gap_s": round(lag, 1)})
                log(f"WARNING time gap of {lag:.0f} s (sleep/hibernate?)")
                next_tick = now
            max_lag = max(max_lag, lag)

            if not backend.alive():
                code = backend.proc.returncode
                summary["crashes"].append({"at": iso(utc_now()), "exit_code": code})
                log(f"CRASH: backend exited with code {code}; restarting to continue the run")
                backend.start()
                meter = ProcessMeter(backend.proc.pid)
                api.forget_tokens()

            if now >= next_episode and now < final_phase_at:
                episode[next_episode_idx % args.patients] = now + EPISODE_S
                log(f"critical episode for {patients[next_episode_idx % args.patients]}")
                next_episode_idx += 1
                next_episode += args.critical_every * 60

            if not final_setup_done and now >= final_phase_at:
                # Open HIGH alarms for the restart check: P01-P03 stay critical until the stop,
                # P04 gets a short episode (latched ACTIVE), P02's alarm is acknowledged later.
                final_critical = {0, 1, 2}
                episode[3] = now + 10
                final_setup_done = True
                log("final phase: SOAK-P01..P03 critical until the stop, SOAK-P04 short episode")

            for i, device in enumerate(devices):
                critical = i in final_critical or episode.get(i, 0) > now
                try:
                    response = api.http.post("/readings", json=reading(device, rng, critical))
                    sent += 1
                    if response.status_code == 201:
                        ok += 1
                    else:
                        errors += 1
                except httpx.HTTPError:
                    sent += 1
                    errors += 1

            if now >= next_sample:
                sample_row()
                next_sample += args.sample_every

            next_tick += 1
            delay = next_tick - time.monotonic()
            if delay > 0:
                time.sleep(delay)
    except KeyboardInterrupt:
        summary["aborted_at"] = iso(utc_now())
        log("ABORTED with Ctrl+C - recording the real duration")

    summary["soak_duration_s"] = round(time.monotonic() - start, 1)
    sample_row()
    summary.update({"readings_sent": sent, "readings_ok": ok, "http_errors": errors, "acks": acks})
    with ws_stats.lock:
        summary["websocket"] = {"messages": ws_stats.messages, "reconnects_during_soak": ws_stats.reconnects,
                                "last_error": ws_stats.last_error}
    log(f"soak finished after {summary['soak_duration_s'] / 3600:.2f} h: sent {sent}, errors {errors}, "
        f"crashes {len(summary['crashes'])}")

    if "aborted_at" not in summary and not args.no_restart:
        summary["restart"] = restart_check(backend, api, devices, patients, rng, final_critical, log)
    ws_stop.set()
    if backend.alive():
        summary["final_stop"] = backend.stop()
    csv_file.close()
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    log(f"summary written to {out / 'summary.json'}")
    events.close()
    return 0


def restart_check(backend: Backend, api: Api, devices, patients, rng, final_critical, log) -> dict:  # noqa: ANN001
    """Leave >= 3 HIGH alarms open, restart the backend, compare ``GET /alarms``."""
    result: dict = {}
    # Acknowledge the alarm of SOAK-P02 so ACKNOWLEDGED (condition still active) is covered too.
    before = api.open_alarms()
    for alarm in before:
        if alarm["patient_id"] == patients[1] and alarm["state"] == "ACTIVE" and alarm["priority"] == "HIGH":
            api.http.post(f"/alarms/{alarm['id']}/ack", headers=api.headers("nurse"))
    before = api.open_alarms()
    high_open = [a for a in before if a["priority"] == "HIGH"]
    result["open_before"] = len(before)
    result["high_open_before"] = len(high_open)
    log(f"restart: {len(before)} open alarms before the stop ({len(high_open)} HIGH)")
    if len(high_open) < 3:
        log("WARNING fewer than 3 HIGH alarms open before the restart")

    result["stop"] = backend.stop()
    log(f"backend stopped: {result['stop']}")
    restart_started = utc_now()
    result["startup_s"] = round(backend.start(), 2)
    healthy_at = utc_now()
    api.forget_tokens()

    after = api.open_alarms()
    key = lambda a: (a["state"], a["acknowledged_by"], a["priority"], a["kind"], a["patient_id"])  # noqa: E731
    before_map = {a["id"]: key(a) for a in before}
    after_map = {a["id"]: key(a) for a in after}
    lost = sorted(set(before_map) - set(after_map))
    changed = sorted(i for i in before_map if i in after_map and before_map[i] != after_map[i])
    result.update({"open_after": len(after), "lost_ids": lost, "changed_ids": changed,
                   "alarms_before": before, "alarms_after": after})
    log(f"restart: {len(after)} open alarms after the restart, lost {len(lost)}, changed {len(changed)}")

    # Data loss again + no duplicates: everybody sends except the silent patient.
    silent = SILENT_PATIENT - 1 if SILENT_PATIENT <= len(devices) else len(devices) - 1
    high_per_patient_before = {p: sum(1 for a in after if a["patient_id"] == p and a["priority"] == "HIGH")
                               for p in (patients[i] for i in final_critical)}
    detected_at = None
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and detected_at is None:
        tick = time.monotonic()
        for i, device in enumerate(devices):
            if i != silent:
                api.http.post("/readings", json=reading(device, rng, i in final_critical))
        for alarm in api.open_alarms():
            if alarm["patient_id"] == patients[silent] and alarm["kind"] == "DATA_LOSS":
                detected_at = utc_now()
                result["data_loss_alarm"] = alarm
                break
        time.sleep(max(0.0, 1 - (time.monotonic() - tick)))
    if detected_at:
        result["data_loss_after_restart_s"] = round((detected_at - restart_started).total_seconds(), 1)
        alarm_time = datetime.fromisoformat(result["data_loss_alarm"]["timestamp"].replace("Z", "+00:00"))
        result["data_loss_alarm_after_healthy_s"] = round((alarm_time - healthy_at).total_seconds(), 1)
        log(f"restart: DATA_LOSS for {patients[silent]} detected "
            f"{result['data_loss_alarm_after_healthy_s']} s after the backend was healthy again")
    else:
        log("restart: NO data-loss alarm within 30 s")
    final = api.open_alarms()
    high_per_patient_after = {p: sum(1 for a in final if a["patient_id"] == p and a["priority"] == "HIGH")
                              for p in high_per_patient_before}
    result["duplicate_high_alarms"] = {p: high_per_patient_after[p] - high_per_patient_before[p]
                                       for p in high_per_patient_before}
    result["verdict_restart"] = (
        "PASS" if not lost and not changed and detected_at and result["high_open_before"] >= 3
        and not any(result["duplicate_high_alarms"].values()) else "FAIL"
    )
    log(f"restart check: {result['verdict_restart']}")
    return result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MediTrace TC-024 soak + restart test")
    parser.add_argument("--hours", type=float, default=8.0, help="soak duration in hours (default 8)")
    parser.add_argument("--minutes", type=float, default=0, help="soak duration in minutes (dry runs)")
    parser.add_argument("--patients", type=int, default=20)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--critical-every", type=float, default=10.0, help="minutes between critical episodes")
    parser.add_argument("--sample-every", type=float, default=60.0, help="seconds between samples")
    parser.add_argument("--seed", type=int, default=24)
    parser.add_argument("--out", help="output folder (default ~/meditrace-soak/<time>)")
    parser.add_argument("--db", help="SQLite file (default <out>/soak.db)")
    parser.add_argument("--database-url", help="e.g. PostgreSQL from docker compose instead of SQLite")
    parser.add_argument("--python", default=sys.executable, help="Python that runs uvicorn")
    parser.add_argument("--no-restart", action="store_true", help="skip the restart check")
    args = parser.parse_args(argv)
    if args.patients < 4:
        parser.error("--patients must be at least 4 (restart check uses 4 patients)")
    return args


if __name__ == "__main__":
    sys.exit(run(parse_args()))
