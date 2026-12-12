import { useEffect, useRef, useState } from 'react'
import type { ApprovalRow, Card, EventRow, Idea, Ledger, Plan, Status, StandingOrder } from './api'
import { AgentsPanel } from './components/AgentsPanel'
import { Board } from './components/Board'
import { BudgetTab } from './components/Budget'
import { Decisions } from './components/Decisions'
import { Header } from './components/Header'
import { ApprovalsTab, EventsTab, StandingOrdersTab } from './components/History'
import { PlansTab } from './components/Plans'
import { ThreadsTab } from './components/Threads'
import { useLive, useLiveQuery } from './live'
import { PeerStrip, useMissionControl } from './peerMc'

type Tab = 'plans' | 'threads' | 'approvals' | 'budget' | 'orders' | 'events'
const TABS: [Tab, string][] = [
  ['plans', 'Plans & execution'],
  ['threads', 'Agent threads'],
  ['approvals', 'Approvals history'],
  ['budget', 'Budget'],
  ['orders', 'Standing orders'],
  ['events', 'Activity'],
]

function beep() {
  try {
    const ctx = new AudioContext()
    const o = ctx.createOscillator()
    const g = ctx.createGain()
    o.frequency.value = 880
    g.gain.value = 0.08
    o.connect(g).connect(ctx.destination)
    o.start()
    o.stop(ctx.currentTime + 0.18)
  } catch {
    /* audio blocked until the first click */
  }
}

export default function App() {
  const status = useLiveQuery<Status>('/status', ['tick', 'agents', 'queue', 'ledger', 'runs'], 3000)
  const cards = useLiveQuery<{ cards: Card[] }>('/cards?include_closed=true&limit=300', ['cards'], 5000)
  const plans = useLiveQuery<{ plans: Plan[] }>('/plans?limit=200', ['plans'], 4000)
  const ideas = useLiveQuery<Idea[]>('/ideas', ['ideas', 'plans'], 10000)
  const [tab, setTab] = useState<Tab>('plans')
  const [runSel, setRunSel] = useState<string | null>(null)
  const [planSel, setPlanSel] = useState<string | null>(null)
  const [sound, setSound] = useState(true)
  const bottom = useRef<HTMLDivElement>(null)
  const { lastNotify } = useLive()
  const ledger = useLiveQuery<Ledger>(tab === 'budget' ? '/ledger' : null, ['ledger'], 10000)
  const approvals = useLiveQuery<ApprovalRow[]>(tab === 'approvals' ? '/approvals' : null, ['approvals'], 10000)
  const events = useLiveQuery<EventRow[]>(tab === 'events' ? '/events' : null, ['cards', 'plans', 'approvals'], 10000)
  const orders = useLiveQuery<StandingOrder[]>(tab === 'orders' ? '/standing-orders' : null, ['approvals'], 15000)
  const kinds = useLiveQuery<{ kinds: string[] }>(tab === 'orders' ? '/schema/actions' : null, [], 0)

  useEffect(() => {
    if (!lastNotify) return
    if (sound && (lastNotify.urgent || lastNotify.budget_line)) beep()
    if (lastNotify.urgent && 'Notification' in window && Notification.permission === 'granted') {
      new Notification('Agent Ops: decision needed', { body: lastNotify.title ?? lastNotify.plan_id ?? '' })
    }
  }, [lastNotify, sound])

  const s = status.data
  const mc = useMissionControl(s?.mc_ui_url)
  const openRun = (id: string) => {
    setRunSel(id)
    setTab('threads')
    bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
  const openPlan = (id: string) => {
    setPlanSel(id)
    setTab('plans')
    bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
  return (
    <div className="app">
      <Header status={s} mc={mc} />
      <PeerStrip mc={mc} />
      {status.error && <div className="banner banner-bad">agent-ops API unreachable: {status.error}</div>}
      {s && !s.mc_ok && <div className="banner banner-bad">mission-control unreachable at {s.mc_url}: agents are paused until it is back. {s.mc_error}</div>}
      <main className="grid">
        <AgentsPanel agents={s?.agents ?? []} onOpenRun={openRun} />
        <Board cards={cards.data?.cards ?? []} tick={s?.tick ?? null} tickMs={s?.tick_ms ?? 1000} onOpenRun={openRun} onOpenPlan={openPlan} />
        <Decisions plans={plans.data?.plans ?? []} ideas={ideas.data ?? []} status={s} onOpenPlan={openPlan} onOpenRun={openRun} />
      </main>
      <section className="panel bottom" ref={bottom}>
        <nav className="tabs" role="tablist">
          {TABS.map(([k, label]) => (
            <button key={k} role="tab" aria-selected={tab === k} className={`tab ${tab === k ? 'tab-on' : ''}`} onClick={() => setTab(k)}>
              {label}
            </button>
          ))}
          <span className="grow" />
          <label className="check small">
            <input type="checkbox" checked={sound} onChange={(e) => {
              setSound(e.target.checked)
              if (e.target.checked && 'Notification' in window && Notification.permission === 'default') void Notification.requestPermission()
            }} /> sound + browser alert on urgent decisions
          </label>
        </nav>
        <div className="tab-body">
          {tab === 'plans' && <PlansTab plans={plans.data?.plans ?? []} selected={planSel} onSelect={setPlanSel} onOpenRun={openRun} />}
          {tab === 'threads' && <ThreadsTab selected={runSel} onSelect={setRunSel} agents={(s?.agents ?? []).map((a) => a.agent)} />}
          {tab === 'approvals' && <ApprovalsTab rows={approvals.data ?? []} />}
          {tab === 'budget' && <BudgetTab ledger={ledger.data} />}
          {tab === 'orders' && <StandingOrdersTab orders={orders.data ?? []} kinds={kinds.data?.kinds ?? []} />}
          {tab === 'events' && <EventsTab rows={events.data ?? []} />}
        </div>
      </section>
      <footer className="legend foot">
        <span className="legend-item"><i className="swatch sw-agent" />Monitor agent</span>
        <span className="legend-item"><i className="swatch sw-coordinator" />Coordinator</span>
        <span className="legend-item"><i className="swatch sw-human" />Human decision</span>
        <span className="legend-item"><i className="swatch sw-markets" />Markets / RFPs / economy</span>
        <span className="legend-item"><i className="swatch sw-actions" />Flight ops / vehicles</span>
        <span className="legend-item"><i className="swatch sw-discovery" />Competitors / surveys (public data)</span>
        <span className="legend-item"><i className="swatch sw-stream" />Comms</span>
        <span className="grow" />
        <span className="dim small">schema: {s?.schema_source ?? '—'}</span>
      </footer>
    </div>
  )
}
