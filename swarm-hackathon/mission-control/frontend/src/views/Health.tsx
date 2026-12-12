import { Fragment } from 'react'
import type { HealthResp } from '../api'
import { Card, Empty, Loading, Stat, Tag } from '../components/ui'
import { ago, num } from '../format'
import { useApi, useLive } from '../live'

export function HealthView() {
  const { data, error } = useApi<HealthResp>('/api/health', ['ingestor', 'gap', 'epoch_reset', 'poll'], 1000)
  const { wsConnected } = useLive()
  if (!data) return <Loading error={error} />
  const i = data.ingestor
  const d = i.dsn
  return (
    <div className="grid g-1">
      <div className="kpis">
        <Stat label="Stream state" plane="stream" value={<span className={i.state === 'streaming' ? 'ok' : 'bad'}>{i.state}</span>} sub={i.connected_since ? `connected ${ago(i.connected_since)}` : i.last_error ?? ''} />
        <Stat label="Epoch / cursor" plane="stream" value={<span className="mono">{i.stream_epoch ?? '—'} / {i.last_seq}</span>} sub={`server latest ${i.server_latest_seq ?? '—'} · lag ${i.seq_lag ?? '—'}`} tone={(i.seq_lag ?? 0) > 5 ? 'warn' : undefined} />
        <Stat label="Throughput" plane="stream" value={`${num(i.packets_per_sec, 1)} pkt/s`} sub={`last packet ${i.last_packet_age_s === null ? '—' : `${num(i.last_packet_age_s, 1)} s ago`} · tick ${i.last_tick ?? '—'}`} />
        <Stat label="Gaps" plane="stream" value={i.gaps_detected} sub={`${i.gap_seqs_recovered} seqs recovered · ${i.gap_seqs_unrecoverable} lost`} tone={i.gap_seqs_unrecoverable ? 'warn' : 'ok'} />
        <Stat label="DSN snapshots (window)" plane="teststand" value={<span className="mono">{d.compact_used}/{d.compact_free} · {d.full_used}/{d.full_free}</span>}
          sub={`compact/${d.compact_window_ticks}t · full/${d.full_window_ticks}t · ${d.total_calls} total · ${d.paid_calls} paid`} />
        <Stat label="Database" plane="mcp" value={`${num(data.db.packets, 0)} pkts`} sub={<span title={data.db.path}>{num(data.db.size_mb, 1)} MB · {data.db.path.split('/').slice(-2).join('/')}</span>} />
      </div>
      <div className="grid g-2">
        <Card title="Counters" plane="stream" dense>
          <div className="kv">
            {(['packets_received', 'inserted', 'duplicates', 'backfill_calls', 'backfill_packets', 'lagged_frames', 'reconnects', 'epoch_resets', 'hello_frames'] as const).map((k) => (
              <Fragment key={k}><span>{k.replace(/_/g, ' ')}</span><b className="mono">{num(i[k], 0)}</b></Fragment>
            ))}
            <span>server</span><b className="mono small">{i.api_url}</b>
            <span>UI push channel</span><b className={wsConnected ? 'ok' : 'bad'}>{wsConnected ? `connected (${data.bus_subscribers} clients)` : 'disconnected'}</b>
            <span>last error</span><b className="small">{i.last_error ?? 'none'}</b>
          </div>
        </Card>
        <Card title="Pollers (free endpoints only)" plane="discovery" dense>
          <table className="t">
            <thead><tr><th>endpoint</th><th className="num">every</th><th className="num">last tick</th><th>last ok</th><th className="num">ok / err</th><th className="num">ms</th><th>error</th></tr></thead>
            <tbody>
              {data.polls.map((p) => (
                <tr key={p.endpoint} className={p.last_error ? 'row-bad' : ''}>
                  <td className="mono">{p.path}</td><td className="num">{p.cadence_ticks}t</td><td className="num">{p.last_tick ?? '—'}</td>
                  <td>{ago(p.last_ok_at)}</td><td className="num">{p.ok_count} / {p.error_count}</td><td className="num">{num(p.last_latency_ms, 0)}</td>
                  <td className="small">{p.last_error ?? ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="faint small" style={{ padding: 8 }}>/v1/company/state and /v1/company/telemetry are never polled: they are DSN-metered and used only for one cold-recovery pull at bootstrap, epoch reset, or a lost gap — and only inside the free quota.</div>
        </Card>
      </div>
      <div className="grid g-2">
        <Card title="Gaps" plane="stream" dense>
          {data.gaps.length ? (
            <table className="t">
              <thead><tr><th>epoch</th><th>seqs</th><th>reason</th><th className="num">tick</th><th className="num">recovered</th><th>result</th></tr></thead>
              <tbody>
                {data.gaps.map((g) => (
                  <tr key={g.id}><td className="num">{g.stream_epoch}</td><td className="mono">{g.from_seq}–{g.to_seq}</td><td>{g.reason}</td><td className="num">{g.detected_tick ?? '—'}</td>
                    <td className="num">{g.recovered_count}/{g.to_seq - g.from_seq + 1}</td><td>{g.unrecoverable ? <Tag tone="bad">lost</Tag> : <Tag tone="ok">backfilled</Tag>}</td></tr>
                ))}
              </tbody>
            </table>
          ) : <Empty title="No gaps detected">Every seq since we connected has been persisted in order.</Empty>}
        </Card>
        <Card title="Stream epochs" plane="stream" dense>
          <table className="t">
            <thead><tr><th>epoch</th><th>first seen</th><th>previous</th></tr></thead>
            <tbody>{data.epochs.map((e) => <tr key={e.stream_epoch}><td className="num">{e.stream_epoch}</td><td>{ago(e.first_seen_at)}</td><td className="small">{e.previous_epoch !== null ? `epoch ${e.previous_epoch} at seq ${e.previous_last_seq}` : 'first boot'}</td></tr>)}</tbody>
          </table>
        </Card>
      </div>
    </div>
  )
}
