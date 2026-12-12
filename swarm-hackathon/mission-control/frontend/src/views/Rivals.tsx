import type { LeaderboardResp } from '../api'
import { TimeChart, type SeriesDef } from '../components/charts'
import { Card, Empty, Loading, Tag } from '../components/ui'
import { SERIES, money } from '../format'
import { useApi } from '../live'

export function RivalsView() {
  const { data, error } = useApi<LeaderboardResp>('/api/leaderboard', ['poll:leaderboard'], 2000)
  if (!data) return <Loading error={error} />
  // colour follows the company (sorted id), never its rank; > 8 companies: the rest fold into gray
  const ids = [...data.companies].sort((a, b) => a.company_id.localeCompare(b.company_id))
  const color: Record<string, string> = {}
  ids.forEach((c, i) => (color[c.company_id] = i < SERIES.length ? SERIES[i] : '#6b7280'))
  const act = Object.fromEntries(data.activity.map((a) => [a.company_id, a]))
  const series: SeriesDef[] = ids.map((c) => ({ key: c.company_id, name: `${c.name}${c.me ? ' (us)' : ''}`, color: color[c.company_id], width: c.me ? 3.5 : 1.75 }))
  return (
    <div className="grid g-1">
      <Card title="Net economic value over time" plane="discovery" right={<span className="faint">/v1/leaderboard every 5 ticks · NEV = cash + escrow + appraised assets + stockpiles − debt</span>}>
        {data.series.length > 1 ? (
          <TimeChart data={data.series} x="tick" xLabel="tick" height={320} yFmt={(v) => money(v)} series={series} />
        ) : <Empty title="NEV history needs at least 2 leaderboard polls">One poll every 5 ticks; the chart fills in within ~10 s.</Empty>}
      </Card>
      <Card title={`Leaderboard (${data.latest.length} companies)`} plane="discovery" dense>
        {data.latest.length ? (
          <table className="t">
            <thead>
              <tr><th className="num">rank</th><th>company</th><th className="num">NEV</th><th className="num">NEV Δ/tick (60t)</th><th>orbit</th>
                <th className="num">assemblies</th><th className="num">off-Earth assets</th><th className="num">cash</th><th className="num">debt</th>
                <th className="num">trades seen</th><th className="num">listings</th><th className="num">comms</th></tr>
            </thead>
            <tbody>
              {data.latest.map((r) => {
                const a = act[r.company_id]
                const slope = a?.nev_per_tick ?? null
                return (
                  <tr key={r.company_id} className={r.me ? 'me' : ''}>
                    <td className="num"><b>{r.rank}</b></td>
                    <td><i className="dot" style={{ background: color[r.company_id] }} /> {r.name} {r.me ? <Tag plane="stream">us</Tag> : r.is_bot ? <Tag>bot</Tag> : null}
                      <div className="faint mono small">{r.company_id}</div></td>
                    <td className="num mono">{money(r.nev)}</td>
                    <td className={`num mono ${slope === null || Math.abs(slope) < 0.5 ? 'faint' : slope < 0 ? 'down' : 'up'}`}>{slope === null ? '—' : money(slope, { sign: true })}</td>
                    <td>{r.reached_orbit ? <Tag tone="ok">yes</Tag> : <span className="faint">no</span>}</td>
                    <td className="num">{r.assemblies ?? '—'}</td>
                    <td className="num">{r.off_earth_assets ?? '—'}</td>
                    <td className="num mono">{r.me ? money(r.cash_usd) : <span className="faint" title="redacted for rivals">hidden</span>}</td>
                    <td className="num mono">{r.me ? money(r.credit_debt) : <span className="faint">hidden</span>}</td>
                    <td className="num">{a?.trades_seen ?? 0}</td>
                    <td className="num">{a?.active_listings ?? 0}</td>
                    <td className="num">{a?.comms_sent ?? 0}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        ) : <Empty title="No leaderboard yet" />}
      </Card>
    </div>
  )
}
