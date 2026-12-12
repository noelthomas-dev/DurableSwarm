import { useState, type ReactNode } from 'react'
import { Line, LineChart, ResponsiveContainer, YAxis } from 'recharts'
import type { Alert } from '../api'

export function Card(props: { title?: ReactNode; plane?: string; right?: ReactNode; children: ReactNode; className?: string; dense?: boolean }) {
  return (
    <section className={`card ${props.plane ? `card-${props.plane}` : ''} ${props.className ?? ''}`}>
      {(props.title || props.right) && (
        <header className="card-h">
          <h2>{props.title}</h2>
          {props.right && <div className="card-right">{props.right}</div>}
        </header>
      )}
      <div className={props.dense ? 'card-b dense' : 'card-b'}>{props.children}</div>
    </section>
  )
}

export function Stat(props: { label: string; value: ReactNode; sub?: ReactNode; plane?: string; tone?: 'ok' | 'warn' | 'bad' }) {
  return (
    <div className={`stat ${props.plane ? `stat-${props.plane}` : ''} ${props.tone ? `tone-${props.tone}` : ''}`}>
      <div className="stat-l">{props.label}</div>
      <div className="stat-v">{props.value}</div>
      {props.sub !== undefined && <div className="stat-s">{props.sub}</div>}
    </div>
  )
}

/** Explains why a panel is empty and what makes data appear. */
export function Empty(props: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <div className="empty-t">{props.title}</div>
      {props.children && <div className="empty-d">{props.children}</div>}
    </div>
  )
}

export function Tag(props: { plane?: string; tone?: 'ok' | 'warn' | 'bad'; children: ReactNode; title?: string }) {
  const cls = props.tone ? `tag tag-${props.tone}` : props.plane ? `tag tag-${props.plane}` : 'tag'
  return <span className={cls} title={props.title}>{props.children}</span>
}

const SEV_ICON: Record<string, string> = { critical: '⛔', warning: '⚠', info: 'ℹ' }

export function AlertList({ alerts, max }: { alerts: Alert[]; max?: number }) {
  const [all, setAll] = useState(false)
  if (alerts.length === 0) return <div className="all-clear">✓ All clear — no alerts</div>
  const shown = all || !max ? alerts : alerts.slice(0, max)
  return (
    <div className="alerts">
      {shown.map((a) => (
        <div key={a.key} className={`alert sev-${a.severity}`}>
          <span className="alert-i" aria-label={a.severity}>{SEV_ICON[a.severity] ?? '•'}</span>
          <div className="alert-body">
            <div className="alert-t">{a.title}</div>
            {a.detail && <div className="alert-d">{a.detail}</div>}
          </div>
          {a.tick !== null && <span className="alert-tick">t{a.tick}</span>}
        </div>
      ))}
      {max && alerts.length > max && (
        <button className="link-btn" onClick={() => setAll(!all)}>
          {all ? 'show fewer' : `show all ${alerts.length}`}
        </button>
      )}
    </div>
  )
}

export function Spark({ data, k, color, domain }: { data: Record<string, number | null>[]; k: string; color: string; domain?: [number, number] }) {
  if (data.length < 2) return <span className="faint">—</span>
  return (
    <div className="spark">
      <ResponsiveContainer width="100%" height={26}>
        <LineChart data={data} margin={{ top: 3, bottom: 3, left: 0, right: 0 }}>
          <YAxis hide domain={domain ?? ['auto', 'auto']} />
          <Line type="monotone" dataKey={k} stroke={color} strokeWidth={1.5} dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

/** Horizontal 0..1 meter with threshold colouring. */
export function Meter({ v, warn = 0.5, bad = 0.25, invert = false }: { v: number | null; warn?: number; bad?: number; invert?: boolean }) {
  if (v === null || v === undefined) return <span className="faint">—</span>
  const x = Math.max(0, Math.min(1, v))
  const tone = invert ? (x >= bad ? 'bad' : x >= warn ? 'warn' : 'ok') : x <= bad ? 'bad' : x <= warn ? 'warn' : 'ok'
  return (
    <span className="meter" title={`${(x * 100).toFixed(0)}%`}>
      <span className={`meter-f tone-bg-${tone}`} style={{ width: `${x * 100}%` }} />
      <span className="meter-v">{(x * 100).toFixed(0)}%</span>
    </span>
  )
}

export function Segmented<T extends string>({ value, options, onChange }: { value: T; options: { v: T; label: ReactNode }[]; onChange: (v: T) => void }) {
  return (
    <div className="seg" role="tablist">
      {options.map((o) => (
        <button key={o.v} role="tab" aria-selected={o.v === value} className={o.v === value ? 'on' : ''} onClick={() => onChange(o.v)}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Json({ v }: { v: unknown }) {
  return <pre className="json">{JSON.stringify(v, null, 2)}</pre>
}

export function Loading({ error }: { error?: string | null }) {
  return error ? <Empty title="Could not load data">{error} — is the backend on :8200 running?</Empty> : <div className="loading">Loading…</div>
}
