import { useMemo, useState } from 'react'
import { postJson, type Card } from '../api'
import { useActor } from '../actor'
import { agentPlane, CATEGORY_LABEL, CATEGORY_PLANE, CLASS_LABEL, pct, ticksToTime, URGENCY_LABEL, usd } from '../format'

type Sort = 'score' | 'rank' | 'deadline' | 'new'
const OPEN = new Set(['new', 'ranked', 'planned', 'awaiting_approval'])
const CLASS_TAG: Record<string, string> = { auto: 'tag-agent', coordinator: 'tag-coordinator', human: 'tag-human', never: 'tag-bad' }

export function Board({ cards, tick, tickMs, onOpenRun, onOpenPlan }: {
  cards: Card[]
  tick: number | null
  tickMs: number
  onOpenRun: (id: string) => void
  onOpenPlan: (id: string) => void
}) {
  const [sort, setSort] = useState<Sort>('score')
  const [cat, setCat] = useState<string>('all')
  const [showClosed, setShowClosed] = useState(false)
  const cats = useMemo(() => Array.from(new Set(cards.map((c) => c.category))).sort(), [cards])
  const shown = useMemo(() => {
    let list = cards.filter((c) => (showClosed ? c.status !== 'invalid' : OPEN.has(c.status)))
    if (cat !== 'all') list = list.filter((c) => c.category === cat)
    const by: Record<Sort, (a: Card, b: Card) => number> = {
      score: (a, b) => b.score - a.score,
      rank: (a, b) => (a.coord_rank ?? 999) - (b.coord_rank ?? 999) || b.score - a.score,
      deadline: (a, b) => a.expires_tick - b.expires_tick,
      new: (a, b) => b.created_at - a.created_at,
    }
    return [...list].sort(by[sort])
  }, [cards, sort, cat, showClosed])
  const openCount = cards.filter((c) => OPEN.has(c.status)).length
  const invalid = cards.filter((c) => c.status === 'invalid').length
  return (
    <section className="panel board" aria-label="Opportunity board">
      <div className="board-head">
        <h2>
          Opportunity board <span className="h-sub">{openCount} open{invalid ? ` · ${invalid} rejected by validation (hidden)` : ''}</span>
        </h2>
        <div className="board-controls">
          <label>
            Sort
            <select value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
              <option value="score">EV × urgency</option>
              <option value="rank">Coordinator rank</option>
              <option value="deadline">Deadline</option>
              <option value="new">Newest</option>
            </select>
          </label>
          <label className="check">
            <input type="checkbox" checked={showClosed} onChange={(e) => setShowClosed(e.target.checked)} /> show closed
          </label>
        </div>
      </div>
      <div className="chips" role="tablist" aria-label="Filter by domain">
        <button className={`chip ${cat === 'all' ? 'chip-on' : ''}`} onClick={() => setCat('all')}>All</button>
        {cats.map((c) => (
          <button key={c} className={`chip tag-${CATEGORY_PLANE[c] ?? 'mcp'} ${cat === c ? 'chip-on' : ''}`} onClick={() => setCat(c)}>
            {CATEGORY_LABEL[c] ?? c}
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <div className="empty">
          {openCount === 0
            ? 'No open opportunities. Monitor agents post cards here when they find something in the game data (mission-control). Expired and decided cards are under "show closed".'
            : 'Nothing matches this filter.'}
        </div>
      ) : (
        <div className="cards">
          {shown.map((c) => (
            <OpportunityCard key={c.card_id} c={c} tick={tick} tickMs={tickMs} onOpenRun={onOpenRun} onOpenPlan={onOpenPlan} />
          ))}
        </div>
      )}
    </section>
  )
}

function OpportunityCard({ c, tick, tickMs, onOpenRun, onOpenPlan }: {
  c: Card
  tick: number | null
  tickMs: number
  onOpenRun: (id: string) => void
  onOpenPlan: (id: string) => void
}) {
  const { actor, needName } = useActor()
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const [asking, setAsking] = useState(false)
  const [question, setQuestion] = useState('')
  const [confirm, setConfirm] = useState('')
  const e = c.estimate ?? { est_nev_delta_usd: 0, p_success: 0, cost_usd: 0, downside_usd: 0 }
  const ev = e.est_nev_delta_usd * e.p_success
  const left = tick !== null ? c.expires_tick - tick : null
  const ttl = Math.max(1, c.expires_tick - c.created_tick)
  const frac = left !== null ? Math.max(0, Math.min(1, left / ttl)) : 1
  const open = OPEN.has(c.status)
  const plane = CATEGORY_PLANE[c.category] ?? 'mcp'
  const acts = c.proposed_actions ?? []
  const info = acts.length === 0 && (c.kind === 'finding' || c.kind === 'prediction')
  const decide = async (what: 'approve' | 'reject') => {
    if (!actor) return needName()
    setBusy(true)
    setMsg(null)
    try {
      const r = await postJson<{ path?: string; plan_id?: string }>(`/cards/${c.card_id}/${what}`, { actor, note: '', confirm: confirm || null })
      setMsg(what === 'approve' ? `Approved: ${r.path ?? ''}${r.plan_id ? ` (${r.plan_id})` : ''}` : 'Rejected')
    } catch (err) {
      setMsg(String(err))
    } finally {
      setBusy(false)
    }
  }
  const ask = async () => {
    if (!actor) return needName()
    setBusy(true)
    try {
      await postJson(`/cards/${c.card_id}/ask`, { actor, question: question || 'Is this worth doing now? Draft a concrete plan.' })
      setMsg('Asked the coordinator (jumps the LLM queue). Its plan will appear under Decisions.')
      setAsking(false)
      setQuestion('')
    } catch (err) {
      setMsg(String(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <article className={`ocard plane plane-${plane} ${c.urgency === 'now' && open ? 'ocard-urgent' : ''} ${!open ? 'ocard-closed' : ''}`}>
      <div className="ocard-top">
        <span className={`tag tag-${plane}`}>{CATEGORY_LABEL[c.category] ?? c.category}</span>
        <span className="tag">{c.kind.replace('_', ' ')}</span>
        <span className={`tag tag-${agentPlane(c.source_agent)}`}>{c.source_agent}</span>
        {c.coord_rank !== null && <span className="tag tag-coordinator" title={c.coord_note ?? ''}>coordinator #{c.coord_rank}</span>}
        <span className="grow" />
        <span className={`status status-${c.status}`}>{c.status.replace(/_/g, ' ')}</span>
      </div>
      <h3 className="ocard-title">{c.title}</h3>
      <p className="ocard-summary">{c.summary}</p>
      <div className="metrics">
        <div className="metric metric-ev" title="expected value = est. NEV delta × p(success)">
          <span className="m-label">EV</span>
          <span className="m-value">{usd(ev)}</span>
        </div>
        <div className="metric"><span className="m-label">NEV Δ</span><span className="m-value">{usd(e.est_nev_delta_usd)}</span></div>
        <div className="metric"><span className="m-label">p</span><span className="m-value">{pct(e.p_success)}</span></div>
        <div className="metric"><span className="m-label">cost</span><span className="m-value">{usd(e.cost_usd)}</span></div>
        <div className="metric"><span className="m-label">downside</span><span className="m-value fg-bad">{usd(e.downside_usd)}</span></div>
        <div className="metric"><span className="m-label">confidence</span><span className="m-value">{pct(c.confidence)}</span></div>
      </div>
      <div className={`deadline urg-${c.urgency}`}>
        <span className="urg">{URGENCY_LABEL[c.urgency]}</span>
        <div className="bar"><i style={{ width: `${frac * 100}%` }} /></div>
        <span className="mono">
          {left === null ? '' : left > 0 ? `expires in ${left} ticks (${ticksToTime(left, tickMs)})` : `deadline tick ${c.expires_tick}`}
        </span>
      </div>
      {c.recommended_action && (
        <div className="recommend">
          <span className="m-label">Recommended</span> {c.recommended_action}
        </div>
      )}
      {c.coord_note && <div className="coord-note">Coordinator: {c.coord_note}</div>}
      {acts.length > 0 && (
        <div className="actions-list">
          <span className="m-label">Proposed actions</span>
          {acts.map((a, i) => (
            <code key={i} className="action-chip" title={JSON.stringify(a, null, 1)}>
              <b>{a.kind}</b> {Object.entries(a).filter(([k]) => k !== 'kind').map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : String(v)}`).join(' ')}
            </code>
          ))}
        </div>
      )}
      <details className="evidence" open>
        <summary>Evidence ({(c.evidence ?? []).length}) · from {c.run_id ? <button className="link" onClick={(ev2) => { ev2.preventDefault(); onOpenRun(c.run_id!) }}>{c.run_id}</button> : 'a human'}{c.version > 1 ? ` · updated ×${c.version - 1}` : ''}</summary>
        <ul>
          {(c.evidence ?? []).map((x, i) => (
            <li key={i}>
              <span className="src">{x.source}</span> <code>{x.db_ref}</code>
              {x.field ? <> · {x.field} = <b className="mono">{typeof x.value === 'object' ? JSON.stringify(x.value) : String(x.value ?? '')}</b></> : null}
              {x.observed_tick !== null && x.observed_tick !== undefined ? <span className="dim"> @ tick {x.observed_tick}</span> : null}
            </li>
          ))}
        </ul>
      </details>
      <div className="decide">
        {!info && <span className={`tag ${CLASS_TAG[c.approval_class] ?? ''}`} title={c.approval_reason}>{CLASS_LABEL[c.approval_class]}</span>}
        <span className="reason dim" title={c.approval_reason}>{info ? 'information only: no action proposed' : c.approval_reason}</span>
        {c.plan_id && (
          <button className="link" onClick={() => onOpenPlan(c.plan_id!)}>plan {c.plan_id}</button>
        )}
      </div>
      {open && (
        <div className="decide-buttons">
          {c.approval_class === 'never' && (
            <input className="confirm-input" placeholder="type CONFIRM" value={confirm} onChange={(ev2) => setConfirm(ev2.target.value)} />
          )}
          <button className={`btn ${info ? 'btn-primary' : 'btn-approve'}`} disabled={busy || c.status === 'planned'} onClick={() => decide('approve')}
            title={acts.length ? 'Approve: these exact actions go to the executor' : info ? 'Information only: mark as seen' : 'Approve in principle: the coordinator drafts a plan, which you approve next'}>
            {c.status === 'planned' ? 'Plan being drafted…' : c.plan_id && c.status === 'awaiting_approval' ? `Approve ${c.plan_id}` : acts.length ? 'Approve & execute' : info ? 'Acknowledge' : 'Approve → plan'}
          </button>
          <button className="btn btn-reject" disabled={busy} onClick={() => decide('reject')}>Reject</button>
          <button className="btn btn-ask" disabled={busy} onClick={() => setAsking((v) => !v)}>Ask coordinator</button>
        </div>
      )}
      {asking && (
        <div className="ask-box">
          <input autoFocus placeholder="Question for the coordinator (optional)" value={question} onChange={(ev2) => setQuestion(ev2.target.value)}
            onKeyDown={(ev2) => ev2.key === 'Enter' && ask()} />
          <button className="btn btn-ask" onClick={ask} disabled={busy}>Send</button>
        </div>
      )}
      {c.decided_by && <div className="dim small">Decided by {c.decided_by}{c.decision_note ? `: ${c.decision_note}` : ''}</div>}
      {msg && <div className="msg">{msg}</div>}
    </article>
  )
}
