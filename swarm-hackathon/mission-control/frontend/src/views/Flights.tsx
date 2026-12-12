import { useState } from 'react'
import type { Flight, FlightDetail } from '../api'
import { TimeChart } from '../components/charts'
import { Card, Empty, Loading, Stat, Tag } from '../components/ui'
import { PLANE, SERIES, km, num } from '../format'
import { useApi } from '../live'

const OK = ['success', 'orbit_achieved', 'landed', 'docked']

function Outcome({ o }: { o: string | null }) {
  return <Tag tone={o && OK.includes(o) ? 'ok' : 'bad'}>{o ?? '—'}</Tag>
}

export function FlightsView() {
  const { data, error } = useApi<{ flights: Flight[] }>('/api/flights', ['packet:flight_playback'], 1000)
  const [sel, setSel] = useState<string | null>(null)
  if (!data) return <Loading error={error} />
  const flights = data.flights
  const key = sel ?? (flights[0] ? `${flights[0].stream_epoch}/${flights[0].seq}` : null)
  if (!flights.length)
    return (
      <Card title="Flights" plane="actions">
        <Empty title="No flights yet">
          A flight_playback packet arrives the tick after a launch_transit (or landing / docking) executes, during a high-gain pass.
          Each one carries the full 0.5 s RK4 trace, which shows here as altitude, velocity, dynamic pressure and g-load charts.
        </Empty>
      </Card>
    )
  return (
    <div className="grid g-flights">
      <Card title={`Flights (${flights.length})`} plane="actions" dense>
        <table className="t clickable">
          <thead><tr><th className="num">tick</th><th>vehicle</th><th>phase</th><th>route</th><th>outcome</th></tr></thead>
          <tbody>
            {flights.map((f) => {
              const k = `${f.stream_epoch}/${f.seq}`
              return (
                <tr key={k} className={k === key ? 'sel' : ''} onClick={() => setSel(k)}>
                  <td className="num mono">{f.tick}</td>
                  <td>{f.assembly_label ?? f.assembly_id}</td>
                  <td>{f.phase}</td>
                  <td className="mono small">{f.from_node} → {f.to_node}</td>
                  <td><Outcome o={f.outcome} /></td>
                </tr>
              )
            })}
          </tbody>
        </table>
        <div className="faint small" style={{ padding: 8 }}>
          Flight packets are our own company's flights (the stream is per company).
        </div>
      </Card>
      {key && <FlightDetailCard k={key} />}
    </div>
  )
}

