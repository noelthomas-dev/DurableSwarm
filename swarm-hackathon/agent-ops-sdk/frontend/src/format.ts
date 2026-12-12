export function usd(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const a = Math.abs(v)
  const sign = v < 0 ? '−' : ''
  if (a >= 1e9) return `${sign}$${(a / 1e9).toFixed(2)}B`
  if (a >= 1e6) return `${sign}$${(a / 1e6).toFixed(a >= 1e7 ? 1 : 2)}M`
  if (a >= 1e4) return `${sign}$${(a / 1e3).toFixed(0)}k`
  return `${sign}$${a.toLocaleString(undefined, { maximumFractionDigits: digits })}`
}

/** LLM dollars: show fractions of a cent. */
export function llmUsd(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  if (v === 0) return '$0'
  if (v < 0.01) return `$${v.toFixed(4)}`
  if (v < 10) return `$${v.toFixed(3)}`
  return `$${v.toFixed(2)}`
}

export function num(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined) return '—'
  return v.toLocaleString(undefined, { maximumFractionDigits: digits })
}

export function pct(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  return `${Math.round(v * 100)}%`
}

export function ago(ts: number | null | undefined): string {
  if (!ts) return '—'
  const s = Math.max(0, Date.now() / 1000 - ts)
  if (s < 60) return `${Math.round(s)}s ago`
  if (s < 3600) return `${Math.round(s / 60)}m ago`
  return `${(s / 3600).toFixed(1)}h ago`
}

export function clock(ts: number | null | undefined): string {
  if (!ts) return '—'
  return new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

/** ticks -> human duration using the live tick length (1 tick = 1 s at real speed). */
export function ticksToTime(ticks: number, tickMs: number): string {
  const s = Math.round((ticks * tickMs) / 1000)
  if (s < 0) return 'passed'
  if (s < 90) return `${s}s`
  if (s < 3600) return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s`
  return `${(s / 3600).toFixed(1)}h`
}

export function ms(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  return v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(1)} s`
}

export const CATEGORY_PLANE: Record<string, string> = {
  market: 'markets',
  contract: 'markets',
  finance: 'markets',
  flight_ops: 'actions',
  transfer_window: 'actions',
  competitor: 'discovery',
  survey: 'discovery',
  comms: 'stream',
  infra: 'mcp',
}

export const CATEGORY_LABEL: Record<string, string> = {
  market: 'Market',
  contract: 'Contract / RFP',
  finance: 'Finance',
  flight_ops: 'Flight ops',
  transfer_window: 'Transfer window',
  competitor: 'Competitor',
  survey: 'Survey',
  comms: 'Comms',
  infra: 'Infra',
}

export const URGENCY_LABEL: Record<string, string> = {
  now: 'NOW',
  lt_60_ticks: '< 60 ticks',
  lt_600_ticks: '< 600 ticks',
  background: 'background',
}

export const CLASS_LABEL: Record<string, string> = {
  auto: 'auto (policy)',
  coordinator: 'coordinator may approve',
  human: 'needs a human',
  never: 'typed CONFIRM',
}

export function agentPlane(agent: string): string {
  if (agent === 'coordinator') return 'coordinator'
  if (agent.startsWith('human')) return 'human'
  return 'agent'
}
