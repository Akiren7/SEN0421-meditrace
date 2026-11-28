# MediTrace — Dashboard screens (ARC-008; PLN-06 Sprint 2, PLN-12 Sprint 3)

The screenshots below are from the **live mode** end-to-end run of 28.11.2026 on the **real backend** (test plan
§8.2): `main` 442590b with Bahadır's auth/audit (PR #15) and Ege's alarm service (PR #24) + simulator (`deterioration`
scenario, 5 patients) + dashboard dev server. All data is simulated. Viewport 1360 × 860, Chromium.

The **mock mode** (`npm run dev:mock`, used by the tests) shows the same screens with the simulated ward of Sprint 2
(beds 1–8, every status present) and a demo role switch on the login screen instead of real authentication.

Common elements on every clinical screen (Doctor, Nurse):
- **Header:** navigation for the role, **live alarm connection state** (WebSocket), backend `/health` badge (re-checked
  every 10 s), user and role, sign out.
- **Mode strip:** green "LIVE — data from the MediTrace backend" or yellow "SIMULATED DATA — mock mode".
- **Connection-lost banner** (amber, RISK-003): appears when the alarm WebSocket has not been connected for more than
  5 s: "Live alarms not connected — rely on bedside monitors". The client reconnects with back-off (1, 2, 4, 8, 15 s).
- **HIGH-alarm banner** (red, REQ-005/022/025): one row per active HIGH alarm with its own *Acknowledge* button
  (2 clicks from any screen), "ESCALATED" mark after 60 s unacknowledged (real backend: 1 Hz check, faster repeating sound), mute-for-demo toggle.
- **401 anywhere** (expired or invalid token, also WebSocket close 4401) → back to the login screen with a message.

---

## 1. Login — `screens/01-login.png`

![Login](screens/01-login.png)

- Live mode: username + password → `POST /auth/login`; the role comes from the token response (no role switch).
- Clear messages for **401** ("Invalid username or password."), **423** ("Account locked: … 15 minutes …") and an
  unreachable backend. The screenshot shows the 401 message after a wrong password.
- The token is kept in `sessionStorage` (cleared when the tab is closed) and sent as `Authorization: Bearer`.
- After sign-in: Doctor/Nurse → ward overview, Admin → devices, Auditor → logs.

## 2. Ward overview — `screens/02-patient-list.png`

![Ward overview](screens/02-patient-list.png)

Serves: REQ-002, REQ-003, REQ-015 (display), REQ-004/005 (live alarms), REQ-022.

- `GET /patients` every 5 s: one card per patient with the newest HR, BP, SpO₂ (amber = non-critical, red = critical
  value), status label, **time since last reading (ticks every second; corrected by the server clock from the HTTP
  `Date` header)**, number of active alarms.
- Status: Alarm = critical value, 5-reading streak, or an ACTIVE HIGH/MEDIUM alarm from the server (live mode sees only
  the newest reading, so the server's smart validation is authoritative) · Warning · Data loss (≥ 10 s) · Normal.
- Alarms arrive over the WebSocket without reload; here three HIGH SpO₂ alarms of the deterioration scenario.

## 3. Patient detail — `screens/03-patient-detail.png`

![Patient detail](screens/03-patient-detail.png)

Serves: REQ-014, REQ-023, REQ-006, REQ-007.

- **Lazy-loaded route** (`React.lazy`): the chart library is only loaded when a detail screen is opened (initial bundle
  300 kB instead of ~650 kB).
- Latest values (coloured with the patient's thresholds), the patient's alarms, the thresholds table, and the 24-h charts
  (HR, blood pressure, SpO₂) from `GET /patients/{id}/readings?limit=86400`, refreshed with the newest 20 readings every
  5 s, windowed to [now − 24 h, now] and min/max-downsampled to ≤ 1 000 points per vital. The axis shows seconds when
  less than 2 h of data exist (short demo runs).
- The footer shows the measured time from opening the screen to the rendered charts (REQ-023 evidence).

## 4. Alarm screen — `screens/04-alarms.png`

![Alarm screen](screens/04-alarms.png)

Serves: REQ-005, REQ-007, REQ-022, REQ-025.

- Active alarms HIGH → MEDIUM → LOW (oldest first inside a priority), from the WebSocket snapshot + events.
- *Acknowledge* → "Acknowledge as Nurse?" → *Confirm* sends `POST /alarms/{id}/ack`; the acknowledged list shows the
  **server's** user and time. A **409** (a colleague acknowledged first) is shown as blue information, not as an error,
  and the list is refreshed. There is no dismiss button.
- Escalated HIGH alarms carry the yellow **ESCALATED** mark.

## 5. Thresholds (Doctor) — `screens/05-thresholds-doctor.png`

![Thresholds](screens/05-thresholds-doctor.png)

Serves: REQ-006 (RISK-004).

- Doctor and Nurse see the patient's thresholds ("Normal range" and "Critical — immediate HIGH when …"); only the Doctor
  sees *Edit thresholds*. The form sends `PUT /patients/{id}/thresholds`; inconsistent values (low ≥ high, critical
  inside the non-critical range, non-integers) are rejected in the browser before sending; server answers **403** and
  **422** are shown as messages.
- In the screenshot the SpO₂ low limit was changed to 90 (saved, audited); the other values are the D-01 defaults
  returned by the server (HR critical < 41, systolic 91–180) — dashboard and server use the same values.

## 6. Logs (Auditor) — `screens/06-logs-auditor.png`

![Logs](screens/06-logs-auditor.png)

Serves: REQ-011, REQ-012.

- Auditor: audit log from `GET /audit` (filter by actor / action, non-OK rows highlighted) and hazard log from
  `GET /hazards`. Doctor sees only the hazard log. The screenshot shows the whole run: pairing by the simulator (Admin),
  the failed login, the 5-second `patients.list` reads, `alarm.ack`, `thresholds.update`.

## 7. Connection lost — `screens/07-connection-lost.png`

![Connection lost](screens/07-connection-lost.png)

Serves: RISK-003 (risk control of the dashboard), REQ-004.

- The backend was stopped while the Nurse was signed in: after 5.3 s the amber banner appears, the header shows "Live
  alarms: disconnected" and the patient list shows the failed refresh. The last known alarms stay visible.

## Admin screen (not shown)

Admin: pairing form (`POST /devices/pair`, REQ-013) and the role matrix; no access to vitals.
