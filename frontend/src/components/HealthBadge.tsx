import { useEffect, useState } from 'react'
import { useSession, useWard } from '../state/contexts'

type HealthState = 'checking' | 'online' | 'offline'

/** Backend status from GET /health, re-checked every 10 s in live mode. */
export function HealthBadge() {
  const { healthCheck } = useWard()
  const { mode } = useSession()
  const [state, setState] = useState<HealthState>('checking')

  useEffect(() => {
    let cancelled = false
    const check = () =>
      healthCheck().then((ok) => {
        if (!cancelled) setState(ok ? 'online' : 'offline')
      })
    void check()
    const timer = mode === 'live' ? setInterval(check, 10_000) : undefined
    return () => {
      cancelled = true
      if (timer) clearInterval(timer)
    }
  }, [healthCheck, mode])

  const label = { checking: 'checking…', online: 'online', offline: mode === 'mock' ? 'offline (mock data)' : 'offline' }[state]
  return (
    <span className={`health health--${state}`} title="GET /health via /api proxy">
      <span className="health__dot" aria-hidden="true" /> Backend: {label}
    </span>
  )
}
