# Agent Orchestration Spec (for workstream F, agent-ops)

Source: workstream G strategy analysis (`reports/strategy.html`, section 6). Game facts cite `docs-mirror/txt/<page>`.
Anything marked **ASSUMED** is our design choice or estimate, not a game rule.

## 1. Purpose and boundary

Two speeds, as the organizers require (`docs_skill.txt` s2-s3, `cb_hybrid-swarm-architecture.txt`):

- **Fast loop (deterministic, 1 s):** the executor. Reads approved plans and standing orders from the DB, submits
  `POST /v1/company/actions` with deterministic `idempotency_key = f"{mission_id}:{step_name}:{target_tick}"`,
  confirms each action via the `action_receipt` packet. No LLM in this loop. Not part of agent-ops.
- **Slow loop (agents, this service):** monitor agents read **our** database (never the game server directly, except the
  free public GETs that the ingestor already polls), write **opportunity cards**; the **coordinator** ranks cards and
  drafts **plans**; **humans** approve plans above a threshold; approved plans go to the executor's queue.

The judges inspect this boundary at the 3:00 PM floor walkthrough (`cb_hybrid-swarm-architecture.txt`, last line).
Every card, plan, approval and LLM call must be logged and viewable (thread viewer + ledger).

## 2. Data the agents read (provided by mission-control ingestor, workstream D)

Agents query tables; table names below are **proposed**, align with D's schema.

> **As built (H, 2026-12-11):** mission-control's real table and view names (`macro_curves`, `v_rfp_deadline`,
> `v_implied_world_supply`, `v_our_fleet_status`, `triggers`, ...) are mapped one-to-one in
> `mission-control/README.md` § Agent-ops mapping. agent-ops reads them over HTTP (`POST :8200/api/sql`, read-only).

| Source | Kind | Poll / push | Proposed table |
|---|---|---|---|
| `WS /ws/company/stream` | all 9 packet kinds (`docs_protocol.txt` s5) | push | `stream_packets(stream_epoch, seq, tick, kind, payload_json)` |
| `GET /v1/market/macro` | 4 demand curves, current prices | every 5 ticks | `macro_snapshots(tick, json)` |
| `GET /v1/market/orderbook` | resting orders + 16-tick trade tape | every 5 ticks | `orderbook_snapshots`, `trades` (dedupe by trade id) |
| `GET /v1/rfps` (Bearer) | RFPs incl. `bid_count`, `my_bid`, consortiums, `public_utilities` | every 5 ticks | `rfps`, `rfp_history(tick, rfp_id, bid_count)` |
| `GET /v1/p2p/listings` | service listings | every 15 ticks | `listings` |
| `GET /v1/p2p/contracts` (Bearer) | our contracts | every 15 ticks | `contracts` |
| `GET /v1/comms` | public broadcast, 16-tick window | every 5 ticks | `comms` (dedupe by id) |
| `GET /v1/leaderboard` (Bearer) | NEV rankings + our breakdown | every 10 ticks | `leaderboard(tick, company_id, nev, ...)` |
| `GET /v1/company/whoami` | cash, NEV, home weather | every 5 ticks | `whoami` |
| `GET /v1/catalog` | static world | once at boot | `catalog` |

Never call `/v1/company/state` or `/v1/company/telemetry?compact=0` from agents: 1 free full pull per 32 ticks, then
$2,500-$25,000 each (`docs_protocol.txt` s3.2).

Derived views agents should get pre-computed (cheap SQL/Python, not LLM):
- `implied_world_supply(market, tick)`: invert the demand curve, `Q_world = (P_base/P - 1) * Q_cap / 0.65`
  (`docs_physics.txt` s6). This tells us how crowded each export market is.
- `rfp_deadline_view`: open RFPs with `ticks_to_deadline`, `bid_count`, ceiling, our capability match.
- `rival_activity(company_id)`: NEV slope, trades, listings, comms mentions, last seen.
- `our_fleet_status`: per assembly health, link tier, bus temp, fuel, faults (from `telemetry_pulse`).

