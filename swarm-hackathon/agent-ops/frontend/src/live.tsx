// Live push: one WebSocket to /api/live. Every message bumps a version counter for its topic
// (cards, plans, runs, agents, queue, ledger, approvals, ideas, notify, tick). Panels refetch when a topic they watch changes.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { getJson } from './api'

interface LiveState {
  versions: Record<string, number>
  connected: boolean
  lastNotify: { plan_id?: string; title?: string; urgent?: boolean; budget_line?: string; at: number } | null
}

const LiveCtx = createContext<LiveState>({ versions: {}, connected: false, lastNotify: null })

export function LiveProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<LiveState>({ versions: {}, connected: false, lastNotify: null })
  const pending = useRef<Record<string, number>>({})
  const notify = useRef<LiveState['lastNotify']>(null)

  useEffect(() => {
    let ws: WebSocket | null = null
    let closed = false
    let retry = 0
    let timer: number | undefined
    const flush = window.setInterval(() => {
      const p = pending.current
      const n = notify.current
      if (Object.keys(p).length === 0 && !n) return
      pending.current = {}
      notify.current = null
      setState((s) => {
        const versions = { ...s.versions }
        for (const [k, v] of Object.entries(p)) versions[k] = (versions[k] ?? 0) + v
        return { ...s, versions, lastNotify: n ?? s.lastNotify }
      })
    }, 300)
    const connect = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${proto}://${location.host}/api/live`)
      ws.onopen = () => {
        retry = 0
        // refetch everything after a reconnect: we may have missed messages
        for (const k of ['cards', 'plans', 'runs', 'agents', 'ledger', 'approvals', 'ideas']) pending.current[k] = (pending.current[k] ?? 0) + 1
        setState((s) => ({ ...s, connected: true }))
      }
      ws.onmessage = (ev) => {
        let msg: { topic?: string; data?: Record<string, unknown> }
        try {
          msg = JSON.parse(String(ev.data))
        } catch {
          return
        }
        if (!msg.topic) return
        pending.current[msg.topic] = (pending.current[msg.topic] ?? 0) + 1
        if (msg.topic === 'notify') notify.current = { ...(msg.data ?? {}), at: Date.now() } as LiveState['lastNotify']
      }
      ws.onclose = () => {
        setState((s) => ({ ...s, connected: false }))
        if (closed) return
        const delay = [500, 1000, 2000, 5000][Math.min(retry, 3)]
        retry += 1
        timer = window.setTimeout(connect, delay)
      }
    }
    connect()
    return () => {
      closed = true
      window.clearInterval(flush)
      if (timer) window.clearTimeout(timer)
      ws?.close()
    }
  }, [])
  return <LiveCtx.Provider value={state}>{children}</LiveCtx.Provider>
}

export function useLive() {
  return useContext(LiveCtx)
}

/** Fetch `path`, refetch when any of `topics` changes, and every `pollMs` as a safety net. */
export function useLiveQuery<T>(path: string | null, topics: string[], pollMs = 5000) {
  const { versions } = useLive()
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const key = topics.map((t) => versions[t] ?? 0).join('.')
  const [tick, setTick] = useState(0)
  const reload = useCallback(() => setTick((t) => t + 1), [])
  useEffect(() => {
    if (!path) return
    let alive = true
    getJson<T>(path)
      .then((d) => {
        if (alive) {
          setData(d)
          setError(null)
        }
      })
      .catch((e: unknown) => alive && setError(String(e)))
    return () => {
      alive = false
    }
  }, [path, key, tick])
  useEffect(() => {
    if (!pollMs) return
    const t = window.setInterval(reload, pollMs)
    return () => window.clearInterval(t)
  }, [pollMs, reload])
  return { data, error, reload }
}
