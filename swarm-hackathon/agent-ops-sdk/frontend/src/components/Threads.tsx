import { useMemo, useState } from 'react'
import type { RunDetail, RunSummary } from '../api'
import { agentPlane, clock, llmUsd, ms, num } from '../format'
import { useLiveQuery } from '../live'

function pretty(text: string | null | undefined): string {
  if (!text) return ''
  const i = text.indexOf('{')
  if (i >= 0) {
    try {
      const head = text.slice(0, i)
      const tailIdx = text.lastIndexOf('}')
      const obj: unknown = JSON.parse(text.slice(i, tailIdx + 1))
      return head + JSON.stringify(obj, null, 2) + text.slice(tailIdx + 1)
    } catch {
      return text
    }
  }
  return text
}

export function ThreadsTab({ selected, onSelect, agents }: { selected: string | null; onSelect: (id: string) => void; agents: string[] }) {
  const [agent, setAgent] = useState('')
  const list = useLiveQuery<RunSummary[]>(`/threads?limit=200${agent ? `&agent=${agent}` : ''}`, ['runs'], 10000)
  const runs = list.data ?? []
  const current = selected ?? runs[0]?.run_id ?? null
  const detail = useLiveQuery<RunDetail>(current ? `/threads/${current}` : null, ['runs'], 0)
  return (
    <div className="split">
      <div className="split-list">
        <div className="list-filter">
          <select value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Filter by agent">
            <option value="">all agents</option>
            {agents.map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
          <span className="dim small">{runs.length} runs</span>
        </div>
        <table className="tbl">
          <thead><tr><th>Run</th><th>Status</th><th>Latency</th><th>Tokens in/out</th><th>Would $</th></tr></thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.run_id} className={r.run_id === current ? 'sel' : ''} onClick={() => onSelect(r.run_id)}>
                <td>
                  <span className={`tag tag-${agentPlane(r.agent)}`}>{r.agent}</span>
                  <div className="dim small">{clock(r.enqueued_at)} · tick {r.tick} · {r.trigger_kind}</div>
                </td>
                <td><span className={`tag ${r.status === 'ok' ? 'tag-ok' : r.status === 'invalid' || r.status === 'error' ? 'tag-bad' : 'tag-warn'}`}>{r.status}</span>{r.repaired ? <span className="dim small"> repaired</span> : null}</td>
                <td className="mono small">{ms(r.latency_ms)}<div className="dim">wait {ms(r.queue_wait_ms)}</div></td>
                <td className="mono small">{num(r.input_tokens + r.cached_tokens)}/{num(r.output_tokens)}</td>
                <td className="mono small">{llmUsd(r.would_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="split-detail">{detail.data ? <RunView r={detail.data} /> : <div className="empty small">Select a run.</div>}</div>
    </div>
  )
}

function RunView({ r }: { r: RunDetail }) {
  const user = useMemo(() => pretty(r.user_prompt), [r.user_prompt])
  const out = useMemo(() => pretty(r.raw_output), [r.raw_output])
  return (
    <div className="run-view">
      <div className="ocard-top">
        <span className={`tag tag-${agentPlane(r.agent)}`}>{r.agent}</span>
        <span className="mono small">{r.run_id}</span>
        <span className={`tag ${r.status === 'ok' ? 'tag-ok' : 'tag-bad'}`}>{r.status}</span>
      </div>
      <div className="kv">
        <span>provider / model</span><span className="mono small">{r.provider} · {r.model} <span className="dim">(priced as {r.would_model})</span></span>
        <span>trigger</span><span>{r.trigger_kind} · tick {r.tick} · priority {r.priority}</span>
        <span>inputs</span><span className="mono small">{r.inputs_summary}</span>
        <span>timing</span><span>queued {clock(r.enqueued_at)} · waited {ms(r.queue_wait_ms)} · ran {ms(r.latency_ms)}</span>
        <span>tokens</span><span className="mono small">in {num(r.input_tokens)} · cached {num(r.cached_tokens)} · out {num(r.output_tokens)}</span>
        <span>cost</span><span className="mono small">actual {llmUsd(r.usd)} · would {llmUsd(r.would_usd)}</span>
        {r.error && (<><span>error</span><span className="fg-bad">{r.error}</span></>)}
        <span>produced</span>
        <span>
          {r.cards.map((c) => <span key={c.card_id} className="tag" title={c.title}>{c.card_id} ({c.status})</span>)}
          {r.plans.map((p) => <span key={p.plan_id} className="tag tag-coordinator" title={p.title}>{p.plan_id} ({p.status})</span>)}
          {r.cards.length + r.plans.length === 0 && <span className="dim">nothing</span>}
        </span>
      </div>
      <h4>LLM calls ({r.calls.length})</h4>
      <table className="tbl small">
        <thead><tr><th>#</th><th>purpose</th><th>ok</th><th>latency</th><th>in</th><th>cached</th><th>out</th><th>would $</th></tr></thead>
        <tbody>
          {r.calls.map((c) => (
            <tr key={c.id}><td>{c.id}</td><td>{c.purpose}</td><td>{c.ok ? 'ok' : <span className="fg-bad">{c.error}</span>}</td><td>{ms(c.latency_ms)}</td>
              <td>{num(c.input_tokens)}</td><td>{num(c.cached_tokens)}</td><td>{num(c.output_tokens)}</td><td>{llmUsd(c.would_usd)}</td></tr>
          ))}
        </tbody>
      </table>
      <details><summary>System prompt (static, cacheable) · {num(r.system_prompt.length)} chars</summary><pre className="pre">{r.system_prompt}</pre></details>
      <details open><summary>Input context (user turn) · {num(r.user_prompt.length)} chars</summary><pre className="pre">{user}</pre></details>
      <details open><summary>Model output</summary><pre className="pre">{out || '(none)'}</pre></details>
    </div>
  )
}
