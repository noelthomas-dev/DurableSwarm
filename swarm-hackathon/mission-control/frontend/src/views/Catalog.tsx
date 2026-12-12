import { useState } from 'react'
import type { CatalogResp, Spaceport } from '../api'
import { Card, Empty, Loading, Segmented, Tag } from '../components/ui'
import { PLANE, money, num, pct } from '../format'
import { useApi } from '../live'

type Tab = 'spaceports' | 'modules' | 'commodities' | 'nodes' | 'blueprints' | 'recipes'

/** Compass strip 0..360°: the shaded arc is the legal launch-azimuth corridor. */
function Corridor({ sp }: { sp: Spaceport }) {
  const w = 160
  const x = (d: number) => (d / 360) * w
  const segs: [number, number][] = sp.min_azimuth_deg <= sp.max_azimuth_deg
    ? [[sp.min_azimuth_deg, sp.max_azimuth_deg]]
    : [[sp.min_azimuth_deg, 360], [0, sp.max_azimuth_deg]]
  return (
    <svg width={w} height={16} className="corridor" aria-label={`azimuth ${sp.min_azimuth_deg}–${sp.max_azimuth_deg}°`}>
      <rect x={0} y={6} width={w} height={4} rx={2} fill="#2d3540" />
      {segs.map(([a, b]) => <rect key={a} x={x(a)} y={3} width={Math.max(2, x(b) - x(a))} height={10} rx={2} fill={PLANE.actions} />)}
      {[90, 180, 270].map((d) => <line key={d} x1={x(d)} x2={x(d)} y1={0} y2={16} stroke="#46505d" />)}
    </svg>
  )
}

