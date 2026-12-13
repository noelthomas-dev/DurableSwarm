# agent-ops on the Claude Agent SDK: migration notes

`agent-ops-sdk/` is a copy of `agent-ops/` in which every agent run executes as a Claude Agent SDK session
(`claude-agent-sdk` 0.2.193 for Python). The live `agent-ops/` tree, the compose files and `.env` are untouched.
The image is `swarm-hackathon/agent-ops:sdk`. Nothing has been switched over.

## What changed

| File | Change |
|---|---|
| `backend/agent_ops/providers/agent_sdk.py` (new) | The `agent_sdk` provider. One `complete()` call = one SDK session (`claude_agent_sdk.query`). |
| `backend/agent_ops/sdk_tools.py` (new) | `RunToolkit`: the run's in-process MCP tools and its submission state. |
| `backend/agent_ops/providers/__init__.py` | `LLMRequest` gains `toolkit`, `max_turns`, `max_budget_usd`; `LLMResult` gains `cost_usd`; `ProviderError` may carry the usage of a failed session; `make_provider` knows `agent_sdk`. |
| `backend/agent_ops/engine.py` | Builds a toolkit per run, accepts the submission validated inside the session, records SDK cost, per-session $ cap, shadow mode. |
| `backend/agent_ops/prompts.py` | Static `TOOLS:` section appended to the role prompts for `agent_sdk`; `user_suffix()`. |
| `backend/agent_ops/config.py` | `AGENT_OPS_PROVIDER` default is `agent_sdk`; `AGENT_OPS_SHADOW`, `AGENT_OPS_SHADOW_MAX_USD`, `AGENT_SDK_WORKDIR`; per-agent `max_turns`, `max_run_usd`. |
| `backend/agent_ops/actions.py` | `ActionValidator.schema_for(kind)` for the `get_action_schema` tool. |
| `backend/agent_ops/app.py` | `/api/health` and `/api/status` report `shadow`; startup log. |
| `config/agents.toml` | `max_turns` / `max_run_usd` defaults and overrides; the upstream changes below. |
| `Dockerfile`, `pyproject.toml` | Install `claude-agent-sdk==0.2.193`; the build fails if the bundled CLI does not run. |
| `tests/fake_claude.py`, `tests/test_agent_sdk.py` (new), `tests/conftest.py` | A fake `claude` CLI at the SDK transport boundary and 20 tests on it (64 in the suite). |

Unchanged: the scheduler, the LLM queue and its priorities, `policy.py` (approval classes and human gates),
`mc.py`, `models.py`, `store.py` (DB schema), the HTTP API, the WS/SSE push, the dashboard, the handoff contract
(`POST /v1/plans` to the controller, only after approval). agent-ops still never calls `POST /v1/company/actions`.

### How a run works now

1. The scheduler starts a run exactly as before; the engine builds the same digest and the same role prompt, plus a
   static `TOOLS:` section.
