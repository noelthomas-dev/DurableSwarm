// Number / money / time formatting and plane colours (hex mirrors of reports/assets/palette.css, for SVG charts).

export const PLANE = {
  discovery: '#58a6ff',
  stream: '#2dd4bf',
  actions: '#fb923c',
  markets: '#b392f0',
  teststand: '#ff6b6b',
  mcp: '#9ca3af',
} as const

export const STATUS = { ok: '#3fb950', warn: '#d29922', bad: '#f85149', info: '#58a6ff' } as const
export const GRID = '#2d3540'
export const AXIS = '#8b95a1'

// Categorical order for per-company series (dataviz reference palette, dark steps; validated on #151b23:
// all six checks pass). Assigned by company_id order, never by rank, so a company keeps its colour.
export const SERIES = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'] as const

export function money(v: number | null | undefined, opts: { compact?: boolean; sign?: boolean } = {}): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const sign = opts.sign && v > 0 ? '+' : ''
  const a = Math.abs(v)
  if (opts.compact !== false && a >= 1e6) return `${sign}${v < 0 ? '-' : ''}$${(a / 1e6).toFixed(a >= 1e8 ? 0 : 2)}M`
  if (opts.compact !== false && a >= 1e4) return `${sign}${v < 0 ? '-' : ''}$${(a / 1e3).toFixed(a >= 1e6 ? 0 : 1)}k`
  return `${sign}${v < 0 ? '-' : ''}$${a.toLocaleString(undefined, { maximumFractionDigits: a < 100 ? 2 : 0 })}`
}

export function num(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return v.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: 0 })
}

export function pct(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  return `${(v * 100).toFixed(digits)}%`
}

export function km(m: number | null | undefined): string {
  if (m === null || m === undefined) return '—'
  return `${(m / 1000).toLocaleString(undefined, { maximumFractionDigits: 1 })} km`
}

export function ago(unixSec: number | null | undefined): string {
  if (!unixSec) return '—'
  const s = Date.now() / 1000 - unixSec
  if (s < 2) return 'just now'
  if (s < 90) return `${Math.round(s)} s ago`
  if (s < 5400) return `${Math.round(s / 60)} min ago`
  return `${(s / 3600).toFixed(1)} h ago`
}

export function str(v: unknown): string {
  if (v === null || v === undefined) return ''
  if (typeof v === 'string') return v
  if (typeof v === 'number' || typeof v === 'boolean') return String(v)
  return JSON.stringify(v)
}

/** One-line human summary of a stream packet, shared by Overview feed and the Log view. */
export function summarize(kind: string, d: Record<string, unknown>): string {
  switch (kind) {
    case 'action_receipt':
      return `${d.ok === false ? 'FAILED ' : ''}${str(d.kind ?? 'action')}: ${str(d.summary)}`
    case 'command_queued':
      return `${str(d.command_id)} -> ${str(d.target_node)} queued for pass @${str(d.queued_for_pass_tick)}, executes @${str(d.execute_tick)}`
    case 'flight_playback':
      return `${str(d.assembly_label ?? d.assembly_id)} ${str(d.phase)} ${str(d.outcome)}: ${str(d.diagnostic)}`
    case 'order_fill':
      return `${str(d.commodity)} ${num(Number(d.quantity), 2)} t @ ${money(Number(d.price), { compact: false })} at ${str(d.node_id)} (${str(d.buyer_id)} <- ${str(d.seller_id)})`
    case 'event':
      return `[${str(d.category)}] ${str(d.message)}`
    case 'dm_received':
      return `DM ${str(d.sender_id)}: ${str(d.topic)} — ${str(d.body)}`
    case 'recon_geoscan':
      return `${str(d.cells_count)} geoscan cells for ${str(d.body_id)} (${num(Number(d.pass_bandwidth_kbps), 0)} kbps pass)`
    case 'assay_discovery':
      return `${str(d.node_id)} survey level ${str(d.survey_level)}${d.discovered_quirk ? `, quirk ${str(d.discovered_quirk)}` : ''}`
    case 'telemetry_pulse':
      return `cash ${money(Number(d.cash))}, ${str(d.in_transit_count)} in transit, wx ${str((d.home_weather as Record<string, unknown> | undefined)?.clearance)}`
    default:
      return JSON.stringify(d).slice(0, 160)
  }
}

export function isProblem(kind: string, d: Record<string, unknown>): boolean {
  if (kind === 'action_receipt') return d.ok === false
  if (kind === 'event') return ['warning', 'error', 'critical', 'alert'].includes(str(d.severity))
  if (kind === 'flight_playback') return !['success', 'orbit_achieved', 'landed', 'docked'].includes(str(d.outcome))
  return false
}

export const KIND_PLANE: Record<string, string> = {
  action_receipt: 'actions',
  command_queued: 'actions',
  flight_playback: 'actions',
  order_fill: 'markets',
  dm_received: 'markets',
  event: 'stream',
  recon_geoscan: 'stream',
  assay_discovery: 'stream',
  telemetry_pulse: 'stream',
}

export const KIND_LABEL: Record<string, string> = {
  action_receipt: 'receipt',
  command_queued: 'cmd queued',
  flight_playback: 'flight',
  order_fill: 'fill',
  dm_received: 'DM',
  event: 'event',
  recon_geoscan: 'geoscan',
  assay_discovery: 'assay',
  telemetry_pulse: 'pulse',
}
