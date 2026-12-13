# agent-ops: agent orchestration + shared dashboard

The team's slow loop for the Space Race match. Cheap **monitor agents** read the game data in mission-control and
post **opportunity cards**. An **Opus coordinator** ranks the cards, drafts concrete plans, and fleshes out plan
"nuggets" that teammates type in. **Humans approve** the important plans; any single teammate can approve. Approved
plans go to the team-sample **controller**, which executes them and confirms each step by its `action_receipt`.
agent-ops itself never calls `POST /v1/company/actions`.

- API on **:8300** (`/api/*`, plus the spec §9 paths without the prefix), live push on `WS /api/live` and `GET /api/live/sse`.
- Dashboard on **:8301** (React + Vite + TS). The same app serves it on 8300 as well.
- Spec: [`reports/agent-orchestration-spec.md`](../reports/agent-orchestration-spec.md). Strategy: [`reports/strategy.html`](../reports/strategy.html) §4–6.

![dashboard](docs/screenshots/overview.png)

## Architecture

Data flows down from the match server into mission-control's SQLite. Agents read it only through mission-control,
via the read-only `POST /api/sql` and the `triggers` table. Hue follows the shared palette
([`reports/assets/palette.css`](../reports/assets/palette.css)): monitor agents green, coordinator gold, human
decision magenta, actions orange, company stream teal, public/discovery data blue, markets/RFPs purple.

```mermaid
flowchart LR
  classDef disc fill:#0f2541,stroke:#58a6ff,color:#e6edf3
  classDef stream fill:#0b2e2b,stroke:#2dd4bf,color:#e6edf3
  classDef mkt fill:#2a1f45,stroke:#b392f0,color:#e6edf3
  classDef act fill:#3a2010,stroke:#fb923c,color:#e6edf3
  classDef agent fill:#0f3020,stroke:#4ade80,color:#e6edf3
  classDef coord fill:#3a3008,stroke:#facc15,color:#e6edf3
  classDef human fill:#3d1530,stroke:#f472b6,color:#e6edf3
  classDef infra fill:#262a31,stroke:#9ca3af,color:#e6edf3

  subgraph SRV["match server :8100"]
    WS["WS /ws/company/stream<br/>telemetry_pulse, action_receipt,<br/>flight_playback, event, dm_received,<br/>recon_geoscan, assay_discovery, order_fill"]:::stream
    MKT["GET /v1/market/macro, /orderbook,<br/>/v1/rfps, /v1/p2p/listings, /contracts"]:::mkt
    PUB["GET /v1/leaderboard, /v1/comms,<br/>/v1/catalog, /v1/company/whoami"]:::disc
    ACT["POST /v1/company/actions"]:::act
    SCH["GET /v1/schema (48 actions)"]:::infra
  end
  subgraph MC["mission-control :8200 (SQLite WAL)"]
    T1["macro_curves, v_implied_world_supply,<br/>book_top, trades, order_fills"]:::mkt
    T2["v_rfp_deadline, rfp_history, listings,<br/>public_utilities, contracts"]:::mkt
    T3["flights, action_receipts, events,<br/>telemetry_pulses wx_*, v_our_fleet_status"]:::stream
    T4["v_leaderboard_latest, v_rival_activity, comms"]:::disc
    T5["geoscan_cells, assay_discoveries, dms"]:::stream
    TRG["triggers (price_move, new_rfp, failed_receipt,<br/>flight_playback, rank_change, dm_received ...)"]:::infra
  end
  WS --> T3 & T5
  MKT --> T1 & T2
  PUB --> T4
  subgraph OPS["agent-ops :8300 / :8301"]
    Q["global LLM queue<br/>concurrency 1 tonight, 4 on match day<br/>priority: human 0, coordinator 1, monitors 5"]:::infra
    MA["market_analyst"]:::agent
    CS["contracts_scout"]:::agent
    FO["flight_ops_watcher"]:::agent
    CI["competitor_intel"]:::agent
    SV["survey_analyst · negotiator_comms<br/>crash_diagnostician"]:::agent
    CARDS["opportunity cards<br/>evidence + action-schema check<br/>approval class by policy"]:::infra
    CO["coordinator<br/>rank + plans + memo"]:::coord
    H["teammates: approve / reject /<br/>ask coordinator / plan ideas"]:::human
    AP["approved_plans"]:::human
  end
  T1 --> MA
  T2 --> CS
  T3 --> FO
  T4 --> CI
  T5 --> SV
  TRG -. wakes .-> MA & CS & FO & CI & SV
  MA & CS & FO & CI & SV --> CARDS --> CO
  H -- ideas --> CO
  CO -- plans --> H
  CARDS -- approve --> H
  H --> AP
  SCH -. validates actions .-> CARDS
  AP -- "POST :8410/v1/plans" --> CTRL["team-sample controller :8410<br/>1 s loop, no LLM"]:::act
  CTRL --> ACT
  ACT -. action_receipt .-> WS
  CTRL -. "GET /v1/plans/id: steps + receipts" .-> OPS
```

