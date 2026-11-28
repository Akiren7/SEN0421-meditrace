import { useEffect, useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ApiError } from '../api/client'
import { AlarmRow } from '../components/AlarmRow'
import { ThresholdsPanel } from '../components/ThresholdsPanel'
import { VitalChart } from '../components/VitalChart'
import { DAY_READINGS_LIMIT } from '../data/source'
import { sortAlarms } from '../lib/alarms'
import { prepareChartData } from '../lib/chart'
import { measureSinceDetailOpen } from '../lib/perf'
import { formatAge, formatUtcTime, patientStatus, STATUS_LABEL, validReadings, vitalLevel } from '../lib/status'
import { DEFAULT_THRESHOLDS, VITAL_LABEL, VITAL_UNIT } from '../lib/thresholds'
import { useWard } from '../state/contexts'
import { VITALS, type Reading, type Thresholds } from '../types'

/** Newest readings fetched on every live refresh (merged into the 24-h window). */
const REFRESH_LIMIT = 20

function mergeReadings(current: Reading[], incoming: Reading[]): Reading[] {
  const seen = new Set(current.map((r) => r.timestamp))
  const added = incoming.filter((r) => !seen.has(r.timestamp))
  return added.length ? [...current, ...added] : current
}

const bound = (n: number | null | undefined): number | undefined => (n === null ? undefined : n)

/**
 * Patient detail (lazy-loaded route, REQ-023): latest values, alarms, thresholds (REQ-006) and the
 * 24-h charts (REQ-014). Live: `GET /patients/{id}/readings?limit=86400` once, then the newest
 * readings every 5 s; mock: generated 24-h history.
 */
export default function PatientDetailPage() {
  const { patientId = '' } = useParams()
  // Keyed: a different patient gets a fresh component (no stale readings from the previous one).
  return <PatientDetail key={patientId} patientId={patientId} />
}

