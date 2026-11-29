import { describeAlarm } from '../lib/alarms'
import { formatUtcTime } from '../lib/status'
import { bedOf, useWard } from '../state/contexts'
import type { Alarm } from '../types'
import { AckControl } from './AckControl'
import { EscalatedMark } from './EscalatedMark'

/**
 * One alarm in a list. ACTIVE alarms offer only "Acknowledge" — there is no close/dismiss
 * control (REQ-007). Acknowledged alarms show who acknowledged them and when (server values).
 */
export function AlarmRow({ alarm, showPatient = true }: { alarm: Alarm; showPatient?: boolean }) {
  const { patients } = useWard()
  const patient = patients.find((p) => p.patient.id === alarm.patient_id)?.patient

  return (
    <li className={`alarm alarm--${alarm.priority.toLowerCase()} alarm--${alarm.state.toLowerCase()}`} data-testid="alarm-row" data-alarm-id={alarm.id}>
      <span className={`prio prio--${alarm.priority.toLowerCase()}`}>{alarm.priority}</span>
      <div className="alarm__body">
        <div className="alarm__title">
          {showPatient && (
            <span className="alarm__bed">
              {bedOf(patients, alarm.patient_id)}
              {patient?.bed && ` · ${patient.display_name}`}
            </span>
          )}
          <span className="alarm__desc">{describeAlarm(alarm)}</span>
          <EscalatedMark alarm={alarm} />
        </div>
        <div className="alarm__meta">
          {alarm.kind} · raised {formatUtcTime(alarm.timestamp)} · {alarm.risk_id} · {alarm.id}
        </div>
        {alarm.state === 'ACKNOWLEDGED' && (
          <div className="alarm__ack" data-testid="ack-info">
            Acknowledged by <strong>{alarm.acknowledged_by}</strong> at {alarm.acknowledged_at && formatUtcTime(alarm.acknowledged_at)}
          </div>
        )}
      </div>
      <div className="alarm__actions">
        <AckControl alarm={alarm} />
      </div>
    </li>
  )
}