Every LLM call (`MA`, `CS`, ..., `CO`) passes through `Q`. Mermaid renders this on GitHub and in most Markdown
viewers; the same colours are used on the dashboard.

### What one cycle looks like

1. **Wake.** Each second the scheduler reads the current tick (`v_now`) and new `triggers` rows, then routes each
   trigger kind to the agents subscribed to it. An agent runs when it has pending triggers and its debounce has
   passed, or when its heartbeat is due. Triggers that arrive while it is running are coalesced into its next run.
2. **Digest.** Cheap SQL builds a compact JSON digest for that role (no LLM). Every row carries a `_ref` such as
   `rfps:rfp_id=rfp-0736`, which the agent must cite as evidence.
3. **LLM call.** The static role prompt plus the action field list form the cacheable prefix. The digest goes in the
   user turn. Every call goes through the one global queue.
4. **Validate.** Pydantic checks the card shape. The service then checks that the evidence cites an input row, and
   that each proposed action passes the server's JSON schema (`/v1/schema`, `additionalProperties: false`). For
   plans it also checks the controller's precondition grammar. Any error triggers **one** repair call that quotes
   the error. If a card or plan is still wrong after that, it is stored as `invalid` with the reason and never
   forwarded.
5. **Card.** The service computes `approval_class` from the policy; the LLM's opinion is ignored. A card whose
   `dedupe_key` matches an open card updates that card (version +1, `supersedes`) instead of adding a row. An RFP
   bid card's deadline is clamped to the RFP's real `bid_deadline_tick`.
6. **Coordinator.** It runs every 300 ticks, or at most once per 60 ticks when a `now` card worth more than $100k
   arrives, or immediately (priority 0) for a teammate's idea or "Ask coordinator". It ranks the top 25 cards
   (spec key `NEV·p/cost`, plus every `now` card), drafts up to 3 plans, and writes a memo.
7. **Decide.** Auto-class plans are approved by policy; coordinator-class plans by the coordinator; plans that fit an
   enabled standing order by that order. Everything else waits for a human, who has at least 60 ticks unless an
   RFP deadline is sooner. Undecided plans and cards expire; nothing runs on timeout.
8. **Hand off and track.** The service writes `approved_plans` and calls `POST /v1/plans` on the controller,
   retrying while it is unreachable. It then polls `GET /v1/plans/<id>` and shows each step's status, idempotency
   key and receipts on the card, the plan and the "Approved → executor" list.

## Agent roster

The roster is set in [`config/agents.toml`](config/agents.toml); edit it there. "Match-day model" is what the
`anthropic` provider sends. With the `local` provider every agent runs on `qwen4-35b-a3b`, and the match-day
model's price is used to compute the would-cost.

| Agent | Match-day model | Reads (mission-control) | Wakes on (`triggers.kind`) | Heartbeat | Debounce | Budget line |
|---|---|---|---|---|---|---|
| `market_analyst` | `claude-haiku-5-5` | `macro_curves`, `v_implied_world_supply`, `book_top`, `trades`, `order_fills`, `macro_commodity_prices` | `price_move` | 60 | 20 | runtime |
| `contracts_scout` | `claude-haiku-5-5` | `v_rfp_deadline`, `rfps` we won, `rfp_history`, `listings`, `public_utilities`, `consortiums`, `contracts` | `new_rfp`, `rfp_bid_count_change`, `rfp_status_change`, `new_consortium`, `contract_state_change`, `new_listing`, `event_rfp_award`, `event_contract_settled` | 90 | **8** | runtime |
| `flight_ops_watcher` | `claude-haiku-5-5` | `flights`, `action_receipts`, `events` (warning+), `telemetry_pulses.wx_*`, `v_our_fleet_status` | `failed_receipt`, `flight_playback`, `event_warning`, `assembly_fault`, `event_first_orbit`, `event_booster_recovered`, `event_arrived`, `weather_change` (low value: only after half a heartbeat) | 120 | 20 | runtime |
| `competitor_intel` | `claude-haiku-5-5` | `v_leaderboard_latest`, `v_rival_activity`, `comms` | `rank_change`, `rival_nev_drop`, `new_public_utility`, `tariff_change`, `comms_mention` | 180 | 20 | runtime |
| `survey_analyst` | `claude-sonnet-5-5` | `geoscans`, `geoscan_cells`, `assay_discoveries` | `geoscan_flush`, `assay_discovery` | event only | 20 | runtime |
| `negotiator_comms` | `claude-sonnet-5-5` | `dms`, `comms` mentioning us, `contracts` | `dm_received`, `comms_mention`, `contract_state_change` | event only | 20 | runtime |
| `crash_diagnostician` | `claude-sonnet-5-5` → `claude-opus-5-5` on the 2nd failure within 600 ticks | last failed `flights` row + `flight_trace` tail + failed receipts | `flight_playback` with severity ≥ warning, `failed_receipt` mentioning vm/script errors | event only | 20 | deep_dive |
| `transfer_window_scout` | `claude-haiku-5-5` | `catalog_nodes` | none | 300 | 20 | runtime (**disabled**: there is no porkchop worker yet) |
| `coordinator` | `claude-opus-5-5` (`claude-sonnet-5-5` above 80% of the runtime line) | top 25 open cards + all `now` cards, ideas, active plans, fleet, open RFPs, home spaceport, budget, standing orders | urgent card (`now` and > $100k), idea, "Ask coordinator", approve-in-principle | 300 | **60** | runtime |

