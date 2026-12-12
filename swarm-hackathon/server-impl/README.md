# server-impl: Space Race match server (practice mock)

A FastAPI reimplementation of the organizers' **Space Race** match server, built from the public docs mirror
(`../docs-mirror/txt/`). Use it to practice before the event: ingest the stream, fly the starter rocket, test
ground-segment code against realistic contracts. Rival bot companies keep the markets and RFPs active.

It is **not** the real server. Field names, paths, status codes, fees, quotas and packet shapes follow the docs.
Everything the docs leave out is **INVENTED** and listed below, so don't treat those numbers as real.

## Run

```bash
# local (Python 3.12 venv managed by uv)
uv sync
make dev                     # http://localhost:8100  (autoreload)
make test                    # full pytest suite

# docker (root compose)
cd .. && docker compose up -d --build server-impl
curl -s localhost:8100/v1/health | jq .
```

Speed for practice: `TICK_MS=250` or `SIM_SPEED=4` at boot, or at runtime:

```bash
curl -X POST -H 'Authorization: Bearer admin-dev-token' -H 'Content-Type: application/json' \
  -d '{"sim_speed": 10}' localhost:8100/v1/admin/speed        # back to real time: {"tick_ms": 1000}
```

| Env | Default | Meaning |
|---|---|---|
| `TICK_MS` / `SIM_SPEED` | 1000 / 1.0 | wall ms per tick = TICK_MS / SIM_SPEED (real game: 1000 ms = 8.64 sim h) |
| `START_PAUSED` | 0 | start paused; advance with `POST /v1/admin/step` |
| `BOTS` | 1 | spawn 4 rival bot companies |
| `EVENT_PASSCODE` | `spacerace` | passcode for `POST /v1/register` (empty = open) |
| `ADMIN_TOKEN` / `STAGE_PASS` | `admin-dev-token` / `sr-watch-dev` | admin and broadcast plane |
| `SITE_PASSWORD` | empty | enables the site gate |
| `DEV_TOKENS` | empty | `Name:sr-token,...` companies pre-registered at boot with fixed tokens |
| `WORLD_SEED`, `WORLD_ID`, `MATCH_TICKS`, `DATA_DIR`, `RATE_LIMIT_RPS`, `RATE_LIMIT_BURST` | see `server_impl/config.py` | |

Register a team: `curl -X POST localhost:8100/v1/register -H 'Content-Type: application/json' -d '{"name":"Us","passcode":"spacerace"}'`.
Connect Claude Code: `claude mcp add --transport http spacerace http://localhost:8100/mcp --header "Authorization: Bearer sr-..."`.

## Endpoint map

The full per-endpoint table (auth, cost, purpose, decision it informs) is in [API_NOTES.md](API_NOTES.md).
Interactive schemas: Swagger UI `/swagger`, ReDoc `/redoc`, OpenAPI `/v1/openapi.json`. The real server serves
the ICD documents at `/docs/*`, so Swagger can't live there.

| Group | Routes |
|---|---|
| Discovery | `/v1/health` `/v1/event` `/v1/register` `/v1/catalog` (+`/v1/world`, `/v1/public/catalog`) `/SKILL.md` (+`/skill.md`, `/llms.txt`) `/docs/{protocol,actions,physics,flight-vm}` `/v1/openapi.json` `/v1/schema` (+`/v1/docs`) `/metrics` `/v1/gate/*` `/sdk/quickstart.sh` |
| Company | `/v1/company/whoami` `/v1/company/ws-ticket` `/v1/company/stream` WS `/ws/company/stream` `/v1/company/events` `/v1/company/telemetry` `/v1/company/state` |
| Actions | `POST /v1/company/actions` (48 kinds) |
| Stands | `POST /v1/company/test-stand/flight` ($2,000) `/autonomy` ($750) |
| Markets | `/v1/market/macro` `/v1/market/orderbook` (+`/v1/p2p/orderbook`) `/v1/rfps` `/v1/leaderboard` `/v1/comms` |
| P2P | `/v1/p2p/listings` `/v1/p2p/contracts` |
| MCP | `POST /mcp` (+`/v1/mcp`): 14 tools, 7 resources, `architect_ground_segment` prompt (official `mcp` SDK v2) |
| Admin / broadcast | `/v1/admin/{status,pause,resume,speed,step,reset,rfp,lock-registration,companies}` `/v1/spectator/snapshot` `/v1/broadcast/*` WS `/ws/broadcast` `/ws/spectator` |

## Code layout

