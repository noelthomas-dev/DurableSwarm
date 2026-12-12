// Types mirror the agent-ops backend (backend/agent_ops/*). JSON columns arrive without the `_json` suffix.

export interface Evidence {
  source: string
  db_ref: string
  field?: string | null
  value?: unknown
  observed_tick?: number | null
}

export interface Estimate {
  est_nev_delta_usd: number
  p_success: number
  cost_usd: number
  downside_usd: number
  time_to_value_ticks?: number | null
}

export type Action = Record<string, unknown> & { kind: string }

export interface Card {
  card_id: string
  created_tick: number
  expires_tick: number
  source_agent: string
  kind: string
  category: string
  title: string
  summary: string
  recommended_action: string
  evidence: Evidence[] | null
  proposed_actions: Action[] | null
  estimate: Estimate | null
  confidence: number
  urgency: 'now' | 'lt_60_ticks' | 'lt_600_ticks' | 'background'
  approval_class: 'auto' | 'coordinator' | 'human' | 'never'
  approval_reason: string
  dedupe_key: string
  status: string
  supersedes: { version: number; run_id: string; tick: number; title: string }[] | null
  plan_id: string | null
  run_id: string | null
  validation_error: string | null
  score: number
  coord_rank: number | null
  coord_note: string | null
  decided_by: string | null
  decision_note: string | null
  version: number
  created_at: number
  updated_at: number
}

export interface Step {
  step_name: string
  target_tick: number | null
  preconditions: string[]
  actions: Action[]
  confirm: Record<string, unknown>
}

export interface ExecStep {
  step_name: string
  status: string
  idempotency_key: string | null
  attempts: number
  started_tick: number | null
  done_tick: number | null
  detail: unknown
  receipts: { kind?: string; ok?: boolean; summary?: string; receipt_tick?: number; created_id?: string }[]
}

export interface Plan {
  plan_id: string
  created_tick: number
  title: string
  card_ids: string[] | null
  idea_id: string | null
  mission_id: string
  rationale: string
  steps: Step[] | null
  spend_cap_usd: number | null
  abort_if: string[] | null
  expires_tick: number
  est_nev_delta_usd: number | null
  downside_usd: number | null
  approval_class: Card['approval_class']
  approval_reason: string
  status: string
  validation_error: string | null
  source: string
  run_id: string | null
  approved_by: string | null
  approved_at: number | null
  approved_tick: number | null
  authorized_by: string | null
  handoff_status: string | null
  handoff_error: string | null
  exec_status: string | null
  exec: { status: string; error: string | null; started_tick: number | null; finished_tick: number | null; steps: ExecStep[] } | null
  created_at: number
}

export interface Idea {
  idea_id: string
  author: string
  text: string
  created_at: number
  tick: number
  status: string
  card_id: string | null
  plan_id: string | null
  note: string | null
}

export interface RunSummary {
  run_id: string
  agent: string
  provider: string
  model: string
  would_model: string
  trigger_kind: string
  priority: number
  status: string
  tick: number
  enqueued_at: number
  started_at: number | null
  finished_at: number | null
  queue_wait_ms: number | null
  latency_ms: number | null
  inputs_summary: string | null
  error: string | null
  repaired: number
  input_tokens: number
  cached_tokens: number
  output_tokens: number
  usd: number
  would_usd: number
  result: Record<string, string[]> | null
}

export interface LlmCall {
  id: number
  purpose: string
  model: string
  would_model: string
  started_at: number | null
  finished_at: number | null
  latency_ms: number | null
  ok: number
  error: string | null
  input_tokens: number
  cached_tokens: number
  cache_write_tokens: number
  output_tokens: number
  usd: number
  would_usd: number
  prompt_text: string | null
  response_text: string | null
}

export interface RunDetail extends RunSummary {
  system_prompt: string
  user_prompt: string
  raw_output: string | null
  parsed: unknown
  trigger_refs: unknown[] | null
  calls: LlmCall[]
  cards: { card_id: string; title: string; status: string; category: string; urgency: string }[]
  plans: { plan_id: string; title: string; status: string }[]
}