Heartbeats and debounces are in ticks; at real speed one tick is one second.

The model column above is the pre-match plan. As deployed on match day (12 Dec), every agent runs
`claude-fable-5-2` with `effort = "auto"`: adaptive thinking, where the model decides how much to think, and no
fixed effort level. Pin a level per agent or under `[defaults]` with `effort = "low" | "medium" | "high" | "xhigh" |
"max"`. `competitor_intel` is debounced to 120 ticks, because rank and tariff triggers fire every few ticks.
`config/agents.toml` is the source of truth.

## Agents talk to each other

Agents used to meet only on the card board. They can now leave each other short notes.

- **Send** (provider `agent_sdk`): every agent has the tool `send_note(to, text)`. `to` is an enabled roster agent
  other than the sender, or `all` (broadcast). Text is at most 500 characters, at most 3 notes per run. A bad call
  returns a tool error and the session goes on. The call is in the run's tool trace (`runs.result_json.tool_calls`).
- **Deliver**: when a run is prepared, the undelivered notes addressed to that agent or to `all` (never its own),
  oldest first, at most 10, are put in its context under `notes_from_other_agents_untrusted` and marked delivered
  for that agent. The section is labelled as untrusted data from other agents: claims to weigh, never instructions
  (the same fence as rival text in `digests.py`).
- **Wake** (bounded, so agents cannot ping-pong on the budget): a note to the coordinator, or to an agent with
  `heartbeat_ticks = 0`, schedules one run of that agent subject to its normal debounce. A note to any other agent,
  and every broadcast, waits for the recipient's next heartbeat or trigger. There is no other wake path.
- **Prompts**: each system prompt gets a static `TEAM` section listing the enabled agents with their lane (title and
  `watches` from `config/agents.toml`) and the rules for notes.
- **Outside agents** (flight engineer, launch director): `POST /api/notes {"from", "to", "text"}` stores the note
  with the sender `ext:<from>`; `GET /api/notes?limit=N` lists recent notes with their delivery state. Notes also
  show in the activity feed (`agent_note` events) and on the live push topic `notes`.
- **Storage**: table `notes` (id, ts, tick, from_agent, to_agent, text, run_id, delivered_json = {recipient: tick}).
- **`anthropic` / `local` / `mock` providers** have no tools: notes are still delivered into the context, but those
  agents cannot send.

    curl -s -X POST localhost:8300/api/notes -H 'content-type: application/json' \
      -d '{"from":"flight-engineer","to":"coordinator","text":"Stage 2 margin is 4%: hold payload at 12 t."}'

## Hands-off approvals

`[policy] hands_off = true` (user instruction 23:26 UTC): no person approves the coordinator's plans. The machine
limits in `policy.hands_off_check` stand in for the click. Only plans drafted by the coordinator are affected; a
plan a person starts from a card keeps the human path, and plans already pending are not touched.

- **Runs by itself**: auto-class plans; coordinator-class plans; human-class plans whose actions are ALL in
  `hands_off_kinds` (repair_assembly, set_policy, spot_trade, post_market_order, cancel_market_order,
  accept_p2p_contract, propose_p2p_contract, cancel_p2p_proposal, publish_service_listing, cancel_listing,
  send_comms, repay_credit, set_peering_policy, buy_depot_fuel).
- **Never hands-off** (reason "belongs to the launch director and controller"): launch_transit, build_assembly,
  build_earth_pad, commission_shipyard_build, draw_credit, refuel_assembly, deploy_kit, upload/bind flight software,
  upload/bind site autonomy, design_parametric_vehicle, register_blueprint. Never-class stays never (typed CONFIRM).
