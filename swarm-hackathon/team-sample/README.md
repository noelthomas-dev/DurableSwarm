# team-sample: what a Space Race team writes

Sample code a hackathon team would bring to the "Space Race" match: onboard flight software, site autonomy,
a VM linter, a local physics twin with dispersion sweeps, an astrodynamics workbench, and a deterministic
1 s control daemon that flies the starter rocket to orbit and executes human/agent-approved plans.

Everything is built from the public docs (`../docs-mirror/txt/`), not from the practice server's source.
Constants the docs don't give are marked **ASSUMED** in the code.

## Match-day pipeline

```mermaid
flowchart LR
  A[flight_sw/*.py<br/>step telem, mem] --> B[tools/lint_vm.py<br/>grammar + 24,576 B cap]
  B --> C[sim/flight_twin.py<br/>0.5 s polar RK4, $0]
  C --> D[sim/ascent_sweep.py<br/>50+ seeds x payload x shear]
  D --> E{HITL flight stand<br/>$2,000, ONCE}
  E --> F[controller: upload + bind<br/>ascent + booster_landing]
  F --> G[controller: weather hold<br/>+ azimuth corridor]
  G --> H[launch_transit]
  H --> I[verify: action_receipt,<br/>flight_playback, events]
  I --> J[ongoing policy +<br/>approved plans]
```

ASCII version:

```
flight_sw/*.py -> lint_vm -> local RK4 twin -> dispersion sweep -> [HITL once] -> upload+bind
     -> weather/corridor gate -> launch_transit -> verify (receipt, flight_playback, events) -> policy / plans
```

## 0. Setup

```bash
cd team-sample
uv sync                       # httpx, websockets, pytest (Python 3.12+)
uv run pytest                 # 49 tests: linter, sim, astro, controller state machine
```

The linter, sim and astro code are stdlib-only (`python3` works). The controller needs `httpx` and `websockets`.

## 1. Get a token and cache the catalog

```bash
export SPACERACE_API_URL=http://localhost:8100        # match day: the URL from Discord
uv run python -m controller register --name "Our Team" --passcode <PASSCODE>   # ONE call; writes .local/company.json
uv run python -m astro.porkchop corridor --url $SPACERACE_API_URL              # caches .local/catalog.json, prints table
```

The corridor table lists each of the 50 spaceports with the azimuth that reaches the target shell's
inclination (`cos i = cos(lat) sin(az)`), whether that azimuth is inside the spaceport's corridor, and the
upper-stage plane-change Δv if it isn't. Example: Cape Canaveral → 44.96° for leo_return. Vandenberg's
147–235° corridor can't reach 51.64° (1,573 m/s plane change); with `destination_node = "auto"` the
controller picks sso_polar from there.

## 2. Write and lint flight software

| File | Phase | What it does |
|---|---|---|
| `flight_sw/ascent_v1.py` | ascent | Vis-viva apsides from raw telem. Explicit SECO at periapsis ≥ 175 km. Max-Q throttle bucket. Gravity turn with a loft floor. Early staging if the booster would land past 540 km. Closed-loop upper-stage guidance (v_r → 0 at circular speed). AoA band keeps Q·sin(aoa) < 0.2 max Q. |
| `flight_sw/booster_asds_v1.py` | booster_landing | Explicit surface-relative retrograde pitch. 3-engine entry burn. Q guard. Single-engine landing that tracks a braking profile with a flare near the ground. Lands on the drone ship (20–680 km). |
| `flight_sw/reentry_capsule_v1.py` | atmospheric_reentry | Bank-angle modulation at 20° trim AoA, lift-up above 6 g, automatic chutes below 40 km. |
| `flight_sw/lunar_descent_v1.py` | powered_descent | Braking burn that splits thrust between horizontal kill and a vertical-rate target. Terminal descent on one engine (keeps the 0.32 throttle floor below hover thrust). Divert on steep slopes; anchor_grapple on microgravity bodies. |
| `flight_sw/docking_vbar_v1.py` | orbital_docking | Clohessy-Wiltshire feed-forward, PD on cross-track, closing-speed profile on the V-bar (≤ 0.25 m/s for the last 15 m). |
| `site_sw/site_fdir_v1.py` | step_site | Clears sel_latched first (power-cycle). EDAC scrub, conjunction evasion, CME/flare load shed. Lunar-night duty budget (keeps 30% battery at dawn). Holds 245–335 K. Cryocooler before 285 kPa venting, capped when the bus is hot. Dust/glaze housekeeping. |

