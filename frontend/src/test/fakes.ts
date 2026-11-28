/**
 * Test doubles for the live mode: a routed `fetch` and a controllable WebSocket.
 * They follow the A6.3 contract (status codes, JSON bodies, close codes).
 */
import { vi } from 'vitest'
import type { Alarm, PatientSummary, Reading } from '../types'

export interface FetchCall {
  method: string
  url: string
  headers: Record<string, string>
  body: unknown
}

type Handler = (call: FetchCall) => { status?: number; body?: unknown } | undefined

/** `fetch` that answers from `routes` (key: "METHOD /path" without query) and records every call. */
export function routedFetch(routes: Record<string, Handler | { status?: number; body?: unknown }>) {
  const calls: FetchCall[] = []
  const impl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = (init?.method ?? 'GET').toUpperCase()
    const headers = (init?.headers ?? {}) as Record<string, string>
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
    const call = { method, url, headers, body }
    calls.push(call)
    const path = url.replace(/^\/api/, '').split('?')[0]
    const route = routes[`${method} ${path}`]
    const answer = typeof route === 'function' ? route(call) : route
    if (!answer) return new Response(JSON.stringify({ detail: 'Not Found' }), { status: 404 })
    return new Response(answer.body === undefined ? '' : JSON.stringify(answer.body), {
      status: answer.status ?? 200,
      headers: { 'Content-Type': 'application/json' },
    })
  })
  return { fetchImpl: impl as unknown as typeof fetch, calls }
}

/** Controllable stand-in for the browser WebSocket. */
export class FakeWebSocket {
  static instances: FakeWebSocket[] = []
  static reset() {
    FakeWebSocket.instances = []
  }
  static last(): FakeWebSocket {
    const ws = FakeWebSocket.instances.at(-1)
    if (!ws) throw new Error('no WebSocket was opened')
    return ws
  }

  readonly url: string
  readyState = 0
  onopen: ((event: Event) => void) | null = null
  onmessage: ((event: MessageEvent) => void) | null = null
  onclose: ((event: CloseEvent) => void) | null = null
  onerror: ((event: Event) => void) | null = null
  closedByClient = false

  constructor(url: string) {
    this.url = url
    FakeWebSocket.instances.push(this)
  }

  /** Server accepted the connection. */
  open() {
    this.readyState = 1
    this.onopen?.(new Event('open'))
  }

  /** Server sends a JSON frame. */
  send(message: unknown) {
    this.onmessage?.(new MessageEvent('message', { data: JSON.stringify(message) }))
  }

  /** Server (or network) closed the connection. */
  drop(code = 1006) {
    this.readyState = 3
    this.onclose?.(new CloseEvent('close', { code }))
  }

  close() {
    this.closedByClient = true
    this.readyState = 3
  }
}

export const T0 = '2026-11-28T10:00:00Z'

export function reading(patientId: string, overrides: Partial<Reading> = {}): Reading {
  return { patient_id: patientId, device_id: `DEV-${patientId}`, timestamp: T0, hr: 72, sys_bp: 120, dia_bp: 78, spo2: 97, valid: true, ...overrides }
}

export function summary(patientId: string, name: string, last: Partial<Reading> | null = {}): PatientSummary {
  return { patient_id: patientId, name, device_id: `DEV-${patientId}`, last_reading: last === null ? null : reading(patientId, last) }
}

export function alarm(overrides: Partial<Alarm> = {}): Alarm {
  return {
    id: '7d1f0c1e-0000-4000-8000-000000000001',
    patient_id: 'P1',
    kind: 'THRESHOLD',
    priority: 'HIGH',
    vital: 'spo2',
    value: 83,
    timestamp: T0,
    state: 'ACTIVE',
    acknowledged_by: null,
    acknowledged_at: null,
    risk_id: 'RISK-009',
    escalated: false,
    escalated_at: null,
    ...overrides,
  }
}