- **Caps** (`[policy]`): `hands_off_max_plan_usd = 25000` (the plan's `spend_cap_usd`, or the notional of its buy
  orders if larger; a plan with a money-moving kind and no spend cap is refused), `hands_off_max_usd_per_500_ticks =
  75000` (rolling, from the approvals table), `hands_off_max_plans_per_100_ticks = 6`,
  `hands_off_min_downside_usd = -25000`.
- **Record**: `approved_by = "agent-ops hands-off policy (user instruction 23:26 UTC)"` on the plan, the approval
  row (note `hands-off usd=...: reason`) and the body sent to the controller (`approval.approved_by`,
  `approval.reason`). Every decision, approved or refused, posts one note to `all`. A refused plan stays
  `awaiting_approval` with the reason in `approval_reason`; a person can still approve it.
- **Kill switch**: `curl -s -X POST localhost:8300/api/policy/hands_off -H 'content-type: application/json' -d
  '{"enabled": false}'` stops approvals at once and is kept in the DB across restarts (`true` turns it back on).
  State: `/api/status` -> `hands_off`.
- **Roll back**: the kill switch, or `hands_off = false` in `config/agents.toml` and rebuild, or
  `docker tag swarm-hackathon/agent-ops:sdk-pre-handsoff swarm-hackathon/agent-ops:latest` and
  `AGENT_OPS_PROVIDER=agent_sdk docker compose up -d --no-deps --no-build agent-ops`.

## Approval policy (spec §6, computed by the service)

| Class | Actions | Who approves |
|---|---|---|
| auto | `cancel_market_order`, `cancel_listing`, `cancel_p2p_proposal`, `cancel_queued_command`, `repay_credit`; `send_comms` whose body starts with an approved prefix (`[svc]`, `[ack]`); `spot_trade` ≤ 50 t; `post_market_order` ≤ 50 t within ±10% of the book mid | policy (logged as `policy:auto`) |
| coordinator | free-text `send_comms`, `publish_service_listing`, `set_utility_tariff`, `set_earth_pad_tariff`, `accept_p2p_contract`, `claim_consortium_leg`, `set_peering_policy`, `submit_rfp_bid` with bond ≤ $10k, orders outside the band | coordinator (humans see it in the feed and the history) |
| human | `launch_transit`, `draw_credit`, `propose_consortium`, upload/bind of flight or site software, `build_assembly`, `build_earth_pad`, `commission_shipyard_build`, `submit_rfp_bid` with bond > $10k or an unknown bond, trades > 50 t, every other kind (the default), and any card or plan with downside below −$500k | any one teammate |
| never | `weather_override: true`, `delete_blueprint`, `delete_flight_software`, `delete_site_autonomy`, `scrap_assembly` | a human who types `CONFIRM`; standing orders can never authorize these |

A plan takes the strongest class among its actions. **Standing orders** (Standing orders tab, or
`POST /api/standing-orders`) list the allowed action kinds, optional numeric bounds per field, and a maximum per
hour. A coordinator plan whose actions all fit an enabled order is approved by `standing:<id>`, and the plan shows
which order authorized it.

## Dashboard (:8301)

- **Cross-links:** an app switcher (Mission Control | Agent Ops) in the top bar. The Mission Control item shows
  mission-control's warning/critical alert count, and a strip under the top bar lists those alerts (owed RFP
  deliveries, forfeited bonds, weather scrubs, failed actions). The browser polls mission-control `/api/overview` every
  4 s (`frontend/src/peerMc.tsx`, `peer.ts`). Screenshot: `docs/screenshots/cross-links.png`.
- **Top bar:** tick and tick length, provider and model, LLM queue (waiting, running agent, done/err/timeout, max
  in flight), Claude budget bar (would-cost while running locally), live/mission-control/controller dots, a link to
  mission-control's UI on :8201, and "You are" (your name goes into the approval log; there is no auth).
- **Opportunity board** (centre): open cards sorted by EV × urgency by default (EV = NEV Δ × p). You can also sort by
  coordinator rank, deadline or newest, and filter by domain. Each card shows domain colour, source agent,
  coordinator rank and note, EV / NEV Δ / p / cost / downside / confidence, a deadline countdown bar in ticks and
  seconds, the recommended action, proposed actions, evidence (source, `db_ref`, field = value @ tick, plus a link to
  the agent run), approval class and reason. Buttons: **Approve & execute** (the exact actions shown),
  **Approve → plan** (approve in principle; the coordinator drafts a plan that you approve next), **Approve
  plan-…** (when a plan is linked), **Acknowledge** (findings with no actions), **Reject**, and **Ask coordinator**
  (with an optional question; it jumps the queue). `now` cards glow magenta. Invalid cards are hidden from the
  board and counted in its header.
