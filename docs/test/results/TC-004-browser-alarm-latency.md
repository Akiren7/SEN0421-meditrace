---
tc: TC-004
req: [REQ-004]
level: system
result: PASS
date: 2026-12-12
commit: 03893c2
executed_by: Mert Eser
---

# TC-004 (browser side) — HIGH alarm shown on the dashboard ≤ 3 s at 20 patients × 1 reading/s (REQ-004)

Complements Bahadır's server-side record [`TC-004-server-alarm-latency.md`](TC-004-server-alarm-latency.md) (PLN-17). That record measures the time until the alarm message arrives on `WS /ws/alarms`. This record measures the time until the alarm is **visible in the browser DOM**.

## Environment
- **Laptop:** Monster Abra A5 V20.3, Intel Core i7-13700H (14 cores / 20 threads), 15.7 GB RAM, Windows 11 Pro 10.0.26300.
- **Same machine for everything:** backend, database, simulator, measurement script and browser all ran on this laptop. The task allows this.
- **Browser:** Microsoft Edge 158.0.4370.61, driven by Playwright (`playwright-core` 1.66.0), headed, 1366×768, logged in as `nurse`, on the ward overview.
- **Dashboard:** production build served by `npx vite preview --port 4173` (proxy `/api` and the alarm WebSocket to port 8000). Node 26.13.1.
- **Backend:** `uvicorn app.main:app --port 8000` without `--reload`, Python 3.15.2, **file SQLite** with the dummy keys of `.env.example` (Docker not available, so no PostgreSQL).
- **Code under test:** `main` 03893c2.

## Procedure
1. Start the backend as above.
2. Run the simulator: `python simulator/simulator.py --patients 20 --scenario normal --password dev-demo --seed 42`. Measured ingest rate: 20.0 readings/s.
3. Build and serve the dashboard: `npm run build` and `npx vite preview --port 4173`.
4. Run `node tools/demo/tc004_browser.mjs --alarms 60 --gap 3 --out docs/test/results/TC-004-browser-alarm-latency.csv`. The script does the following:
   - logs in as `nurse` in Edge and waits 3 s on the ward overview;
   - installs a `MutationObserver` that records `Date.now()` the first time an alarm ID appears in the HIGH banner (`[data-banner-alarm-id]`);
   - sends 60 critical readings (SpO₂ 84, REQ-015 critical limit), one every 3 s, round-robin over `SIM-DEV-001…020`, with `timestamp` = send time rounded **down** to the whole second;
   - after each alarm has been seen, acknowledges it through `POST /alarms/{id}/ack`, so the banner stays short;
   - matches the server alarm to the sent reading by patient and reading timestamp (the engine copies the reading timestamp into `alarm.timestamp`);
   - computes latency = time first shown in the DOM − `alarm.timestamp`. An alarm not shown within 10 s counts as late.

## Acceptance criterion
SRS v2.1, REQ-004: "≥ 99 % of alarms on the dashboard ≤ 3 s after validation, at 20 patients × 1 reading/s".

## Results
Raw data:
- [`TC-004-browser-alarm-latency.csv`](TC-004-browser-alarm-latency.csv): one row per critical reading;
- [`TC-004-browser-alarm-latency-summary.json`](TC-004-browser-alarm-latency-summary.json).

| Measure | Value |
| ------- | ----- |
| Run (UTC) | 2026-12-12 17:10:07 – 17:13:09 |
| Critical readings sent (HTTP 201) | 60 (60) |
| HIGH alarms raised / shown in the banner | 60 / 60 |
| Shown ≤ 3 s | **60 of 60 (100 %)** |
| Latency p50 / p95 / p99 / max | 601 / 993 / 1 016 / 1 016 ms |
| Latency min | 52 ms |

Percentiles use the nearest-rank method.

## Verdict
**PASS.** All 60 alarms (100 % ≥ 99 %) appeared in the dashboard ≤ 3 s after the alarm timestamp, with a maximum of 1 016 ms under the 20 × 1 Hz load.

## Deviations / problems
- **Upper bound:** the reading timestamp is rounded down to the whole second before sending, and validation happens after the send. The measured time can therefore be up to ≈ 1 s **longer** than "validation complete → shown". This is why p50 is ≈ 600 ms. The error makes the result worse, not better.
- **Sample size:** 60 alarms, so "≥ 99 %" here means "no alarm late". Bahadır's server-side run uses ≥ 200 alarms.
- **Same machine** for server, simulator and browser, so they compete for CPU (conservative).
- **SQLite file instead of PostgreSQL** (Docker not installed). Python 3.15 / Node 26 instead of 3.12 / 22.
- During the run a HIGH data-loss alarm for the TC-023 test patient `SIM-P900` was active (no more readings after its seeding). It was in the banner before the measurement started and is not counted.
- **Browser clock = server clock:** the same laptop, so there is no clock offset between the two.
