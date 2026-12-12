// TC-023 (REQ-023) + TC-014 (REQ-014): open the patient detail of SIM-P900 (24 h of 1-Hz readings,
// seeded with seed_24h.py) N times and record
//   - the dashboard's own browser timing (performance mark on the click → one frame after the
//     charts are committed; shown as "screen rendered … ms" and read from the Performance API),
//   - the number of valid readings the chart uses ("… valid readings in the last 24 h"),
//     compared with the number of seeded readings inside [now − 24 h, now].
// Every run uses a fresh browser context (cold cache: login, lazy chunk and 86 400-reading
// download included) — the conservative case.
//
// Usage: node tools/demo/tc023_chart.mjs --base http://localhost:4173 --seed <tc023-seed.json>
//        --password dev-demo --runs 5 --out docs/test/results/TC-023-chart-laptop.json
import { readFileSync, writeFileSync } from 'node:fs'
import { chromium } from 'playwright-core'

const arg = (name, fallback) => {
  const i = process.argv.indexOf(`--${name}`)
  return i > 0 ? process.argv[i + 1] : fallback
}
const BASE = arg('base', 'http://localhost:4173')
const PASSWORD = arg('password', process.env.DEMO_PASSWORD ?? 'dev-demo')
const RUNS = Number(arg('runs', '5'))
const OUT = arg('out', 'TC-023-chart-laptop.json')
const seed = JSON.parse(readFileSync(arg('seed', 'tc023-seed.json'), 'utf8'))
const PATIENT = seed.patient_id
const FIRST = Date.parse(seed.first_timestamp)
const LAST = Date.parse(seed.last_timestamp)
const DAY = 24 * 3600 * 1000

/** Seeded readings (1 per second, FIRST…LAST) with timestamp in [now − 24 h, now]. */
function expectedInWindow(now) {
  const lo = Math.max(FIRST, Math.ceil((now - DAY - FIRST) / 1000) * 1000 + FIRST)
  const hi = Math.min(LAST, now)
  return hi < lo ? 0 : Math.floor((hi - lo) / 1000) + 1
}

const browser = await chromium.launch({ channel: 'msedge', headless: false })
const runs = []
for (let run = 1; run <= RUNS; run++) {
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 } })
  const page = await context.newPage()
  await page.goto(`${BASE}/`)
  const inputs = page.locator('form input:not([type=radio])')
  await inputs.nth(0).fill('nurse')
  await inputs.nth(1).fill(PASSWORD)
  await page.getByRole('button', { name: /sign in|log in/i }).click()
  const card = page.locator(`a[href="/patients/${PATIENT}"]`)
  await card.waitFor({ timeout: 30_000 })
  await page.waitForTimeout(1000) // ward overview settled

  const clickedAt = Date.now()
  await card.click()
  const stats = page.getByTestId('chart-stats')
  await stats.filter({ hasText: 'screen rendered' }).waitFor({ timeout: 60_000 })
  const renderedAt = Date.now()
  const text = (await stats.innerText()).replace(/\s+/g, ' ')
  const measureMs = await page.evaluate(
    () => performance.getEntriesByName('meditrace:patient-detail-rendered', 'measure').at(-1)?.duration ?? null,
  )
  const shownMs = Number(/screen rendered (\d+) ms/.exec(text)?.[1])
  const inWindow = Number(/([\d,]+) valid readings/.exec(text)?.[1].replace(/,/g, ''))
  const plotted = Number(/→ (\d+) plotted/.exec(text)?.[1])
  const expLo = expectedInWindow(renderedAt)
  const expHi = expectedInWindow(clickedAt)
  const row = {
    run,
    clicked_at: new Date(clickedAt).toISOString(),
    measure_ms: measureMs === null ? null : Math.round(measureMs),
    shown_ms: shownMs,
    wall_click_to_stats_ms: renderedAt - clickedAt,
    in_window_shown: inWindow,
    expected_in_window_min: Math.min(expLo, expHi),
    expected_in_window_max: Math.max(expLo, expHi),
    window_ok: inWindow >= Math.min(expLo, expHi) && inWindow <= Math.max(expLo, expHi),
    plotted_points_per_vital: plotted,
    pass_2s: measureMs !== null && measureMs <= 2000,
  }
  console.log(JSON.stringify(row))
  runs.push(row)
  await context.close()
}
await browser.close()

const result = {
  tc: 'TC-023 / TC-014',
  base: BASE,
  patient: PATIENT,
  seeded: seed,
  browser: 'Microsoft Edge (Chromium), Playwright playwright-core 1.66.0, headed, 1366×768',
  runs,
  max_measure_ms: Math.max(...runs.map((r) => r.measure_ms ?? Infinity)),
  all_pass_2s: runs.every((r) => r.pass_2s),
  all_window_ok: runs.every((r) => r.window_ok),
}
writeFileSync(OUT, JSON.stringify(result, null, 2))
console.log(JSON.stringify({ max_measure_ms: result.max_measure_ms, all_pass_2s: result.all_pass_2s, all_window_ok: result.all_window_ok }))
