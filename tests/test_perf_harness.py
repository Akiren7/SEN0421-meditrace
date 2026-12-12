"""Unit tests of the performance tools in ``tools/perf/`` (PLN-17).

These tests check the tools (statistics, message parsing, planning, output
files), not a requirement, so they carry no ``TC-xxx / REQ-xxx`` tag. The load
harness itself needs a running backend and never runs in CI; the evidence it
produces is in ``docs/test/results/`` (TC-018, TC-004 server side, TC-020).
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "perf"))

import crypto_benchmark  # noqa: E402
import load_test as lt  # noqa: E402


@pytest.mark.parametrize(
    ("values", "q", "expected"),
    [
        ([5.0], 95, 5.0),
        ([1.0, 2.0, 3.0, 4.0], 50, 2.0),
        ([float(v) for v in range(1, 101)], 95, 95.0),
        ([float(v) for v in range(1, 101)], 99, 99.0),
        ([float(v) for v in range(100, 0, -1)], 100, 100.0),  # input order does not matter
        ([3.0, 1.0, 2.0], 0, 1.0),
        ([float(v) for v in range(1, 21)], 95, 19.0),  # nearest rank: ceil(0.95 * 20) = 19
    ],
)
def test_percentile_is_nearest_rank(values, q, expected):
    assert lt.percentile(values, q) == expected


def test_percentile_of_nothing_and_invalid_q():
    assert lt.percentile([], 95) is None
    with pytest.raises(ValueError):
        lt.percentile([1.0], 101)


def test_summarize_rounds_and_handles_empty_input():
    summary = lt.summarize([1.0, 2.0, 3.0, 4.0, 100.123])
    assert summary == {"count": 5, "mean": 22.02, "p50": 3.0, "p95": 100.12, "p99": 100.12, "max": 100.12}
    assert lt.summarize([]) == {"count": 0, "mean": None, "p50": None, "p95": None, "p99": None, "max": None}


def test_share_within_counts_missing_alarms_as_late():
    assert lt.share_within([0.5, 2.9, 3.0, 3.1, None], 3.0, 5) == pytest.approx(0.6)
    assert lt.share_within([], 3.0, 0) is None


def test_timestamps_round_trip_with_milliseconds():
    sent = datetime(2026, 12, 12, 15, 30, 1, 123456, tzinfo=UTC)
    text = lt.format_timestamp(sent)
    assert text == "2026-12-12T15:30:01.123Z"
    # the server echoes the reading timestamp with microseconds: same instant
    assert lt.parse_timestamp("2026-12-12T15:30:01.123000Z") == lt.parse_timestamp(text)
    assert lt.parse_timestamp("2026-12-12T18:30:01.123+03:00") == lt.parse_timestamp(text)
    with pytest.raises(ValueError):
        lt.parse_timestamp("2026-12-12T15:30:01")


def _alarm(**changes):
    alarm = {
        "id": "a-1", "patient_id": "SIM-P001", "kind": "THRESHOLD", "priority": "HIGH",
        "vital": "spo2", "value": 84, "timestamp": "2026-12-12T15:30:01.123000Z", "state": "ACTIVE",
        "acknowledged_by": None, "acknowledged_at": None, "risk_id": "RISK-009",
        "escalated": False, "escalated_at": None,
    }
    alarm.update(changes)
    return {"type": "alarm", "alarm": alarm}


def test_parse_alarm_message_accepts_a_new_critical_alarm():
    seen = lt.parse_alarm_message(_alarm())
    assert seen == lt.AlarmSeen(
        alarm_id="a-1", patient_id="SIM-P001",
        timestamp=datetime(2026, 12, 12, 15, 30, 1, 123000, tzinfo=UTC),
        raw_timestamp="2026-12-12T15:30:01.123000Z",
    )


@pytest.mark.parametrize(
    "message",
    [
        {"type": "snapshot", "alarms": []},
        _alarm(state="ACKNOWLEDGED"),
        _alarm(state="RESOLVED"),
        _alarm(priority="MEDIUM"),
        _alarm(kind="DATA_LOSS", vital=None),
        _alarm(kind="ARTEFACT_SUSPECTED", priority="LOW"),
        _alarm(vital="hr"),
        _alarm(escalated=True),
        _alarm(timestamp="not a time"),
        {"type": "alarm", "alarm": "broken"},
        {"type": "alarm", "alarm": {"kind": "THRESHOLD", "priority": "HIGH", "state": "ACTIVE", "vital": "spo2"}},
        [],
    ],
)
def test_parse_alarm_message_ignores_everything_else(message):
    assert lt.parse_alarm_message(message) is None


def test_plan_spreads_critical_readings_over_patients():
    plan = lt.plan_critical_readings(patients=20, duration=600, rate=1, alarms=240)
    assert len(plan) == 240
    per_patient = {p: sorted(t for q, t in plan if q == p) for p in range(20)}
    assert all(len(ticks) == 12 for ticks in per_patient.values())
    gaps = [b - a for ticks in per_patient.values() for a, b in zip(ticks, ticks[1:], strict=False)]
    assert min(gaps) >= lt.MIN_EPISODE_TICKS
    ticks = [t for _, t in plan]
    assert min(ticks) >= lt.WARMUP_S and max(ticks) <= 600 - lt.COOLDOWN_S


def test_plan_rejects_impossible_runs():
    assert lt.plan_critical_readings(patients=5, duration=40, rate=1, alarms=0) == set()
    with pytest.raises(ValueError, match="longer than warmup"):
        lt.plan_critical_readings(patients=5, duration=20, rate=1, alarms=10)
    with pytest.raises(ValueError, match="too many"):
        lt.plan_critical_readings(patients=2, duration=60, rate=1, alarms=100)
    with pytest.raises(ValueError):
        lt.plan_critical_readings(patients=0, duration=600, rate=1, alarms=10)


def test_ws_url_keeps_host_and_quotes_the_token():
    assert lt.ws_url("http://localhost:8000", "a.b+c") == "ws://localhost:8000/ws/alarms?token=a.b%2Bc"
    assert lt.ws_url("https://example.test/", "t") == "wss://example.test/ws/alarms?token=t"
    with pytest.raises(ValueError):
        lt.ws_url("localhost:8000", "t")


def _args(**changes):
    values = {"label": "unit", "database": "test", "url": "http://localhost:8000", "patients": 2,
              "rate": 1.0, "duration": 10.0, "alarms": 2, "critical_spo2": 84, "warmup": 1.0, "cooldown": 1.0}
    values.update(changes)
    return SimpleNamespace(**values)


def _fake_run(latencies):
    run = lt.Run(url="http://localhost:8000")
    run.readings = [lt.ReadingSample(t_s=float(i), patient_id="SIM-P001", critical=False, status="201",
                                     rtt_ms=10.0 + i, lag_ms=0.5) for i in range(20)]
    run.readings.append(lt.ReadingSample(t_s=20.0, patient_id="SIM-P002", critical=True, status="500",
                                         rtt_ms=300.0, lag_ms=1.0))
    for i, latency in enumerate(latencies):
        probe = lt.AlarmProbe(t_s=float(i), patient_id="SIM-P002", reading_timestamp=f"t{i}", t_sent=100.0)
        if latency is not None:
            probe.t_ws, probe.alarm_id, probe.ack_status, probe.ack_ms = 100.0 + latency, f"a{i}", "200", 4.0
        run.probes[("SIM-P002", datetime(2026, 12, 12, 0, 0, i, tzinfo=UTC))] = probe
    run.error("POST /readings SIM-P002: HTTP 500")
    return run


def test_summary_reports_errors_and_missing_alarms_as_failures():
    run = _fake_run([0.010, 0.020, None])
    now = datetime(2026, 12, 12, tzinfo=UTC)
    summary = lt.build_summary(_args(), run, now, now)
    readings, alarms = summary["readings"], summary["alarms"]
    assert readings["sent"] == 21 and readings["status_counts"] == {"201": 20, "500": 1}
    assert readings["rtt_ms_201"]["count"] == 20
    assert readings["pass"] is False  # a 500 is never a pass, whatever the p95
    assert (alarms["injected"], alarms["received"], alarms["missing"]) == (3, 2, 1)
    assert alarms["share_within_3s"] == pytest.approx(0.6667, abs=1e-4)
    assert alarms["pass"] is False
    assert alarms["ack_status_counts"] == {"200": 2, "none": 1}
    assert summary["errors"] == ["POST /readings SIM-P002: HTTP 500"]


def test_write_results_creates_small_csv_and_json_files(tmp_path):
    run = _fake_run([0.010, 0.020])
    now = datetime(2026, 12, 12, tzinfo=UTC)
    summary = lt.build_summary(_args(), run, now, now)
    paths = lt.write_results(tmp_path, "unit", summary, run)
    assert [p.name for p in paths] == [
        "TC-018-readings-unit.csv", "TC-004-server-alarms-unit.csv", "TC-018-TC-004-summary-unit.json",
    ]
    with paths[0].open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 21 and rows[-1]["status"] == "500" and rows[-1]["critical"] == "1"
    with paths[1].open(encoding="utf-8") as handle:
        alarms = list(csv.DictReader(handle))
    assert [a["ws_latency_ms"] for a in alarms] == ["10.00", "20.00"]
    assert json.loads(paths[2].read_text(encoding="utf-8"))["alarms"]["received"] == 2
    assert lt.write_results(tmp_path, "only", summary) == [tmp_path / "TC-018-TC-004-summary-only.json"]


def test_parse_args_needs_a_password(monkeypatch):
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    with pytest.raises(SystemExit):
        lt.parse_args([])
    args = lt.parse_args(["--password", "x", "--label", "postgres"])
    assert (args.patients, args.rate, args.duration, args.alarms) == (20, 1.0, 600.0, 240)


def test_simulator_profile_is_reused():
    sim = lt.load_simulator()
    state = sim.build_states(1, "normal", seed=42)[0]
    reading = sim.generate_reading(state, "normal", 0)
    assert reading["device_id"] == "SIM-DEV-001"
    assert reading["spo2"] - lt.CRITICAL_SPO2 <= 15  # the critical drop is not an RCM-002b artefact


def test_plaintext_cipher_is_an_identity_baseline():
    cipher = crypto_benchmark.PlaintextCipher()
    assert cipher.encrypt(b"x", b"aad") == b"x"
    assert cipher.decrypt_json(cipher.encrypt_json({"hr": 72})) == {"hr": 72}


def test_crypto_benchmark_runs_and_writes_its_files(tmp_path):
    summary, timings = crypto_benchmark.run(ops=30, url="sqlite://")
    assert all(len(values) == 30 for values in timings.values())
    assert set(summary["p95_difference_ms"]) == {"write", "read"}
    assert isinstance(summary["pass"], bool)
    paths = crypto_benchmark.write_results(tmp_path, summary, timings)
    with paths[1].open(encoding="utf-8") as handle:
        assert len(list(csv.reader(handle))) == 31  # header + 30 ops
