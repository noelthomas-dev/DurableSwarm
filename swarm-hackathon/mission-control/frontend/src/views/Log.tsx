import { Fragment, useState } from 'react'
import type { LogItem } from '../api'
import { Card, Empty, Json, Loading, Tag } from '../components/ui'
import { KIND_LABEL, KIND_PLANE, isProblem, summarize } from '../format'
import { useApi } from '../live'

const KINDS = ['event', 'action_receipt', 'flight_playback', 'order_fill', 'command_queued', 'dm_received', 'recon_geoscan', 'assay_discovery', 'telemetry_pulse']

export function LogView() {
  const [kinds, setKinds] = useState<string[]>(KINDS.filter((k) => k !== 'telemetry_pulse'))
  const [problems, setProblems] = useState(false)
  const [q, setQ] = useState('')
  const [open, setOpen] = useState<string | null>(null)
  const params = new URLSearchParams({ kinds: kinds.join(','), limit: '400' })
  if (problems) params.set('severity', 'problems')
  if (q.trim()) params.set('q', q.trim())
  const { data, error } = useApi<{ items: LogItem[] }>(kinds.length ? `/api/log?${params}` : null, ['packet'], 1500)
  const toggle = (k: string) => setKinds(kinds.includes(k) ? kinds.filter((x) => x !== k) : [...kinds, k])
  return (
    <Card title="Events, receipts & stream log" plane="stream"
      right={<span className="faint">every non-telemetry packet, newest first · click a row for the raw JSON</span>} dense>
      <div className="filters bar">
        {KINDS.map((k) => (
          <button key={k} className={`chip-btn ${kinds.includes(k) ? 'on' : ''} plane-${KIND_PLANE[k]}`} onClick={() => toggle(k)}>
            {KIND_LABEL[k]}
          </button>
        ))}
        <label className="check"><input type="checkbox" checked={problems} onChange={(e) => setProblems(e.target.checked)} /> problems only</label>
        <input placeholder="search text / ids" value={q} onChange={(e) => setQ(e.target.value)} style={{ minWidth: 220 }} />
      </div>
      {!kinds.length ? <Empty title="No kinds selected">Pick at least one packet kind above.</Empty> : !data ? <Loading error={error} /> : data.items.length ? (
        <table className="t clickable">
          <thead><tr><th className="num">tick</th><th className="num">seq</th><th>kind</th><th>summary</th><th>via</th></tr></thead>
          <tbody>
            {data.items.map((r) => {
              const k = `${r.stream_epoch}:${r.seq}`
              return (
                <Fragment key={k}>
                  <tr className={isProblem(r.kind, r.data) ? 'row-bad' : ''} onClick={() => setOpen(open === k ? null : k)}>
                    <td className="num mono">{r.tick}</td>
                    <td className="num mono faint">{r.seq}</td>
                    <td><Tag plane={KIND_PLANE[r.kind]}>{KIND_LABEL[r.kind] ?? r.kind}</Tag></td>
                    <td>{summarize(r.kind, r.data)}</td>
                    <td className="faint small">{r.source === 'http_backfill' ? 'backfill' : 'ws'}</td>
                  </tr>
                  {open === k && <tr><td colSpan={5}><Json v={r.data} /></td></tr>}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      ) : <Empty title={problems || q ? 'Nothing matches these filters' : 'No packets of these kinds yet'}>
        {problems ? 'No failed receipts, warning events or failed flights — good.' : 'Packets arrive over the stream as actions execute; telemetry pulses are hidden by default.'}
      </Empty>}
    </Card>
  )
}
