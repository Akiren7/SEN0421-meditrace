---
tc: TC-014
req: [REQ-014]
level: system
result: PASS
date: 2026-12-12
commit: 03893c2
executed_by: Mert Eser
---

# TC-014 (system part) — 24-h chart shows exactly the readings of the window (REQ-014)

## Environment
Same as [TC-023](TC-023-chart-laptop.md):
- Monster Abra A5 V20.3, i7-13700H, 15.7 GB RAM, Windows 11 Pro 10.0.26300;
- Edge 158 via Playwright `playwright-core` 1.66.0;
- production build with `vite preview`;
- backend on the same laptop (Python 3.15.2, file SQLite with the dummy keys of `.env.example`);
- code `main` 03893c2.

## Procedure
1. `python tools/demo/seed_24h.py --password dev-demo`: 87 000 valid 1-Hz readings for `SIM-P900` from 2026-12-11T16:46:50Z to 2026-12-12T16:56:49Z. This is 24 h + 10 min, so the oldest readings are **outside** the 24-h window when the chart is opened.
2. In each of the 5 runs of `tools/demo/tc023_chart.mjs`, the patient detail screen loads `GET /patients/SIM-P900/readings?limit=86400` (the newest 86 400 readings). Some of them are older than 24 h, so the dashboard's window filter has to drop them.
3. The number of readings the chart uses is read from the screen ("N valid readings in the last 24 h", `data-testid="chart-stats"`). The script computes the number of seeded readings with a timestamp in [now − 24 h, now] for `now` = click time and `now` = time the statistics appeared. The two values differ by the 1–2 s the screen needs.

## Acceptance criterion
SRS v2.1, REQ-014: the 24-h chart shows exactly the readings of the last 24 h (no reading older than 24 h, none missing).

## Results
Raw data: [`TC-023-chart-laptop.json`](TC-023-chart-laptop.json) (fields `in_window_shown`, `expected_in_window_min/max`, `window_ok`).

| Run | Readings received from the API | Shown as "in the last 24 h" | Expected (click … render) | Older readings dropped | OK |
| --- | ------------------------------ | --------------------------- | ------------------------- | ---------------------- | -- |
| 1 | 86 400 | 85 658 | 85 657 … 85 659 | 742 | yes |
| 2 | 86 400 | 85 654 | 85 653 … 85 655 | 746 | yes |
| 3 | 86 400 | 85 651 | 85 649 … 85 651 | 749 | yes |
| 4 | 86 400 | 85 646 | 85 645 … 85 647 | 754 | yes |
| 5 | 86 400 | 85 642 | 85 640 … 85 642 | 758 | yes |

In every run, the shown count is inside the expected range. The range is ±1–2 readings because the window moves by one reading per second while the screen loads. In each run the chart was drawn with 1 000 plotted points per vital (min/max downsampling).

## Verdict
**PASS.** In all 5 runs the chart used exactly the readings inside [now − 24 h, now]. The 742–758 readings older than 24 h that the API returned were excluded.

## Deviations / problems
- **Exact boundary moment:** the dashboard's `now` is not exported. The check therefore accepts the range between click time and render time (1–2 readings wide). It does not prove which single reading at the boundary second was included. The unit tests in `frontend/src/lib/chart.test.ts` (TC-014 partial) check the window with a fixed `now`.
- **Invalid readings:** the seeded data has no invalid readings. Excluding invalid readings is covered by the unit tests, not by this run.
- **Shown vs. plotted:** the check covers the readings the chart uses. Whether the downsampled 1 000 points keep every min/max is covered by `downsample.test.ts`.
- SQLite file instead of PostgreSQL, and Python 3.15 / Node 26 (see TC-023).
