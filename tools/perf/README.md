# Performance tools (`tools/perf/`, Sprint 4)

System-level measurements that cannot run as unit tests. Their results are recorded as evidence files in `docs/test/results/` (format: task file A5), which the Compliance Reporter reads. **None of these tools runs in CI.** `tests/test_perf_harness.py` checks their helpers (statistics, message parsing, planning, output files).

| Tool | Owner | Test case | Requirement |
| --- | --- | --- | --- |
| `load_test.py` | Bahadır (PLN-17) | TC-018 ingestion latency, TC-004 server-side alarm latency | REQ-018, REQ-004 |
| `crypto_benchmark.py` | Bahadır (PLN-17) | TC-020 encryption overhead | REQ-020 |
| `soak_test.py`, `fault_injection.py` | Ege (PLN-18) | TC-024, TC-019 | REQ-024, REQ-019 |

All tools use synthetic data only (the simulator's `SIM-P…` patients) and the packages of `backend/requirements.txt` (`httpx`, `websockets`); no extra installation.

## `load_test.py` — TC-018 and TC-004 (server side)

### How to run

1. Start the backend **without** `--reload` (the reloader watches files and adds CPU load):

   ```powershell
   # PostgreSQL (verdict run): dummy values of .env.example are enough
   docker compose up -d
   # or in-memory development mode (see "Known limitations" first)
   cd backend; $env:DEMO_PASSWORD="dev-demo"; uvicorn app.main:app --port 8000
   ```

2. Run the harness from the repository root (10 min):

   ```powershell
   python tools/perf/load_test.py --url http://localhost:8000 --patients 20 --rate 1 --duration 600 `
       --alarms 240 --password <DEMO_PASSWORD> --label postgres --database "PostgreSQL 16 (docker compose)"
   ```

   `--password` defaults to the environment variable `DEMO_PASSWORD`. Short smoke test: `--patients 5 --duration 40 --alarms 10`.

3. Output in `docs/test/results/` (`--out-dir` to change):
   - `TC-018-readings-<label>.csv` — one row per `POST /readings`: send time, patient, critical flag, HTTP status, round trip (ms), schedule lag (ms);
   - `TC-004-server-alarms-<label>.csv` — one row per critical reading: reading timestamp, HTTP status, alarm ID and timestamp from the server, WebSocket latency (ms), acknowledgement status and time;
   - `TC-018-TC-004-summary-<label>.json` — counts, p50/p95/p99/max, share ≤ 3 s, errors, machine and commit.

### What is measured

- **Load:** `--patients` devices × `--rate` readings/s with the simulator's `normal` profile (`simulator/simulator.py`, same IDs and values). Sending is **open loop**: every request starts on its own schedule, even if the previous one has not finished, so a slow server cannot reduce the offered load (no "coordinated omission"). The schedule lag of every request is recorded to show that the client kept up.
- **TC-018 (REQ-018):** HTTP round trip of every `POST /readings`, measured in the client. It contains the server time "receipt → hand-over to Alarm Engine and storage" plus the local network and client overhead, so it is an **upper bound** of the REQ-018 time. Pass: p95 ≤ 200 ms and no request failed.
- **TC-004 server side (REQ-004):** `--alarms` readings carry a critical SpO₂ (default 84 — the REQ-015 critical limit; the drop from the normal profile is ≤ 15 points, so no RCM-002b artefact alarm is mixed in). They are spread evenly over the patients after a 10 s warm-up and before a 15 s cool-down. The clock starts **before** the request is sent (`t_sent`) and stops when the matching `alarm` message arrives on `WS /ws/alarms` as the nurse (match: patient + reading timestamp, which the engine copies into the alarm). This includes request transfer and validation, so it is an upper bound of "validation complete → WebSocket message received". Pass: ≥ 99 % of alarms ≤ 3 s and ≥ 200 alarms; an alarm that never arrives counts as late.
- Each HIGH alarm is acknowledged at once with `POST /alarms/{id}/ack` (nurse); the device's next reading is normal, so the patient can raise a new episode. Acknowledgement status and time are recorded but are not part of a criterion (REQ-022 is Mert's TC-022).
- Percentiles use the **nearest-rank** method (a measured value, never lower than an interpolated one).

### Known limitations

- **Client and server on the same machine.** The harness competes with the server for CPU; for Docker on Windows the requests also cross the WSL 2 VM boundary. Both make the numbers worse, not better.
- **The WebSocket receipt is the dashboard's network layer, not the screen.** The time until the alarm is *shown* in the browser is Mert's TC-004 browser record (`TC-004-browser-alarm-latency.md`, Playwright).
- **In-memory development mode is not usable under concurrent load.** It shares one SQLite connection between all threads (`StaticPool`, `backend/app/db.py`); parallel requests corrupt each other's transactions (HTTP 500, false "device not paired" 422). Found with this harness on 12.12.2026; see the TC-018 record and `docs/reports/report4-notes/bahadir.md`. The sequential simulator rarely triggers it. Use PostgreSQL for load tests.
- The harness pairs `SIM-DEV-001…` with `SIM-P001…`; on a database where these IDs are paired differently pairing fails with 409 — use a fresh database (`docker compose down -v`).

## `crypto_benchmark.py` — TC-020

```powershell
python tools/perf/crypto_benchmark.py --ops 10000
```

Measures (each op with `perf_counter_ns`, 200 warm-up ops discarded):

1. `FieldCipher.encrypt_json` / `decrypt_json` of one reading's vital-sign blob with its associated data;
2. `Repository.add_reading` + `commit` (single-reading write) with the real cipher and with `PlaintextCipher` (same interface, no encryption — exists only in this script);
3. `Repository.list_readings(patient, 1)` (single-reading read: query + decryption) with both.

Encrypted and plaintext operations alternate op by op on two separate in-memory SQLite databases, so warm-up and background load hit both sides equally. Pass (REQ-020): p95(encrypted) − p95(plaintext) ≤ 20 ms for writes and for reads. Output: `TC-020-encryption-benchmark.json` and `.csv` (every timing in µs).

Limitation: SRS REQ-020 says "on the CI runner"; the recorded run is on a laptop (the tool is the same, a CI job was not added in the feature freeze).
