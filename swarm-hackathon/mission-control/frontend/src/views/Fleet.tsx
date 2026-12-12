import type { FleetResp } from '../api'
import { Card, Empty, Loading, Meter, Spark, Tag } from '../components/ui'
import { PLANE, STATUS, ago, num } from '../format'
import { useApi } from '../live'
import { LinkTier } from './Overview'

export function FleetView() {
  const { data, error } = useApi<FleetResp>('/api/fleet', ['packet:telemetry_pulse', 'packet:command_queued', 'snapshot'], 1500)
  if (!data) return <Loading error={error} />
  const snap = data.snapshot
  const transits = snap?.transits ?? []
  return (
    <div className="grid g-1">
      <Card title={`Assemblies (${data.assemblies.length})`} plane="actions"
        right={<span className="faint">live from telemetry_pulse · tick {data.tick} · columns depend on link tier</span>} dense>
        {data.assemblies.length ? (
          <table className="t">
            <thead>
              <tr>
                <th>assembly</th><th>blueprint</th><th>node</th><th>link tier</th><th>health</th><th>health trend</th>
                <th className="num">fuel t</th><th>fuel trend</th><th className="num">battery kWh</th><th className="num">power</th>
                <th className="num">bus K</th><th>temp trend</th><th>fault</th><th>status</th><th className="num">next pass</th>
              </tr>
            </thead>
            <tbody>
              {data.assemblies.map((a) => {
                const h = data.history[a.assembly_id] ?? []
                const fault = a.has_fault || a.fault_flag
                const hot = a.bus_temp_k !== null && (a.bus_temp_k > 380 || a.bus_temp_k < 200)
                return (
                  <tr key={a.assembly_id} className={fault || a.alive === 0 ? 'row-bad' : ''}>
                    <td><b>{a.label ?? a.assembly_id}</b><div className="faint mono small">{a.assembly_id}</div></td>
                    <td className="mono small">{a.blueprint_id ?? '—'}</td>
                    <td className="mono">{a.node_id}{a.in_transit ? <> <Tag plane="actions">in transit</Tag></> : null}</td>
                    <td><LinkTier t={a.link_tier} /></td>
                    <td>{a.health !== null ? <Meter v={a.health} /> : a.health_bucket ?? (a.alive === 0 ? <Tag tone="bad">dead</Tag> : '—')}</td>
                    <td style={{ width: 90 }}><Spark data={h} k="health" color={PLANE.actions} domain={[0, 1]} /></td>
                    <td className="num">{num(a.fuel_t, 2)}</td>
                    <td style={{ width: 90 }}><Spark data={h} k="fuel_t" color={PLANE.actions} /></td>
                    <td className="num">{num(a.battery_kwh, 1)}</td>
                    <td className="num">{a.power_ratio !== null ? num(a.power_ratio, 2) : a.power_ok === null ? '—' : a.power_ok ? 'ok' : <span className="bad">low</span>}</td>
                    <td className={`num ${hot ? 'bad' : ''}`}>{num(a.bus_temp_k, 0)}</td>
                    <td style={{ width: 90 }}><Spark data={h} k="bus_temp_k" color={hot ? STATUS.bad : PLANE.stream} /></td>
                    <td>{fault ? <Tag tone="bad">FAULT</Tag> : <span className="faint">none</span>}</td>
                    <td>{a.status ?? '—'}</td>
                    <td className="num">{a.next_pass_tick ?? '—'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        ) : <Empty title="No assemblies yet">Each tick's telemetry_pulse lists our assemblies. If this stays empty the stream is down — see the Ingestor view.</Empty>}
      </Card>

      <div className="grid g-2">
        <Card title={`In transit (${transits.length})`} plane="actions"
          right={snap ? <span className="faint">from {snap.endpoint} snapshot @ tick {snap.tick} ({ago(snap.fetched_at)}) — not live</span> : null} dense>
          {transits.length ? (
            <table className="t">
              <thead><tr><th>transit</th><th>assembly</th><th>from → to</th><th>mode</th><th className="num">depart</th><th className="num">arrive</th><th className="num">ticks left</th></tr></thead>
              <tbody>
                {transits.map((t) => (
                  <tr key={t.transit_id}>
                    <td className="mono">{t.transit_id}</td><td className="mono">{t.assembly_id}</td>
                    <td className="mono">{t.from_node} → {t.to_node}</td><td>{t.transfer_mode}</td>
                    <td className="num">{t.depart_tick}</td><td className="num">{t.arrival_tick}</td>
                    <td className="num">{t.arrival_tick - data.tick}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <Empty title={snap ? 'Nothing in transit at last snapshot' : 'No state snapshot yet'}>
              Transit details only come from the DSN-metered cold-recovery snapshot (taken once at boot / epoch reset, free quota only).
              The live count is in the top bar: {data.assemblies.filter((a) => a.in_transit).length} assemblies flagged in_transit right now.
            </Empty>
          )}
        </Card>

        <Card title="Store-and-forward commands" plane="actions" dense>
          {data.commands_queued.length ? (
            <table className="t">
              <thead><tr><th>command</th><th>target</th><th className="num">queued</th><th className="num">pass</th><th className="num">executes</th></tr></thead>
              <tbody>
                {data.commands_queued.map((c) => (
                  <tr key={`${c.stream_epoch}:${c.seq}`}>
                    <td className="mono">{c.command_id}</td><td className="mono">{c.target_node}</td>
                    <td className="num">{c.tick}</td><td className="num">{c.queued_for_pass_tick}</td>
                    <td className={`num ${c.execute_tick >= data.tick ? 'warn' : 'faint'}`}>{c.execute_tick}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <Empty title="No queued off-Earth commands">command_queued packets appear when an action targets an off-Earth node outside its high-gain pass.</Empty>}
        </Card>
      </div>

      {snap && (
        <div className="grid g-2">
          <Card title="Inventories (last snapshot)" plane="markets" dense>
            {snap.inventories && Object.keys(snap.inventories).length ? (
              <table className="t">
                <thead><tr><th>node</th><th>commodity</th><th className="num">t</th></tr></thead>
                <tbody>
                  {Object.entries(snap.inventories).flatMap(([node, inv]) =>
                    Object.entries(inv).map(([c, q]) => (
                      <tr key={`${node}:${c}`}><td className="mono">{node}</td><td>{c}</td><td className="num">{num(q, 2)}</td></tr>
                    )),
                  )}
                </tbody>
              </table>
            ) : <Empty title="Empty inventories">at snapshot tick {snap.tick}</Empty>}
          </Card>
          <Card title="Programs & blueprints (last snapshot)" plane="actions" dense>
            <div className="kv">
              <span>blueprints</span><b className="mono small">{snap.blueprints.join(', ') || '—'}</b>
              <span>flight programs</span><b className="mono small">{(snap.flight_programs ?? []).map((p) => `${p.name} (${p.phase})`).join(', ') || 'none uploaded'}</b>
              <span>pads</span><b>{(snap.pads ?? []).length}</b>
              <span>kits</span><b>{(snap.kits ?? []).length}</b>
              <span>open orders</span><b>{(snap.orders ?? []).length}</b>
              <span>snapshot reason</span><b>{snap.reason}</b>
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