function PatientDetail({ patientId }: { patientId: string }) {
  const { patients, now, alarms, source } = useWard()
  const entry = patients.find((p) => p.patient.id === patientId)
  const [readings, setReadings] = useState<Reading[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [thresholds, setThresholds] = useState<Thresholds>(DEFAULT_THRESHOLDS)
  const [thresholdsNote, setThresholdsNote] = useState<string | null>(null)
  const [renderMs, setRenderMs] = useState<number>()

  useEffect(() => {
    let cancelled = false
    source
      .readings(patientId, DAY_READINGS_LIMIT)
      .then((list) => !cancelled && setReadings(list))
      .catch((err: unknown) => !cancelled && setError(err instanceof ApiError ? err.message : 'could not load readings'))
    source
      .thresholds(patientId)
      .then((t) => {
        if (!cancelled) {
          setThresholds(t)
          setThresholdsNote(null)
        }
      })
      .catch((err: unknown) => !cancelled && setThresholdsNote(`Per-patient thresholds not available (${err instanceof ApiError ? err.message : 'error'}); showing the defaults.`))
    const timer =
      source.pollMs !== undefined
        ? setInterval(() => {
            source
              .readings(patientId, REFRESH_LIMIT)
              .then((list) => !cancelled && setReadings((current) => (current ? mergeReadings(current, list) : list)))
              .catch(() => undefined)
          }, source.pollMs)
        : undefined
    return () => {
      cancelled = true
      if (timer) clearInterval(timer)
    }
  }, [patientId, source])

  const chart = useMemo(() => (readings ? prepareChartData(readings, now) : undefined), [readings, now])

  useEffect(() => {
    if (!chart) return
    // One frame after the charts are committed: browser timing for REQ-023.
    const frame = requestAnimationFrame(() => setRenderMs((ms) => ms ?? measureSinceDetailOpen()))
    return () => cancelAnimationFrame(frame)
  }, [chart])

  const all = readings ?? entry?.recent ?? []
  const last = validReadings(all).at(-1) ?? validReadings(entry?.recent ?? []).at(-1)
  const own = alarms.filter((a) => a.patient_id === patientId)
  const status = patientStatus(last ? [last] : [], now, thresholds, own)
  const patientAlarms = sortAlarms(own.filter((a) => a.state !== 'RESOLVED'))
  const t = thresholds

  if (!entry && error) {
    return (
      <section className="panel">
        <h1>Patient {patientId}</h1>
        <p role="alert">{error}</p>
        <Link to="/patients">Back to ward overview</Link>
      </section>
    )
  }

  return (
    <section>
      <Link to="/patients" className="back">
        ← Ward overview
      </Link>
      <div className="page-head">
        <h1>
          {entry?.patient.bed ? `${entry.patient.bed} · ` : ''}
          {entry?.patient.display_name ?? patientId}{' '}
          <span className="muted">
            ({patientId}
            {entry?.patient.device_id ? `, ${entry.patient.device_id}` : ''})
          </span>
        </h1>
        <span className={`status status--${status} status--lg`}>{STATUS_LABEL[status]}</span>
      </div>

      <div className="tiles">
        {VITALS.map((vital) => (
          <div key={vital} className={`tile tile--${last ? vitalLevel(vital, last[vital], t) : 'normal'}`}>
            <div className="tile__label">{VITAL_LABEL[vital]}</div>
            <div className="tile__value">
              {last ? last[vital] : '—'} <small>{VITAL_UNIT[vital]}</small>
            </div>
          </div>
        ))}
        <div className="tile tile--info">
          <div className="tile__label">Last valid reading</div>
          <div className="tile__value tile__value--sm">{formatAge(last?.timestamp, now)}</div>
          <div className="muted small">{last && formatUtcTime(last.timestamp)}</div>
        </div>
      </div>

      {patientAlarms.length > 0 && (
        <div className="panel">
          <h2>Alarms for this patient</h2>
          <ul className="alarms">
            {patientAlarms.map((a) => (
              <AlarmRow key={a.id} alarm={a} showPatient={false} />
            ))}
          </ul>
        </div>
      )}

      {thresholdsNote && <p className="muted small">{thresholdsNote}</p>}
      <ThresholdsPanel patientId={patientId} thresholds={thresholds} onSaved={setThresholds} />

      <div className="panel">
        <h2>Last 24 hours</h2>
        {error && <p role="alert">Could not load readings: {error}</p>}
        {!chart && !error && <p className="muted">Loading readings…</p>}
        {chart && (
          <>
            <VitalChart
              title="Heart rate"
              unit="bpm"
              domain={[30, 170]}
              series={[{ name: 'HR', color: '#1565c0', points: chart.series.hr }]}
              limits={[
                { value: bound(t.hr.non_critical.high), label: String(t.hr.non_critical.high) },
                { value: bound(t.hr.non_critical.low), label: String(t.hr.non_critical.low) },
                { value: bound(t.hr.critical.high), label: `${t.hr.critical.high} critical`, critical: true },
              ]}
            />
            <VitalChart
              title="Blood pressure"
              unit="mmHg"
              domain={[40, 200]}
              series={[
                { name: 'Systolic', color: '#6a1b9a', points: chart.series.sys_bp },
                { name: 'Diastolic', color: '#ab47bc', points: chart.series.dia_bp },
              ]}
              limits={[
                { value: bound(t.sys_bp.non_critical.high), label: `sys ${t.sys_bp.non_critical.high}` },
                { value: bound(t.sys_bp.non_critical.low), label: `sys ${t.sys_bp.non_critical.low}` },
              ]}
            />
            <VitalChart
              title="SpO₂"
              unit="%"
              domain={[80, 100]}
              series={[{ name: 'SpO₂', color: '#00897b', points: chart.series.spo2 }]}
              limits={[
                { value: bound(t.spo2.non_critical.low), label: String(t.spo2.non_critical.low) },
                { value: bound(t.spo2.critical.low), label: `${t.spo2.critical.low} critical`, critical: true },
              ]}
            />
            <p className="muted small" data-testid="chart-stats">
              {chart.inWindow.toLocaleString('en')} valid readings in the last 24 h → {chart.plotted} plotted points per vital (min/max
              downsampling, invalid readings excluded)
              {renderMs !== undefined && (
                <>
                  {' '}
                  · screen rendered {Math.round(renderMs)} ms after opening (REQ-023 target ≤ 2 000 ms)
                </>
              )}
            </p>
          </>
        )}
      </div>
    </section>
  )
}