Each file starts with a header comment explaining its logic.

```bash
python3 tools/lint_vm.py flight_sw/ascent_v1.py step        # -> OK: flight_sw/ascent_v1.py passes ...
python3 tools/lint_vm.py site_sw/site_fdir_v1.py step_site
python3 tools/lint_vm.py --all
```

`tools/lint_vm.py` is a whitelist linter for the docs_flight-vm grammar. It rejects `is`/`is not`, lambda,
class, try, with, global/nonlocal, del, assert, yield, `//=` `%=` `**=`, imports other than `math`, and
f-strings. It also rejects these, which the docs don't list: comprehensions, slices, sets, keyword arguments,
nested `def`, unknown functions, undefined names, dunder access, and method calls other than `.get`
(`--allow-methods` permits `append/pop/keys/values/items`). Size cap is 24,576 bytes.

## 3. Local twin ($0)

```bash
python3 -m sim.ascent_sweep --seeds 60 --payload 0 13.5 --shear 0 15 30          # Cape, az 45
python3 -m sim.ascent_sweep --lat 45.92 --az 63.14 --elev 90 --json out.json      # another site
python3 -m sim.site_twin site_sw/site_fdir_v1.py                                  # 7 site scenarios
```

- `sim/vm_exec.py` runs the same source through the linter. It then rewrites the AST to count ops
  (4,000/step, 12M/flight; 2,400/tick for sites) and execs with only the documented builtins.
  It also enforces persistent mem size, collection ≤ 256 and recursion ≤ 16.
- `sim/physics.py` implements docs_physics: atmosphere, wind shear, drag, nozzle backpressure, dry-mass
  floor and vis-viva. Its dry-mass formula reproduces the catalog's starter stage masses (31.627 t / 9.989 t).
- `sim/flight_twin.py` is the 0.5 s polar RK4 for ascent (with staging, fairing, the RUD limits and the
  explicit-SECO success rule), booster recovery, reentry, powered descent and CW docking.
- `sim/ascent_sweep.py` reports pass rate, apsides, peak Q, upper-stage and booster fuel margins.
  Each seed draws atm_disp ∈ [0.985, 1.015], thrust_disp ∈ [0.99, 1.01] and wind_disp ∈ [−1, 1].
- `sim/site_twin.py` is a **surrogate**. Its thermal, radiator, MLI, Carnot-cryo and latch-up rules come from
  the docs, but its rig size and hazard timings are ASSUMED. Qualify on the $750 stand before trusting it.

Current results:

| Check | Result |
|---|---|
| Ascent + booster sweep at Cape, az 45 (60 seeds × payload {0, 13.5} t × shear {0, 15, 30} m/s) | 360/360 orbit, 360/360 boosters landed |
| Periapsis / apoapsis | 175–202 km / 208–298 km |
| Peak Q | ≤ 40.3 kPa (limit 54 kPa) |
| Site surrogate | 7/7 scenarios survived |
| Other phases (reentry, lunar descent, docking, standalone booster stand state) | all succeed on the twin |

The twin agrees with the practice server's flight stand. Cape az 45 on the stand: 184 × 237 km, booster landed at 0.73 m/s.
A live launch from Baikonur reached 187 × 293 km, booster landed at 0.68 m/s.

## 4. Astrodynamics workbench

```bash
python3 -m astro.porkchop moon --tick 1200      # Earth->Moon tof_hours (geocentric Lambert, LEO->LLO)
python3 -m astro.porkchop mars --tick 1200 --window 600 --full   # Earth->Mars window + full grid
```