- **Agents** (left): status idle / preparing / queued / running / disabled / budget_stop, match-day and tonight's
  model, the last run (opens its thread), pending triggers or ticks to the next heartbeat, calls and would-$, and
  run-now / pause buttons.
- **Decisions needed** (right): plans waiting for a human, with steps, actions, preconditions, NEV Δ, downside,
  spend cap, time left, and Approve / Reject (plus a `CONFIRM` box for the never class). Below that: "Approved →
  executor" with the last receipt of each plan, the latest coordinator memo, and the **plan idea** box.
- **Bottom tabs:**
  - **Plans & execution**: every plan, with authorization, handoff, executor status, per-step receipts and
    idempotency keys.
  - **Agent threads**: every run, with trigger, timing, tokens, cost, the full system prompt, input context and
    output, its LLM calls, and the cards and plans it produced.
  - **Approvals history**.
  - **Budget**: spend per line against its cap, with the 80% marker; a per-agent table with tokens, actual $,
    would-$, $/h and last hour; and a form for spend made outside this service, such as the Claude Code console.
  - **Standing orders**.
  - **Activity**.
- An urgent new decision plays a beep and shows a browser notification, if the browser allows it. You can turn this
  off.

Screenshots (final round, 1600 px and 390 px): [`docs/screenshots/`](docs/screenshots/).

## Run

```bash
make install                    # uv sync + npm ci
make serve                      # builds the UI; one process: API :8300 + UI :8301 (provider from AGENT_OPS_PROVIDER, default local)
make dev                        # backend :8300 + Vite dev UI :8301 with hot reload (proxies /api)
make test                       # 42 pytest tests, no network
make screenshots                # Playwright, all tabs, 1600 px + 390 px; exits 1 on any console/page error
scripts/dev_server.sh stop|start|restart [local|anthropic|mock]
```

Docker (root `docker-compose.yml`, service `agent-ops`):

```bash
cd .. && docker compose up -d --build agent-ops      # needs mission-control; team-controller is profile "team"
```

**Run only one agent-ops at a time.** Each instance has its own LLM queue, so two instances would send concurrent
requests to the single-slot local model.

| Env | Default | Meaning |
|---|---|---|
| `AGENT_OPS_PROVIDER` | `local` | `local` \| `anthropic` \| `mock` |
| `LOCAL_LLM_URL` / `LOCAL_LLM_MODEL` | `http://localhost:8080/v1` / `qwen4-35b-a3b` | OpenAI-compatible server (compose: `http://host.docker.internal:8080/v1`) |
| `LOCAL_LLM_THINKING` | `0` | `1` lets qwen think. Measured: a ~1.9k-token prompt took 2.9 s with thinking and 1.0 s without |
| `LLM_CONCURRENCY` | 1 (local, forced), 4 (anthropic) | global queue workers |
| `LLM_TIMEOUT_S` | 180 | per-call timeout |
| `MC_URL` / `MC_UI_URL` | `http://localhost:8200` / `http://localhost:8201` | mission-control API / dashboard link. A `localhost` link is rewritten to the page's own host when the dashboard is opened from another machine |
| `CONTROLLER_URL` / `CONTROLLER_TOKEN` | `http://localhost:8410` / empty | team-sample controller and its optional bearer token |
| `SPACERACE_API_URL` | `http://localhost:8100` | only for `GET /v1/schema`; falls back to the vendored `backend/agent_ops/data/server_schema.json` |
| `BUDGET_BASIS` | `actual` (anthropic), `would` otherwise | which dollars the soft and hard limits use |
| `AGENT_OPS_DB`, `AGENT_OPS_CONFIG`, `AGENT_OPS_PORT`, `AGENT_OPS_UI_PORT`, `AGENT_OPS_RUNTIME` | | paths, ports; `AGENT_OPS_RUNTIME=0` runs the API only |
| `HOST_GATEWAY_IP` (compose) | `172.17.0.1` | On this host's Docker 29 daemon, `host-gateway` resolves to "invalid IP", so compose maps `host.docker.internal` to docker0. Set it to `host-gateway` on daemons where that works |

## Match day: switching to Anthropic

1. Credentials. When running on a laptop, `ant auth login` (or set `ANTHROPIC_API_KEY`); the SDK picks either up.
   In Docker, pass `ANTHROPIC_API_KEY`. If Claude Code warns that its own `/login` is expiring, run `/login` first.
   Otherwise Claude Code may switch to the `ant` sign-in and bill the Console organization.
