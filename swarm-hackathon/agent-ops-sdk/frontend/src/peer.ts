// Cross-links between the two team dashboards (mission-control :8201 <-> agent-ops :8301).
// The same file is vendored in mission-control/frontend/src and agent-ops/frontend/src: keep them identical.
import { useEffect, useState } from 'react'

const isLocal = (h: string) => h === 'localhost' || h === '127.0.0.1' || h === '::1' || h === '[::1]'

/** Browser-side base URL of the other dashboard. Uses the configured URL unless it points at localhost while this
 * page was opened from another host (a VM, the tailnet): then the same host as this page with the peer's port. */
export function peerUrl(configured: string | null | undefined, port: number): string {
  const here = window.location.hostname
  if (configured) {
    try {
      const u = new URL(configured)
      if (!(isLocal(u.hostname) && !isLocal(here))) return configured.replace(/\/+$/, '')
    } catch {
      /* not a URL: fall back */
    }
  }
  return `${window.location.protocol}//${here}:${port}`
}

/** Poll a JSON endpoint on the other dashboard (both APIs allow CORS). ok=false while it is unreachable. */
export function usePeer<T>(url: string | null, everyMs = 5000): { data: T | null; ok: boolean | null } {
  const [data, setData] = useState<T | null>(null)
  const [ok, setOk] = useState<boolean | null>(null)
  useEffect(() => {
    if (!url) return
    let stop = false
    const load = async () => {
      try {
        const r = await fetch(url, { cache: 'no-store' })
        if (!r.ok) throw new Error(String(r.status))
        const j = (await r.json()) as T
        if (!stop) {
          setData(j)
          setOk(true)
        }
      } catch {
        if (!stop) setOk(false)
      }
    }
    void load()
    const t = setInterval(load, everyMs)
    return () => {
      stop = true
      clearInterval(t)
    }
  }, [url, everyMs])
  return { data, ok }
}

export type PeerSeverity = 'critical' | 'warning' | 'info' | 'human'
export interface PeerItem {
  key: string
  severity: PeerSeverity
  text: string
  when?: string
}
