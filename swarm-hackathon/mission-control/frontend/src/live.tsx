// Live push: one WebSocket to /api/live. Each message bumps a version counter for its topic
// ("packet:<kind>", "poll:<endpoint>", "trades", "comms", ...). Views refetch when a topic they watch changes.
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { getJson, type IngestorHealth } from './api'

interface LiveState {
  versions: Record<string, number>
  health: IngestorHealth | null
  wsConnected: boolean
  lastMsgAt: number
}

const LiveCtx = createContext<LiveState>({ versions: {}, health: null, wsConnected: false, lastMsgAt: 0 })

interface LiveMsg {
  topic: string
  kind?: string
  endpoint?: string
  health?: IngestorHealth
}

function isLiveMsg(v: unknown): v is LiveMsg {
  return typeof v === 'object' && v !== null && 'topic' in v && typeof (v as { topic: unknown }).topic === 'string'
}

export function LiveProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<LiveState>({ versions: {}, health: null, wsConnected: false, lastMsgAt: 0 })
  const pending = useRef<Record<string, number>>({})
  const pendingHealth = useRef<IngestorHealth | null>(null)

  useEffect(() => {
    let ws: WebSocket | null = null
    let closed = false
    let retry = 0
    let timer: number | undefined

    // Batch version bumps into one React update per 250 ms so a 10x server does not re-render 40 times a second.
    const flush = window.setInterval(() => {
      const p = pending.current
      const h = pendingHealth.current
      if (Object.keys(p).length === 0 && !h) return
      pending.current = {}
      pendingHealth.current = null
      setState((s) => {
        const versions = { ...s.versions }
        for (const [k, n] of Object.entries(p)) versions[k] = (versions[k] ?? 0) + n
        return { ...s, versions, health: h ?? s.health, lastMsgAt: Date.now() }
      })
    }, 250)

    const connect = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${proto}://${location.host}/api/live`)
      ws.onopen = () => {
        retry = 0
        setState((s) => ({ ...s, wsConnected: true }))
      }
      ws.onmessage = (ev) => {
        let msg: unknown
        try {
          msg = JSON.parse(String(ev.data))
        } catch {
          return
        }
        if (!isLiveMsg(msg)) return
        if (msg.health) pendingHealth.current = msg.health
        const keys = [msg.topic]
        if (msg.kind) keys.push(`${msg.topic}:${msg.kind}`)
        if (msg.endpoint) keys.push(`${msg.topic}:${msg.endpoint}`)
        for (const k of keys) pending.current[k] = (pending.current[k] ?? 0) + 1
      }
      ws.onclose = () => {
        setState((s) => ({ ...s, wsConnected: false }))
        if (closed) return
        const delay = [500, 1000, 2000, 5000][Math.min(retry, 3)]
        retry += 1
        timer = window.setTimeout(connect, delay)
      }
    }
    connect()
    getJson<{ ingestor: IngestorHealth }>('/api/health')
      .then((h) => setState((s) => ({ ...s, health: s.health ?? h.ingestor })))
      .catch(() => undefined)
    return () => {
      closed = true
      window.clearInterval(flush)
      window.clearTimeout(timer)
      ws?.close()
    }
  }, [])

  return <LiveCtx.Provider value={state}>{children}</LiveCtx.Provider>
}

export function useLive(): LiveState {
  return useContext(LiveCtx)
}

/** Fetch `path`, then refetch whenever any watched topic changes (at most once per `minMs`). */
export function useApi<T>(path: string | null, topics: string[], minMs = 1000): { data: T | null; error: string | null; loading: boolean } {
  const { versions } = useLive()
  const sig = topics.map((t) => versions[t] ?? 0).join(',')
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const lastFetch = useRef(0)
  const lastPath = useRef<string | null>(null)

  useEffect(() => {
    if (!path) return
    const pathChanged = lastPath.current !== path
    lastPath.current = path
    if (pathChanged) setLoading(true)
    const wait = pathChanged ? 0 : Math.max(0, minMs - (Date.now() - lastFetch.current))
    const t = window.setTimeout(() => {
      lastFetch.current = Date.now()
      const requested = path
      // Not aborted on topic bumps (that could starve a busy view); stale paths are ignored on arrival.
      getJson<T>(requested)
        .then((d) => {
          if (lastPath.current !== requested) return
          setData(d)
          setError(null)
          setLoading(false)
        })
        .catch((e: unknown) => {
          if (lastPath.current !== requested) return
          setError(e instanceof Error ? e.message : String(e))
          setLoading(false)
        })
    }, wait)
    return () => window.clearTimeout(t)
  }, [path, sig, minMs])

  return { data, error, loading }
}