- `astro/kepler.py`: J2000 propagation of `/v1/catalog` orbital_elements (`M = M0 + 2π t/T`,
  t = tick × 8.64 h). Uses hierarchical parent frames (Moon → Earth → Sun) and returns position and velocity.
- `astro/lambert.py`: universal-variable Lambert solver. It reproduces Curtis Example 5.2 to 1e-3 km/s.
- `astro/azimuth.py`: reproduces the cookbook's `evaluate_earth_azimuth` (gives `(45.0, 288.83, 3.95)` for Cape).
  It also has an exact corridor solver and a per-spaceport table.
- `astro/porkchop.py`: scans (depart_tick, tof_hours) and adds Oberth burns at both ends. Example at tick 1000:
  Moon best tof 128 h (3.08 km/s TLI + 0.81 km/s capture); Mars best departure tick 1260, tof 4,800 h, 6.2 km/s total.
  ASSUMED: the server's patched-conic evaluation ranks TOFs the same way. Confirm on the first transit.

## 5. The control daemon

```bash
export SPACERACE_API_TOKEN=sr-...                      # or rely on .local/company.json
uv run python -m controller run --config config/controller.toml [--exit-when first-orbit]
uv run python -m controller timeline                   # tick / cash / message log
uv run python -m controller status                     # view + missions (JSON)
```

The loop runs every 1 s and contains no LLM. Each iteration it:

1. Drains stream packets. A WS thread writes them to SQLite. It mints a fresh ticket per connect, resumes with
   `after_seq`, resets on a new epoch, records gaps, backfills over HTTP after `stream_lagged`, and backs off
   0.5 → 1 → 2 → 5 s on reconnect.
2. Matches each `action_receipt` FIFO to the action we sent. It cross-checks `data.kind` when the server
   includes it; the docs don't promise that field.
3. Steps the launch mission state machine (`controller/missions.py`). State is persisted in SQLite through
   the DurableWorkflow interface from `research/durable/`:

   ```
   PLANNED -lint+sweep(+HITL once)-> QUALIFIED -[build_assembly]-> BUILT -spot_trade x3 + refuel-> FUELED
   -upload+bind ascent/booster_landing-> SOFTWARE_READY -> AWAITING_WEATHER -clear + corridor, launch_transit->
   LAUNCHED -flight_playback success-> ARRIVED -booster_recovered-> RECOVERED -> DONE      (any -> FAILED)
   ```

   - Each batch is saved as an intent before it is sent. Its idempotency key is `<mission>:<step>:<attempt>`,
     sent with a short prefix stored in this controller's database, so a new database for a company that already
     ran the controller does not collide with the old keys (the server would deduplicate them and no receipt would come).
     A crash and restart re-sends the same key, the server deduplicates it, and the receipts come from the
     packet log. Tested: propellant is bought exactly once across a restart.
   - A failed receipt gets a new attempt key, at most `max_step_retries` times; after that the mission goes FAILED.
   - Propellant is bought exactly from the catalog blueprint: 414.07 t lox, 90.20 t lch4, 15.73 t lh2.
   - The azimuth comes from `astro/azimuth.py`. The launch is refused if it falls outside the corridor, or if the
     sweep's worst-case upper-stage fuel can't pay the plane change.
   - **HITL**: with `hitl_enabled = true` (or `CONTROLLER_HITL=1`) the controller calls the $2,000 flight stand
     ONCE per (script hash, site, azimuth). A kv record is written before the call. Any later attempt, including
     after a timeout or crash where the charge is unknown, reuses the record and never calls again.
4. Executes approved plans (below).
5. After first orbit, runs the ongoing policy in `controller/policy.py`. Each part is off by default in `config/controller.toml`:
   - `relaunch`: a cadence of new starter builds. The Stage-1 share is 62% cheaper when a recovered core is stored.
   - `macro_sell`: sells exports we hold into the Earth demand curves while price ≥ `min_price_frac` × base.
   - `quotes`: keeps one bid on the uniform-price orderbook, cancelled and re-posted every `refresh_ticks`.