export function CatalogView() {
  const { data, error } = useApi<CatalogResp>('/api/catalog', ['poll:catalog'], 5000)
  const [tab, setTab] = useState<Tab>('spaceports')
  const [q, setQ] = useState('')
  if (!data) return <Loading error={error} />
  if (!data.loaded) return <Card title="Catalog"><Empty title="Catalog not loaded yet">GET /v1/catalog is fetched once at boot (and retried until it succeeds).</Empty></Card>
  const m = (s: string) => !q || s.toLowerCase().includes(q.toLowerCase())
  return (
    <Card title={`World catalog · ${data.catalog_version ?? ''}`} plane="discovery"
      right={
        <div className="filters">
          <Segmented value={tab} onChange={setTab} options={[
            { v: 'spaceports', label: `spaceports (${data.spaceports.length})` }, { v: 'modules', label: `modules (${data.modules.length})` },
            { v: 'commodities', label: `commodities (${data.commodities.length})` }, { v: 'nodes', label: `nodes (${data.nodes.length})` },
            { v: 'blueprints', label: `blueprints (${data.blueprints.length})` }, { v: 'recipes', label: `recipes (${data.recipes.length})` }]} />
          <input placeholder="filter" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      } dense>
      {tab === 'spaceports' && (
        <table className="t">
          <thead><tr><th>spaceport</th><th>region</th><th>type</th><th className="num">lat</th><th className="num">lon</th><th>azimuth corridor (0–360°)</th><th className="num">min°</th><th className="num">max°</th>
            <th className="num">clear wx</th><th className="num">mfg ×</th><th className="num">prop ×</th></tr></thead>
          <tbody>
            {data.spaceports.filter((s) => m(`${s.id} ${s.name} ${s.region}`)).map((s) => (
              <tr key={s.id}>
                <td><b>{s.name}</b><div className="faint mono small">{s.id}</div></td><td>{s.region}</td><td>{s.archetype}</td>
                <td className="num">{num(s.lat_deg, 2)}</td><td className="num">{num(s.lon_deg, 2)}</td>
                <td><Corridor sp={s} /></td><td className="num">{s.min_azimuth_deg}</td><td className="num">{s.max_azimuth_deg}</td>
                <td className="num">{pct(s.base_clear_weather_prob)}</td><td className="num">{num(s.manufacturing_cost_mult, 2)}</td><td className="num">{num(s.propellant_cost_mult, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {tab === 'modules' && (
        <table className="t">
          <thead><tr><th>module</th><th>category</th><th className="num">dry t</th><th className="num">draw kW</th><th className="num">gen kW</th><th className="num">reject kW</th><th className="num">cost</th><th>vacuum only</th><th>description</th></tr></thead>
          <tbody>
            {data.modules.filter((x) => m(`${x.kind} ${x.category} ${x.description}`)).map((x) => (
              <tr key={x.kind}><td className="mono">{x.kind}</td><td><Tag plane="actions">{x.category}</Tag></td><td className="num">{num(x.dry_mass_t, 1)}</td>
                <td className="num">{num(x.power_draw_kw, 1)}</td><td className="num">{num(x.power_gen_kw, 1)}</td><td className="num">{num(x.heat_rejection_kw, 1)}</td>
                <td className="num mono">{money(x.build_cost_usd)}</td><td>{x.vacuum_only ? 'yes' : ''}</td><td className="small">{x.description}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      {tab === 'commodities' && (
        <table className="t">
          <thead><tr><th>commodity</th><th>category</th><th className="num">Earth mid $/t</th><th>export curve</th><th className="num">export $/t</th><th>buyable on Earth</th></tr></thead>
          <tbody>
            {data.commodities.filter((x) => m(`${x.id} ${x.category}`)).map((x) => (
              <tr key={x.id}><td className="mono">{x.id}</td><td>{x.category}</td><td className="num mono">{money(x.earth_mid_price_usd_per_t, { compact: false })}</td>
                <td>{x.export_curve ?? '—'}</td><td className="num mono">{money(x.export_price_usd_per_t, { compact: false })}</td><td>{x.earth_buyable ? 'yes' : 'no'}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      {tab === 'nodes' && (
        <table className="t">
          <thead><tr><th>node</th><th>name</th><th>kind</th><th>body</th><th className="num">alt km</th><th className="num">incl°</th><th>hub</th><th>role</th></tr></thead>
          <tbody>
            {data.nodes.filter((x) => m(`${x.id} ${x.name} ${x.kind} ${x.body_id}`)).map((x) => (
              <tr key={x.id}><td className="mono">{x.id}</td><td>{x.name}</td><td>{x.kind}</td><td>{x.body_id}</td><td className="num">{num(x.altitude_km, 0)}</td>
                <td className="num">{num(x.inclination_deg, 1)}</td><td>{x.market_hub ? <Tag plane="markets">hub</Tag> : ''}</td><td className="small">{x.typical_role}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      {tab === 'blueprints' && (
        data.blueprints.length ? (
          <table className="t">
            <thead><tr><th>blueprint</th><th>stage</th><th>propellant</th><th className="num">prop t</th><th className="num">engines</th><th className="num">thrust kN/eng</th><th className="num">Isp vac s</th><th className="num">dry t</th><th>reusable</th></tr></thead>
            <tbody>
              {data.blueprints.filter((b) => m(`${b.id} ${b.name}`)).flatMap((b) => b.stages.map((s, i) => (
                <tr key={`${b.id}${i}`}><td>{i === 0 ? <><b>{b.name}</b><div className="faint mono small">{b.id}</div></> : ''}</td><td>{s.name}</td><td>{s.propellant}</td>
                  <td className="num">{num(s.propellant_mass_t, 1)}</td><td className="num">{s.engine_count}</td><td className="num">{num(s.thrust_per_engine_kn, 0)}</td>
                  <td className="num">{num(s.isp_vac_s, 1)}</td><td className="num">{num(s.dry_mass_t, 1)}</td><td>{s.reusable ? 'yes' : ''}</td></tr>
              )))}
            </tbody>
          </table>
        ) : <Empty title="No public blueprints" />
      )}
      {tab === 'recipes' && (
        <table className="t">
          <thead><tr><th>recipe</th><th>module</th><th>inputs</th><th>outputs</th><th className="num">kW</th><th>requires</th><th>env</th></tr></thead>
          <tbody>
            {data.recipes.filter((x) => m(`${x.id} ${x.name} ${x.module}`)).map((x) => (
              <tr key={x.id}><td><b>{x.name}</b><div className="faint mono small">{x.id}</div></td><td className="mono">{x.module}</td>
                <td className="small">{Object.entries(x.inputs).map(([k, v]) => `${v} ${k}`).join(', ') || '—'}</td>
                <td className="small">{Object.entries(x.outputs).map(([k, v]) => `${v} ${k}`).join(', ')}</td>
                <td className="num">{num(x.power_kw, 0)}</td><td className="mono small">{x.requires ?? '—'}</td><td>{x.environment}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  )
}
