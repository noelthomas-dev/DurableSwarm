# ops-console: the Mission Control console layer

A console layer and agent swarm that sits on top of **Swarm OS** (the engine room) and the team's running services. It
is read-only toward the match. It never sends game actions, never uploads or binds software, and never calls
DSN-metered endpoints. All match data comes from mission-control's read-only `POST /api/sql` (port 8200).

- Service: `ops-console.service` (systemd, `Restart=always`, `MemoryMax=400M`, `CPUQuota=50%`). HTTP on
  **127.0.0.1:8430** only. It has its own SQLite database at `data/ops.db`.
- Tunnel: `ssh -L 8430:localhost:8430 azvm`, then open http://localhost:8430/
- Stop: `systemctl stop ops-console` (and `systemctl disable ops-console` to keep it off after a reboot). Stopping it
  affects nothing else. If the controller patch below were applied, the controller would hold launches while ops-console
  is down (it fails closed).

## What it is (mapped to the design and to Swarm OS)

| Design console | Real component | Kind |
|---|---|---|
| Engine room (ingestor, gateway, mission runner, guardrails) | mission-control (ingestor, :8200) + team-sample controller (:8410). Swarm OS's own engine (`legacy_v1/swarm_os`, `swarm_lean`) targets the old mock server (`/api/state`), so it is not run against the live match | unchanged |
| Council | Swarm OS `swarm_lean.council.Council` (3 personas, 2-of-3, rule fallback), imported read-only and run on every poll through an adapter | Fable 5.2, effort low |
| Strategist → **PLANNER** | ops-console agent. It takes unowned tickets and makes budget requests | `claude-fable-5-2` (medium) |
| Flight Engineer → **BACKROOM** | ops-console agent. It owns onboard/flight code health | `claude-sonnet-5-5` |
| Market Analyst + Diplomat → **COMMERCE/PAO** | ops-console agent. agent-ops `market_analyst` / `negotiator_comms` overlap with it | `claude-haiku-5-5` |
| **EECOM** | power/thermal/fuel rule monitors plus an agent. It owns the shed-order rule | `claude-sonnet-5-5` |
| **INCO** | comms/blackout/ingestor rule monitors plus an agent | `claude-haiku-5-5` |
| **FIDO** | team-sample `astro.azimuth.solve_corridor` (rules) plus an agent | `claude-haiku-5-5` |
| **WEATHER** | weather-watch `GET :8420/api/status` verdict, falling back to `telemetry_pulses.wx_*` | deterministic |
| **Site Lead** (one per off-Earth asset) | spawned from a template when a new off-Earth assembly appears in `assembly_vitals`. It gets a site row, a budget and an onboard program v1. It is retired when the asset is wrecked or vanishes | `claude-sonnet-5-5` |
| CAPCOM / Gateway | `GET /api/gateway/clearance`, which the controller reads (patch 01). ops-console itself sends nothing | deterministic |
| TREASURY | rule-based. Every 60 ticks it keeps max($1M, 25% of cash) in reserve and splits the rest across sites, capped at $500k each | deterministic |
| L0 onboard | `onboard/site_safety_template.py` plus `onboard/gen.py` (per-site params from approved rules) | deterministic, onboard VM |
| "61 ms worst-case loop" | Swarm OS README/contract. Our own rules loop measures its lag live (header: "rules loop worst lag") | measured |

**Agent contract (from Swarm OS):** an agent only reads saved data and proposes. Each call takes one request and returns
one structured answer (`output_config.format` JSON schema, validated before anything is written). Calls run on a
background asyncio thread, so the 1 s rules loop never waits on them. No agent calls another agent. Coordination
happens through the DB (tickets, votes, rules, proposals). Each agent has a time limit, a per-call cost cap and a safe
default, which is the deterministic rule answer. Global limits: concurrency 2, a 90 s debounce per agent, at most 6
runs per agent per hour, and a hard **$15** total cap (`OPS_LLM_BUDGET_USD`). There is also a kill switch.

**Proposal path:** guardrails (cash reserve, site cap) → rule checks (validated by `onboard/gen.py`) → human approval
(UI/API) → only then is a clearance or budget written. Launches go through the **Go/No-Go poll**. WEATHER, FIDO, EECOM,
INCO and PLANNER each vote GO or NO_GO with a one-line reason. Each console first computes a rule vote from real data.
Its LLM may only turn GO into NO_GO. Any NO_GO blocks the launch. The Swarm OS **Council** votes on the same proposal,
and its answer sets the approval item's safe default after the 15-minute deadline: GO only if the Council approves and
no console voted NO_GO. FLIGHT, a human, makes the final call: `POST /api/polls/{id}/flight {decision, name}`. GO is
refused while any NO_GO stands.

**Authority:** L3 FLIGHT (human), L2 Go/No-Go poll, L1 Site Lead plus rules inside the site budget, L0 onboard. A site
whose `link_tier` becomes `occluded_blackout`, or whose vitals go stale for more than 16 ticks, drops to L0
automatically. When contact returns, its log is saved to `site_logs` and it moves back to L1.

