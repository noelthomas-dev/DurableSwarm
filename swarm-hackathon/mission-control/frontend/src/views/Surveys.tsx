import { Fragment, useState } from 'react'
import type { Cell, SurveysResp } from '../api'
import { Card, Empty, Loading, Tag } from '../components/ui'
import { num, pct } from '../format'
import { useApi } from '../live'

// single-hue sequential ramp (teal = stream plane), light->dark by grade
function frac(v: number, min: number, max: number): number {
  return max > min ? Math.min(1, Math.max(0, (v - min) / (max - min))) : 0.5
}

function shade(x: number): string {
  return `rgba(45,212,191,${(0.1 + 0.85 * x).toFixed(3)})`
}

/** Most informative grade to show first: water_ice if present, else the one with the largest relative spread. */
function pickGrade(cells: Cell[], grades: string[]): string | undefined {
  if (grades.includes('water_ice')) return 'water_ice'
  let best: string | undefined
  let bestCv = -1
  for (const g of grades) {
    const vs = cells.map((c) => c.grades[g] ?? 0)
    const mean = vs.reduce((a, b) => a + b, 0) / Math.max(1, vs.length)
    const sd = Math.sqrt(vs.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(1, vs.length))
    const cv = mean > 0 ? sd / mean : 0
    if (cv > bestCv) {
      bestCv = cv
      best = g
    }
  }
  return best
}

function CellMap({ cells, grade }: { cells: Cell[]; grade: string }) {
  const lats = [...new Set(cells.map((c) => c.lat_deg))].sort((a, b) => b - a)
  const lons = [...new Set(cells.map((c) => c.lon_deg))].sort((a, b) => a - b)
  const vals = cells.map((c) => c.grades[grade] ?? 0)
  const max = Math.max(...vals)
  const min = Math.min(...vals)
  const at = new Map(cells.map((c) => [`${c.lat_deg}|${c.lon_deg}`, c]))
  return (
    <div className="cellmap" style={{ gridTemplateColumns: `60px repeat(${lons.length}, minmax(44px, 1fr))` }}>
      <div />
      {lons.map((l) => <div key={l} className="cm-h mono">{num(l, 1)}°</div>)}
      {lats.map((la) => (
        <Fragment key={la}>
          <div className="cm-h mono">{num(la, 1)}°</div>
          {lons.map((lo) => {
            const c = at.get(`${la}|${lo}`)
            const v = c?.grades[grade] ?? null
            const x = v === null ? 0 : frac(v, min, max)
            return (
              <div key={`${la}|${lo}`} className="cm-c" style={{ background: v === null ? 'transparent' : shade(x), color: x > 0.55 ? '#0d1117' : undefined, textShadow: x > 0.55 ? 'none' : undefined }}
                title={c ? `${grade} ${pct(v ?? 0, 2)} · slope ${num(c.terrain_slope_deg, 1)}° · boulders ${pct(c.boulder_hazard)} · sun ${pct(c.horizon_sun_mask)} · σ ${num(c.noise_sigma, 2)}` : 'not scanned'}>
                {v === null ? '' : pct(v, 1)}
                {c && (c.boulder_hazard ?? 0) > 0.3 ? <span className="cm-warn">⚠</span> : null}
              </div>
            )
          })}
        </Fragment>
      ))}
    </div>
  )
}

export function SurveysView() {
  const { data, error } = useApi<SurveysResp>('/api/surveys', ['packet:recon_geoscan', 'packet:assay_discovery'], 2000)
  const [body, setBody] = useState<string | null>(null)
  const [grade, setGrade] = useState<string | null>(null)
  if (!data) return <Loading error={error} />
  const bodies = [...new Set(data.cells.map((c) => c.body_id))]
  const b = body ?? bodies[0] ?? null
  const cells = data.cells.filter((c) => c.body_id === b)
  const grades = [...new Set(cells.flatMap((c) => Object.keys(c.grades)))].sort()
  const g = grade && grades.includes(grade) ? grade : pickGrade(cells, grades)
  return (
    <div className="grid g-1">
      <Card title="Geoscan cells" plane="stream"
        right={bodies.length ? (
          <div className="filters">
            <select value={b ?? ''} onChange={(e) => setBody(e.target.value)}>{bodies.map((x) => <option key={x}>{x}</option>)}</select>
            <select value={g ?? ''} onChange={(e) => setGrade(e.target.value)}>{grades.map((x) => <option key={x}>{x}</option>)}</select>
          </div>
        ) : null}>
        {cells.length && g ? (
          <>
            <div className="faint small" style={{ marginBottom: 8 }}>Latest scan per cell; brighter = higher {g} grade (scaled min→max on screen). ⚠ = boulder hazard &gt; 30%. Hover for slope, sun mask, noise.</div>
            <CellMap cells={cells} grade={g} />
          </>
        ) : (
          <Empty title="No geoscan data yet">
            recon_geoscan packets arrive when a scan_surface_swathe buffer flushes during a high-gain pass. They are not in any snapshot,
            so the ingestor persists them immediately — anything that arrived while we were connected is here.
          </Empty>
        )}
      </Card>
      <div className="grid g-2">
        <Card title={`Assay discoveries (${data.assays.length})`} plane="stream" dense>
          {data.assays.length ? (
            <table className="t">
              <thead><tr><th className="num">tick</th><th>node</th><th className="num">survey lvl</th><th>deposits</th><th>quirk</th></tr></thead>
              <tbody>
                {data.assays.map((a) => (
                  <tr key={`${a.stream_epoch}:${a.seq}`}>
                    <td className="num mono">{a.tick}</td><td className="mono">{a.node_id}</td><td className="num">{a.survey_level}{a.direct_survey ? '' : ' (remote)'}</td>
                    <td className="small">{Object.entries(a.revealed_deposits).map(([k, v]) => `${k} ${pct(v, 1)}`).join(', ')}</td>
                    <td>{a.discovered_quirk ? <Tag plane="stream">{a.discovered_quirk}</Tag> : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <Empty title="No assays yet">assay_discovery packets arrive when a node's survey level advances.</Empty>}
        </Card>
        <Card title={`Scan downlinks (${data.scans.length})`} plane="stream" dense>
          {data.scans.length ? (
            <table className="t">
              <thead><tr><th className="num">tick</th><th>body</th><th className="num">cells</th><th className="num">pass kbps</th></tr></thead>
              <tbody>{data.scans.map((s) => <tr key={`${s.stream_epoch}:${s.seq}`}><td className="num mono">{s.tick}</td><td>{s.body_id}</td><td className="num">{s.cells_count}</td><td className="num">{num(s.pass_bandwidth_kbps, 0)}</td></tr>)}</tbody>
            </table>
          ) : <Empty title="No downlinks yet" />}
        </Card>
      </div>
    </div>
  )
}
