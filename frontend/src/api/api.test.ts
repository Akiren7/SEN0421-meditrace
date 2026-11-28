import { afterEach, describe, expect, it, vi } from 'vitest'
import { alarm, FakeWebSocket, routedFetch } from '../test/fakes'
import { ApiError, createApiClient } from './client'
import { endpoints } from './endpoints'
import { alarmSocketUrl, BACKOFF_MS, openAlarmStream, type AlarmStreamHandlers } from './ws'

describe('API client', () => {
  it('sends the bearer token, encodes path and query, parses JSON', async () => {
    const { fetchImpl, calls } = routedFetch({ 'GET /patients/P%2F1/readings': { body: [] } })
    const api = endpoints(createApiClient({ getToken: () => 'abc', onUnauthorized: vi.fn(), fetchImpl }))
    await expect(api.readings('P/1', 86400)).resolves.toEqual([])
    expect(calls[0]).toMatchObject({ method: 'GET', url: '/api/patients/P%2F1/readings?limit=86400' })
    expect(calls[0].headers.Authorization).toBe('Bearer abc')
  })

  it('turns FastAPI errors into ApiError (text and 422 list) and calls onUnauthorized only for authenticated 401s', async () => {
    const onUnauthorized = vi.fn()
    const { fetchImpl } = routedFetch({
      'PUT /patients/P1/thresholds': { status: 422, body: { detail: [{ msg: 'a' }, { msg: 'b' }] } },
      'GET /patients': { status: 401, body: { detail: 'not authenticated' } },
      'POST /auth/login': { status: 401, body: { detail: 'invalid username or password' } },
    })
    const api = endpoints(createApiClient({ getToken: () => 't', onUnauthorized, fetchImpl }))
    await expect(api.updateThresholds('P1', {} as never)).rejects.toMatchObject({ status: 422, detail: 'a; b' })
    await expect(api.login('x', 'y')).rejects.toMatchObject({ status: 401, detail: 'invalid username or password' })
    expect(onUnauthorized).not.toHaveBeenCalled()
    await expect(api.patients()).rejects.toBeInstanceOf(ApiError)
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
  })

  it('reports a network failure as status 0 and learns the server clock offset from the Date header', async () => {
    const failing = createApiClient({ getToken: () => null, onUnauthorized: vi.fn(), fetchImpl: (() => Promise.reject(new TypeError('x'))) as typeof fetch })
    await expect(failing.request('GET', '/health')).rejects.toMatchObject({ status: 0 })

    const serverTime = new Date(Date.now() + 60_000).toUTCString()
    const client = createApiClient({
      getToken: () => null,
      onUnauthorized: vi.fn(),
      fetchImpl: (async () => new Response('{"status":"ok"}', { headers: { date: serverTime } })) as typeof fetch,
    })
    await client.request('GET', '/health', { auth: false })
    expect(client.serverOffsetMs()).toBeGreaterThan(55_000)
    expect(client.serverOffsetMs()).toBeLessThan(61_000)
  })
})

describe('alarm WebSocket client', () => {
  afterEach(() => {
    vi.useRealTimers()
    FakeWebSocket.reset()
  })

  const handlers = (): AlarmStreamHandlers & { states: string[] } => {
    const states: string[] = []
    return { states, onSnapshot: vi.fn(), onAlarm: vi.fn(), onState: vi.fn((s) => states.push(s)), onUnauthorized: vi.fn() }
  }

  it('builds the proxied URL with the token and dispatches snapshot / alarm messages; ignores malformed frames', () => {
    expect(alarmSocketUrl('a b', '/api', { protocol: 'https:', host: 'ward.local' })).toBe('wss://ward.local/api/ws/alarms?token=a%20b')
    const h = handlers()
    openAlarmStream('ws://x/api/ws/alarms?token=t', h, { WebSocketImpl: FakeWebSocket as never })
    const ws = FakeWebSocket.last()
    ws.open()
    ws.send({ type: 'snapshot', alarms: [alarm()] })
    ws.send({ type: 'alarm', alarm: alarm({ escalated: true }) })
    ws.onmessage?.(new MessageEvent('message', { data: '{not json' }))
    ws.send({ type: 'unknown' })
    expect(h.onSnapshot).toHaveBeenCalledWith([alarm()])
    expect(h.onAlarm).toHaveBeenCalledWith(alarm({ escalated: true }))
    expect(h.states).toEqual(['connecting', 'open'])
  })

  it('reconnects with growing back-off, resets after success, and stops on 4401 / 4403 / stop()', () => {
    vi.useFakeTimers()
    const h = handlers()
    const stream = openAlarmStream('ws://x', h, { WebSocketImpl: FakeWebSocket as never })
    FakeWebSocket.last().drop()
    vi.advanceTimersByTime(BACKOFF_MS[0] - 1)
    expect(FakeWebSocket.instances).toHaveLength(1)
    vi.advanceTimersByTime(1)
    expect(FakeWebSocket.instances).toHaveLength(2)
    FakeWebSocket.last().drop()
    vi.advanceTimersByTime(BACKOFF_MS[1])
    expect(FakeWebSocket.instances).toHaveLength(3)
    FakeWebSocket.last().open() // success resets the back-off
    FakeWebSocket.last().drop()
    vi.advanceTimersByTime(BACKOFF_MS[0])
    expect(FakeWebSocket.instances).toHaveLength(4)

    FakeWebSocket.last().drop(4403)
    vi.advanceTimersByTime(60_000)
    expect(FakeWebSocket.instances).toHaveLength(4)
    stream.stop()

    const h2 = handlers()
    openAlarmStream('ws://x', h2, { WebSocketImpl: FakeWebSocket as never })
    FakeWebSocket.last().drop(4401)
    vi.advanceTimersByTime(60_000)
    expect(h2.onUnauthorized).toHaveBeenCalledTimes(1)
    expect(FakeWebSocket.instances).toHaveLength(5)

    const h3 = handlers()
    const s3 = openAlarmStream('ws://x', h3, { WebSocketImpl: FakeWebSocket as never })
    const ws = FakeWebSocket.last()
    s3.stop()
    expect(ws.closedByClient).toBe(true)
    ws.drop()
    vi.advanceTimersByTime(60_000)
    expect(FakeWebSocket.instances).toHaveLength(6)
  })
})
