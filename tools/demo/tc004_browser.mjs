// TC-004 browser side (REQ-004): time from the alarm's server `timestamp` to the moment the alarm
// appears in the dashboard DOM (HIGH banner entry `[data-banner-alarm-id]`).
//
// Preconditions: backend on --api, dashboard (production build, `npm run preview`) on --base,
// simulator running with 20 patients (`--scenario normal`), so the load is 20 × 1 reading/s.
// The script logs in as nurse in a real browser (Edge via Playwright) and stays on the ward
// overview. It sends --alarms critical readings (SpO₂ 84, REQ-015 critical) round-robin over
// SIM-DEV-001…020, one every --gap seconds, with `timestamp` = send time. The engine copies the
// reading timestamp into the alarm, so `alarm.timestamp` ≤ validation time: the measured latency is
// an upper bound of "validation complete → shown". A MutationObserver in the page records
// Date.now() when an alarm ID first appears in the banner. Each alarm is acknowledged through the
// API after it was seen (so the banner stays short); the simulator's next normal reading lets the
// patient raise a new episode later. An alarm not shown within --timeout seconds counts as late.
//
// Usage: node tools/demo/tc004_browser.mjs --alarms 60 --gap 3 --out docs/test/results/TC-004-browser-alarm-latency.csv
import { writeFileSync } from 'node:fs'
import { chromium } from 'playwright-core'

const arg = (name, fallback) => {
  const i = process.argv.indexOf(`--${name}`)
  return i > 0 ? process.argv[i + 1] : fallback
}
const BASE = arg('base', 'http://localhost:4173')
const API = arg('api', 'http://localhost:8000')
const PASSWORD = arg('password', process.env.DEMO_PASSWORD ?? 'dev-demo')
const ALARMS = Number(arg('alarms', '60'))
const GAP_S = Number(arg('gap', '3'))
const TIMEOUT_S = Number(arg('timeout', '10'))
const PATIENTS = Number(arg('patients', '20'))
const OUT = arg('out', 'TC-004-browser-alarm-latency.csv')
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function api(method, path, token, body) {
  const res = await fetch(`${API}${path}`, {
    method,
    headers: { 'content-type': 'application/json', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  })
  const text = await res.text()
  return { status: res.status, json: text ? JSON.parse(text) : null }
}

const login = await api('POST', '/auth/login', null, { username: 'nurse', password: PASSWORD })
if (login.status !== 200) throw new Error(`API login failed: ${login.status}`)
const token = login.json.access_token

const browser = await chromium.launch({ channel: 'msedge', headless: false })
const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage()
await page.goto(`${BASE}/`)
const inputs = page.locator('form input:not([type=radio])')
await inputs.nth(0).fill('nurse')
await inputs.nth(1).fill(PASSWORD)
await page.getByRole('button', { name: /sign in/i }).click()
await page.getByTestId('patient-card').first().waitFor({ timeout: 30_000 })
await page.waitForTimeout(3000) // WebSocket snapshot received, ward settled

await page.evaluate(() => {
  const seen = (window.__seen = {})
  const scan = () => {
    const now = Date.now()
    for (const el of document.querySelectorAll('[data-banner-alarm-id]')) {
      const id = el.getAttribute('data-banner-alarm-id')
      if (!(id in seen)) seen[id] = now
    }
  }
  scan()
  window.__preexisting = Object.keys(seen)
  new MutationObserver(scan).observe(document.body, { childList: true, subtree: true })
})

const sent = []
for (let n = 0; n < ALARMS; n++) {
  const i = (n % PATIENTS) + 1
  const device = `SIM-DEV-${String(i).padStart(3, '0')}`
  const patient = `SIM-P${String(i).padStart(3, '0')}`
  const ts = new Date()
  ts.setMilliseconds(0) // whole seconds, like the simulator
  const timestamp = ts.toISOString().replace('.000Z', 'Z')
  const res = await api('POST', '/readings', null, { device_id: device, timestamp, hr: 80, sys_bp: 120, dia_bp: 78, spo2: 84 })
  sent.push({ n: n + 1, patient, device, reading_timestamp: timestamp, sent_at_ms: Date.now(), http: res.status })
  await sleep(GAP_S * 1000)
  // acknowledge whatever of this run is active and already seen (keeps the banner short)
  const active = await api('GET', '/alarms?state=ACTIVE&limit=500', token)
  const seen = await page.evaluate(() => window.__seen)
  for (const a of active.json ?? []) {
    if (a.priority === 'HIGH' && a.id in seen && sent.some((s) => s.patient === a.patient_id && Date.parse(s.reading_timestamp) === Date.parse(a.timestamp))) {
      await api('POST', `/alarms/${a.id}/ack`, token)
    }
  }
  process.stdout.write(`\r${n + 1}/${ALARMS} sent`)
}
await sleep(TIMEOUT_S * 1000)
const seen = await page.evaluate(() => window.__seen)
const all = (await api('GET', '/alarms?limit=1000', token)).json ?? []
await browser.close()

const rows = sent.map((s) => {
  const alarm = all.find((a) => a.patient_id === s.patient && a.priority === 'HIGH' && Date.parse(a.timestamp) === Date.parse(s.reading_timestamp))
  const shownAt = alarm ? seen[alarm.id] : undefined
  const latency = alarm && shownAt ? shownAt - Date.parse(alarm.timestamp) : null
  return {
    ...s,
    alarm_id: alarm?.id ?? '',
    alarm_timestamp: alarm?.timestamp ?? '',
    shown_at: shownAt ? new Date(shownAt).toISOString() : '',
    latency_ms: latency,
    within_3s: latency !== null && latency <= 3000,
  }
})
const header = Object.keys(rows[0])
writeFileSync(OUT, [header.join(','), ...rows.map((r) => header.map((h) => r[h] ?? '').join(','))].join('\n') + '\n')

const lat = rows.map((r) => r.latency_ms).filter((v) => v !== null).sort((a, b) => a - b)
const rank = (p) => lat[Math.min(lat.length - 1, Math.ceil((p / 100) * lat.length) - 1)]
const summary = {
  alarms_sent: rows.length,
  http_201: rows.filter((r) => r.http === 201).length,
  alarms_raised: rows.filter((r) => r.alarm_id).length,
  alarms_shown: lat.length,
  within_3s: rows.filter((r) => r.within_3s).length,
  share_within_3s: rows.filter((r) => r.within_3s).length / rows.length,
  p50_ms: rank(50),
  p95_ms: rank(95),
  p99_ms: rank(99),
  max_ms: lat.at(-1),
  min_ms: lat[0],
}
writeFileSync(OUT.replace(/\.csv$/, '-summary.json'), JSON.stringify(summary, null, 2))
console.log('\n' + JSON.stringify(summary, null, 2))
