import { useEffect, useRef } from 'react'
import type { Status } from '../api'
import { useActor } from '../actor'
import { llmUsd, num } from '../format'
import { useLive } from '../live'
import type { MissionControl } from '../peerMc'

export function Header({ status, mc }: { status: Status | null; mc: MissionControl }) {
  const { connected } = useLive()
  const { actor, setActor, flash } = useActor()
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (flash) input.current?.focus()
  }, [flash])
  const q = status?.queue
  const b = status?.budget
  const provider = status?.provider ?? '…'
  const running = q?.running[0]
  return (
    <header className="topbar">
      <div className="brand">
        <span className="brand-mark" aria-hidden>◆</span>
        <div>
          <div className="brand-title">Agent Ops</div>
          <div className="brand-sub">Space Race · monitors → coordinator → you</div>
        </div>
      </div>
      <nav className="appswitch" aria-label="Team dashboards">
        <a className="as-i as-mc" href={mc.base} target="mission-control" rel="noreferrer"
          title={mc.reachable === false ? `mission-control not reachable at ${mc.base}` : `${mc.alerts} alert(s), ${mc.owed} delivery(ies) owed`}>
          <i className="as-dot" />Mission Control
          {mc.reachable === false ? <span className="as-off">offline</span>
            : mc.alerts > 0 ? <span className={`as-n ${mc.critical ? '' : 'as-n-warn'}`}>{mc.alerts}</span> : null} ↗
        </a>
        <span className="as-i as-ao as-on"><i className="as-dot" />Agent Ops</span>
      </nav>
      <div className="stat">
        <span className="stat-label">Tick</span>
        <span className="stat-value mono">{num(status?.tick)}</span>
        <span className="stat-sub">{status ? `${status.tick_ms} ms/tick` : ''}</span>
      </div>
      <div className="stat" title={status?.provider === 'local' ? 'Local OpenAI-compatible server; $ shown are what Anthropic would charge' : ''}>
        <span className="stat-label">LLM provider</span>
        <span className="stat-value">
          <span className={`pill ${provider === 'anthropic' ? 'pill-ok' : 'pill-dim'}`}>{provider}</span>
          {status?.local_model && <span className="mono small"> {status.local_model}</span>}
        </span>
        <span className="stat-sub">concurrency {q?.concurrency ?? '—'}{q && q.violations > 0 ? ` · ${q.violations} VIOLATIONS` : ''}</span>
      </div>
      <div className="stat queue-stat" title="Global LLM queue: one request at a time to the local model; coordinator and human-triggered calls jump ahead of monitors">
        <span className="stat-label">LLM queue</span>
        <span className="stat-value">
          <b className="mono">{q?.depth ?? 0}</b> waiting · {running ? <span className="fg-agent">{running.agent} {running.running_s.toFixed(0)}s</span> : <span className="dim">idle</span>}
        </span>
        <span className="stat-sub">
          {q ? `${q.completed} done · ${q.errors} err · ${q.timeouts} timeout · max in flight ${q.max_in_flight_observed}` : ''}
        </span>
      </div>
      <div className="stat" title={b?.basis === 'would' ? 'Running on the local model: totals are the Anthropic price of the same tokens (would-cost)' : 'Actual Anthropic spend'}>
        <span className="stat-label">Claude budget {b?.basis === 'would' ? '(would-cost)' : ''}</span>
        <span className="stat-value mono">
          {llmUsd(b?.spent_total)} <span className="dim">/ ${b?.total_cap ?? 500}</span>
        </span>
        <div className="mini-bar"><i style={{ width: `${Math.min(100, ((b?.spent_total ?? 0) / (b?.total_cap ?? 500)) * 100)}%` }} /></div>
      </div>
      <div className="conn">
        <span className={`dot ${connected ? 'dot-ok' : 'dot-bad'}`} /> live
        <span className={`dot ${status?.mc_ok ? 'dot-ok' : 'dot-bad'}`} title={status?.mc_url} /> mission-control
        <span className={`dot ${status?.controller_ok ? 'dot-ok' : status?.controller_ok === false ? 'dot-bad' : 'dot-dim'}`} title={status?.controller_url} /> controller
      </div>
      <label className={`whoami ${!actor ? 'whoami-empty' : ''} ${flash ? 'whoami-flash' : ''}`} key={flash}>
        <span>You are</span>
        <input ref={input} value={actor} placeholder="your name" maxLength={40} onChange={(e) => setActor(e.target.value)} />
      </label>
    </header>
  )
}
