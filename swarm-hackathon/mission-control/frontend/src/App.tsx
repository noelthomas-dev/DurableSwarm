import { useEffect, useState, type ReactNode } from 'react'
import type { Overview } from './api'
import { money, num } from './format'
import { useApi, useLive } from './live'
import { peerUrl, usePeer, type PeerItem } from './peer'
import { CatalogView } from './views/Catalog'
import { CommsView } from './views/Comms'
import { ContractsView } from './views/Contracts'
import { FleetView } from './views/Fleet'
import { FlightsView } from './views/Flights'
import { HealthView } from './views/Health'
import { LogView } from './views/Log'
import { MarketsView } from './views/Markets'
import { OverviewView } from './views/Overview'
import { RivalsView } from './views/Rivals'
import { SurveysView } from './views/Surveys'

interface Route {
  id: string
  label: string
  plane: string
  key: string
  render: () => ReactNode
}

const ROUTES: Route[] = [
  { id: 'overview', label: 'Overview', plane: 'stream', key: '1', render: () => <OverviewView /> },
  { id: 'fleet', label: 'Fleet', plane: 'actions', key: '2', render: () => <FleetView /> },
  { id: 'flights', label: 'Flights', plane: 'actions', key: '3', render: () => <FlightsView /> },
  { id: 'markets', label: 'Markets', plane: 'markets', key: '4', render: () => <MarketsView /> },
  { id: 'contracts', label: 'Contracts', plane: 'markets', key: '5', render: () => <ContractsView /> },
  { id: 'rivals', label: 'Rivals', plane: 'discovery', key: '6', render: () => <RivalsView /> },
  { id: 'comms', label: 'Comms', plane: 'markets', key: '7', render: () => <CommsView /> },
  { id: 'log', label: 'Events log', plane: 'stream', key: '8', render: () => <LogView /> },
  { id: 'surveys', label: 'Surveys', plane: 'stream', key: '9', render: () => <SurveysView /> },
  { id: 'catalog', label: 'Catalog', plane: 'discovery', key: '0', render: () => <CatalogView /> },
  { id: 'health', label: 'Ingestor', plane: 'stream', key: 'i', render: () => <HealthView /> },
]

