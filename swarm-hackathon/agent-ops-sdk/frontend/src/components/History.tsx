import { useState } from 'react'
import { postJson, type ApprovalRow, type EventRow, type StandingOrder } from '../api'
import { useActor } from '../actor'
import { clock } from '../format'

const ACTION_TAG: Record<string, string> = {
  approve: 'tag-human', approve_in_principle: 'tag-human', reject: 'tag-bad', expire: 'tag-warn', auto_approve: 'tag-coordinator',
  handoff: 'tag-actions', handoff_rejected: 'tag-bad', exec_done: 'tag-ok', exec_failed: 'tag-bad', exec_aborted: 'tag-bad',
  ask_coordinator: 'tag-coordinator', submit: 'tag-human',
}

export function ApprovalsTab({ rows }: { rows: ApprovalRow[] }) {
  return (
    <table className="tbl">
      <thead><tr><th>Time</th><th>Tick</th><th>Who</th><th>Action</th><th>Target</th><th>Note</th></tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.id}>
            <td className="mono small">{clock(r.ts)}</td><td className="mono small">{r.tick ?? '—'}</td>
            <td>{r.actor}</td>
            <td><span className={`tag ${ACTION_TAG[r.action] ?? ''}`}>{r.action.replace(/_/g, ' ')}</span></td>
            <td className="mono small">{r.target_type} {r.target_id}</td>
            <td className="small clip-2">{r.note}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export function EventsTab({ rows }: { rows: EventRow[] }) {
  return (
    <ul className="feed">
      {rows.map((e) => (
        <li key={e.id} className={`sev-${e.severity}`}>
          <span className="mono small dim">{clock(e.ts)} · {e.tick ?? '—'}</span>
          <span className="tag">{e.kind}</span>
          <span>{e.message}</span>
        </li>
      ))}
    </ul>
  )
}

export function StandingOrdersTab({ orders, kinds }: { orders: StandingOrder[]; kinds: string[] }) {
  const { actor, needName } = useActor()
  const [name, setName] = useState('')
  const [allowed, setAllowed] = useState('')
  const [maxPerHour, setMax] = useState(2)
  const [bounds, setBounds] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  const create = async () => {
    if (!actor) return needName()
    try {
      const pb: unknown = bounds.trim() ? JSON.parse(bounds) : {}
      await postJson('/standing-orders', {
        name, allowed_kinds: allowed.split(/[ ,]+/).filter(Boolean), max_per_hour: maxPerHour, param_bounds: pb, created_by: actor,
      })
      setName('')
      setAllowed('')
      setBounds('')
      setMsg('Created.')
    } catch (e) {
      setMsg(String(e))
    }
  }
  const toggle = async (o: StandingOrder) => {
    if (!actor) return needName()
    await postJson(`/standing-orders/${o.order_id}/${o.enabled ? 'disable' : 'enable'}`, { actor })
  }
  return (
    <div className="orders">
      <p className="dim small">
        Standing orders are pre-approved envelopes (spec §6) for when nobody is at the keyboard (after 3:00 PM tools-down).
        A coordinator plan whose actions all fit an enabled order (kinds, numeric bounds, rate) is approved by that order; the plan shows which order authorized it.
        Orders never authorize scrap/delete or weather_override.
      </p>
      <table className="tbl">
        <thead><tr><th>Order</th><th>Allowed kinds</th><th>Bounds</th><th>Max/h</th><th>Uses</th><th>By</th><th /></tr></thead>
        <tbody>
          {orders.map((o) => (
            <tr key={o.order_id}>
              <td><b>{o.name}</b><div className="mono small dim">{o.order_id}</div></td>
              <td className="mono small">{(o.allowed_kinds ?? []).join(', ')}</td>
              <td className="mono small">{JSON.stringify(o.param_bounds ?? {})}</td>
              <td>{o.max_per_hour}</td><td>{o.uses.length}</td><td>{o.created_by}</td>
              <td><button className="btn-xs" onClick={() => toggle(o)}>{o.enabled ? 'disable' : 'enable'}</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {orders.length === 0 && <div className="empty small">No standing orders.</div>}
      <h4>New standing order</h4>
      <div className="order-form">
        <input placeholder="name, e.g. relaunch compute kit when clear" value={name} onChange={(e) => setName(e.target.value)} />
        <input placeholder="allowed kinds, e.g. launch_transit refuel_assembly" value={allowed} onChange={(e) => setAllowed(e.target.value)} list="kinds" />
        <datalist id="kinds">{kinds.map((k) => <option key={k} value={k} />)}</datalist>
        <input placeholder='bounds JSON, e.g. {"launch_transit": {"launch_azimuth_deg": [40, 50]}}' value={bounds} onChange={(e) => setBounds(e.target.value)} />
        <label className="small">max/hour <input type="number" min={0} max={60} value={maxPerHour} onChange={(e) => setMax(Number(e.target.value))} /></label>
        <button className="btn btn-primary" onClick={create} disabled={name.length < 3 || !allowed.trim()}>Create</button>
      </div>
      {msg && <div className="msg small">{msg}</div>}
    </div>
  )
}
