import { formatUtcTime } from '../lib/status'
import type { Alarm } from '../types'

// Implements REQ-025
// Controls RISK-005
/** "ESCALATED" mark of a HIGH alarm still unacknowledged 60 s after it was raised (RCM-005b). */
export function EscalatedMark({ alarm }: { alarm: Alarm }) {
  if (!alarm.escalated || alarm.state !== 'ACTIVE') return null
  return (
    <span className="escalated" data-testid="escalated-mark" title={alarm.escalated_at ? `escalated at ${formatUtcTime(alarm.escalated_at)}` : undefined}>
      ESCALATED
    </span>
  )
}