```
server_impl/
  config.py           env settings
  app/main.py         app factory + lifespan (world, tick loop, MCP session manager, bots), site gate
  api/deps.py         auth / rate limit / admin-plane guard;  api/errors.py  400-not-422, JSON 404
  api/routers/        discovery, company, stream (HTTP+WS), actions, test_stands, markets, p2p, mcp, admin
  models/             pydantic: enums, subschemas, actions (48, discriminated on kind, extra=forbid),
                      packets (9 kinds + hello + stream_lagged), requests, responses
  engine/             world.py (state + helpers), state.py (records), clock.py (wall-clock TickLoop),
                      tick.py (per-tick pipeline), stream.py (16-tick ring, fan-out, lag), queue.py (64/tick,
                      idempotency), metering.py (DSN fees, HITL quotas, rate limit), views.py (whoami, pulses,
                      snapshots, NEV, leaderboard), settlement.py (RFPs, contracts, consortiums),
                      rfp_generator.py, actions/{vehicle,software,spaceports,manufacturing,astrogation,markets,p2p}.py
  physics/            constants, kepler, lambert, launch_geometry, weather, atmosphere, propulsion,
                      flight_common, ascent_rk4, edl (booster/reentry/descent), docking_cw, flight (dispatcher),
                      thermal, site_scenarios, comms, economy
  vm/                 compiler.py (AST whitelist), interpreter.py (sandboxed evaluator), errors.py
  bots/               base + 4 scripted rivals
  data/               spaceports, bodies, nodes, commodities, modules, recipes, economy, space_catalog,
                      blueprints, catalog.build_catalog(), docs/*.txt, example_scripts/*.py
```

`ARCHITECTURE.md` describes the internal contracts between packages.

## What the tick does (1 tick = 8.64 sim h)

1. Weather for all 50 spaceports. 2. Store-and-forward commands that are due. 3. Queued actions (FIFO per company)
→ `action_receipt`. 4. Transit arrivals and landing flights; pads finish building. 5. Off-Earth sites: power,
`step_site`, recipes, beamed-power and compute revenue. 6. Credit interest. 7. Uniform-price batch orderbook
clearing → `order_fill`. 8. RFP generator, awards and settlement; P2P contracts; consortiums. 9. Pass-gated downlinks
(`recon_geoscan`, `assay_discovery`). 10. `telemetry_pulse` per company, 16-tick eviction.

Earth launches run the documented 0.5 s polar RK4 flight in a worker thread with the bound `ascent` program
(and `booster_landing` if bound). Typical wall cost is 0.03–0.04 s per ascent.

## Example flight scripts

`server_impl/data/example_scripts/`:

- `ascent_leo.py` reaches orbit from Cape Canaveral at azimuth 45°: 120 of 120 dispersion runs succeed (payload 0 and 13.5 t).
- `ascent_bad.py` never cuts the engines, so it fails.
- `booster_asds.py` lands Stage 1 on the drone ship.
- `reentry_capsule.py`, `descent_lander.py` and `docking_vbar.py` cover the other flight phases.
- `site_fdir.py` is the cookbook FDIR controller and survives all 7 autonomy scenarios.

The tests and the bots both use these scripts.

## Bots (strategies INVENTED)

| Bot | Home | Strategy |
|---|---|---|
| Equator Lift Co | earth_kourou | flies starter lifters to leo_equatorial, lists launch_rideshare, rebuilds while cash > $2.6M |
| Lagrange Liquidity | earth_cape_canaveral | stocks propellant, two-sided limit orders at Cape Canaveral and Kourou, re-quotes every 20 ticks |
| Sealed Bid Systems | earth_baikonur | bids 62–80% of ceiling on LEO `orbital_delivery` RFPs, then flies there to deliver |
| Equatorial Pads Ltd | earth_alcantara | public pads at Alcântara and Kourou with launch fees, tariff ads on /v1/comms |

## INVENTED values (the docs don't specify these)

Each data module also marks these inline with `# INVENTED`.

**World & catalog**

- The 49 spaceports other than Cape Canaveral: real coordinates, but invented corridors, archetypes, cost multipliers and clear-weather probability. Only Cape Canaveral's 28.57° latitude and 35–120° corridor are documented. No corridor wraps past 360°. The home spaceport rotation order is invented too.
- Off-Earth nodes: llo_depot, shackleton_rim, farside_relay, mars_jezero and moon_gateway are named in the docs; everything else is invented, including all their numbers, hidden deposits and quirks. Earth-shell sunlit fractions and sink temperatures are picked from the documented ranges.
- Body orbital elements use approximate real J2000 values. GM values for bodies not in the docs table are real published values.
- Commodities:
  - Earth mid prices are invented except the six export prices, which are documented. The quickstart fuel order costs about $256k at Cape Canaveral.
  - `amm_k` is invented for non-propellant goods without a documented value.
  - `earth_buyable` flags are invented.
- Modules: all 27 masses, power, heat, costs, BOMs and capacities are invented. Documented exceptions: mass_driver 25 t per shot, compute_cluster 180 kWe / 4.5 PFLOPs, the vacuum_only flags, solar_power_transmitter coupling, and the 1.35× relay boost.
- All 14 recipes (ratios, rates, power) are invented.
- The space_catalog list is invented.
- Starter lifter: fairing mass 2.07 t, bus 1.4 t and build cost $1.59M are invented; Stage 1 is 65% of that cost. The stage masses (31.63 / 9.99 t dry) come from the documented dry-mass formula.
- Parametric build cost model, invented: per-tonne dry-mass rates by propellant, $70 per kN, +18% for reusable, plus integration, bus and fairing costs.
- The free starter lifter is appraised at $0 in NEV, so NEV equals cash at start, as in the documented whoami sample.