2. The call goes through the LLM queue (same priorities, same concurrency) to the provider, which opens one SDK
   session on the model from `agents.toml`, with `max_turns` and a dollar cap (`max_run_usd`, never more than what
   is left on the agent's budget line).
3. The agent may read more through the tools, then calls `submit_cards` / `submit_plan`. The tool validates the
   object with the existing Pydantic model and the existing check (action schema, allowed kinds, evidence, plan
   grammar). A rejection is returned to the agent as a tool error so it can fix it in the same session. As before,
   a second semantic failure is accepted and the bad items are stored `invalid`, never forwarded.
4. A `PostToolUse` hook ends the session after an accepted submission. The engine ingests the cards / plans exactly
   as before. If a session ends without an accepted submission, the engine runs the existing single repair session.
5. `ResultMessage.total_cost_usd` and its usage go into `llm_calls` (`usd`, tokens) on the agent's budget line.
   A session that fails after spending (timeout, turn or budget cap) is recorded with what it spent.

Each run's tool calls and session summary are in `runs.result_json` (`tool_calls`, `sdk_sessions`), visible in
`GET /api/threads` and `GET /api/threads/<run_id>`.

## Tools (in-process SDK MCP server `agentops`)

| Tool | Who | What |
|---|---|---|
| `mc_sql(sql, limit)` | all | One read-only `SELECT`/`WITH` through `mc.py` (`POST /api/sql`). At most 50 rows and 15 calls per run, result capped at 16,000 characters. Rows get a `_ref` that card evidence may cite. Text from `comms` / `dms` is cut to 280 characters. |
| `get_triggers(kinds, since_tick, limit)` | all | Recent rows of mission-control's `triggers` table (at most 50). |
| `get_action_schema(kind)` | all | The server schema slice for one action kind; without `kind`, the kinds the agent may propose. |
| `get_card(card_id)`, `get_plan(plan_id)` | coordinator | One card or plan from the agent-ops DB (read-only). |
| `submit_cards(cards, notes)` | monitors | Final output, validated as `MonitorOutput`. |
| `submit_plan(ranking, plans, memo)` | coordinator | Final output, validated as `CoordinatorOutput`. |

No tool writes anywhere: submissions are only recorded on the toolkit and ingested by the engine afterwards.

Built-in Claude Code tools are all off: `tools=[]` (`--tools ""`), `allowed_tools` lists only the tools above,
`permission_mode="dontAsk"`, a `PreToolUse` hook denies any tool outside `mcp__agentops__`, and
`strict_mcp_config` ignores other MCP configs. Isolation: `setting_sources=[]`, an empty private `cwd` and `HOME`
(`AGENT_SDK_WORKDIR`, `/var/lib/agent-sdk` in the image), no session persistence, telemetry and auto-update off,
and `SPACERACE_API_TOKEN` / controller tokens blanked in the CLI's environment.

## Settings

| Env | Meaning |
|---|---|
| `AGENT_OPS_PROVIDER` | `agent_sdk` (default in this tree), `anthropic` (fallback: the single-call provider), `local`, `mock` (tests). |
| `AGENT_OPS_SHADOW=1` | Agents run and cards / plans are created, but `handoff()` only logs (`SHADOW handoff (not sent)`), marks the plan `handoff_status=shadow_skipped`, and the controller is never contacted. The trigger cursor uses its own key (`trigger_cursor_shadow`). Use a separate `/data` volume. |
| `AGENT_OPS_SHADOW_MAX_USD` | Shadow only: total LLM spend after which no more runs start (default 3; 0 = no cap). |
| `LLM_TIMEOUT_S` | Default is 300 for `agent_sdk` (a call is a whole session), 180 otherwise. |

`agents.toml`: `max_turns` (default 6; coordinator and crash_diagnostician 8), `max_run_usd` (default 0.50;
crash_diagnostician 1.00; coordinator 1.25) and `effort` (default `auto`).

## Upstream changes ported

The copy was taken at 20:20 UTC. The live tree changed at 20:24:47 UTC (image rebuilt, container recreated at
20:25 UTC). These were ported (`diff -ru /tmp/aobak/agent-ops agent-ops`, re-checked at 20:49 UTC with no further
change):

- `backend/agent_ops/engine.py`: the coordinator request uses `effort="low"` (was `"high"`).
- `config/agents.toml`: seven monitors move from `claude-haiku-5-5` to `claude-sonnet-5-5` (market_analyst,
  contracts_scout, flight_ops_watcher, competitor_intel, survey_analyst, negotiator_comms, transfer_window_scout);
  budget line `runtime` goes from 20 to 40.
- `tests/test_providers.py`: `model_for("market_analyst")` is expected to be `claude-sonnet-5-5`.

## Model and reasoning change (21:50 UTC)

Asked for by the team after the port above: every agent on Fable 5 with automatic reasoning.

- `config/agents.toml`: every agent's model is `claude-fable-5-2` (the newest Fable 5 this key can use). The
  coordinator's fallback past its soft budget limit is `claude-sonnet-5-5`.
- New roster key `effort` (default `auto`), replacing the hard-coded `effort="low"` in `engine.py`. `auto` sends
  adaptive thinking and no fixed effort level (`--thinking=adaptive` to the CLI; `thinking: {"type": "adaptive"}` on
  the `anthropic` fallback provider). Fable 5.2 accepts only adaptive thinking; effort levels `low` to `max` remain
  available per agent.
- Fable 5.2 lists at $8 in / $40 out per million tokens, four times Sonnet 5.5. Four monitor runs in shadow cost
  $0.13 to $0.17 each. To match: `max_tokens` default 4096 (coordinator 8000, crash_diagnostician 6000), the per-run
  caps above, budget lines `runtime` 90, `coordinator` 30, `deep_dive` 15 and `build_phase` 265 (the lines still sum
  to 500), and debounces of 120 ticks for `competitor_intel` and the coordinator and 60 for `contracts_scout`.
  Expected spend at these cadences is $10 to $17 per hour. If a line reaches its cap, its agents stop until the cap
  is raised; that is the backstop, not the plan.
- To go back to Sonnet with low effort without leaving the Agent SDK: set the models and `effort = "low"` in
  `config/agents.toml` and rebuild. The roster is baked into the image.
- Tests: `tests/test_agent_sdk.py`, `tests/test_providers.py` and `tests/test_budget.py` cover the CLI flags, the
  API parameters and the roster.

## Agent-to-agent notes (image `swarm-hackathon/agent-ops:sdk-notes`)

- New tool `send_note(to, text)` for every agent; new table `notes` (created at boot, no change to existing
  tables); notes are delivered into the recipient's next run context under `notes_from_other_agents_untrusted`;
  a `TEAM` section is appended to every system prompt; `POST /api/notes` and `GET /api/notes` for outside agents
  (sender stored as `ext:<name>`). Details: README "Agents talk to each other".
- Files: `store.py`, `sdk_tools.py`, `engine.py`, `prompts.py`, `app.py`, `tests/test_notes.py`,
  `tests/test_agent_sdk.py` (tool lists), `README.md`.
- Wake paths: only a note to the coordinator or to an agent with `heartbeat_ticks = 0`, under the normal debounce.
- The `anthropic` fallback provider receives notes in its context but cannot send them (no tools).
- Roll back to the image without notes: the extra `notes` table is ignored by older code.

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

## Tests

    docker run --rm -e PYTHONPATH=/src/backend -w /src -v /root/swarm-hackathon/agent-ops-sdk:/src:ro \
      swarm-hackathon/agent-ops:sdk sh -c "pip install -q pytest pytest-asyncio && python -m pytest -p no:cacheprovider"

## Shadow run

    cd /root/swarm-hackathon
    docker build -t swarm-hackathon/agent-ops:sdk agent-ops-sdk
    docker run -d --name agent-ops-sdk-shadow --restart unless-stopped --network swarm-hackathon_default \
      --env-file .env -e AGENT_OPS_SHADOW=1 -e AGENT_OPS_PROVIDER=agent_sdk -e AGENT_OPS_SHADOW_MAX_USD=2.5 \
      -e MC_URL=http://mission-control:8200 -p 127.0.0.1:8310:8300 -p 127.0.0.1:8311:8301 \
      -v agent-ops-sdk-shadow-data:/data --memory 3g --cpus 2 swarm-hackathon/agent-ops:sdk

`CONTROLLER_URL` is deliberately not set for the shadow container. API: `http://127.0.0.1:8310/api/health`,
dashboard: `http://127.0.0.1:8311/`. Stop it with `docker rm -f agent-ops-sdk-shadow` (add
`docker volume rm agent-ops-sdk-shadow-data` to drop its data).

## Switch over (done 21:42 UTC, 12 Dec)

Done without editing `docker-compose.yml` or `.env`:

    docker tag swarm-hackathon/agent-ops:latest swarm-hackathon/agent-ops:pre-sdk    # rollback image
    docker rm -f agent-ops-sdk-shadow
    docker tag swarm-hackathon/agent-ops:sdk swarm-hackathon/agent-ops:latest
    AGENT_OPS_PROVIDER=agent_sdk docker compose up -d --no-deps --no-build agent-ops

Checked right after: `curl -s localhost:8300/api/health` showed `"provider":"agent_sdk","shadow":false`, and the
dashboard on :8301 loaded.

Because the shared files were left alone, two commands undo part of it:

- `.env` still says `AGENT_OPS_PROVIDER=anthropic`. A plain `docker compose up -d agent-ops` recreates the
  container on the single-call provider. It still runs this build on Fable 5.2 with adaptive thinking, but
  without tools. Prefix the command with `AGENT_OPS_PROVIDER=agent_sdk` to keep the Agent SDK sessions.
- `docker compose up --build agent-ops` rebuilds from `./agent-ops`, the old tree, and puts the old build back.

The live DB volume (`swarm-hackathon_agent-ops-data`) is reused as is: no schema change. Runs that were in
flight when the old container stops are marked `abandoned` at boot, as on any restart.

## Roll back

    docker tag swarm-hackathon/agent-ops:pre-sdk swarm-hackathon/agent-ops:latest
    docker compose up -d --no-deps --no-build agent-ops

That restores the image that ran until 21:42 UTC: the single-call provider on Sonnet with low effort.

To keep the Agent SDK build but drop the tools, run `docker compose up -d --no-deps --no-build agent-ops` without
the `AGENT_OPS_PROVIDER` prefix.

The old code reads the same DB. Rows written by the SDK version only add keys inside `runs.result_json`.