function FlightDetailCard({ k }: { k: string }) {
  const { data, error } = useApi<FlightDetail>(`/api/flights/${k}`, [], 100000)
  if (!data) return <Loading error={error} />
  const f = data.flight
  const tr = data.trace.map((p) => ({ ...p, alt_km: p.alt_m !== null ? p.alt_m / 1000 : null, q_kpa: p.q_pa !== null ? p.q_pa / 1000 : null }))
  const bt = data.booster_trace.map((p) => ({ ...p, alt_km: p.alt_m !== null ? p.alt_m / 1000 : null }))
  const maxQ = tr.reduce<{ t: number; q: number } | null>((m, p) => (p.q_kpa !== null && (!m || p.q_kpa > m.q) ? { t: p.t, q: p.q_kpa } : m), null)
  const tf = (v: number) => `${num(v, 0)}s`
  return (
    <div className="stack">
      <Card title={<>{f.assembly_label ?? f.assembly_id} · {f.phase} <Outcome o={f.outcome} /></>} plane="actions" right={<span className="faint mono">{f.flight_id} · tick {f.tick}</span>}>
        <div className={`diag ${f.outcome && OK.includes(f.outcome) ? '' : 'diag-bad'}`}>{f.diagnostic}</div>
        <div className="kpis">
          <Stat label="Apoapsis × periapsis" value={<span className="small">{km(f.achieved_apoapsis_m)} × {km(f.achieved_periapsis_m)}</span>} />
          <Stat label="Flight time" value={`${num(f.flight_time_s, 1)} s`} />
          <Stat label="Max-Q" value={`${num((f.peak_q_pa ?? 0) / 1000, 1)} kPa`} sub={`peak Mach ${num(f.peak_mach, 1)}`} />
          <Stat label="Peak g" value={num(f.peak_g_load, 2)} sub={`heat ${num(f.peak_heat_wm2, 0)} W/m²`} />
          <Stat label="Δv expended" value={`${num(f.delta_v_expended_ms, 0)} m/s`} sub={`prop used ${num(f.propellant_used_t, 1)} t, left ${num(f.propellant_remaining_t, 1)} t`} />
          <Stat label="Booster" value={f.booster_recovered === null ? '—' : f.booster_recovered ? 'recovered ✓' : 'lost'}
            tone={f.booster_recovered === null ? undefined : f.booster_recovered ? 'ok' : 'bad'}
            sub={f.booster_touchdown_ms !== null ? `touchdown ${num(f.booster_touchdown_ms, 1)} m/s, ${km(f.booster_pad_error_m)} downrange of pad` : undefined} />
        </div>
      </Card>
      {tr.length > 1 ? (
        <div className="grid g-2">
          <Card title="Altitude (km)" plane="stream"><TimeChart data={tr} x="t" xLabel="T+" xFmt={tf} height={180} series={[{ key: 'alt_km', name: 'altitude', color: PLANE.stream }]} /></Card>
          <Card title="Velocity (m/s)" plane="stream"><TimeChart data={tr} x="t" xLabel="T+" xFmt={tf} height={180} series={[
            { key: 'speed_ms', name: 'speed', color: SERIES[0] }, { key: 'v_tangential_ms', name: 'tangential', color: SERIES[1] }, { key: 'v_radial_ms', name: 'radial', color: SERIES[2] }]} /></Card>
          <Card title="Dynamic pressure Q (kPa)" plane="stream"><TimeChart data={tr} x="t" xLabel="T+" xFmt={tf} height={180}
            series={[{ key: 'q_kpa', name: 'Q', color: PLANE.actions }]} refPoint={maxQ ? { x: maxQ.t, y: maxQ.q, color: PLANE.actions, label: `Max-Q ${num(maxQ.q, 1)}` } : undefined} /></Card>
          <Card title="g-load" plane="stream"><TimeChart data={tr} x="t" xLabel="T+" xFmt={tf} height={180} series={[{ key: 'g_load', name: 'g', color: PLANE.teststand }]} /></Card>
          <Card title="Throttle" plane="stream"><TimeChart data={tr} x="t" xLabel="T+" xFmt={tf} height={180} series={[{ key: 'throttle', name: 'throttle (0-1)', color: SERIES[0] }]} /></Card>
          <Card title="Pitch (deg)" plane="stream"><TimeChart data={tr} x="t" xLabel="T+" xFmt={tf} height={180} series={[{ key: 'pitch_deg', name: 'pitch', color: SERIES[6] }]} /></Card>
        </div>
      ) : <Card><Empty title="This flight carried no telemetry trace" /></Card>}
      {bt.length > 1 && (
        <div className="grid g-2">
          <Card title="Booster altitude (km)" plane="stream"><TimeChart data={bt} x="t" xLabel="T+" xFmt={tf} height={170} series={[{ key: 'alt_km', name: 'booster altitude', color: SERIES[3] }]} /></Card>
          <Card title="Booster speed (m/s)" plane="stream"><TimeChart data={bt} x="t" xLabel="T+" xFmt={tf} height={170} series={[{ key: 'speed_ms', name: 'booster speed', color: SERIES[3] }]} /></Card>
        </div>
      )}
      <Card title="Flight events" plane="stream" dense>
        {f.events.length ? <ol className="events">{f.events.map((e, i) => <li key={i} className="mono small">{e}</li>)}</ol> : <Empty title="No events listed" />}
      </Card>
    </div>
  )
}