## Endpoints (127.0.0.1:8430)
`GET /` UI · `GET /api/overview` · `GET /api/health` ·
`POST /api/polls {azimuth?, destination?, blueprint?, assembly_id?, payload_t?, site?, wait?}` · `GET /api/polls/{id}` ·
`POST /api/polls/{id}/flight {decision: GO|SCRUB, name, note?}` · `GET /api/gateway/clearance?assembly_id=` ·
`POST /api/drills/blackout` · `GET /api/drills/{id}` · `GET|POST /api/tickets` · `POST /api/tickets/{id}/status` ·
`GET|POST /api/rules` · `POST /api/rules/{id}/{approve|reject|retire} {name}` · `POST /api/proposals/{id}/{approve|reject} {name}` ·
`POST /api/treasury/run` · `POST /api/kill {on, name}` · `POST /api/agents/{id}/wake` · `GET /api/programs/{site}` ·
`GET /api/controller-rules`

## Blackout drill (the demo)
Click **Run drill** in the UI or run `curl -XPOST localhost:8430/api/drills/blackout`. This creates a **SIMULATED** site
(`SIM-LUNA-*`) and spawns its Site Lead agent. It generates the onboard program from the real template and runs it tick
by tick (one tick every 2.5 s) in the strict local VM twin on the `flare_blackout` scenario. The run goes: nominal at L1,
then a CME warning (INCO ticket), then the flare hits and contact is lost (L0). Onboard, the program enters flare safe
mode, power-cycles the latch-up, holds the last plan and sheds load as the battery falls. When contact returns, the mem
log is downlinked to `site_logs` and the site goes back to L1. EECOM, INCO, BACKROOM and Site Lead tickets are filed,
and those agents wake on their inboxes and respond for real. The site and its Site Lead are retired at the end. Nothing
in the drill touches the match server.

## Onboard L0 safety template
`onboard/site_safety_template.py` contains: the last uploaded plan (`plan`, `plan_expires_tick`); a brownout shed in
EECOM's priority order (`shed_order`/`shed_batt`); hold-last-safe-plan after `comms_loss_ticks` without contact; flare/CME
safe mode; and a bounded event log in mem (a 32-entry ring). `onboard/gen.py` renders it per site and strict-lints it.
`onboard/twin.py` runs it in the team's VM executor (op and mem budgets) with the real-VM semantics we found added.
`python3 onboard/twin.py` passes lunar_night, cme_storm, all 7 stand scenarios, comms_loss, flare_blackout and plan
expiry.

**Real-stand findings (2 × $750 spent, both runs failed with VM faults; found by the real stand, now reproduced and
fixed in the twin):**
1. cme_storm: `line 24: '+' requires numbers, got list`. The real VM has no list concatenation (`buf = buf + [0]`). The
   strict lint now rejects `+` on list, dict or str literals.
2. lunar_night: `line 14: KeyError: 'lk'`. A helper function (`init_mem(mem, p)`) mutated `mem`, but on the real VM a
   helper receives a **copy** of its dict args, so the writes were lost. The twin's `StrictProgram` now deep-copies
   helper args and reproduces the exact KeyError on the old program. Template v2 writes mem only inline in
   `step_site`.
Because of the 2-run cap, template v2 is **not stand-verified**. It is verified only in the strict twin. The stand's
lunar_night rig is also smaller than the twin's assumed rig (340 kWh battery at tick 0, night starting about tick 3).
Responses are in `data/stand/`. Each stand response includes `final_mem`, so the stand does report mem back. A live
site has no known downlink channel for mem, so for real sites `site_logs` records vitals only.

## What is simulated and what is real
- Real: votes, tickets, sites and treasury are computed from live mission-control data. LLM agent calls use the team
  ANTHROPIC_API_KEY. The 2 stand runs were real.
- Simulated: the blackout drill site, its twin physics (an ASSUMED rig, adapted from team-sample `sim/site_twin.py`)
  and the `link_tier` hint in the twin telemetry (the real `step_site` telem only has `in_conjunction`).

## Patches written, not applied (`patches/`)
- `01-controller-gonogo-gate-and-qualify-success.patch` (team-sample): `qualify.py` accepts outcome `"success"` (the
  real server's value) in addition to `"orbit_achieved"`. In `missions.py`, `AWAITING_WEATHER` asks
  `GET :8430/api/gateway/clearance` before `launch_transit` and fails closed. Bypass with `CONTROLLER_REQUIRE_GONOGO=0`.
- `02-agent-ops-launch-approval-requires-gonogo.patch` (agent-ops): `approve_plan` refuses plans that contain
  `launch_transit` without a Go/No-Go clearance. This puts the poll in place of coordinator-only launch approval.
Apply with `cd /root/swarm-hackathon && patch -p1 < ops-console/patches/<file>`, then rebuild or restart that service.
Coordinate with teammates first.

## Tests
`.venv/bin/python app.py --selftest` runs offline against a temp DB with the LLM off. It covers the twin (all
scenarios), the votes, the poll and FLIGHT rules, spawn/L0/L1/retire, rule versioning, the treasury, proposal
guardrails and the drill.
