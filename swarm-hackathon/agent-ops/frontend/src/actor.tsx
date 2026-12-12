// "Who am I": any single teammate can approve (no auth). The name is kept per browser and goes into the approval log.
import { createContext, useContext, useState, type ReactNode } from 'react'

interface ActorState {
  actor: string
  setActor: (v: string) => void
  flash: number
  needName: () => void
}

const Ctx = createContext<ActorState>({ actor: '', setActor: () => {}, flash: 0, needName: () => {} })
const KEY = 'agentops.actor'

function load(): string {
  try {
    return localStorage.getItem(KEY) ?? ''
  } catch {
    return ''
  }
}

export function ActorProvider({ children }: { children: ReactNode }) {
  const [actor, set] = useState(load)
  const [flash, setFlash] = useState(0)
  const setActor = (v: string) => {
    set(v)
    try {
      localStorage.setItem(KEY, v)
    } catch {
      /* private window: keep it in memory */
    }
  }
  return <Ctx.Provider value={{ actor, setActor, flash, needName: () => setFlash((f) => f + 1) }}>{children}</Ctx.Provider>
}

export function useActor() {
  return useContext(Ctx)
}