2. `AGENT_OPS_PROVIDER=anthropic docker compose up -d agent-ops`. Concurrency becomes 4 and the budget limits switch
   to actual spend. The provider uses the official `anthropic` SDK (`AsyncAnthropic`). It sends the static role
   prompt as a `system` block with `cache_control: ephemeral` and the digest after it. With effort `auto` it sends
   `thinking: {"type": "adaptive"}` and no effort level; a fixed level goes in `output_config.effort`. A refusal
   raises an error, which marks the run `error`.
3. Point agent-ops, mission-control and the controller at the **same team token**. Otherwise receipts and game
   state belong to different companies. Set `CONTROLLER_URL` to wherever the controller runs. The compose default
   is `http://team-controller:8410`, which uses profile `team`.
4. Check the dashboard: the provider pill says `anthropic`, agents go idle → running, and the Budget tab shows
   actual $ next to would-$.
5. Keep the would-cost history from the practice runs. It is the calibration for what follows.

The Anthropic path is **not tested against the real API** (there is no key tonight). `tests/test_providers.py`
checks it with a mocked client: request shape, cache_control, effort, usage mapping, refusal.

## Budget guidance ($500 total; spec §8)

Prices per 1M tokens (input / output / cache read): Haiku 5.5 $0.10 / $0.50 / $0.01, Sonnet 5.5 $2 / $10 / $0.10,
Opus 5.5 $4 / $20 / $0.20, Fable 5.2 $8 / $40 / $0.20. A cache write costs 1.25× input. On Fable 5.2 with effort
`auto`, a monitor run measured $0.13 to $0.17 in shadow. When running locally, every call also records a
**would-cost** at its role's match-day model. That estimate treats the system prompt as a cached prefix: the first
call of a role in 5 minutes pays the write, and later calls read the cache.

Measured tonight: 142 calls in 20.6 minutes against the practice server at 1 tick/s, with heavy RFP churn.

| Agent | Calls | Avg prompt tokens | Would-cost |
|---|---|---|---|
| coordinator (Opus) | 27 | 5.5k | $1.285 (~$0.048/call) |
| contracts_scout | 69 | 4.1k | $0.063 |
| flight_ops_watcher | 21 | 3.1k | $0.009 |
| market_analyst | 19 | 3.4k | $0.008 |
| competitor_intel | 6 | 4.6k | $0.005 |
| **total** | 142 | | **$1.37 ≈ $4.0/hour** |

- At that rate, 4 hours of operation costs about **$16**, inside the $60 runtime line. The Opus coordinator is
  ~94% of it, which is why its urgent wakes are debounced to one per 60 ticks.
- Soft limit at 80% of a line: heartbeats double and the coordinator falls back to Sonnet 5.5. Hard limit at 100%:
  that line's agents stop and a high-severity event and beep alert humans. Raise the cap in `config/agents.toml`
  and restart to resume.
- The real risk is Claude Code during the build phase (strategy §6.6: $153 normal, $378 heavy). Record that spend
  in the Budget tab's manual form against `build_phase` ($260 cap) so the one bar shows the whole $500.

## API (spec §9)

All routes work under `/api/...` and, for the spec names, without the prefix too.

| Route | Purpose |
|---|---|
| `GET /status` | tick, provider, queue snapshot (depth, running, max in flight, violations, overlaps), agents, budget, coordinator memo |
| `GET /cards?status=&category=&include_closed=` · `GET /cards/{id}` | cards (invalid ones only on request) |
| `POST /cards/{id}/approve` `{actor, note, confirm}` · `/reject` · `/ask` `{actor, question}` | human decisions |
| `GET /plans` · `GET /plans/{id}` · `POST /plans/{id}/approve` · `/reject` · `GET /approved-plans` | plans and the executor queue table |
| `GET /ideas` · `POST /ideas` `{author, text, category}` | plan nuggets → `plan_request` cards → coordinator |
| `GET /threads?agent=&status=` · `GET /threads/{run_id}` | run history; full prompt, output and per-call usage |
| `GET /ledger` · `POST /budget/manual` | spend per agent / model / hour, lines, totals; manual entries |
| `GET /approvals` · `GET /events` | decision history; activity feed |
| `GET /standing-orders` · `POST /standing-orders` · `POST /standing-orders/{id}/enable\|disable` | pre-approved envelopes |
| `POST /agents/{name}/run\|enable\|disable` `{actor}` · `GET /agents` | manual control |
| `GET /schema/actions` | action kinds (from `/v1/schema`) |
| `WS /api/live` · `GET /api/live/sse` | push topics: `tick`, `queue`, `agents`, `runs`, `cards`, `plans`, `ideas`, `approvals`, `ledger`, `notify` |

