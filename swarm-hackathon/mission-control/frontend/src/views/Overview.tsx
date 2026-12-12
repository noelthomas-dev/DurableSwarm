import type { Overview } from '../api'
import { TimeChart } from '../components/charts'
import { AlertList, Card, Empty, Loading, Meter, Stat, Tag } from '../components/ui'
import { KIND_LABEL, KIND_PLANE, PLANE, STATUS, isProblem, money, num, pct, summarize } from '../format'
import { useApi } from '../live'

export function OverviewView() {
  const { data: ov, error } = useApi<Overview>('/api/overview', ['packet', 'poll:whoami', 'poll:leaderboard', 'poll:health', 'gap'], 1000)
  if (!ov) return <Loading error={error} />
  const nevDelta = ov.nev_hist.length > 1 ? ov.nev_hist[ov.nev_hist.length - 1].nev - ov.nev_hist[0].nev : null
  const nevSpan = ov.nev_hist.length > 1 ? ov.nev_hist[ov.nev_hist.length - 1].tick - ov.nev_hist[0].tick : 0
  const wx = ov.weather
  const ing = ov.ingestor
  const creditUse = ov.credit_limit ? (ov.credit_debt ?? 0) / ov.credit_limit : null
  return (
    <div className="grid g-overview">
      <div className="kpis span-all">
        <Stat label="Cash" plane="markets" value={money(ov.cash)} sub={`credit ${money(ov.credit_debt)} / ${money(ov.credit_limit)}`} tone={ov.cash !== null && ov.cash < 250000 ? 'bad' : undefined} />
        <Stat label="Net economic value" plane="markets" value={money(ov.nev)}
          sub={nevDelta === null ? 'Δ needs 2 whoami polls' : <span className={Math.abs(nevDelta) < 1 ? '' : nevDelta > 0 ? 'up' : 'down'}>{money(nevDelta, { sign: true })} over {nevSpan} ticks</span>} />
        <Stat label="Rank (NEV)" plane="discovery" value={<>{ov.rank ?? '—'}<span className="faint small"> of {ov.companies}</span></>}
          sub={ov.reached_orbit ? 'reached orbit ✓' : 'not yet in orbit'} />
        <Stat label="Home weather" plane="actions"
          value={<span className={`wx wx-${wx?.clearance ?? 'na'}`}>{wx?.clearance ?? '—'}</span>}
          sub={wx ? `${wx.spaceport_id} · wind ${num(wx.wind_shear_ms, 0)} m/s · ltg ${pct(wx.lightning_risk)}${wx.next_clear_eta_ticks ? ` · clear in ${wx.next_clear_eta_ticks}t` : ''}` : 'waiting for telemetry_pulse'} />
        <Stat label="Revenue (cumulative)" plane="markets" value={money((ov.beamed_power_revenue_usd ?? 0) + (ov.orbital_compute_revenue_usd ?? 0))}
          sub={`power ${money(ov.beamed_power_revenue_usd)} · compute ${money(ov.orbital_compute_revenue_usd)}`} />
        <Stat label="Fleet" plane="actions" value={ov.fleet.length} sub={`${ov.in_transit_count ?? 0} in transit · ${ov.command_queue_len ?? 0} cmds queued`} />
      </div>

      <Card title="Alerts" className="span-2 alerts-card" right={<span className="faint">{ov.alerts.length} active</span>}>
        <AlertList alerts={ov.alerts} max={8} />
        <div className="subhead">Deadlines</div>
        {ov.obligations.length || ov.closing_rfps.length ? (
          <table className="t">
            <tbody>
              {ov.obligations.map((o) => (
                <tr key={o.rfp_id}>
                  <td><Tag tone={o.ticks_left <= 20 ? 'bad' : 'warn'}>we owe</Tag></td>
                  <td>{o.title}</td>
                  <td className="num mono">{money(o.award_usd)}</td>
                  <td className={`num mono ${o.ticks_left <= 20 ? 'bad' : 'warn'}`}>deliver in {o.ticks_left}t</td>
                </tr>
              ))}
              {ov.closing_rfps.map((r) => (
                <tr key={r.rfp_id}>
                  <td><Tag plane="markets">{r.we_bid ? 'bid in' : 'RFP open'}</Tag></td>
                  <td>{r.title} <span className="faint small">· {r.bid_count ?? 0} bids</span></td>
                  <td className="num mono">{money(r.ceiling_usd)}</td>
                  <td className={`num mono ${r.ticks_to_bid_deadline <= 5 ? 'warn' : ''}`}>bids close in {r.ticks_to_bid_deadline}t</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="faint small">No delivery obligations and no RFPs closing soon.</div>}
      </Card>

      <Card title="Ingestor" plane="stream" right={<a href="#/health">details →</a>}>
        <div className="kv">
          <span>state</span><b className={ing.state === 'streaming' ? 'ok' : 'bad'}>{ing.state}</b>
          <span>epoch / seq</span><b className="mono">{ing.stream_epoch ?? '—'} / {ing.last_seq}</b>
          <span>seq lag</span><b className={(ing.seq_lag ?? 0) > 5 ? 'warn' : ''}>{ing.seq_lag ?? '—'}</b>
          <span>packets/s</span><b>{num(ing.packets_per_sec, 1)}</b>
          <span>last packet</span><b className={(ing.last_packet_age_s ?? 0) > 5 ? 'warn' : ''}>{ing.last_packet_age_s === null ? '—' : `${num(ing.last_packet_age_s, 1)} s ago`}</b>
          <span title="counters since this process started; the alert above covers the database">gaps this run (lost)</span><b className={ing.gap_seqs_unrecoverable ? 'warn' : ''}>{ing.gaps_detected} ({ing.gap_seqs_unrecoverable})</b>
          <span>DSN snapshots</span><b title="metered cold-recovery pulls used in the current window / free quota">compact {ing.dsn.compact_used}/{ing.dsn.compact_free} · full {ing.dsn.full_used}/{ing.dsn.full_free} · paid {ing.dsn.paid_calls}</b>
        </div>
      </Card>

      <Card title="Cash & credit debt" plane="markets" className="span-2">
        {ov.finance.length > 1 ? (
          <TimeChart data={ov.finance} x="tick" xLabel="tick" height={190} yFmt={(v) => money(v)}
            series={[{ key: 'cash', name: 'cash', color: PLANE.markets }, { key: 'credit_debt', name: 'credit debt', color: STATUS.bad, dash: '4 3' }]} />
        ) : <Empty title="No cash history yet">Filled from telemetry_pulse packets (one per tick).</Empty>}
      </Card>

      <Card title="Leaderboard" plane="discovery" right={<a href="#/rivals">rivals →</a>} dense>
        {ov.leaderboard.length ? (
          <table className="t">
            <tbody>
              {ov.leaderboard.map((r) => (
                <tr key={r.company_id} className={r.me ? 'me' : ''}>
                  <td className="num">{r.rank}</td>
                  <td>{r.name}{r.me ? <Tag plane="stream">us</Tag> : null}</td>
                  <td className="num mono">{money(r.nev)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <Empty title="No leaderboard yet">Polled from /v1/leaderboard every 5 ticks.</Empty>}
      </Card>

      <Card title="Fleet" plane="actions" className="span-2" right={<a href="#/fleet">fleet →</a>} dense>
        {ov.fleet.length ? (
          <table className="t">
            <thead><tr><th>assembly</th><th>node</th><th>link</th><th>health</th><th className="num">fuel t</th><th className="num">bus K</th><th>status</th></tr></thead>
            <tbody>
              {ov.fleet.map((a) => (
                <tr key={a.assembly_id} className={a.has_fault || a.fault_flag ? 'row-bad' : ''}>
                  <td>{a.label ?? a.assembly_id}</td>
                  <td className="mono">{a.node_id}{a.in_transit ? <Tag plane="actions">transit</Tag> : null}</td>
                  <td><LinkTier t={a.link_tier} /></td>
                  <td>{a.health !== null ? <Meter v={a.health} /> : <span>{a.health_bucket ?? '—'}</span>}</td>
                  <td className="num">{num(a.fuel_t, 1)}</td>
                  <td className="num">{num(a.bus_temp_k, 0)}</td>
                  <td>{a.has_fault || a.fault_flag ? <Tag tone="bad">fault</Tag> : a.status ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <Empty title="No assemblies reported">Assemblies appear in each tick's telemetry_pulse.</Empty>}
      </Card>

      <Card title="Credit used" plane="markets">
        <div style={{ padding: '6px 0' }}><Meter v={creditUse} warn={0.5} bad={0.8} invert /></div>
        <div className="faint small">{money(ov.credit_debt)} of {money(ov.credit_limit)} limit (rises to $2.5M after first orbit)</div>
        <div className="kv" style={{ marginTop: 10 }}>
          <span>server</span><b className="mono small">{ov.api_url}</b>
          <span>world</span><b className="mono small">{ov.world_id ?? '—'}</b>
          <span>tick length</span><b>{ov.tick_ms ? `${num(ov.tick_ms, 0)} ms` : '—'}</b>
        </div>
      </Card>

      <Card title="Latest activity" plane="stream" className="span-all" right={<a href="#/log">full log →</a>} dense>
        {ov.recent.length ? (
          <table className="t">
            <tbody>
              {ov.recent.map((r) => (
                <tr key={`${r.stream_epoch}:${r.seq}`} className={isProblem(r.kind, r.data) ? 'row-bad' : ''}>
                  <td className="num mono faint">t{r.tick}</td>
                  <td><Tag plane={KIND_PLANE[r.kind]}>{KIND_LABEL[r.kind] ?? r.kind}</Tag></td>
                  <td className="ellipsis">{summarize(r.kind, r.data)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <Empty title="Nothing but telemetry so far">Receipts, flights, fills, events and DMs show here as they stream in. Submit an action to see one.</Empty>}
      </Card>
    </div>
  )
}

export function LinkTier({ t }: { t: string | null }) {
  if (!t) return <span className="faint">—</span>
  const tone = t === 'high_gain_pass' ? 'ok' : t === 'low_rate_beacon' ? 'warn' : 'bad'
  const label = t === 'high_gain_pass' ? 'high-gain' : t === 'low_rate_beacon' ? 'beacon' : t === 'occluded_blackout' ? 'blackout' : t
  return <Tag tone={tone} title={t}>{label}</Tag>
}