## 3. Agent roster

All monitors are stateless per call: input = role prompt (cached) + a compact JSON digest built by SQL for that role
+ open cards from the same role (to avoid duplicates). Output = 0..N cards (structured output, schema in s4).

| Agent | Model (match day) | Model (tonight) | Watches | Triggers | Heartbeat |
|---|---|---|---|---|---|
| `market_analyst` | `claude-haiku-5-5` | local `qwen4-35b-a3b` | macro_snapshots, implied_world_supply, orderbook, trades, our inventories | macro price move > 5% in 30 ticks; new trade at a node we hold custody; spread > 10% between hubs | 60 ticks |
| `contracts_scout` | `claude-haiku-5-5` | local | rfps, rfp_history, listings, consortiums, contracts | new RFP; `bid_count` change; RFP < 120 ticks to deadline; new consortium; contract state change | 90 ticks |
| `flight_ops_watcher` | `claude-haiku-5-5` | local | flight_playback, action_receipt (ok=false), event (warning+), telemetry_pulse home_weather, fleet status | any failed receipt; any `flight_playback` outcome != success; event severity >= warning; weather clearance change before a scheduled launch | 120 ticks |
| `competitor_intel` | `claude-haiku-5-5` | local | leaderboard, comms, trades, listings, public_utilities | rank change in top 10; rival NEV drop > 15% (likely RUD); new public utility or tariff | 180 ticks |
| `survey_analyst` | `claude-sonnet-5-5` | local | recon_geoscan cells, assay_discovery | each geoscan flush; each assay_discovery | none (event only) |
| `transfer_window_scout` | `claude-haiku-5-5` (summary only; math is deterministic) | local | output of our Lambert/porkchop worker | window opens within 300 ticks | 300 ticks |
| `negotiator_comms` | `claude-sonnet-5-5` | local | dm_received, comms mentioning us, contract proposals to us | every DM; every proposal to us | none |
| `crash_diagnostician` | `claude-sonnet-5-5` (escalate to Opus on 2nd failure) | local | full flight_playback trace + program source + local-sim replay | flight failure, `vm_error`, `script_error` | none |
| `coordinator` | `claude-opus-5-5` | local | all open cards, active plans, budget ledger, standing orders, state summary | any card with urgency `now` and `est_nev_delta` > $100k; any human request | 300 ticks |

**ASSUMED** limits: per-agent minimum spacing 20 ticks between calls (debounce event storms); at most 1 call in flight per
agent; global LLM queue with concurrency 1 tonight (local server handles one request at a time, `PLAN.md`) and
concurrency 4 on match day.

## 4. Opportunity card schema

```json
{
  "card_id": "card-812-market_analyst-03",
  "created_tick": 812,
  "expires_tick": 872,
  "source_agent": "market_analyst",
  "kind": "opportunity",
  "category": "market",
  "title": "Orbital compute under-supplied: implied world supply 0.31 x Q_cap",
  "summary": "Macro price $560/PFLOP-tick implies ~28 PFLOP world supply. One more cluster earns ~$2.5k/tick.",
  "evidence": [
    {"source": "GET /v1/market/macro", "db_ref": "macro_snapshots:tick=812", "field": "orbital_compute_usd_per_pflop_tick", "value": 560.0, "observed_tick": 812}
  ],
  "proposed_actions": [
    {"kind": "build_assembly", "blueprint_id": "bp-compute-sso-1", "node_id": "earth_home", "packed": true, "label": "kit-compute-2"}
  ],
  "estimate": {
    "est_nev_delta_usd": 1800000,
    "p_success": 0.8,
    "cost_usd": 450000,
    "downside_usd": -450000,
    "time_to_value_ticks": 900
  },
  "confidence": 0.6,
  "urgency": "lt_600_ticks",
  "approval_class": "human",
  "dedupe_key": "market:orbital_compute:add_capacity",
  "status": "new",
  "supersedes": [],
  "links": {"plan_id": null, "thread_id": "thr-..."}
}
```