export interface AgentStatus {
  agent: string
  title: string
  role: 'monitor' | 'coordinator'
  status: 'idle' | 'preparing' | 'queued' | 'running' | 'disabled' | 'budget_stop'
  enabled: boolean
  model: string
  match_day_model: string
  heartbeat_ticks: number
  next_heartbeat_tick: number | null
  ticks_to_heartbeat: number | null
  triggers: string[]
  pending_triggers: number
  pending_kinds: string[]
  watches: string
  last_run: { run_id: string; status: string; tick: number; finished_at: number | null; latency_ms: number | null; trigger_kind: string; result: Record<string, string[]> | null; error: string | null } | null
  budget_line: string
  budget_soft: boolean
  spend_usd: number
  would_usd: number
  calls: number
  coordinator_pending: number | null
}

export interface QueueSnap {
  concurrency: number
  depth: number
  in_flight: number
  max_in_flight_observed: number
  violations: number
  overlaps_recent: number
  completed: number
  errors: number
  timeouts: number
  timeout_s: number
  queued: { run_id: string; agent: string; priority: number; waiting_s: number }[]
  running: { run_id: string; agent: string; model: string; priority: number; running_s: number }[]
}

export interface BudgetLine { line: string; cap: number; spent: number; soft: boolean; hard: boolean }
export interface Budget {
  basis: 'actual' | 'would'
  total_cap: number
  spent_total: number
  llm_actual_usd: number
  llm_would_usd: number
  manual_usd: number
  lines: BudgetLine[]
}

export interface Status {
  tick: number | null
  tick_ms: number
  provider: string
  local_model: string | null
  mc_ok: boolean
  mc_url: string
  mc_ui_url: string
  mc_error: string | null
  controller_ok: boolean | null
  controller_url: string
  schema_source: string
  runtime: boolean
  queue: QueueSnap
  agents: AgentStatus[]
  budget: Budget
  coordinator_memo: { tick: number; memo: string; run_id: string; ts: number } | null
  uptime_s: number
}

export interface LedgerAgent {
  agent: string
  calls: number
  input_tokens: number
  cached_tokens: number
  cache_write_tokens: number
  output_tokens: number
  usd: number
  would_usd: number
  usd_last_hour: number
  would_usd_last_hour: number
  usd_per_hour_avg: number
  would_usd_per_hour_avg: number
  avg_latency_ms: number
  errors: number
  match_day_model: string | null
}

export interface Ledger {
  per_agent: LedgerAgent[]
  per_model: { model: string; would_model: string; calls: number; input_tokens: number; cached_tokens: number; output_tokens: number; usd: number; would_usd: number }[]
  totals: { calls: number; input_tokens: number; cached_tokens: number; output_tokens: number; usd: number; would_usd: number }
  manual: { id: number; ts: number; line: string; usd: number; note: string; actor: string }[]
  budget: Budget
  provider: string
}

export interface ApprovalRow { id: number; ts: number; tick: number | null; actor: string; target_type: string; target_id: string; action: string; note: string }
export interface EventRow { id: number; ts: number; tick: number | null; kind: string; severity: string; message: string; ref: string | null }
export interface StandingOrder {
  order_id: string
  name: string
  enabled: number
  allowed_kinds: string[] | null
  param_bounds: Record<string, Record<string, [number | null, number | null]>> | null
  max_per_hour: number
  note: string
  created_by: string
  created_at: number
  uses: { plan_id: string; ts: number }[]
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function handle<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = `HTTP ${r.status}`
    try {
      const body: unknown = await r.json()
      if (body && typeof body === 'object' && 'detail' in body) {
        const d = (body as { detail: unknown }).detail
        msg = typeof d === 'string' ? d : JSON.stringify(d)
      }
    } catch {
      /* keep the status text */
    }
    throw new ApiError(r.status, msg)
  }
  return (await r.json()) as T
}

export async function getJson<T>(path: string): Promise<T> {
  return handle<T>(await fetch(`/api${path}`))
}

export async function postJson<T>(path: string, body: unknown): Promise<T> {
  return handle<T>(
    await fetch(`/api${path}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
  )
}
