/**
 * Live mode (Sprint 3, PLN-12): screens on the REST API and the alarm WebSocket, with `fetch`
 * and `WebSocket` replaced by contract-shaped fakes (A6.3). UI-only checks of requirements that
 * also have API criteria are tagged "(partial)" (A8.3, RISK-010).
 */
import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { alarm, FakeWebSocket, routedFetch, summary } from './test/fakes'
import { DOCTOR, fakeSound, NURSE, renderLive } from './test/render'

const ALARM_ID = '7d1f0c1e-0000-4000-8000-000000000001'
const ward = () => ({ 'GET /patients': { body: [summary('P1', 'Ward Patient 1', { spo2: 83, timestamp: new Date().toISOString() })] } })

class MemoryStorage implements Storage {
  private data = new Map<string, string>()
  get length() {
    return this.data.size
  }
  clear() {
    this.data.clear()
  }
  getItem(key: string) {
    return this.data.get(key) ?? null
  }
  key(index: number) {
    return [...this.data.keys()][index] ?? null
  }
  removeItem(key: string) {
    this.data.delete(key)
  }
  setItem(key: string, value: string) {
    this.data.set(key, value)
  }
}

/** Open the alarm socket and send the snapshot. */
async function connect(alarms = [alarm()]) {
  await act(async () => {
    FakeWebSocket.last().open()
    FakeWebSocket.last().send({ type: 'snapshot', alarms })
  })
}

beforeEach(() => FakeWebSocket.reset())
afterEach(() => vi.useRealTimers())