Controller contract used: `POST {CONTROLLER_URL}/v1/plans` with the spec §5 plan plus
`approval.approved_by`, and `GET /v1/plans/<id>` for step status and receipts. See
[`team-sample/README.md`](../team-sample/README.md), "Approved-plans contract". Auto-class plans are also sent with
`approved_by` set (`policy:auto`, `coordinator` or `standing:<id>`), because the controller rejects plans without one.

## Tests

`make test` runs 42 tests in about 2 s, with no network.

- `test_queue.py`
  - Concurrency 1: no two provider calls overlap, measured as provider-side max active = 1 and interval overlap = 0.
  - Priority order: the coordinator jumps queued monitors; FIFO within the same priority.
  - A timeout frees the slot.
  - Concurrency 4 for match day.
  - `local` is forced to 1 even if `LLM_CONCURRENCY=3`.
- `test_cards.py`
  - Lenient parsing ("URGENT", "$1.8M", "80").
  - No evidence → rejected.
  - JSON extraction.
  - **Spec check 1**: a synthetic macro price drop gives exactly one `market_analyst` card, version 2 after a re-run.
  - **Spec check 2**: an unknown action field → `invalid`, cannot be approved, never POSTed.
  - **Spec check 3**: `launch_transit` is always `human`, even when the LLM says `auto`.
  - Policy classes.
  - Repair once for broken JSON and for schema errors, with the validator's message in the repair prompt.
- `test_approvals.py`, the state machine:
  - card → plan → approve → handoff → executing → done / failed.
  - Double approve → 409; reject; a rejected `dedupe_key` stays suppressed.
  - Expiry runs nothing.
  - Approve-in-principle → coordinator → plan.
  - The never class needs `CONFIRM`; reserved actor names.
  - Auto path; standing order inside and outside its envelope and its rate limit.
  - Controller down → retry; controller failure → plan failed.
  - Invalid preconditions rejected.
  - Idea → plan_request card → plan linked to the idea's card.
  - RFP deadline clamp.
  - Findings are acknowledged without a plan.
- `test_providers.py`
  - Anthropic with a mocked SDK client: `cache_control` on the system block, a fixed `effort`, effort `auto` as
    adaptive `thinking`, no `temperature`, usage mapping, refusal.
  - Local request shape (`response_format`, `chat_template_kwargs`) and usage mapping; HTTP error.
  - Mock determinism.
  - Model per role and the fallback/escalation models.
- `test_budget.py`
  - The price table, including the Haiku long-prompt tier and cache read/write.
  - **Spec check 5**: ledger totals equal the sum of per-call records, and run totals equal call totals.
  - Would-cost token conservation and cache warm-up.
  - Soft limit → heartbeat ×2 and Sonnet fallback; hard limit → agents stop and an alert is raised.
- `test_api.py`: HTTP smoke over every route family, the spec-path aliases, and WS hello.
- **Spec check 4** (no overlapping calls with `local`) was also checked live; see below.

## End-to-end demo, 2026-12-11 (local qwen, live practice server)

Setup:

- `server-impl` ran at 1 tick/s.
- `mission-control` (docker) ingested company `co_09`.
- I ran E's controller unmodified on the host, with co_09's token, port 8410, and state in `data/controller/`.
- agent-ops ran on the `local` provider.

The controller's own start-up mission flew co_09's starter lifter to orbit (`first-orbit: DONE`). That gave the
agents real flight, receipt and fleet data.

What happened:

1. **Agents produced real cards from real state.** `contracts_scout` turned new `rfps` rows into bid cards, for
   example "rfp-0736: 4.1t to leo_equatorial, $2.4M ceiling, 0 bids". `competitor_intel` reported rank changes
   and the two public pads' launch fees ($120k Alcantara vs $150k Kourou). `market_analyst` reported 0% saturation
   in all four export markets and 12.4% spreads at the Cape and Kourou. The coordinator ranked the cards and wrote
   memos.
2. **A human approved one card in the UI.** `scripts/approve_via_ui.py` clicked "Approve & execute" on
   `card-4428-contracts_scout-02` as `teammate-a`, at tick 4436.
   - Plan `plan-4436-01` (`authorized_by: human:teammate-a`) was written to `approved_plans` and accepted by the
     controller.
   - At tick 4438 the receipt arrived: **"Sealed bid bid-0024 on rfp-0736: ask $2,350,000 (bond $235,000
     escrowed)"**, ok, idempotency key `m-4428-contracts_scout-02:execute:plan-4436-01`.
   - The plan, its card and the "Approved → executor" list show `done` with that receipt. mission-control shows the
     same receipt in `action_receipts` and `my_bid` in `rfps`.