### Approved-plans contract (for agent-ops, workstream F)

The controller accepts plans that a human or the agent layer has **already approved**. It never asks an LLM anything.

- `POST http://<host>:8410/v1/plans` with the plan JSON. Returns `202 {"ok":true,"plan_id","status":"queued"}`,
  `202 {"duplicate":true}` for a plan_id it already has, or `400 {"ok":false,"error"}`.
  Optional auth: set `CONTROLLER_HTTP_TOKEN` and send `Authorization: Bearer …`.
- Alternatively, drop `*.json` into `plans/inbox/` (`CONTROLLER_PLANS_INBOX`). Files move to `accepted/` or `rejected/`.
- `GET /v1/plans`, `GET /v1/plans/<plan_id>`: plan status, per-step status, idempotency key, attempts, and the
  matched receipts.
- `GET /v1/status`, `GET /v1/missions/<id>` (full transition history with evidence), `GET /v1/timeline`, `GET /health`.

Plan schema, from `reports/agent-orchestration-spec.md` §5:

```json
{"plan_id": "plan-830-01", "mission_id": "compute-2",
 "approval": {"required": true, "approved_by": "alice", "approved_at_tick": 829},
 "steps": [{"step_name": "build_kit", "target_tick": 835,
            "preconditions": ["cash_usd >= 600000", "home_weather.clearance == 'clear'", "receipt(prev_step).ok"],
            "actions": [{"kind": "build_assembly", "...": "..."}],
            "confirm": {"packet": "action_receipt", "ok": true}}],
 "spend_cap_usd": 650000, "abort_if": ["cash_usd < 300000", "any step receipt ok=false twice"],
 "expires_tick": 900}
```

Rules:

- `approval.approved_by` is required.
- Every action `kind` must be one of the 48 documented kinds.
- `weather_override: true` is always rejected; it needs a typed human confirmation outside this loop.
- Steps run in order.
  - A step starts at `target_tick`, or at the first tick its preconditions hold when `target_tick` is null.
  - Its idempotency key is `<mission_id>:<step_name>:<target_tick>`, or `…:<plan_id>` when target_tick is null.
  - A failed step is retried once with a `:r2` suffix.
- `confirm` can also be `{"packet": "flight_playback", "outcome": "success"}`. The executor then waits for the
  launched assembly's flight.
- Preconditions and `abort_if` use a fixed grammar; there is no `eval`:
  - `<field> <op> <number|'string'>` with field in `cash_usd, tick, credit_debt, in_transit_count,
    home_weather.clearance, home_weather.wind_shear_ms, home_weather.lightning_risk`
  - `receipt(<step>).ok`
  - `any step receipt ok=false twice`
- Plan status: `queued → running → done | failed | aborted | expired` (`rejected` at intake).

Examples are in `plans/examples/`. `second_launch.json` uses Cape's 44.96° azimuth and the program names our
controller uploaded; adjust both for your spaceport.

## 6. Verified end to end against the practice server

All test companies were registered by us; no bot companies were used. Cash is the server's cash.

**Real speed (1 tick/s).** Company co_07, home Baikonur, HITL enabled.

| Tick | Cash | Event |
|---|---|---|
| 1780 | $4,000,000 | Cold start. Local sweep 400/400 orbit, 400/400 boosters. HITL run: orbit 185 × 209 km, booster recovered. QUALIFIED |
| 1781–1782 | $3,764,225 | Fuel batch: 414.07 lox $94,690 + 90.20 lch4 $58,399 + 15.73 lh2 $80,685, refuel ok. FUELED |
| 1783–1784 | | Upload + bind ascent and booster programs (4 receipts ok). SOFTWARE_READY |
| 1785–1791 | | AWAITING_WEATHER: Baikonur scrub (shear 35–36 m/s) |
| 1792–1793 | | Clear. launch_transit at az 63.138° to leo_return. flight_playback success, 186.7 × 292.7 km, Max-Q 36.6 kPa |
| 1794 | | ARRIVED |
| 1795 | | RECOVERED: booster touchdown 0.68 m/s, ASDS. Events `first_orbit` and `booster_recovered` received |
| 1796 | $3,764,225 | DONE |