function useHashRoute(): [string, (r: string) => void] {
  const read = () => location.hash.replace(/^#\/?/, '').split('/')[0] || 'overview'
  const [r, setR] = useState(read)
  useEffect(() => {
    const on = () => setR(read())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return [r, (x: string) => (location.hash = `/${x}`)]
}

function StreamPill() {
  const { health, wsConnected } = useLive()
  if (!wsConnected) return <span className="pill pill-bad" title="Browser lost the push channel to mission-control (:8200)">● UI offline</span>
  if (!health) return <span className="pill">● …</span>
  const age = health.last_packet_age_s
  if (health.state === 'streaming' && (age === null || age < 5))
    return (
      <span className="pill pill-ok" title={`epoch ${health.stream_epoch}, seq ${health.last_seq}, lag ${health.seq_lag ?? 0}`}>
        ● LIVE {num(health.packets_per_sec, 1)}/s
      </span>
    )
  if (health.state === 'streaming') return <span className="pill pill-warn">● STALE {num(age, 0)}s</span>
  return <span className="pill pill-bad" title={health.last_error ?? ''}>● {health.state.toUpperCase()}</span>
}

interface AoCard { card_id: string; title: string; urgency: string; expires_tick: number; approval_class: string; status: string }
interface AoPlan { plan_id: string; title: string; expires_tick: number; status: string }

/** What agent-ops wants from a human right now: plans awaiting approval + open cards due in < 60 ticks. */
function useAgentOps(ov: Overview | null) {
  const base = peerUrl(ov?.links?.agent_ops, 8301)
  const plans = usePeer<{ plans: AoPlan[] }>(`${base}/api/plans?status=awaiting_approval&limit=20`, 4000)
  const cards = usePeer<{ tick: number; cards: AoCard[] }>(`${base}/api/cards?status=new,ranked&limit=100`, 4000)
  const tick = cards.data?.tick ?? ov?.tick ?? 0
  const waiting = plans.data?.plans ?? []
  const urgent = (cards.data?.cards ?? []).filter((c) => c.urgency === 'now' || c.urgency === 'lt_60_ticks')
    .sort((a, b) => a.expires_tick - b.expires_tick)
  const items: PeerItem[] = [
    ...waiting.map((p) => ({ key: p.plan_id, severity: 'human' as const, text: `Decision needed: ${p.title}`, when: `${p.expires_tick - tick}t` })),
    ...urgent.slice(0, 3).map((c) => ({ key: c.card_id, severity: (c.urgency === 'now' ? 'warning' : 'info') as PeerItem['severity'],
      text: c.title, when: `${c.expires_tick - tick}t` })),
  ]
  return { base, ok: plans.ok !== false && cards.ok !== false, reachable: plans.ok, waiting: waiting.length, urgent: urgent.length, items }
}

function AppSwitch({ ao }: { ao: ReturnType<typeof useAgentOps> }) {
  const n = ao.waiting + ao.urgent
  return (
    <nav className="appswitch" aria-label="Team dashboards">
      <span className="as-i as-mc as-on"><i className="as-dot" />Mission Control</span>
      <a className="as-i as-ao" href={ao.base} target="agent-ops" rel="noreferrer"
        title={ao.reachable === false ? `agent-ops not reachable at ${ao.base}` : `${ao.waiting} decision(s) waiting, ${ao.urgent} card(s) due in < 60 ticks`}>
        <i className="as-dot" />Agent Ops
        {ao.reachable === false ? <span className="as-off">offline</span>
          : n > 0 ? <span className={`as-n ${ao.waiting ? 'as-n-human' : 'as-n-warn'}`}>{n}</span> : null} ↗
      </a>
    </nav>
  )
}

function PeerStrip({ ao }: { ao: ReturnType<typeof useAgentOps> }) {
  if (!ao.items.length) return null
  return (
    <div className="peerstrip" role="status">
      <span className="ps-src">Agent Ops</span>
      {ao.items.map((i) => (
        <a key={i.key} className={`ps-i ps-${i.severity}`} href={ao.base} target="agent-ops" rel="noreferrer">
          {i.text}{i.when && <span className="ps-when">{i.when}</span>}
        </a>
      ))}
      <a className="ps-more" href={ao.base} target="agent-ops" rel="noreferrer">open board ↗</a>
    </div>
  )
}

function TopBar({ ov, ao }: { ov: Overview | null; ao: ReturnType<typeof useAgentOps> }) {
  const tick = ov?.tick ?? 0
  const total = ov?.match_ticks ?? 0
  const frac = total ? Math.min(1, tick / total) : 0
  const crit = ov?.alerts.filter((a) => a.severity !== 'info').length ?? 0
  const wx = ov?.weather?.clearance
  return (
    <header className="topbar">
      <div className="brand">
        <span className="brand-dot" />
        <div>
          <div className="brand-t">Mission Control</div>
          <div className="brand-s">{ov?.company.name ?? 'no company'} · {ov?.company.id ?? '—'}</div>
        </div>
      </div>
      <AppSwitch ao={ao} />
      <div className="tb-tick" title={`${num(tick, 0)} of ${num(total, 0)} ticks; 1 tick = 8.64 sim hours`}>
        <div className="tb-l">TICK</div>
        <div className="tb-v mono">{num(tick, 0)}<span className="faint"> / {num(total, 0)}</span></div>
        <div className="progress"><span style={{ width: `${frac * 100}%` }} /></div>
      </div>
      <div className="tb-kpi"><div className="tb-l">CASH</div><div className="tb-v mono">{money(ov?.cash)}</div></div>
      <div className="tb-kpi"><div className="tb-l">NEV</div><div className="tb-v mono">{money(ov?.nev)}</div></div>
      <div className="tb-kpi"><div className="tb-l">RANK</div><div className="tb-v mono">{ov?.rank ?? '—'}<span className="faint"> / {ov?.companies ?? '—'}</span></div></div>
      <div className="tb-kpi">
        <div className="tb-l">HOME WX</div>
        <div className={`tb-v wx wx-${wx ?? 'na'}`}>{wx ?? '—'}</div>
      </div>
      <div className="tb-right">
        {ov?.paused && <span className="pill pill-warn">PAUSED</span>}
        {ov?.sim_speed && ov.sim_speed !== 1 ? <span className="pill pill-warn">{ov.sim_speed}× speed</span> : null}
        {crit > 0 && <a href="#/overview" className="pill pill-bad">{crit} alert{crit > 1 ? 's' : ''}</a>}
        <StreamPill />
      </div>
    </header>
  )
}

export default function App() {
  const [route, go] = useHashRoute()
  const { data: ov } = useApi<Overview>('/api/overview', ['packet:telemetry_pulse', 'poll:whoami', 'poll:leaderboard', 'poll:health'], 1000)
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const t = e.target
      if (t instanceof HTMLInputElement || t instanceof HTMLTextAreaElement || t instanceof HTMLSelectElement) return
      if (e.metaKey || e.ctrlKey || e.altKey) return
      const r = ROUTES.find((x) => x.key === e.key)
      if (r) go(r.id)
    }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [go])
  const cur = ROUTES.find((r) => r.id === route) ?? ROUTES[0]
  const alertCount = ov?.alerts.filter((a) => a.severity !== 'info').length ?? 0
  const ao = useAgentOps(ov)
  return (
    <div className="app">
      <TopBar ov={ov} ao={ao} />
      <nav className="nav">
        {ROUTES.map((r) => (
          <a key={r.id} href={`#/${r.id}`} className={`nav-i nav-${r.plane} ${r.id === cur.id ? 'on' : ''}`}>
            <span className="nav-k">{r.key}</span>
            <span className="nav-l">{r.label}</span>
            {r.id === 'overview' && alertCount > 0 && <span className="nav-b">{alertCount}</span>}
          </a>
        ))}
        <div className="nav-legend">
          <div><i className="sw sw-stream" /> stream / telemetry</div>
          <div><i className="sw sw-actions" /> vehicles / actions</div>
          <div><i className="sw sw-markets" /> markets / contracts</div>
          <div><i className="sw sw-discovery" /> public data</div>
          <div className="faint" style={{ marginTop: 6 }}>keys 1–9, 0, i switch views</div>
        </div>
      </nav>
      <main className="main"><PeerStrip ao={ao} />{cur.render()}</main>
    </div>
  )
}
