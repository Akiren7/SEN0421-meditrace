# MediTrace demo video — runbook (PLN-19)

**Recorded by:** Mert Eser · **Code:** merged `main` (same code as `v1.0`) · **Length:** 4–6 min · **Format:** 1080p MP4
**Tools:** Windows 11 Snipping Tool screen recorder or OBS Studio; captions/title cards in Clipchamp.
**Data:** synthetic only (`Simulated Patient 001…`). No real names, keys or passwords on screen; the demo password `dev-demo` is a local dummy.
**Delivery:** MP4 to Barış for the cloud folder by 22:30. **Never commit the video to git.**

## Before recording (≈ 10 min)

1. `git checkout main && git pull`; check that the latest CI run on `main` is green (needed for scene 11).
2. Close other apps and notifications (Focus / "Do not disturb"), set the screen to 1920×1080 at 100 % scaling, and set the volume so the alarm sound can be heard.
3. Backend dependencies (`.venv`) and `frontend/node_modules` are installed (`npm ci`).
4. Edge/Chrome: one window, zoom 100 %, bookmarks bar hidden, tabs: `http://localhost:5173` and the GitHub repository (Actions + latest run artifacts).
5. Practise scenes 4–7 once without recording; the timings depend on the simulator.

## Start

```powershell
powershell -ExecutionPolicy Bypass -File tools/demo/run_demo.ps1
```

This opens three windows: backend (port 8000, file database with the dummy keys of `.env.example`), dashboard (port 5173) and simulator (8 patients, `normal`). The demo uses a file database, not the in-memory mode, because scene 7 restarts the backend and the alarms must survive it.

## Scenes

| # | Time | What to show | How | REQ / RISK | Caption (if there is no narration) |
| - | ---- | ------------ | --- | ---------- | --------------------------------- |
| 1 | 0:00–0:10 | Title card | Clipchamp: "MediTrace – IEC 62304 Class B vital-sign monitoring – SDS-02", then the team: Barış Bağbekleyen, Ege Arıcan, Bahadır Duran, Mert Eser · SEN0421 · İKÜ · Fall 2026 | — | — |
| 2 | 0:10–0:30 | The system starts | Show the three windows for a few seconds: uvicorn "Application startup complete", Vite "Local: http://localhost:5173", simulator pairing 8 devices | ARC-001, 002, 008 | "Backend, dashboard and device simulator (synthetic data)" |
| 3 | 0:30–0:55 | Ward overview, live | Log in as `nurse`. Show the 8 cards updating each second (the age of the last reading ticks). | REQ-001, REQ-014 | "Nurse: ward overview updates every second" |
| 4 | 0:55–2:00 | Deterioration → MEDIUM → HIGH | In the simulator window press Ctrl+C, then run `python simulator/simulator.py --patients 8 --scenario deterioration --password dev-demo`. SpO₂ starts falling after 10 s (0.12 points/s): after ≈ 1 min the cards show MEDIUM (5 consecutive readings < 92 %); after ≈ 2 min SpO₂ < 85 % → immediate HIGH, red banner and sound. Cut the waiting time in the editor. | REQ-015, REQ-005 | "MEDIUM after 5 consecutive violating readings · critical value → immediate HIGH" |
| 5 | 2:00–3:15 | Acknowledge in 2 clicks; escalation | From the ward screen: banner → **Acknowledge** → **Confirm** for one HIGH alarm (show "acknowledged by nurse"). Leave another HIGH alarm unacknowledged for 60 s → **ESCALATED** mark, faster sound. You can cut the waiting time in the editor (show a clock). | REQ-007, REQ-022, REQ-025 | "2 clicks from any screen · unacknowledged HIGH escalates after 60 s" |
| 6 | 3:15–3:45 | Data loss | Ctrl+C the simulator, run `python simulator/simulator.py --patients 8 --scenario disconnect --disconnect-after 15 --password dev-demo`. ≈ 25 s later patient 001 shows a HIGH data-loss alarm (10 s without data). | REQ-003 | "No data for 10 s → HIGH data-loss alarm" |
| 7 | 3:45–4:20 | Backend down → warning → back | Ctrl+C in the backend window. After ≈ 5 s the amber "Live alarms not connected" banner appears. Restart it (↑ + Enter). The dashboard reconnects and the active alarms come back. | RCM-013, REQ-004, REQ-024 | "Connection lost → warning after 5 s · after the restart the active alarms are back" |
| 8 | 4:20–4:50 | Roles: thresholds | Log out, log in as `doctor`, open a patient → **Thresholds** → change one limit → save. Log out, log in as `nurse` and open the same patient: no edit button. | REQ-006, REQ-009 | "Only a Doctor can change thresholds" |
| 9 | 4:50–5:15 | Audit and hazard log | Log in as `auditor`. Audit log: logins, acknowledgements, the threshold change (no vital values in the log). Hazard log: data loss, implausible values. | REQ-011, REQ-012 | "Append-only audit log · hazard log" |
| 10 | 5:15–5:30 | Lockout | Log out. Enter a wrong password for `auditor` 5 times → "account locked". | REQ-008 | "5 failed logins → account locked" |
| 11 | 5:30–5:50 | CI and compliance | GitHub → Actions → latest run on `main`: all jobs green. Open the generated traceability matrix / compliance PDF artifact. | REQ-016 | "CI: tests, PostgreSQL, frontend, traceability matrix and compliance report" |
| 12 | 5:50–6:00 | End card | "github.com/Akiren7/SEN0421-meditrace · v1.0 · Simulated data only" | — | — |

## After recording

- Trim, add captions and title cards in Clipchamp; export at **1080p MP4**; check the sound of the HIGH alarm is audible.
- Give the file to Barış (Drive); write the length, the tool used and any recording problems in `docs/reports/report4-notes/mert.md`.
- Stop the three windows (Ctrl+C); the demo database is `%TEMP%\meditrace-demo.db` (delete it or keep it with `-Keep`).

## Fallbacks

| Problem | What to do |
| ------- | ---------- |
| Port 8000 or 5173 in use | Close the old windows; `Get-NetTCPConnection -LocalPort 8000` shows the owning process. |
| No HIGH alarm after 2 min in scene 4 | Check the simulator window for HTTP errors; restart it with the same command. |
| Escalation wait too long for the video | Record the full 60 s and cut it in the editor, showing the clock before and after. |
| Auditor locked before scene 9 | Restart with `run_demo.ps1` (fresh database, lockout cleared). |
| GitHub CI not green on `main` | Record scene 11 on the latest green run and say so in the caption. |
