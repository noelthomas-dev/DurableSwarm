import { useState } from 'react'
import { postJson, type AgentStatus } from '../api'
import { useActor } from '../actor'
import { ago, llmUsd, ms } from '../format'

const STATUS_CLASS: Record<string, string> = {
  running: 'st-running',
  queued: 'st-queued',
  preparing: 'st-queued',
  idle: 'st-idle',
  disabled: 'st-off',
  budget_stop: 'st-bad',
}

export function AgentsPanel({ agents, onOpenRun }: { agents: AgentStatus[]; onOpenRun: (runId: string) => void }) {
  const { actor, needName } = useActor()
  const [err, setErr] = useState<string | null>(null)
  const act = async (a: AgentStatus, what: 'run' | 'enable' | 'disable') => {
    if (!actor) return needName()
    try {
      setErr(null)
      await postJson(`/agents/${a.agent}/${what}`, { actor })
    } catch (e) {
      setErr(String(e))
    }
  }
  return (
    <section className="panel agents-panel" aria-label="Agents">
      <h2>Agents <span className="h-sub">{agents.filter((a) => a.status === 'running').length} running</span></h2>
      {err && <div className="error-line">{err}</div>}
      <ul className="agent-list">
        {agents.map((a) => {
          const res = a.last_run?.result
          const made = res ? (res.created?.length ?? 0) + (res.updated?.length ?? 0) : 0
          return (
            <li key={a.agent} className={`agent plane ${a.role === 'coordinator' ? 'plane-coordinator' : 'plane-agent'} ${!a.enabled ? 'agent-off' : ''}`}>
              <div className="agent-top">
                <span className="agent-name">{a.title}</span>
                <span className={`st ${STATUS_CLASS[a.status] ?? ''}`}>{a.status.replace('_', ' ')}</span>
              </div>
              <div className="agent-model mono" title={`tonight: ${a.model} · match day: ${a.match_day_model}`}>
                {a.match_day_model.replace('claude-', '')}
                <span className="dim"> · tonight {a.model.replace('claude-', '')}</span>
              </div>
              <div className="agent-meta">
                {a.last_run ? (
                  <button className="link" onClick={() => onOpenRun(a.last_run!.run_id)} title="Open this run in the thread viewer">
                    last: {a.last_run.status} {ago(a.last_run.finished_at)}
                    {a.last_run.latency_ms ? ` · ${ms(a.last_run.latency_ms)}` : ''}
                    {res ? ` · ${made} card${made === 1 ? '' : 's'}` : ''}
                  </button>
                ) : (
                  <span className="dim">no runs yet</span>
                )}
              </div>
              <div className="agent-meta dim">
                {!a.enabled
                  ? 'disabled'
                  : a.role === 'coordinator'
                    ? `${a.coordinator_pending ? `${a.coordinator_pending} request(s) waiting · ` : ''}heartbeat ${a.ticks_to_heartbeat !== null ? `in ${Math.max(0, a.ticks_to_heartbeat)} ticks` : '—'}`
                    : a.pending_triggers > 0
                      ? `${a.pending_triggers} trigger(s): ${a.pending_kinds.join(', ')}`
                      : a.heartbeat_ticks
                        ? `heartbeat in ${a.ticks_to_heartbeat !== null ? Math.max(0, a.ticks_to_heartbeat) : '—'} ticks`
                        : `event-driven: ${a.triggers.slice(0, 2).join(', ') || 'none'}`}
                {a.budget_soft && <span className="tag tag-warn">budget 80%: heartbeat ×2</span>}
              </div>
              <div className="agent-foot">
                <span className="mono small nowrap" title="LLM calls · would-cost at the match-day model's price (· paid = actual Anthropic $)">
                  {a.calls} calls · {llmUsd(a.would_usd)}
                  {a.spend_usd > 0 && <> · paid {llmUsd(a.spend_usd)}</>}
                </span>
                <span className="agent-buttons">
                  {a.enabled && <button className="btn-xs" onClick={() => act(a, 'run')} disabled={a.status !== 'idle'} title="Run now (jumps the queue)">run</button>}
                  <button className="btn-xs" onClick={() => act(a, a.enabled ? 'disable' : 'enable')}>{a.enabled ? 'pause' : 'enable'}</button>
                </span>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
