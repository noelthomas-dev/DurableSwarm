// agent-ops side of the dashboard cross-links: what mission-control is alarmed about right now.
import { peerUrl, usePeer, type PeerItem } from './peer'

interface McAlert { severity: 'critical' | 'warning' | 'info'; key: string; title: string; detail: string }
interface McOverview { tick: number; alerts: McAlert[]; obligations: { rfp_id: string; ticks_left: number }[] }

export interface MissionControl {
  base: string
  reachable: boolean | null
  alerts: number
  critical: boolean
  owed: number
  items: PeerItem[]
}

/** Polls mission-control's /api/overview (CORS) for non-info alerts, incl. "We owe delivery" for won RFPs. */
export function useMissionControl(configured: string | null | undefined): MissionControl {
  const base = peerUrl(configured, 8201)
  const ov = usePeer<McOverview>(`${base}/api/overview`, 4000)
  const alerts = (ov.data?.alerts ?? []).filter((a) => a.severity !== 'info')
  const rank = { critical: 0, warning: 1, info: 2 }
  alerts.sort((a, b) => rank[a.severity] - rank[b.severity])
  return {
    base,
    reachable: ov.ok,
    alerts: alerts.length,
    critical: alerts.some((a) => a.severity === 'critical'),
    owed: ov.data?.obligations?.length ?? 0,
    items: alerts.slice(0, 4).map((a) => ({ key: a.key, severity: a.severity, text: a.title })),
  }
}

export function PeerStrip({ mc }: { mc: MissionControl }) {
  if (!mc.items.length) return null
  return (
    <div className="peerstrip" role="status">
      <span className="ps-src">Mission Control</span>
      {mc.items.map((i) => (
        <a key={i.key} className={`ps-i ps-${i.severity}`} href={`${mc.base}/#/overview`} target="mission-control" rel="noreferrer">
          {i.text}
        </a>
      ))}
      <a className="ps-more" href={`${mc.base}/#/overview`} target="mission-control" rel="noreferrer">open overview ↗</a>
    </div>
  )
}
