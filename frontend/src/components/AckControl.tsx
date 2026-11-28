import { useState } from 'react'
import { can } from '../lib/permissions'
import { useSession, useWard } from '../state/contexts'
import type { Alarm } from '../types'

// Implements REQ-007, REQ-022
// Controls RISK-005
/**
 * The only way to take an ACTIVE alarm out of the active list: Acknowledge → "Acknowledge as
 * <role>?" → Confirm. Two clicks (REQ-022), wherever the alarm is shown (HIGH banner on every
 * screen, alarm screen, patient detail). Live mode: Confirm sends `POST /alarms/{id}/ack`; the
 * server records user and time. 409 (already acknowledged by a colleague) is shown as info.
 */
export function AckControl({ alarm, light = false }: { alarm: Alarm; light?: boolean }) {
  const { user } = useSession()
  const { acknowledge, ackNotes } = useWard()
  const [confirming, setConfirming] = useState(false)
  const [pending, setPending] = useState(false)
  const result = ackNotes[alarm.id]
  if (!user || !can(user.role, 'ack_alarm')) return null

  const message =
    result && result.kind !== 'ok' ? (
      <span className={`ack-msg ack-msg--${result.kind}`} role="status">
        {result.message}
      </span>
    ) : null
  if (alarm.state !== 'ACTIVE') return message

  const confirm = async () => {
    setPending(true)
    await acknowledge(alarm.id)
    setPending(false)
    setConfirming(false)
  }

  if (!confirming) {
    return (
      <div className="ack">
        {message}
        <button type="button" className={`btn ${light ? 'btn--light' : 'btn--primary'}`} onClick={() => setConfirming(true)}>
          Acknowledge
        </button>
      </div>
    )
  }
  return (
    <div className="confirm" role="group" aria-label="Confirm acknowledgement">
      <span>Acknowledge as {user.role}?</span>
      <button type="button" className={`btn ${light ? 'btn--light' : 'btn--primary'}`} disabled={pending} onClick={() => void confirm()}>
        {pending ? 'Sending…' : 'Confirm'}
      </button>
      <button type="button" className={`btn ${light ? 'btn--ghost-light' : 'btn--ghost'}`} disabled={pending} onClick={() => setConfirming(false)}>
        Cancel
      </button>
    </div>
  )
}
