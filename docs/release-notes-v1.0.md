# MediTrace v1.0 — Release notes

| Field | Value |
| --- | --- |
| Document ID | MT-REL-1.0 |
| Release | `v1.0` (Git tag on `main`, GitHub release with the compliance report PDF) |
| Date | 2026-12-13 |
| Safety class | IEC 62304 Class B |
| Prepared by | Barış Bağbekleyen (Project & Standards Lead), close-out PR `docs/release-v1.0` (PLN-24, #36) |
| Standard | IEC 62304:2006+A1:2015 §5.8 (software release), ISO 14971:2019 §8–9 |

> **Educational project.** MediTrace processes **simulated data only**. It is not a medical device, and its thresholds are educational defaults, not clinical advice.

## 1. What is released

MediTrace v1.0 is a secondary central monitor for a general ward. It collects simulated vital signs (heart rate, blood pressure, SpO₂) from paired devices, validates and stores them encrypted, raises smart alarms, pushes them to a web dashboard and logs hazardous events and user actions.

| Configuration item | Version / identification |
| --- | --- |
| Source code, tests, documents | Git tag `v1.0`, repository `Akiren7/SEN0421-meditrace` |
| Backend | Python 3.12, FastAPI; packages pinned in `backend/requirements.txt` |
| Dashboard | React 19 + TypeScript + Vite; packages pinned in `frontend/package-lock.json` |
| Docker images | `postgres:16@sha256:63e83b5a…` (PostgreSQL 16.16), `python:3.12-slim@sha256:5e2bdb1b…` (Python 3.12.16), pinned in `docker-compose.yml` |
| Tool-only SOUP | ReportLab 5.1.3 (+ pillow 13.0.0, charset-normalizer 3.5.3) in `tools/requirements.txt`, CI only |
| SOUP list | `docs/architecture/soup.md` (47 packages checked against the GitHub Advisory Database: 0 advisories affect a pinned version) |
| Requirements | `docs/SRS.md` v2.3 (25 IDs: 18 Must, 5 Should, 1 Optional, 1 reserved) |
| Plan | `docs/SDP.md` v1.3 |
| Risk file | `docs/risk/risk-management-plan.md`, `risk-register.md` v4.1, `risk-management-report.md` v1.1 |
| Traceability | `docs/traceability.md` (generated) and the compliance report PDF (CI artifact `compliance-report`, attached to the GitHub release) |

Components: ARC-001 Device Simulator, ARC-002 Ingestion & Validation, ARC-003 Alarm Engine, ARC-004 Hazard Log, ARC-005 Auth & RBAC, ARC-006 Audit Log, ARC-007 Encrypted Data Layer, ARC-008 Monitoring Dashboard, ARC-009 Compliance Reporter.

## 2. Verification summary

Results of the CI run on `main` d1ba942 (merge of PR #37). The release tag is set only on a `main` commit where all four required jobs (`tests`, `backend-postgres`, `frontend`, `compliance`) are green.

- **Automated tests:** pytest 449 passed / 0 failed (also on PostgreSQL 16), Vitest 55 passed / 0 failed. Backend coverage ≈ 99 % with branch coverage; integrity-level-3 modules (`alarm/*`, `ingestion/*`) gated at ≥ 80 %.
- **Requirements:** **18/18 Must requirements fully verified.** 24 requirements evaluated: OK 21, PARTIAL 1 (REQ-022), FAILING 1 (REQ-023, Should), NO TEST 1 (REQ-017, Optional).
- **Risks:** 13/14 risks have all control requirements fully verified; RISK-005 is partially verified only because of REQ-022.

System and manual test records (`docs/test/results/`):

| TC | Requirement | Result | Key result |
| --- | --- | --- | --- |
| TC-018 | REQ-018 ingestion latency | PASS | 12 000/12 000 readings, p95 135.9 ms (≤ 200 ms), PostgreSQL |
| TC-004 server | REQ-004 alarm deadline | PASS (partial) | 240/240 alarms on the WebSocket ≤ 3 s, max 167 ms |
| TC-004 browser | REQ-004 alarm deadline | PASS | 60/60 HIGH alarms shown ≤ 3 s, max 1 016 ms |
| TC-019 | REQ-019 robustness | PASS | 1 h, 72 000 readings, 10 % faulty: 0 crashes, 0 5xx, every malformed request → 422, every out-of-range reading → `IMPLAUSIBLE_VALUE` |
| TC-020 | REQ-020 encryption overhead | PASS | p95 +13.3 µs (writes), +21.0 µs (reads), limit 20 ms |
| TC-024 | REQ-024 reliability and restart | PASS | 8 h, 576 000 readings, 0 crashes; 4/4 open HIGH alarms unchanged after a restart |
| TC-014 | REQ-014 24 h chart | PASS | exactly the readings of the last 24 h |
| TC-023 | REQ-023 chart ≤ 2 s | **FAIL** | 1 of 5 runs ≤ 2 s (1 839 – 2 334 ms) |

## 3. Residual risk

14 risks. Before control 2 unacceptable and 12 ALARP; after control **13 acceptable, 1 ALARP (RISK-002, accepted with justification), 0 unacceptable**. The overall residual risk is acceptable for the intended use as a secondary monitor (risk management report v1.1, §3 and §7).

## 4. Known residual anomalies and limitations (IEC 62304 §5.8.2, §5.8.3)

Each item was evaluated by the team; none of them can lead to a missed alarm in the product configuration.

| # | Item | Effect | Why acceptable for v1.0 / what next |
| - | ---- | ------ | ----------------------------------- |
| 1 | **REQ-023 not met (TC-023 FAIL):** the 24 h chart opens in 1.8–2.3 s on a laptop instead of ≤ 2 s | Slower patient detail screen; values are correct (TC-014) | Should requirement; not alarm-related. Fix after the release: server-side downsampling or an aggregate endpoint (new feature, not allowed after the freeze) |
| 2 | **REQ-022 partially verified:** acknowledgement in ≤ 2 clicks is covered by component tests (3 Vitest tests) and the R3 end-to-end check on the real backend (2 clicks); the TC-022 walkthrough with 5 Nurse-role users was **not run** before the release (team decision, 13.12.2026: five participants who do not know the dashboard were not available in time) | No usability evidence with independent users | Should requirement; the click count itself is verified. Walkthrough with 5 users (ideally clinical) for a later version |
| 3 | **REQ-017 trend alert (Optional) not implemented** | No trend alerts | Optional; descoped |
| 4 | **In-memory development mode** shares one SQLite connection between threads: HTTP 500, false 422 and a crash under parallel requests (TC-018 record) | Development mode only | The product configuration (PostgreSQL, `docker compose`) is not affected; never use the in-memory mode for measurements or demos with parallel load (`backend/README.md`) |
| 5 | **Malformed requests leave no record:** invalid JSON, missing field or wrong type gets 422 and is neither stored nor logged; only out-of-range readings and unpaired devices create hazard events | A faulty device is not visible in the hazard log | A device that sends only malformed data raises the data-loss alarm after 10 s (REQ-003) |
| 6 | **Duplicate timestamps** are accepted and stored again (no SRS rule) | A duplicated violating reading counts twice in the 5-reading window; the chart can show a value twice | No path to a missed alarm (risk register §3.8, open point 14); rule for a later version |
| 7 | **JWT in the WebSocket URL** (`?token=`) | A leaked token could be reused for up to 8 h | Masked in all uvicorn logs (RISK-014, RCM-014). **Deployment rule:** any reverse proxy or access log in front of the API must mask query strings. One-time WebSocket tickets are a recommended future change (ADR-002 §5a) |
| 8 | **No test that a device reading creates no audit entry** (TC-011 gap) | Not verified that device readings stay out of the audit log | Behaviour by design (ADR-002 §4, SRS REQ-011); test for a later version |
| 9 | **Audit volume of the ward refresh (RSK-35):** `GET /patients` every 5 s is audited per call (≈ 720 entries per hour per dashboard) | Large audit log | Requirement met as written; auditing list reads once per session is a candidate change |
| 10 | **Measurement deviations:** latencies measured from the client (upper bound); client and server on one machine; browser and laptop runs on file SQLite with other Python/Node versions; TC-020 on a laptop instead of the CI runner; TC-024 memory column invalid on Windows | Measurement conditions differ from the SRS text | Every deviation is stated in its record; all of them make the results worse, not better, except the TC-024 memory column, which is not part of the criterion |
| 11 | Debian packages inside the Docker images were not scanned | Unknown OS-level advisories | Only the pinned Python/JS packages were checked |
| 12 | The simulator's artefact jump (+45 bpm) is below the RCM-002b limit | Simulator runs do not exercise RCM-002b | The control is verified by unit tests and TC-019 |
| 13 | The audit hash anchor is a manual step | Entries after the newest anchor are protected by the triggers and the chain only | Procedure in ADR-002 §4; no automatic daily job in v1 |

## 5. Installation and start

Requirements: Docker Desktop (or Docker Engine with Compose), Node 22, Python 3.12.

```powershell
Copy-Item .env.example .env      # then replace every dummy value; never commit .env
docker compose up -d             # PostgreSQL 16 + API on http://localhost:8000
```

Second terminal (dashboard on http://localhost:5173):

```powershell
cd frontend; npm ci; npm run dev
```

Third terminal, from the repository root (simulated devices):

```powershell
python simulator/simulator.py --patients 5 --password <DEMO_PASSWORD>
```

Demo users (only with `DEMO_USERS=1`): `admin`, `doctor`, `nurse`, `auditor`, all with `DEMO_PASSWORD`. A one-command Windows demo (file database, dummy keys) is `tools/demo/run_demo.ps1`; the demo video follows `docs/demo/demo-script.md`.

## 6. Audit hash anchor

The newest audit entry hash is written down outside the database, so that a later rewrite of the chain is detected (ADR-002 §4):

```powershell
docker compose exec api python -m app.audit.verify                       # prints <id>:<entry_hash>
docker compose exec api python -m app.audit.verify --anchor <id>:<entry_hash>
```

v1.0 has no persistent installation, so no anchor is part of this release document. The anchor is taken at every installation with the commands above and written down outside the database (operations note or ticket); for a later release it is copied into its release notes.

## 7. Release checklist (IEC 62304 §5.8)

| §5.8 activity | Done | Evidence |
| --- | --- | --- |
| 5.8.1 Software verification complete | Yes | §2; CI on `main` |
| 5.8.2 Known residual anomalies documented | Yes | §4 |
| 5.8.3 Known residual anomalies evaluated | Yes | §4 "Why acceptable"; risk management report v1.1 |
| 5.8.4 Released version documented | Yes | §1, tag `v1.0` |
| 5.8.5 How the release was created | Yes | Merge commit on protected `main`, required checks green, tag `v1.0`, GitHub release with the PDF from CI |
| 5.8.6 Activities and tasks complete | Yes | SDP v1.3 §2.3 |
| 5.8.7 Archive | Yes | Git repository and tag; submission folder `SDS-02_MediTrace_Final_Submission` |
| 5.8.8 Reliable delivery | Yes | GitHub release (tag and source archive) |
