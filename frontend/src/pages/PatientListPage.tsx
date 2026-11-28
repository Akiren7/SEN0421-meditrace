import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { WardPatient } from '../data/source'
import { markDetailOpen } from '../lib/perf'
import { formatAge, patientStatus, STATUS_LABEL, validReadings, vitalLevel } from '../lib/status'
import { useWard } from '../state/contexts'
import type { Alarm, PatientStatus, Reading, Vital } from '../types'

const ORDER: PatientStatus[] = ['alarm', 'data_loss', 'warning', 'normal']

function Value({ vital, reading, children }: { vital: Vital; reading: Reading; children: ReactNode }) {
  const level = vitalLevel(vital, reading[vital])
  return <span className={`v v--${level}`}>{children}</span>
}

function PatientCard({ entry, status, now, alarms }: { entry: WardPatient; status: PatientStatus; now: Date; alarms: Alarm[] }) {
  const { patient, recent } = entry
  const last = validReadings(recent).at(-1)
  const invalid = recent.filter((r) => !r.valid).length
  const activeCount = alarms.filter((a) => a.state === 'ACTIVE').length

  return (
    <Link to={`/patients/${encodeURIComponent(patient.id)}`} onClick={markDetailOpen} className={`card card--${status}`} data-testid="patient-card" data-status={status}>
      <div className="card__head">
        <span className="card__bed">{patient.bed ?? patient.display_name}</span>
        <span className={`status status--${status}`}>{STATUS_LABEL[status]}</span>
      </div>
      <div className="card__name">
        {patient.bed ? `${patient.display_name} · ` : ''}
        <span className="muted">
          {patient.id}
          {patient.device_id ? ` · ${patient.device_id}` : ' · no device'}
        </span>
      </div>
      {last ? (
        <dl className={`card__vitals ${status === 'data_loss' ? 'card__vitals--stale' : ''}`}>
          <div>
            <dt>HR</dt>
            <dd>
              <Value vital="hr" reading={last}>
                {last.hr}
              </Value>
              <small>bpm</small>
            </dd>
          </div>
          <div>
            <dt>BP</dt>
            <dd>
              <Value vital="sys_bp" reading={last}>
                {last.sys_bp}
              </Value>
              /{last.dia_bp}
              <small>mmHg</small>
            </dd>
          </div>
          <div>
            <dt>SpO₂</dt>
            <dd>
              <Value vital="spo2" reading={last}>
                {last.spo2}
              </Value>
              <small>%</small>
            </dd>
          </div>
        </dl>
      ) : (
        <p className="muted">No valid reading</p>
      )}
      <div className="card__foot">
        <span title={last?.timestamp} data-testid="reading-age">
          Last reading: {formatAge(last?.timestamp, now)}
        </span>
        {activeCount > 0 && <span className="pill pill--alarm">{activeCount} active alarm{activeCount > 1 ? 's' : ''}</span>}
        {invalid > 0 && <span className="pill">{invalid} invalid excluded</span>}
      </div>
    </Link>
  )
}

/** Ward overview (ARC-008): one card per patient, most urgent first. Live: `GET /patients` every 5 s. */
export function PatientListPage() {
  const { patients, now, alarms, patientsError, source } = useWard()
  const rows = patients.map((entry) => {
    const own = alarms.filter((a) => a.patient_id === entry.patient.id)
    return { entry, alarms: own, status: patientStatus(entry.recent, now, undefined, own) }
  })
  const label = (e: WardPatient) => e.patient.bed ?? e.patient.display_name
  rows.sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status) || label(a.entry).localeCompare(label(b.entry), undefined, { numeric: true }))
  const count = (s: PatientStatus) => rows.filter((r) => r.status === s).length

  return (
    <section>
      <div className="page-head">
        <h1>Ward overview</h1>
        <ul className="legend" aria-label="Status counts">
          {ORDER.map((s) => (
            <li key={s}>
              <span className={`status status--${s}`}>{STATUS_LABEL[s]}</span> {count(s)}
            </li>
          ))}
        </ul>
      </div>
      {patientsError && (
        <p className="panel error" role="alert">
          Could not refresh the patient list: {patientsError}
        </p>
      )}
      {rows.length === 0 && !patientsError && <p className="muted">{source.mode === 'live' ? 'No patients yet (pair a device as Admin).' : 'No patients.'}</p>}
      <div className="grid">
        {rows.map(({ entry, status, alarms: own }) => (
          <PatientCard key={entry.patient.id} entry={entry} status={status} now={now} alarms={own} />
        ))}
      </div>
      <p className="muted small">
        Status rules (default thresholds, D-01): <b>Alarm</b> = critical value, non-critical violation for ≥ 5 consecutive readings (REQ-015) or an
        active HIGH/MEDIUM alarm from the server · <b>Warning</b> = non-critical violation not yet confirmed · <b>Data loss</b> = no valid reading for ≥
        10 s (REQ-003). Invalid readings are excluded (REQ-002).
        {source.mode === 'live' && ' The list refreshes every 5 s; alarms arrive instantly over the WebSocket.'}
      </p>
    </section>
  )
}
