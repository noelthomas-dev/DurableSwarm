import { useState } from 'react'
import { postJson, type Ledger } from '../api'
import { useActor } from '../actor'
import { agentPlane, ago, llmUsd, ms, num } from '../format'

const LINE_LABEL: Record<string, string> = {
  runtime: 'Runtime agents (monitors + coordinator)',
  deep_dive: 'Deep dives (crash diagnostician, Opus what-ifs)',
  build_phase: 'Claude Code build phase (manual entries)',
  reserve: 'Reserve (hard stop for new spend)',
}

export function BudgetTab({ ledger }: { ledger: Ledger | null }) {
  const { actor, needName } = useActor()
  const [line, setLine] = useState('build_phase')
  const [amount, setAmount] = useState('')
  const [note, setNote] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  if (!ledger) return <div className="empty">Loading ledger…</div>
  const b = ledger.budget
  const add = async () => {
    if (!actor) return needName()
    const usd = Number(amount)
    if (!(usd >= 0)) return
    try {
      await postJson('/budget/manual', { line, usd, note, actor })
      setAmount('')
      setNote('')
      setMsg('Recorded.')
    } catch (e) {
      setMsg(String(e))
    }
  }
  return (
    <div className="budget">
      <div className="budget-top">
        <div className="big-number">
          <span className="m-label">{b.basis === 'would' ? 'Would-cost so far (Anthropic prices)' : 'Spent so far'}</span>
          <span className="m-value">{llmUsd(b.spent_total)} <span className="dim">of ${b.total_cap}</span></span>
          <span className="dim small">
            LLM actual {llmUsd(b.llm_actual_usd)} · LLM would-cost {llmUsd(b.llm_would_usd)} · manual {llmUsd(b.manual_usd)} · provider {ledger.provider}
          </span>
        </div>
        <div className="lines">
          {b.lines.map((l) => {
            const f = l.cap ? Math.min(1, l.spent / l.cap) : 0
            return (
              <div key={l.line} className="line">
                <div className="line-head">
                  <span>{LINE_LABEL[l.line] ?? l.line}</span>
                  <span className="mono">{llmUsd(l.spent)} / ${l.cap}{l.hard ? ' · HARD STOP' : l.soft ? ' · soft limit' : ''}</span>
                </div>
                <div className={`bar bar-line ${l.hard ? 'bar-bad' : l.soft ? 'bar-warn' : ''}`}>
                  <i style={{ width: `${f * 100}%` }} />
                  <em style={{ left: '80%' }} title="soft limit 80%: heartbeats ×2, coordinator → Sonnet" />
                </div>
              </div>
            )
          })}
        </div>
      </div>
      <h4>Per agent</h4>
      <table className="tbl">
        <thead>
          <tr><th>Agent</th><th>Match-day model</th><th>Calls</th><th>Tokens in</th><th>Cached</th><th>Out</th><th>Actual $</th><th>Would $</th><th>Would $/h (avg)</th><th>Last hour</th><th>Avg latency</th><th>Errors</th></tr>
        </thead>
        <tbody>
          {ledger.per_agent.map((a) => (
            <tr key={a.agent}>
              <td><span className={`tag tag-${agentPlane(a.agent)}`}>{a.agent}</span></td>
              <td className="mono small">{a.match_day_model ?? '—'}</td>
              <td>{a.calls}</td><td>{num(a.input_tokens)}</td><td>{num(a.cached_tokens)}</td><td>{num(a.output_tokens)}</td>
              <td className="mono">{llmUsd(a.usd)}</td><td className="mono">{llmUsd(a.would_usd)}</td>
              <td className="mono">{llmUsd(a.would_usd_per_hour_avg)}</td><td className="mono">{llmUsd(a.would_usd_last_hour)}</td>
              <td>{ms(a.avg_latency_ms)}</td><td>{a.errors}</td>
            </tr>
          ))}
          <tr className="total">
            <td>Total</td><td /><td>{ledger.totals.calls}</td><td>{num(ledger.totals.input_tokens)}</td><td>{num(ledger.totals.cached_tokens)}</td>
            <td>{num(ledger.totals.output_tokens)}</td><td className="mono">{llmUsd(ledger.totals.usd)}</td><td className="mono">{llmUsd(ledger.totals.would_usd)}</td><td /><td /><td /><td />
          </tr>
        </tbody>
      </table>
      <div className="manual">
        <h4>Record spend outside this service (e.g. Claude Code console)</h4>
        <div className="idea-row">
          <select value={line} onChange={(e) => setLine(e.target.value)} aria-label="Budget line">
            {b.lines.map((l) => <option key={l.line} value={l.line}>{l.line}</option>)}
          </select>
          <input type="number" min="0" step="0.01" placeholder="USD" value={amount} onChange={(e) => setAmount(e.target.value)} />
          <input placeholder="note" value={note} onChange={(e) => setNote(e.target.value)} />
          <button className="btn btn-primary" onClick={add}>Add</button>
        </div>
        {msg && <div className="msg small">{msg}</div>}
        {ledger.manual.length > 0 && (
          <ul className="plain small">
            {ledger.manual.map((m) => <li key={m.id}>{ago(m.ts)} · {m.actor} · {m.line} · {llmUsd(m.usd)} · {m.note}</li>)}
          </ul>
        )}
      </div>
    </div>
  )
}
