import { useState } from 'react'
import { postJson, type Idea, type Plan, type Status } from '../api'
import { useActor } from '../actor'
import { ago, CATEGORY_LABEL, CLASS_LABEL, ticksToTime, usd } from '../format'
import { StepsView } from './Plans'

export function Decisions({ plans, ideas, status, onOpenPlan, onOpenRun }: {
  plans: Plan[]
  ideas: Idea[]
  status: Status | null
  onOpenPlan: (id: string) => void
  onOpenRun: (id: string) => void
}) {
  const waiting = plans.filter((p) => p.status === 'awaiting_approval')
  const memo = status?.coordinator_memo
  return (
    <section className="panel decisions" aria-label="Decisions">
      <h2>Decisions needed <span className={`count ${waiting.length ? 'count-hot' : ''}`}>{waiting.length}</span></h2>
      {waiting.length === 0 ? (
        <div className="empty small">No plan is waiting for approval. Plans from the coordinator (or from approved cards) land here.</div>
      ) : (
        waiting.map((p) => <PlanDecision key={p.plan_id} p={p} tick={status?.tick ?? null} tickMs={status?.tick_ms ?? 1000} onOpenPlan={onOpenPlan} />)
      )}
      <InFlight plans={plans} onOpenPlan={onOpenPlan} />
      {memo && (
        <div className="memo plane plane-coordinator">
          <div className="memo-head">
            <span className="tag tag-coordinator">coordinator memo</span>
            <span className="dim small">tick {memo.tick} · {ago(memo.ts)}</span>
            <button className="link small" onClick={() => onOpenRun(memo.run_id)}>thread</button>
          </div>
          <p>{memo.memo}</p>
        </div>
      )}
      <IdeaBox ideas={ideas} onOpenPlan={onOpenPlan} />
    </section>
  )
}

function PlanDecision({ p, tick, tickMs, onOpenPlan }: { p: Plan; tick: number | null; tickMs: number; onOpenPlan: (id: string) => void }) {
  const { actor, needName } = useActor()
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const [confirm, setConfirm] = useState('')
  const left = tick !== null ? p.expires_tick - tick : null
  const decide = async (what: 'approve' | 'reject') => {
    if (!actor) return needName()
    setBusy(true)
    setMsg(null)
    try {
      await postJson(`/plans/${p.plan_id}/${what}`, { actor, note: '', confirm: confirm || null })
    } catch (e) {
      setMsg(String(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <article className="plan-decision plane plane-human">
      <div className="ocard-top">
        <span className="tag tag-human">{CLASS_LABEL[p.approval_class]}</span>
        <span className={`tag ${p.source === 'coordinator' ? 'tag-coordinator' : ''}`}>{p.source}</span>
        <span className="grow" />
        <button className="link mono small" onClick={() => onOpenPlan(p.plan_id)}>{p.plan_id}</button>
      </div>
      <h3 className="ocard-title">{p.title}</h3>
      <div className="plan-figures">
        <span>NEV Δ <b>{usd(p.est_nev_delta_usd)}</b></span>
        <span>downside <b className="fg-bad">{usd(p.downside_usd)}</b></span>
        {p.spend_cap_usd !== null && <span>spend cap <b>{usd(p.spend_cap_usd)}</b></span>}
        <span className={left !== null && left < 30 ? 'fg-bad' : ''}>
          {left === null ? '' : left > 0 ? `decide within ${ticksToTime(left, tickMs)}` : 'deadline passed'}
        </span>
      </div>
      {p.rationale && <p className="ocard-summary clamp" title="click to expand" onClick={(e) => e.currentTarget.classList.toggle('clamp')}>{p.rationale}</p>}
      <StepsView plan={p} compact />
      <div className="reason dim small">{p.approval_reason}</div>
      <div className="decide-buttons">
        {p.approval_class === 'never' && <input className="confirm-input" placeholder="type CONFIRM" value={confirm} onChange={(e) => setConfirm(e.target.value)} />}
        <button className="btn btn-approve" disabled={busy} onClick={() => decide('approve')}>Approve plan</button>
        <button className="btn btn-reject" disabled={busy} onClick={() => decide('reject')}>Reject</button>
      </div>
      {msg && <div className="msg">{msg}</div>}
    </article>
  )
}

function IdeaBox({ ideas, onOpenPlan }: { ideas: Idea[]; onOpenPlan: (id: string) => void }) {
  const { actor, needName } = useActor()
  const [text, setText] = useState('')
  const [category, setCategory] = useState('infra')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState<string | null>(null)
  const submit = async () => {
    if (!actor) return needName()
    if (text.trim().length < 3) return
    setBusy(true)
    try {
      await postJson('/ideas', { author: actor, text: text.trim(), category })
      setText('')
      setMsg('Sent. The coordinator turns it into a full plan (it jumps the LLM queue).')
    } catch (e) {
      setMsg(String(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="idea-box">
      <h3>Plan idea → coordinator</h3>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={3}
        placeholder="A nugget of a plan, e.g. “Rent Equatorial Pads' public pad at Alcantara for our 2nd launch and bid rfp-0641 with that capacity”"
        onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) submit() }} />
      <div className="idea-row">
        <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Domain">
          {Object.entries(CATEGORY_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <button className="btn btn-primary" disabled={busy || text.trim().length < 3} onClick={submit}>Send idea</button>
      </div>
      {msg && <div className="msg small">{msg}</div>}
      {ideas.length > 0 && (
        <ul className="idea-list">
          {ideas.slice(0, 6).map((i) => (
            <li key={i.idea_id}>
              <span className="tag tag-human">{i.author}</span> {i.text.slice(0, 90)}{i.text.length > 90 ? '…' : ''}
              <span className="dim small"> · {i.status}</span>
              {i.plan_id && <button className="link small" onClick={() => onOpenPlan(i.plan_id!)}> → {i.plan_id}</button>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

const FLIGHT_TAG: Record<string, string> = { executing: 'tag-actions', approved: 'tag-human', done: 'tag-ok', failed: 'tag-bad', aborted: 'tag-bad' }

function InFlight({ plans, onOpenPlan }: { plans: Plan[]; onOpenPlan: (id: string) => void }) {
  const recent = plans.filter((p) => ['approved', 'executing', 'done', 'failed', 'aborted'].includes(p.status)).slice(0, 5)
  if (recent.length === 0) return null
  return (
    <div className="inflight">
      <h3>Approved → executor</h3>
      <ul>
        {recent.map((p) => {
          const steps = p.exec?.steps ?? []
          const okSteps = steps.filter((s) => s.status === 'ok').length
          const receipts = steps.reduce((n, s) => n + s.receipts.length, 0)
          const last = steps.flatMap((s) => s.receipts).slice(-1)[0]
          return (
            <li key={p.plan_id}>
              <button className="link" onClick={() => onOpenPlan(p.plan_id)}>{p.title}</button>
              <div className="small dim">
                <span className={`tag ${FLIGHT_TAG[p.status] ?? ''}`}>{p.exec_status ?? p.status}</span>{' '}
                by {p.approved_by ?? '—'} · steps {okSteps}/{(p.steps ?? []).length} · {receipts} receipt{receipts === 1 ? '' : 's'}
                {p.handoff_status && p.handoff_status !== 'accepted' ? <span className="fg-bad"> · handoff {p.handoff_status}</span> : null}
              </div>
              {last && <div className={`small receipt-line ${last.ok ? 'fg-ok' : 'fg-bad'}`}>receipt{last.receipt_tick ? ` @${last.receipt_tick}` : ''}: {last.summary}</div>}
            </li>
          )
        })}
      </ul>
    </div>
  )
}
