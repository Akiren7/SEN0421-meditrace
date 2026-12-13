---
tc: TC-023
req: [REQ-023]
level: system
result: FAIL
date: 2026-12-12
commit: 03893c2
executed_by: Mert Eser
---

# TC-023 — 24-h chart on a standard laptop (REQ-023)

## Environment
- **Machine:** Monster Abra A5 V20.3 laptop (Mert's own, used for daily work); Intel Core i7-13700H (14 cores / 20 threads), 15.7 GB RAM; Windows 11 Pro 10.0.26300; power plan "Balanced", on battery/AC not controlled.
- **Browser:** Microsoft Edge 158.0.4370.61 (Chromium), driven by Playwright (`playwright-core` 1.66.0), headed window 1366×768.
- **Dashboard:** production build (`npm run build`, then `npx vite preview --port 4173`), proxy `/api` → backend. Node 26.13.1.
- **Backend:** same laptop, `uvicorn app.main:app --port 8000` without `--reload`, Python 3.15.2. Database: **file SQLite** with the dummy keys of `.env.example` (`DATABASE_URL=sqlite:///…/perf.db`). Docker is not installed on this laptop, so PostgreSQL was not used.
- **Code under test:** `main` 03893c2 (the branch adds only tests, tools and documents; the dashboard code is unchanged).

## Procedure
1. Seed 24 h of readings for one synthetic patient through the API: `python tools/demo/seed_24h.py --password dev-demo` → `SIM-P900` ("Chart Test Patient"), one valid reading per second, 87 000 readings from 2026-12-11T16:46:50Z to 2026-12-12T16:56:49Z, 0 errors (730.7 s).
2. `node tools/demo/tc023_chart.mjs --seed tc023-seed.json --runs 5 --out docs/test/results/TC-023-chart-laptop.json`.
   Each run uses a **fresh browser context (cold cache)**: log in as `nurse`, wait for the ward overview, click the patient card, wait until the chart statistics show "screen rendered … ms".
3. The time is the dashboard's own Performance API measure `meditrace:patient-detail-rendered` (`frontend/src/lib/perf.ts`). It starts with a mark in the click handler and ends one animation frame after the charts are committed. It includes the `GET /patients/SIM-P900/readings?limit=86400` download (86 400 decrypted readings), downsampling and rendering of the three charts.

## Acceptance criterion
SRS v2.1, REQ-023: "24-h chart rendered ≤ 2 s on a standard laptop". Test plan: all 5 runs ≤ 2 000 ms.

## Results
Raw data: [`TC-023-chart-laptop.json`](TC-023-chart-laptop.json).

| Run | Clicked at (UTC) | Rendered (Performance measure) | Click → statistics visible (wall clock, Playwright) | ≤ 2 000 ms |
| --- | ---------------- | ------------------------------ | --------------------------------------------------- | ---------- |
| 1 | 17:09:10.835 | **1 839 ms** | 1 901 ms | yes |
| 2 | 17:09:14.402 | **2 209 ms** | 2 357 ms | no |
| 3 | 17:09:18.317 | **2 070 ms** | 2 351 ms | no |
| 4 | 17:09:22.205 | **2 003 ms** | 2 530 ms | no |
| 5 | 17:09:27.150 | **2 334 ms** | 2 382 ms | no |

Min 1 839 ms, max 2 334 ms, median 2 070 ms. 1 of 5 runs met the 2-s target.
A dry run before the seeding had finished (≈ 38 000 readings, not part of the result) rendered in 1 417 ms. The time grows with the number of readings transferred.

## Verdict
**FAIL.** Only 1 of 5 cold-cache runs was ≤ 2 000 ms (max 2 334 ms). The criterion requires all runs to pass.

## Deviations / problems
- **Backend, database and browser all ran on the same laptop.** No simulator and no seeding were running during the 5 runs. A clinical setup would have the server on another machine.
- **SQLite file instead of PostgreSQL** (Docker not available). Reading and decrypting 86 400 rows is part of the measured time, so the database can change the result.
- **Cold cache in every run** (new context, lazy `PatientDetailPage` chunk loaded again). This is the conservative case. Warm-cache runs were not measured because of time.
- Python 3.15 / Node 26 instead of 3.12 / 22 (A7).
- Probable cause (not yet profiled): the full 24-h list (≈ 86 400 JSON objects, several MB) is downloaded and parsed before downsampling to 1 000 points per vital. Possible fixes for after v1.0: server-side downsampling or a time-window/aggregate endpoint. **Features are frozen (A4)**, so this goes to the release notes as a known limitation, and REQ-023 stays not verified.
