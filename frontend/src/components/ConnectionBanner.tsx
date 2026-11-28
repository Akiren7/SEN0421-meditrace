import { useWard } from '../state/contexts'

// Implements REQ-004 (client side)
// Controls RISK-003
/**
 * Prominent warning when the live alarm WebSocket has been disconnected for more than 5 s:
 * new alarms would not reach this screen, so staff must rely on the bedside monitors (the
 * external risk control of the intended use). Shown on every clinical screen.
 */
export function ConnectionBanner() {
  const { connectionLost, connection } = useWard()
  if (!connectionLost) return null
  return (
    <div className="conn-banner" role="alert" data-testid="connection-lost">
      <strong>Live alarms not connected — rely on bedside monitors.</strong>{' '}
      <span>{connection === 'connecting' ? 'Reconnecting…' : 'Connection lost, retrying automatically.'}</span>
    </div>
  )
}