Field rules:
- `kind`: `opportunity | risk | finding | prediction | plan_request`.
- `category`: `market | contract | flight_ops | competitor | survey | transfer_window | comms | finance | infra`.
- `evidence` is mandatory and must point at a DB row or endpoint field with the tick observed. Cards without evidence are
  rejected by the service (not shown to humans).
- `proposed_actions` must validate against the action JSON schema (`/v1/schema`; strict `deny_unknown_fields`,
  `docs_actions.txt`) before the card is accepted. Invalid actions -> card stored with `status: "invalid"` and the
  validation error, never forwarded.
- `urgency`: `now` (< 30 ticks) | `lt_60_ticks` | `lt_600_ticks` | `background`.
- `approval_class` is computed by the service from the policy in s6, not trusted from the LLM.
- `status` lifecycle: `new -> ranked -> planned -> awaiting_approval -> approved | rejected -> executing -> done | failed`;
  any state -> `expired` at `expires_tick`.
- `dedupe_key`: a new card with the same key while one is open updates it (`supersedes`) instead of adding a row.

## 5. Plan schema (coordinator output)

```json
{
  "plan_id": "plan-830-01",
  "created_tick": 830,
  "card_ids": ["card-812-market_analyst-03"],
  "mission_id": "compute-2",
  "rationale": "Ranked #1: highest NEV/$ and the window before rivals' second clusters ...",
  "steps": [
    {"step_name": "build_kit", "target_tick": 835,
     "preconditions": ["cash_usd >= 600000"],
     "actions": [{"kind": "build_assembly", "blueprint_id": "bp-compute-sso-1", "node_id": "earth_home", "packed": true, "label": "kit-compute-2"}],
     "confirm": {"packet": "action_receipt", "ok": true}},
    {"step_name": "launch", "target_tick": null,
     "preconditions": ["home_weather.clearance == 'clear'", "receipt(build_kit).ok"],
     "actions": [{"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return", "launch_azimuth_deg": 45.0, "kits": ["kit-compute-2"]}],
     "confirm": {"packet": "flight_playback", "outcome": "success"}}
  ],
  "spend_cap_usd": 650000,
  "abort_if": ["any step receipt ok=false twice", "cash_usd < 300000"],
  "approval": {"required": true, "approved_by": null, "approved_at_tick": null}
}
```

The executor treats `target_tick: null` as "first tick all preconditions are true". Preconditions are a small,
whitelisted expression language over the state view (no `eval` of LLM text).

## 6. Approval policy (auto vs human)

| Class | Examples | Who approves |
|---|---|---|
| **Deterministic (no agent)** | FDIR reflexes in `step_site`; weather holds; refuel to plan; reconnect/backfill; repay credit when cash > threshold | code only |
| **Auto** (executor runs immediately, logged) | P2P orders inside a pre-set price band and size <= 50 t; cancel own stale orders; `send_comms` from approved templates; RFP bids with bond <= $10k on capabilities flagged "deliverable now"; listing price changes <= 20% | service policy |
| **Coordinator** (Opus decides, humans notified) | tariff changes <= 30%; accept P2P contracts with escrowed payment to us and no delivery obligation beyond what is already in orbit; claim consortium legs we already can fulfil | coordinator |
| **Human (any 1 teammate)** | any `launch_transit`; `build_assembly` or `build_earth_pad` > $250k; `draw_credit`; RFP bids with bond > $10k or new delivery obligations; `propose_consortium`; new flight software bound to a live vehicle; HITL spend beyond $20k/hour; anything with `downside_usd` < -$500k | human |
| **Never automated** | `weather_override: true`; deleting blueprints/programs in use; `scrap_assembly` on an active asset | human, typed confirmation |

After **3:00 PM tools-down** humans may not be at the keyboard. **Standing orders** (pre-approved plan templates with
parameter ranges, e.g. "relaunch compute kit if weather clear and cash > $1M, max 2 per hour") let the coordinator act
inside a pre-approved envelope. The service must show which standing order authorized each action.

