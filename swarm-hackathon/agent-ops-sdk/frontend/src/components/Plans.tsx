import type { Plan } from '../api'
import { ago, CLASS_LABEL, usd } from '../format'

const EXEC_CLASS: Record<string, string> = {
  done: 'tag-ok', ok: 'tag-ok', failed: 'tag-bad', aborted: 'tag-bad', expired: 'tag-warn', rejected: 'tag-bad',
  running: 'tag-actions', queued: 'tag-actions', sent: 'tag-actions', waiting: '', executing: 'tag-actions',
  awaiting_approval: 'tag-human', approved: 'tag-human', invalid: 'tag-bad',
}

export function StepsView({ plan, compact = false }: { plan: Plan; compact?: boolean }) {
  const exec = new Map((plan.exec?.steps ?? []).map((s) => [s.step_name, s]))
  return (
    <ol className={`steps ${compact ? 'steps-compact' : ''}`}>
      {(plan.steps ?? []).map((s) => {
        const ex = exec.get(s.step_name)
        return (
          <li key={s.step_name}>
            <div className="step-head">
              <b className="mono">{s.step_name}</b>
              {s.target_tick !== null && <span className="dim small"> at tick {s.target_tick}</span>}
              {ex && <span className={`tag ${EXEC_CLASS[ex.status] ?? ''}`}>{ex.status}</span>}
              {ex?.attempts ? <span className="dim small"> attempt {ex.attempts}</span> : null}
            </div>
            {s.preconditions.length > 0 && <div className="dim small">when: {s.preconditions.join(' and ')}</div>}
            {s.actions.map((a, i) => (
              <code key={i} className="action-chip"><b>{a.kind}</b> {Object.entries(a).filter(([k]) => k !== 'kind').map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : String(v)}`).join(' ')}</code>
            ))}
            {!compact && <div className="dim small">confirm: {JSON.stringify(s.confirm)}</div>}
            {ex && ex.receipts.length > 0 && (
              <ul className="receipts">
                {ex.receipts.map((r, i) => (
                  <li key={i} className={r.ok ? 'fg-ok' : 'fg-bad'}>
                    receipt {r.ok ? 'ok' : 'FAILED'} · {r.kind ?? ''} {r.summary ?? ''}
                    {r.receipt_tick ? <span className="dim"> @ tick {r.receipt_tick}</span> : null}
                    {r.created_id ? <span className="dim"> → {r.created_id}</span> : null}
                  </li>
                ))}
              </ul>
            )}
            {ex?.idempotency_key && !compact && <div className="dim small mono">key {ex.idempotency_key}</div>}
          </li>
        )
      })}
    </ol>
  )
}

export function PlansTab({ plans, selected, onSelect, onOpenRun }: {
  plans: Plan[]
  selected: string | null
  onSelect: (id: string) => void
  onOpenRun: (id: string) => void
}) {
  const p = plans.find((x) => x.plan_id === selected) ?? plans[0]
  return (
    <div className="split">
      <div className="split-list">
        <table className="tbl">
          <thead>
            <tr><th>Plan</th><th>Status</th><th>Approved by</th><th>Executor</th></tr>
          </thead>
          <tbody>
            {plans.map((x) => (
              <tr key={x.plan_id} className={x.plan_id === p?.plan_id ? 'sel' : ''} onClick={() => onSelect(x.plan_id)}>
                <td><div className="mono small">{x.plan_id}</div><div className="clip">{x.title}</div></td>
                <td><span className={`tag ${EXEC_CLASS[x.status] ?? ''}`}>{x.status.replace('_', ' ')}</span></td>
                <td className="small">{x.approved_by ?? '—'}</td>
                <td className="small">{x.handoff_status ?? '—'}{x.exec_status ? ` · ${x.exec_status}` : ''}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {plans.length === 0 && <div className="empty small">No plans yet.</div>}
      </div>
      <div className="split-detail">
        {p ? (
          <div>
            <div className="ocard-top">
              <span className={`tag ${EXEC_CLASS[p.status] ?? ''}`}>{p.status}</span>
              <span className="tag tag-human">{CLASS_LABEL[p.approval_class]}</span>
              <span className="tag">{p.source}</span>
              {p.run_id && <button className="link small" onClick={() => onOpenRun(p.run_id!)}>thread {p.run_id}</button>}
            </div>
            <h3>{p.title}</h3>
            <p className="ocard-summary">{p.rationale}</p>
            <div className="plan-figures">
              <span>mission <b className="mono">{p.mission_id}</b></span>
              <span>NEV Δ <b>{usd(p.est_nev_delta_usd)}</b></span>
              <span>downside <b>{usd(p.downside_usd)}</b></span>
              <span>spend cap <b>{usd(p.spend_cap_usd)}</b></span>
              <span>expires tick <b>{p.expires_tick}</b></span>
            </div>
            {p.validation_error && <div className="error-line">Invalid: {p.validation_error}</div>}
            <div className="kv">
              <span>cards</span><span className="mono small">{(p.card_ids ?? []).join(', ') || '—'}</span>
              <span>idea</span><span className="mono small">{p.idea_id ?? '—'}</span>
              <span>authorized by</span><span>{p.authorized_by ?? '—'} {p.approved_at ? <span className="dim">({ago(p.approved_at)}, tick {p.approved_tick})</span> : null}</span>
              <span>handoff</span><span>{p.handoff_status ?? '—'} {p.handoff_error ? <span className="fg-bad">{p.handoff_error}</span> : null}</span>
              <span>executor</span><span>{p.exec_status ?? '—'} {p.exec?.error ? <span className="fg-bad">{p.exec.error}</span> : null}{p.exec?.finished_tick ? <span className="dim"> finished tick {p.exec.finished_tick}</span> : null}</span>
              <span>abort if</span><span className="mono small">{(p.abort_if ?? []).join('; ') || '—'}</span>
            </div>
            <StepsView plan={p} />
          </div>
        ) : (
          <div className="empty small">Select a plan.</div>
        )}
      </div>
    </div>
  )
}
