# Frontend — Monitoring Dashboard (ARC-008)

React + TypeScript (Vite) dashboard of MediTrace. Two data modes behind one interface (`src/data/`):

- **live** (default for `npm run dev`): REST API (`src/api/client.ts`, `src/api/endpoints.ts`) and the alarm
  WebSocket (`src/api/ws.ts`) of the backend, through the Vite proxy `/api` → `http://localhost:8000` (`ws: true`).
- **mock** (`npm run dev:mock`, tests): the simulated ward of Sprint 2 (`src/mock/`), no backend needed, demo role switch.

Simulated data only — not for clinical use.

## Run

Node.js 22 LTS. From this folder:

```bash
npm ci                 # exact versions from package-lock.json
npm run dev            # live mode, http://localhost:5173 (backend must run on :8000)
npm run dev:mock       # mock mode, no backend
npm test               # Vitest (watch); CI: npm test -- --run --coverage
npm run build          # type-check (tsc -b) + production build into dist/
npm run lint           # oxlint
```

Live stack (repository root, see `backend/README.md`): `cd backend && uvicorn app.main:app --reload` with
`DEMO_USERS=1` and a `DEMO_PASSWORD` of your choice (never commit it), then `python simulator/simulator.py --patients 5`
with `SIM_PASSWORD` set to the same value. Sign in as `nurse`, `doctor`, `admin` or `auditor`.

## Screens

| Route | Screen | Roles (A6.7) | API (A6.3) | Requirements |
| --- | --- | --- | --- | --- |
| `/login` | Sign-in; 401 / 423 messages | all | `POST /auth/login` | REQ-008 |
| `/patients` | Ward overview, refreshed every 5 s | Doctor, Nurse | `GET /patients`, `WS /ws/alarms` | REQ-002/003/015 (display), REQ-004 |
| `/patients/:id` | Patient detail (lazy route): values, alarms, thresholds, 24-h charts | Doctor, Nurse (edit: Doctor) | `GET /patients/{id}/readings`, `GET/PUT /patients/{id}/thresholds` | REQ-006, REQ-014, REQ-023 |
| `/alarms` | Active (HIGH → LOW) and acknowledged alarms | Doctor, Nurse | `WS /ws/alarms`, `POST /alarms/{id}/ack`, `GET /alarms` (after 409) | REQ-005/007/022/025 |
| `/admin` | Device pairing, role matrix | Admin | `POST /devices/pair` | REQ-013 |
| `/logs` | Audit log (Auditor), hazard log (Doctor, Auditor) | Doctor, Auditor | `GET /audit`, `GET /hazards` | REQ-011, REQ-012 |

On every clinical screen: HIGH-alarm banner with 2-click acknowledgement, ESCALATED mark (REQ-025), connection-lost
banner after 5 s without the alarm WebSocket (RISK-003). Any 401 (and WebSocket close 4401) returns to the login screen.
Screenshots and details: `docs/test/ui-wireframes.md`.

## Structure

```text
src/
  types.ts            shared data contract (A6.2): Reading, Alarm (+escalated), HazardEvent, PatientSummary,
                      AuditEntry, User, Thresholds — same field names as the backend
  api/                fetch client (bearer token, errors, 401 → logout, server clock), endpoints, alarm WebSocket
  data/               DataSource interface; live (API) and mock implementations
  lib/                pure logic: thresholds (D-01), status, alarms, chart window, downsampling, permissions,
                      Web Audio beep, performance timing, messages
  mock/               simulated ward and 24-h history (mock mode)
  state/              React context: session (token, user), ward (patients, alarms, connection, acknowledgement)
  components/ pages/  UI (PatientDetailPage is lazy-loaded)
  **/*.test.ts(x)     Vitest + React Testing Library; live-mode tests use src/test/fakes.ts (fetch + WebSocket)
```

Traceability tags: `TC-xxx / REQ-xxx (partial):` for UI-only checks (A8.3); source `// Implements REQ-xxx`.
See `docs/test/test-plan.md` §4.

## SOUP list (IEC 62304 §8.1.2)

All versions are pinned exactly in `package.json` (no `^`/`~` ranges); `package-lock.json` pins the full
dependency tree and CI installs it with `npm ci`.

**Runtime (shipped in the dashboard bundle)**

| Package | Version | Purpose |
| --- | --- | --- |
| react | 19.3.1 | UI library |
| react-dom | 19.3.1 | React renderer for the browser |
| react-router-dom | 7.18.5 | Client-side routing between the screens |
| recharts | 3.10.1 | 24-h time-series charts (REQ-014) |

**Development and test only (not shipped)**

| Package | Version | Purpose |
| --- | --- | --- |
| vite | 8.3.6 | Dev server and production build |
| @vitejs/plugin-react | 6.1.2 | React support for Vite |
| typescript | 7.0.2 | Type checking (`tsc -b`) |
| @types/react, @types/react-dom | 19.3.0 | React type definitions |
| @types/node | 24.19.2 | Node type definitions for `vite.config.ts` |
| vitest | 5.1.0 | Test runner (`npm test`) |
| @vitest/coverage-v8 | 5.1.0 | Test coverage (V8), CI gate lines ≥ 60 % (added Sprint 3, PLN-15) |
| jsdom | 31.0.1 | Browser-like DOM for tests |
| @testing-library/react | 16.3.3 | Rendering components in tests |
| @testing-library/dom | 10.4.2 | DOM queries (peer of @testing-library/react) |
| @testing-library/user-event | 14.6.10 | Simulated clicks/typing in tests (click counting for TC-022) |
| @testing-library/jest-dom | 7.0.1 | DOM assertions (`toBeInTheDocument`, …) |
| oxlint | 1.90.0 | Linter |

Known anomalies / notes: since Sprint 3 the patient-detail route is lazy-loaded, so the initial bundle is ~300 kB and
recharts (~390 kB) loads only with the detail screen; the Vite chunk-size warning of Sprint 2 is gone.