describe('login on the real API', () => {
  it('TC-008 / REQ-008 (partial): login stores the token and sends it on the next API call; the role comes from the server', async () => {
    const user = userEvent.setup()
    const storage = new MemoryStorage()
    const { fetchImpl, calls } = routedFetch({
      'POST /auth/login': { body: { access_token: 'tok-123', token_type: 'bearer', expires_in: 28800, username: 'doctor', role: 'Doctor' } },
      ...ward(),
    })
    renderLive({ route: '/login', fetchImpl, WebSocketImpl: FakeWebSocket, storage })

    expect(screen.queryByRole('radio')).toBeNull() // no demo role switch in live mode
    await user.type(screen.getByLabelText('Username'), 'doctor')
    await user.type(screen.getByLabelText('Password'), 'not-a-real-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('heading', { name: 'Ward overview' })).toBeInTheDocument()
    expect(screen.getByTestId('user-chip')).toHaveTextContent('doctor · Doctor')
    expect(calls[0]).toMatchObject({ method: 'POST', url: '/api/auth/login', body: { username: 'doctor', password: 'not-a-real-password' } })
    expect(calls[0].headers.Authorization).toBeUndefined()
    const patients = calls.find((c) => c.url === '/api/patients')!
    expect(patients.headers.Authorization).toBe('Bearer tok-123')
    expect(JSON.parse(storage.getItem('meditrace.session')!)).toMatchObject({ token: 'tok-123', username: 'doctor', role: 'Doctor' })
    expect(FakeWebSocket.last().url).toContain('/api/ws/alarms?token=tok-123')
  })

  it.each([
    [401, { detail: 'invalid username or password' }, 'Invalid username or password.'],
    [423, { detail: 'account locked for 15 minutes after 5 failed login attempts' }, 'Account locked: account locked for 15 minutes after 5 failed login attempts'],
  ])('TC-008 / REQ-008 (partial): HTTP %i on login is shown clearly and nothing is stored', async (status, body, text) => {
    const user = userEvent.setup()
    const storage = new MemoryStorage()
    const { fetchImpl } = routedFetch({ 'POST /auth/login': { status, body } })
    renderLive({ route: '/login', fetchImpl, storage })
    await user.type(screen.getByLabelText('Username'), 'nurse')
    await user.type(screen.getByLabelText('Password'), 'wrong')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(text)
    expect(screen.getByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(storage.length).toBe(0)
  })

  it('a 401 on any API call (expired token) logs out and returns to the login screen', async () => {
    const storage = new MemoryStorage()
    storage.setItem('meditrace.session', JSON.stringify({ token: 'old', username: 'nurse', role: 'Nurse', expires_at: Date.now() + 60_000 }))
    const { fetchImpl } = routedFetch({ 'GET /patients': { status: 401, body: { detail: 'not authenticated' } } })
    renderLive({ route: '/patients', fetchImpl, WebSocketImpl: FakeWebSocket, storage })
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.getByText(/session has ended/)).toBeInTheDocument()
    expect(storage.getItem('meditrace.session')).toBeNull()
  })

  it('alarm socket closed with 4401 (bad token) logs out', async () => {
    const { fetchImpl } = routedFetch(ward())
    renderLive({ route: '/patients', user: NURSE, fetchImpl, WebSocketImpl: FakeWebSocket })
    await act(async () => FakeWebSocket.last().drop(4401))
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument()
  })
})

describe('live alarms over the WebSocket', () => {
  it('TC-004 / REQ-004 (partial): an alarm event on the WebSocket appears in the banner and the alarm list without reload', async () => {
    const { fetchImpl, calls } = routedFetch(ward())
    renderLive({ route: '/alarms', user: NURSE, fetchImpl, WebSocketImpl: FakeWebSocket })
    await connect([])
    expect(screen.queryByTestId('high-alarm-banner')).toBeNull()
    const requestsBefore = calls.length

    await act(async () => FakeWebSocket.last().send({ type: 'alarm', alarm: alarm() }))

    expect(screen.getByTestId('high-alarm-banner')).toHaveTextContent('SpO₂ 83 %')
    expect(within(screen.getByTestId('active-alarms')).getAllByTestId('alarm-row')).toHaveLength(1)
    expect(calls.slice(requestsBefore).filter((c) => c.url.startsWith('/api/alarms'))).toHaveLength(0) // pushed, not polled
  })

  it('TC-007 / REQ-007 (partial): acknowledge sends POST /alarms/{id}/ack and shows the user and time returned by the server', async () => {
    const user = userEvent.setup()
    const { fetchImpl, calls } = routedFetch({
      ...ward(),
      [`POST /alarms/${ALARM_ID}/ack`]: {
        body: alarm({ state: 'ACKNOWLEDGED', acknowledged_by: 'nurse', acknowledged_at: '2026-11-28T10:00:42Z' }),
      },
    })
    renderLive({ route: '/alarms', user: NURSE, fetchImpl, WebSocketImpl: FakeWebSocket })
    await connect()

    const row = () => screen.getByTestId('active-alarms').querySelector<HTMLElement>(`[data-alarm-id="${ALARM_ID}"]`)!
    await user.click(within(row()).getByRole('button', { name: 'Acknowledge' }))
    await user.click(within(row()).getByRole('button', { name: 'Confirm' }))

    const ack = calls.find((c) => c.method === 'POST' && c.url === `/api/alarms/${ALARM_ID}/ack`)!
    expect(ack.headers.Authorization).toBe('Bearer jwt-test')
    const acknowledged = await screen.findByTestId('acknowledged-alarms')
    expect(acknowledged).toHaveTextContent('Acknowledged by nurse at 10:00:42 UTC')
    expect(screen.queryByTestId('high-alarm-banner')).toBeNull()
  })

  it('TC-007 / REQ-007 (partial): 409 (already acknowledged by a colleague) is shown as information, not as an error', async () => {
    const user = userEvent.setup()
    const byColleague = alarm({ state: 'ACKNOWLEDGED', acknowledged_by: 'doctor', acknowledged_at: '2026-11-28T10:00:30Z' })
    const { fetchImpl } = routedFetch({
      ...ward(),
      [`POST /alarms/${ALARM_ID}/ack`]: { status: 409, body: { detail: 'alarm is ACKNOWLEDGED' } },
      'GET /alarms': { body: [byColleague] },
    })
    renderLive({ route: '/alarms', user: NURSE, fetchImpl, WebSocketImpl: FakeWebSocket })
    await connect()

    const row = () => document.querySelector<HTMLElement>(`main [data-alarm-id="${ALARM_ID}"]`)!
    await user.click(within(row()).getByRole('button', { name: 'Acknowledge' }))
    await user.click(within(row()).getByRole('button', { name: 'Confirm' }))

    expect(await within(row()).findByText(/Already acknowledged by a colleague/)).toHaveClass('ack-msg--info')
    expect(await screen.findByText('doctor')).toBeInTheDocument()
    expect(screen.queryByRole('alert', { name: /error/i })).toBeNull()
  })

  it('TC-022 / REQ-022 (partial): on live data a HIGH alarm is still acknowledged with 2 clicks from the patient list', async () => {
    const user = userEvent.setup()
    const { fetchImpl, calls } = routedFetch({
      ...ward(),
      [`POST /alarms/${ALARM_ID}/ack`]: { body: alarm({ state: 'ACKNOWLEDGED', acknowledged_by: 'nurse', acknowledged_at: '2026-11-28T10:00:42Z' }) },
    })
    renderLive({ route: '/patients', user: NURSE, fetchImpl, WebSocketImpl: FakeWebSocket })
    expect(await screen.findAllByTestId('patient-card')).toHaveLength(1)
    await connect()

    let clicks = 0
    const click = async (el: HTMLElement) => {
      clicks++
      await user.click(el)
    }
    const banner = () => document.querySelector<HTMLElement>(`[data-banner-alarm-id="${ALARM_ID}"]`)!
    await click(within(banner()).getByRole('button', { name: 'Acknowledge' }))
    await click(within(banner()).getByRole('button', { name: 'Confirm' }))

    expect(clicks).toBeLessThanOrEqual(2)
    expect(calls.some((c) => c.method === 'POST' && c.url === `/api/alarms/${ALARM_ID}/ack`)).toBe(true)
    expect(screen.queryByTestId('high-alarm-banner')).toBeNull()
  })

  it('TC-025 / REQ-025 (partial): an escalated HIGH alarm shows the ESCALATED mark and the alert sound repeats faster until acknowledged', async () => {
    const user = userEvent.setup()
    const sound = fakeSound()
    const { fetchImpl } = routedFetch({
      ...ward(),
      [`POST /alarms/${ALARM_ID}/ack`]: {
        body: alarm({ state: 'ACKNOWLEDGED', escalated: true, escalated_at: '2026-11-28T10:01:00Z', acknowledged_by: 'nurse', acknowledged_at: '2026-11-28T10:01:05Z' }),
      },
    })
    renderLive({ route: '/alarms', user: NURSE, fetchImpl, WebSocketImpl: FakeWebSocket, sound })
    await connect()
    expect(sound.pattern).toBe('high')
    expect(screen.queryByTestId('escalated-mark')).toBeNull()

    // Escalation event from the server after 60 s unacknowledged (RCM-005b).
    await act(async () => FakeWebSocket.last().send({ type: 'alarm', alarm: alarm({ escalated: true, escalated_at: '2026-11-28T10:01:00Z' }) }))
    expect(within(screen.getByTestId('high-alarm-banner')).getByTestId('escalated-mark')).toHaveTextContent('ESCALATED')
    expect(within(screen.getByTestId('active-alarms')).getByTestId('escalated-mark')).toBeInTheDocument()
    expect(sound.start).toHaveBeenLastCalledWith('escalated')
    expect(sound.playing).toBe(true)

    const row = () => screen.getByTestId('active-alarms').querySelector<HTMLElement>(`[data-alarm-id="${ALARM_ID}"]`)!
    await user.click(within(row()).getByRole('button', { name: 'Acknowledge' }))
    await user.click(within(row()).getByRole('button', { name: 'Confirm' }))
    expect(await screen.findByTestId('acknowledged-alarms')).toBeInTheDocument()
    expect(sound.playing).toBe(false)
    expect(screen.queryByTestId('escalated-mark')).toBeNull()
  })
})

describe('connection state (RISK-003)', () => {
  it('shows "live alarms not connected" after 5 s without a WebSocket connection and hides it when connected', async () => {
    vi.useFakeTimers()
    const { fetchImpl } = routedFetch(ward())
    renderLive({ route: '/patients', user: NURSE, fetchImpl, WebSocketImpl: FakeWebSocket })
    await act(async () => vi.advanceTimersByTime(4999))
    expect(screen.queryByTestId('connection-lost')).toBeNull()
    await act(async () => vi.advanceTimersByTime(1))
    expect(screen.getByTestId('connection-lost')).toHaveTextContent('Live alarms not connected — rely on bedside monitors')

    await act(async () => FakeWebSocket.last().open())
    expect(screen.queryByTestId('connection-lost')).toBeNull()
    expect(screen.getByTestId('live-state')).toHaveTextContent('connected')
  })

  it('reconnects with back-off after the WebSocket drops and receives a fresh snapshot', async () => {
    vi.useFakeTimers()
    const { fetchImpl } = routedFetch(ward())
    renderLive({ route: '/alarms', user: NURSE, fetchImpl, WebSocketImpl: FakeWebSocket })
    await connect([])
    await act(async () => FakeWebSocket.last().drop(1006))
    expect(FakeWebSocket.instances).toHaveLength(1)
    expect(screen.getByTestId('live-state')).toHaveTextContent('disconnected')

    await act(async () => vi.advanceTimersByTime(1000)) // first back-off step
    expect(FakeWebSocket.instances).toHaveLength(2)
    await connect([alarm()])
    expect(screen.getByTestId('high-alarm-banner')).toBeInTheDocument()
    expect(screen.queryByTestId('connection-lost')).toBeNull()
  })
})

describe('thresholds form', () => {
  const thresholds = {
    hr: { non_critical: { low: 50, high: 120 }, critical: { low: 41, high: 150 } },
    sys_bp: { non_critical: { low: 91, high: 180 }, critical: {} },
    dia_bp: { non_critical: {}, critical: {} },
    spo2: { non_critical: { low: 92 }, critical: { low: 85 } },
  }
  const routes = (put: { status: number; body: unknown }) => ({
    ...ward(),
    'GET /patients/P1/readings': { body: [] },
    'GET /patients/P1/thresholds': { body: thresholds },
    'PUT /patients/P1/thresholds': put,
  })

  it('TC-006 / REQ-006 (partial): only a Doctor sees the threshold form; a 403 from the server is shown', async () => {
    const nurse = renderLive({ route: '/patients/P1', user: NURSE, fetchImpl: routedFetch(routes({ status: 200, body: thresholds })).fetchImpl, WebSocketImpl: FakeWebSocket })
    expect(await screen.findByTestId('thresholds-panel')).toHaveTextContent('50–120')
    expect(screen.queryByRole('button', { name: 'Edit thresholds' })).toBeNull()
    nurse.unmount()

    const user = userEvent.setup()
    const { fetchImpl, calls } = routedFetch(routes({ status: 403, body: { detail: 'forbidden' } }))
    renderLive({ route: '/patients/P1', user: DOCTOR, fetchImpl, WebSocketImpl: FakeWebSocket })
    await user.click(await screen.findByRole('button', { name: 'Edit thresholds' }))
    const high = screen.getByLabelText('HR High')
    await user.clear(high)
    await user.type(high, '125')
    await user.click(screen.getByRole('button', { name: 'Save thresholds' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Not permitted: only a Doctor may change thresholds (HTTP 403)')
    const put = calls.find((c) => c.method === 'PUT')!
    expect(put.body).toMatchObject({ hr: { non_critical: { low: 50, high: 125 }, critical: { low: 41, high: 150 } } })
  })

  it('TC-006 / REQ-006 (partial): a 422 from the server is shown; a successful save updates the shown thresholds', async () => {
    const user = userEvent.setup()
    let status = 422
    const { fetchImpl } = routedFetch({
      ...routes({ status: 0, body: null }),
      'PUT /patients/P1/thresholds': (call) =>
        status === 422 ? { status: 422, body: { detail: [{ msg: 'critical limit inside the non-critical range' }] } } : { status: 200, body: call.body },
    })
    renderLive({ route: '/patients/P1', user: DOCTOR, fetchImpl, WebSocketImpl: FakeWebSocket })
    await user.click(await screen.findByRole('button', { name: 'Edit thresholds' }))
    await user.click(screen.getByRole('button', { name: 'Save thresholds' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Rejected by the server (HTTP 422): critical limit inside the non-critical range')

    status = 200
    const low = screen.getByLabelText('SpO₂ Low')
    await user.clear(low)
    await user.type(low, '90')
    await user.click(screen.getByRole('button', { name: 'Save thresholds' }))
    expect(await screen.findByText(/Thresholds saved/)).toBeInTheDocument()
    expect(screen.getByTestId('thresholds-panel')).toHaveTextContent('≥ 90')
  })

  it('the form rejects inconsistent values before sending them', async () => {
    const user = userEvent.setup()
    const { fetchImpl, calls } = routedFetch(routes({ status: 200, body: thresholds }))
    renderLive({ route: '/patients/P1', user: DOCTOR, fetchImpl, WebSocketImpl: FakeWebSocket })
    await user.click(await screen.findByRole('button', { name: 'Edit thresholds' }))
    const critLow = screen.getByLabelText('HR Critical low')
    await user.clear(critLow)
    await user.type(critLow, '60')
    await user.click(screen.getByRole('button', { name: 'Save thresholds' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('HR: critical low is inside the non-critical range')
    expect(calls.some((c) => c.method === 'PUT')).toBe(false)
  })
})

describe('logs on the real API', () => {
  it('Auditor sees GET /audit entries (with filter) and GET /hazards entries', async () => {
    const user = userEvent.setup()
    const { fetchImpl, calls } = routedFetch({
      'GET /audit': {
        body: [{ id: 9, timestamp: '2026-11-28T10:00:00Z', actor: 'nurse', role: 'Nurse', action: 'alarm.ack', resource: `alarm/${ALARM_ID}`, outcome: 'OK', detail: '' }],
      },
      'GET /hazards': {
        body: [{ id: 4, timestamp: '2026-11-28T09:59:00Z', patient_id: null, device_id: 'DEV-9', event_type: 'UNPAIRED_DEVICE', risk_id: 'RISK-008', detail: 'reading from unpaired device rejected' }],
      },
    })
    renderLive({ route: '/logs', user: { username: 'auditor', role: 'Auditor' }, fetchImpl, WebSocketImpl: FakeWebSocket })
    expect(await screen.findByTestId('audit-log')).toHaveTextContent('alarm.ack')
    expect(await screen.findByTestId('hazard-log')).toHaveTextContent('UNPAIRED_DEVICE')
    expect(FakeWebSocket.instances).toHaveLength(0) // Auditor gets no alarm stream (A6.7)

    await user.type(screen.getByLabelText('Action'), 'auth.login')
    await user.click(screen.getByRole('button', { name: 'Filter' }))
    expect(calls.at(-1)!.url).toBe('/api/audit?limit=100&action=auth.login')
  })
})