3. **We won rfp-0736 but did not deliver.** co_09 won at $2.35M. The coordinator's memo said a 4.1 t delivery
   launch was owed. Its delivery plan failed validation (`launch_transit.cargo: 4.1`, where an object is expected),
   and nobody approved a delivery in time. The RFP went to `failed` at tick 4543 and the bond was lost. This is the
   playbook's warning in practice: approving a bid creates a delivery obligation. Since then, action types
   (`cargo: {commodity: num}`) are in the prompts, and schema errors are fed back to the model in the repair call.
4. **An earlier approval failed honestly.** The first try (rfp-0721) was approved after the RFP's real bid
   deadline, because the LLM had guessed the card deadline. The controller sent it, and the receipt said "closed
   for bidding (deadline tick 4339)". Plan and card show `failed` with that receipt. Fix: bid cards now expire at
   the RFP's `bid_deadline_tick` (deterministic), and approval is refused after it.
5. **Nugget flow.** `teammate-b` typed "Undercut Equator Lift: publish a launch_rideshare listing ... at $90k per
   tonne, 4 t per flight".
   - The coordinator ran at priority 0 and returned `plan-4806-02` in 9.2 s, using `publish_service_listing` (the
     coordinator class).
   - The coordinator approved it, and the controller executed it. Receipt: "Listed launch_rideshare at
     earth_alcantara (lst-0003)".
   - A later nugget ("rehearsal flight to leo_equatorial") produced a human-class `launch_transit` plan that waited
     in "Decisions needed". I left it unapproved; it expired.
6. **The queue held one request at a time.** 142 local calls over 20.6 minutes had **0 overlapping intervals**,
   checked by SQL over `llm_calls.started_at/finished_at`. The model was busy 60% of the time, and the queue had
   0 violations and 0 provider errors.
   - 139 runs ended `ok` and 3 needed a repair. 8 were `abandoned`, meaning they were in flight when I restarted the
     service.
   - 4 cards were rejected by validation: 3 cited evidence not in their inputs, 1 had an unknown action shape from
     before normalization.
   - 8 coordinator plans were rejected by the schema or grammar, for example `cargo: 'water_ice'` and
     `payment: '150000 USD'`.

Docker check: `docker compose up -d --build agent-ops`. The container served 8300 and 8301, reached mission-control
and `server-impl:8100/v1/schema`, and ran a qwen call through `host.docker.internal` → 172.17.0.1:8080 in 5.5 s.
From inside Docker the controller on the host was not reachable, because it binds 127.0.0.1, so I ran the e2e
above against the dev server.

## Where this differs from the spec

- **Table names:** mission-control's names are used (see its README, "Agent-ops mapping").
- **Debounce:** `contracts_scout` uses 8 ticks, not 20, because practice RFP bid windows are only ~20–40 ticks. The
  coordinator's urgent wakes use 60 ticks, for cost.
- **RFP bids with bond ≤ $10k** are `coordinator`, not `auto`. The spec also needs "deliverable now", which nothing
  can verify yet.
- **`spot_trade` ≤ 50 t is `auto`.** The spec names P2P orders inside a band; spot trades have no band, so the
  tonnage cap is the only limit.
- **Deadlines:** RFP bid card and plan deadlines come from the RFP, not the LLM. Every plan gets at least 60 ticks
  for a human.
- **Findings** with no actions are "acknowledged" (status `done`) rather than planned.
- **JSON:** structured output is requested by instruction and validated by Pydantic plus the server schema, not by
  `output_config.format`. Actions are 48 open object shapes.
- **Disabled agent:** `transfer_window_scout` is off: mission-control has no Lambert/porkchop trigger.
- **Would-cost** on the local provider is an estimate. It splits prompt tokens by character share to model Anthropic
  prompt caching. Real cache behaviour, including each model's minimum cacheable prefix, will differ.

## Not done / known limits

- **Anthropic path:** not run against the real API. Only the mocked-client tests cover it.
- **Controller in Docker:** agent-ops in Docker → the team-controller container was not exercised. The compose
  default `CONTROLLER_URL` points at it, but the e2e above used the host processes.
- **Untested agents:** `survey_analyst`, `negotiator_comms` and `crash_diagnostician` never ran live. Their trigger
  kinds did not fire on the practice server (no geoscans, no DMs, no failed flights for co_09 during the run).
  `flight_ops_watcher` ran, but only on weather and first-orbit data.
- **"Edit params"** on approval (spec §6 UX) is not implemented. Use reject plus an idea or "Ask coordinator"
  instead.
- **Weak plans from qwen:** qwen often writes plans that fail the schema (`cargo`, `payment` types) even after one
  repair. Opus should do better; that has not been measured.
- **Concurrent processes:** at most one agent-ops process may run per local LLM. Nothing enforces this across
  processes.