**Clock, protocol, quotas**

- Snapshot overage fees double for each extra pull inside the window, capped at the documented $5,000 / $25,000.
- Relay discount is 30% per active comms_relay, capped at the documented 90%.
- Rate limit: 20 requests per second, burst 60, per company.
- Per-socket queue holds 1,024 packets before `stream_lagged`; the server remembers 20,000 idempotency keys per company.
- `stream_epoch` increments on every boot (persisted in `DATA_DIR`) and on `/v1/admin/reset`.
- Admin plane endpoints, `DEV_TOKENS`, and the 400/403 error bodies (`invalid_passcode`, `registration_locked`).
- The flight stand defaults to the corridor midpoint when `launch_azimuth_deg` is omitted.

**Weather & comms**

- Front geometry and speeds are invented.
- Scrub at wind shear ≥ 31.5 m/s (52 / 1.65) or lightning ≥ 0.35; caution at ≥ 22 m/s or ≥ 0.15.
- Lightning loss chance on `weather_override` is 0.5 × lightning_risk.
- Earth surface and Earth-orbit nodes are always `high_gain_pass` when the company owns a dish.
- Far-side relays count only at llo_depot, moon_gateway, eml2_halo and eml4_hub.
- Pass search looks 64 ticks ahead.

**Astrodynamics**

- Earth-shell transfers use Hohmann plus a combined plane change.
- Minimum TOF is 0.5× Hohmann time (0.25× for `fast_burn`). Below Hohmann time, cost scales with (t_h / tof)^0.5.
- `low_energy` needs at least 3× Hohmann time and saves 12% (5% interplanetary).
- Landing Δv is 1.15 × v_circ on airless bodies and 0.10× with atmosphere.
- After an Earth launch, the upper stage pays the documented plane-change Δv into the shell inclination; if it can't, the vehicle is lost.

**Flight engine**

- Time limits: ascent 2,400 s (60 s on the pad before `no_liftoff`), booster 1,200 s, reentry 3,600 s, descent 1,500 s.
- Script commands: omitted keys take defaults, out-of-range values give `script_error`, and throttle between 0 and 0.32 is raised to 0.32.
- Chutes deploy below 7 km and 250 m/s.
- Start states for powered descent, the standalone booster stand and docking are invented.
- Default fuel fractions: booster 12%, reentry 5%, descent 60%.
- Live launches arrive at the shell node one tick after liftoff; cargo is unloaded at the destination on arrival.

**VM grammar choices**

- Allowed beyond the documented grammar: tuple unpacking; dict `.keys/.values/.items/.pop`; list `.append/.pop`.
- Rejected: comprehensions, f-strings, slices, sets, `*args`, walrus, `raise`, bit operators, annotations, nested `def`, decorators, and `for`/`while ... else`.
- Integers are 64-bit; strings are capped at 4,096 characters.
- Op counting is one op per AST node evaluated in a statement; module setup gets a 50,000-op budget.
- Memory estimate: 8 B per number, UTF-8 length + 8 per string, 16 B per container.

**Site autonomy stand**

- All seven scenario parameters and the rig itself (solar 60 kW, battery 600 kWh, and so on) are invented.
- Damage rates are invented.
- Outcome rules: survived if minimum health ≥ 0.80, lost if final health ≤ 0.05, otherwise degraded.

**Economy**

- AMM net-flow state per commodity decays 5% per tick.
- The P\* tie-break rule is invented, and the 50 bps fee is charged to both sides.
- One live RFP bid per company: a new bid replaces the old one and refunds its bond.
- The RFP generator is invented: a new RFP every 6 ticks while fewer than 6 are open. Bid windows last 12–30 ticks and delivery windows 60–240.
- RFP kinds: orbital_delivery, commodity_delivery, body_survey, sustained_power, relay_coverage. Issuers are fictional; the lowest ask wins, ties go to the earliest bid.
- P2P settlement: commodity contracts complete on `transfer_cargo`, power SLAs need a `power_beamer` at the node, and license contracts complete on acceptance.
- Consortiums pay the sponsor bounty by `share_bps` once every leg is complete.
- NEV appraisal: Earth fleet at build cost × health, stockpiles at 0.5× price, extra pads at $650k, recovered boosters at 62% of the Stage 1 share.
- Build lead time is 0 ticks (immediate).
- Scrap yields 0.50 metals + 0.30 structural_parts per dry tonne. Earth repairs cost 25% of build cost × damage.

**Live off-Earth sites (simplified)**

- `step_site` runs each tick with a simplified telemetry set. The stand uses the full simulator in `physics/site_scenarios.py`.
- Off-Earth industry needs a bound site program, otherwise duty is 0.
- Beamed power: 6 MWh per tick per transmitter × coupling × sunlit fraction.