Approval UX: card + plan + evidence links + estimated NEV delta + downside; buttons approve / reject / edit-params;
anyone on the team can approve; an `urgency: now` card pages all four people (sound + browser notification).
Unapproved cards expire at `expires_tick`; nothing executes by default on timeout.

## 7. Trigger and cadence rules

- Event bus: the ingestor emits `trigger(kind, ref)` rows (new RFP, bid_count change, failed receipt, flight_playback,
  event >= warning, dm_received, geoscan flush, assay_discovery, price move, rank change).
- Each agent subscribes to its triggers (table in s3) plus a heartbeat. Debounce 20 ticks per agent; coalesce triggers
  that arrive while a call is in flight into the next call.
- Coordinator runs every 300 ticks or immediately on a qualifying `now` card. It sees at most the top 25 open cards
  by `est_nev_delta_usd * p_success / max(1, cost_usd)` plus all `now` cards.
- On budget pressure (s8) heartbeats stretch x2 before any agent is disabled.

## 8. Budget ledger ($500 Anthropic credit; full math in `reports/analysis/out/llm_budget.txt`)

Prices per 1M tokens (Anthropic list, claude-api skill table cached 2026-11-03; Opus/Sonnet 5.5 cache-read rates
corroborated on platform.claude.com pricing page):
Haiku 5.5 $0.10 in / $0.50 out; Sonnet 5.5 $2 / $10 (cache read $0.10); Opus 5.5 $4 / $20 (cache read $0.20);
Fable 5.2 $8 / $40.

| Line | Estimate | Cap |
|---|---|---|
| Runtime monitors + coordinator, 4 h | ~$24 (Opus coordinator ~$17 of it) | $60 |
| Crash / what-if deep dives (Opus) | ~$15 | $30 |
| Claude Code build phase (4 devs, Opus 5.5) | $153 normal, $378 heavy | $260 |
| Reserve | | $150 |

Ledger requirements: record `(agent, model, input_tokens, cached_tokens, output_tokens, usd)` per call from the API
`usage` block; show $/hour per agent; soft limit at 80% of a line (stretch heartbeats, coordinator falls back to
`claude-sonnet-5-5`), hard limit at 100% (agent disabled, humans alerted). Put the static role prompt and schema first
and mark them cacheable so repeated calls read from cache.

## 9. Interfaces agent-ops must expose

- `GET /cards?status=&category=` and `POST /cards/{id}/approve|reject` (any teammate).
- `GET /plans`, `POST /plans/{id}/approve`, `GET /standing-orders`, `POST /standing-orders`.
- `GET /threads/{id}`: full prompt/response per LLM call for the judge walkthrough.
- `GET /ledger`: spend per agent/model/hour; `GET /status`: queue depth, last run per agent, provider in use.
- `POST /ideas`: humans submit plan ideas; they become `plan_request` cards for the coordinator.
- Writes approved plans to the executor queue table (`approved_plans`) and never calls `POST /v1/company/actions` itself.

> **As built (H, 2026-12-11):** the executor is the team-sample controller (`team-controller`, port 8410). agent-ops
> keeps `approved_plans` in its own DB (`GET :8300/api/approved-plans`) and hands each one over with
> `POST {CONTROLLER_URL}/v1/plans`; the controller reports per-step receipts back (`GET :8410/v1/plans/<id>`).
> All agent-ops routes are under `/api` (e.g. `GET :8300/api/cards`). The transfer_window_scout ships disabled:
> there is no Lambert/porkchop worker feeding it yet. Verified end to end in Docker: card approved in the UI ->
> plan -> controller -> `action_receipt` visible in agent-ops and mission-control (STATUS.md § H).

## 10. Acceptance checks for F

1. With the `mock` provider, a synthetic macro price drop produces exactly one `market_analyst` card (dedupe works).
2. A card with an unknown action field is stored as `invalid`, not forwarded.
3. A `launch_transit` card is always `approval_class: human`, whatever the LLM wrote.
4. With the `local` provider, no two LLM calls overlap (queue concurrency 1).
5. Ledger totals match the sum of per-call `usage` records.
