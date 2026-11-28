/**
 * Alarm WebSocket client: `WS /api/ws/alarms?token=<jwt>` (A6.3).
 *
 * Messages: first `{"type":"snapshot","alarms":[...]}`, then `{"type":"alarm","alarm":{...}}` on
 * every create/update/escalation. Close code 4401 = bad/expired token (→ logout, no reconnect),
 * 4403 = role not allowed (no reconnect). Any other close or error → reconnect with back-off.
 * The connection state is exposed so the UI can warn when live alarms are not connected
 * (RISK-003).
 */
import type { Alarm } from '../types'

export type ConnectionState = 'connecting' | 'open' | 'closed'

export interface AlarmStreamHandlers {
  onSnapshot(alarms: Alarm[]): void
  onAlarm(alarm: Alarm): void
  onState(state: ConnectionState): void
  /** Close code 4401: the token was rejected. */
  onUnauthorized(): void
}

export interface AlarmStream {
  stop(): void
}

export const CLOSE_UNAUTHORIZED = 4401
export const CLOSE_FORBIDDEN = 4403
/** Reconnect delays (ms); the last one repeats. Reset after a successful connection. */
export const BACKOFF_MS = [1000, 2000, 4000, 8000, 15000]

type WebSocketCtor = new (url: string) => WebSocket

/** `ws(s)://<host>/api/ws/alarms?token=…` for the page's own origin (Vite proxy with `ws: true`). */
export function alarmSocketUrl(token: string, base = '/api', location: Pick<Location, 'protocol' | 'host'> = window.location): string {
  const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${location.host}${base}/ws/alarms?token=${encodeURIComponent(token)}`
}

// Implements REQ-004
// Controls RISK-003
export function openAlarmStream(
  url: string,
  handlers: AlarmStreamHandlers,
  { WebSocketImpl, backoffMs = BACKOFF_MS }: { WebSocketImpl?: WebSocketCtor; backoffMs?: number[] } = {},
): AlarmStream {
  const Ctor: WebSocketCtor = WebSocketImpl ?? WebSocket
  let socket: WebSocket | null = null
  let retry: ReturnType<typeof setTimeout> | undefined
  let attempt = 0
  let stopped = false

  const connect = () => {
    if (stopped) return
    handlers.onState('connecting')
    const ws = new Ctor(url)
    socket = ws
    ws.onopen = () => {
      attempt = 0
      handlers.onState('open')
    }
    ws.onmessage = (event: MessageEvent) => {
      let message: unknown
      try {
        message = JSON.parse(String(event.data))
      } catch {
        return // ignore malformed frames
      }
      const m = message as { type?: unknown; alarms?: unknown; alarm?: unknown }
      if (m.type === 'snapshot' && Array.isArray(m.alarms)) handlers.onSnapshot(m.alarms as Alarm[])
      else if (m.type === 'alarm' && m.alarm && typeof m.alarm === 'object') handlers.onAlarm(m.alarm as Alarm)
    }
    ws.onclose = (event: CloseEvent) => {
      if (socket !== ws) return
      socket = null
      handlers.onState('closed')
      if (stopped) return
      if (event.code === CLOSE_UNAUTHORIZED) {
        handlers.onUnauthorized()
        return
      }
      if (event.code === CLOSE_FORBIDDEN) return
      const delay = backoffMs[Math.min(attempt, backoffMs.length - 1)]
      attempt++
      retry = setTimeout(connect, delay)
    }
  }

  connect()
  return {
    stop() {
      stopped = true
      if (retry !== undefined) clearTimeout(retry)
      const ws = socket
      socket = null
      ws?.close(1000, 'client stopped')
    },
  }
}