Totals: 16 ticks (16 s wall-clock) from cold start to orbit with booster recovered. Spent **$235,774.72**
(HITL $2,000 + propellant $233,774.72). 9/9 receipts matched.

**10× speed (`POST /v1/admin/speed {"sim_speed": 10}`, reset to 1.0 afterwards).** Company co_08, home
Vandenberg, `destination_node = "auto"`, relaunch + quotes enabled.

- `auto` chose sso_polar at az 189.26° (leo_return would need a 1,573 m/s plane change from there).
- First orbit: ticks 2035–2145. Orbit 184 × 278 km, booster recovered. Spent $261,711.
- relaunch-1: ticks 2145–2275.
  - Built asm-0013 for $1,003,285, with the −62% Stage-1 discount from the recovered core.
  - Fueled, bound the already-uploaded programs, launched. Orbit 186 × 286 km, booster recovered.
  - Spent $1,266,032.
- Approved plan `plan-e2e-01` submitted over HTTP: 2 steps ran in order, then `done`.
- Unapproved plan rejected with 400. The same plan dropped into the inbox was flagged `duplicate`.
- Quotes: 5 refresh cycles, each cancel + post acknowledged ok. The last bid (ord-1831, ttl 40) was left resting.
- 28/28 receipts matched.

**Docker.** Ran `docker compose --profile team up -d --no-deps team-controller`.

- Auto-registered co_10, home Wenchang.
- First orbit with booster recovery at ticks 2598–2609 (11 ticks at 1×).
- POSTed a plan from the host to :8410; it ran to `done`.
- Container then stopped and removed. The `team-controller-data` volume keeps the token.

## 7. Docker

```bash
cd ..   # repo root
docker compose --profile team up -d --build --no-deps team-controller   # profile "team": not in a plain `up`
curl localhost:8410/v1/status
```

| Env | Meaning |
|---|---|
| `SPACERACE_API_URL` | Server URL. Defaults to `http://server-impl:8100`. |
| `TEAM_CONTROLLER_TOKEN` | Optional override. Default: the root `.env` `SPACERACE_API_TOKEN` written by `scripts/bootstrap_team.sh`, the same token mission-control uses. |
| `CONTROLLER_AUTO_REGISTER_NAME` | Practice only, off by default: with no token, register a separate company once and keep the token in `/data`. |
| `CONTROLLER_HITL` | `1` enables the one-time HITL run. |
| `CONTROLLER_HTTP_TOKEN` | Optional bearer token for POST /v1/plans. |

The SQLite DB, token and plans inbox live in `/data`.

## Layout

```
flight_sw/   onboard step() programs (5 phases)       site_sw/   step_site() FDIR
tools/       lint_vm.py                              sim/       vm_exec, physics, flight_twin, ascent_sweep, site_twin
astro/       kepler, lambert, azimuth, porkchop      controller/ daemon, stream, store, missions, plans, policy, qualify, http_api, workflow
config/      controller.toml                         plans/     inbox/ + examples/
tests/       pytest (49)                             Dockerfile
```

## Known gaps

- `site_twin` constants are ASSUMED. `site_fdir_v1` has not been run on the $750 autonomy stand.
- Reentry, lunar descent and docking start from ASSUMED states and vehicles. They pass on the twin but were not
  flown on the server's stand.
- Receipt matching is FIFO. If someone else submits actions for the same company at the same time (e.g. a human
  via MCP), receipts of the same kind could be mis-attributed. Route all actions through this daemon.
- `macro_sell` was not exercised live: we hold no export goods. Quotes are buy-side only unless we hold stock.
