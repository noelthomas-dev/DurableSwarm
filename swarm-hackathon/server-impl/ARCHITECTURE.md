# server-impl architecture and internal interfaces

One process, one asyncio event loop. FastAPI serves REST + WS + MCP; a
background task advances the world one tick every `tick_ms`.

```
server_impl/
  config.py              env settings (TICK_MS, SIM_SPEED, ADMIN_TOKEN, PASSCODE, BOTS, SEED ...)
  app/main.py            FastAPI app factory, lifespan (starts tick loop, bots, MCP session manager)
  api/deps.py            auth (Bearer / X-API-Key / ?token=), rate limiter, admin-plane guard
  api/errors.py          JSON error helpers + 400 (not 422) validation handler + JSON 404 catch-all
  api/routers/
    discovery.py         /v1/health /v1/event /v1/register /v1/catalog(+aliases) /SKILL.md /docs/* /v1/schema /metrics /v1/gate/* /sdk/*
    company.py           /v1/company/{whoami,ws-ticket,telemetry,state,events}
    stream.py            GET /v1/company/stream, WS /ws/company/stream
    actions.py           POST /v1/company/actions
    test_stands.py       POST /v1/company/test-stand/{flight,autonomy}
    markets.py           /v1/market/{macro,orderbook} /v1/p2p/orderbook /v1/rfps /v1/leaderboard /v1/comms
    p2p.py               /v1/p2p/{listings,contracts}
    mcp.py               Streamable HTTP MCP mounted at /mcp and /v1/mcp
    admin.py             /v1/admin/* /v1/spectator/snapshot /v1/broadcast/* (admin token only; team tokens -> 403)
  models/                Pydantic request/response/action/packet models (see below)
  engine/
    world.py             World state container (companies, assemblies, markets, rfps ...); state.py = records
    queue.py             action admission (64/tick cap, idempotency) shared by REST, MCP and bots
    views.py             whoami / telemetry_pulse / snapshots / NEV / leaderboard JSON
    settlement.py        RFP awards + delivery checks, P2P contracts, consortiums
    clock.py             TickLoop: wall-clock scheduler, pause/speed/step/reset
    stream.py            per-company ring buffer (stream_epoch, seq), WS fan-out, stream_lagged
    tick.py              per-tick pipeline (stages 1..9)
    metering.py          DSN snapshot metering, HITL quotas, per-tenant rate limit buckets
    actions/             one module per action domain; HANDLERS[kind] -> fn(world, company, action) -> Receipt
    rfp_generator.py     organizer-side RFP generator
  physics/               one module per domain (constants, kepler, lambert, launch_geometry, weather,
                         atmosphere, propulsion, flight_common, ascent_rk4, edl, docking_cw, flight, thermal,
                         site_scenarios, comms, economy)
  vm/                    sandboxed Python-subset compiler + interpreter
  bots/                  scripted rival companies
  data/                  static catalog data (most of it INVENTED, see README) + mirrored docs/*.txt
```

## Contracts between packages

### vm/
* `vm.compile_program(source: str, entry: str = "step", field: str = "source") -> Program`
  raises `vm.CompileError(message, line, field)`; enforces 24,576 B cap, AST whitelist,
  presence of top-level `def <entry>(telem, mem):`.
* `Program.run(telem: dict, mem: dict, op_budget: int, mem_limit_bytes: int) -> dict`
  raises `vm.VmError(message, line)` (runtime error, op budget, recursion, memory, collection length).
  `Program.ops_used_last` (int). `mem` is mutated in place (persistent across calls).
* Budgets: `vm.FLIGHT_OPS_PER_STEP=4000`, `FLIGHT_OPS_PER_FLIGHT=12_000_000`, `FLIGHT_MEM_BYTES=65536`,
  `SITE_OPS_PER_TICK=2400`, `SITE_MEM_BYTES=16384`, `MAX_RECURSION=16`, `MAX_COLLECTION_LEN=256`.

### physics/ flight engine
* `physics.flight.run_flight(phase, blueprint, *, program, booster_program=None, body_id="earth",
   spaceport=None, launch_azimuth_deg=None, target_alt_m=400_000.0, target_inc_deg=None,
   wind_shear_ms=0.0, payload_mass_t=0.0, fuel_fraction=1.0, propellant_load=None,
   dispersion_seed=None, entry_speed_ms=None, entry_fpa_deg=None, terrain=None, trace_every_s=2.0) -> dict`
  returns a dict with the `flight_playback` data fields
  (`phase, outcome, diagnostic, flight_time_s, peak_q_pa, peak_mach, peak_g_load, peak_heat_wm2,
  achieved_apoapsis_m, achieved_periapsis_m, achieved_inclination_deg, booster_recovered, booster_touchdown_ms,
  booster_pad_error_m, delta_v_expended_ms, propellant_used_t, propellant_remaining_t, events, telemetry,
  booster_telemetry`) plus `success: bool` and `stand_outcome` (e.g. `orbit_achieved`, `landed`, `docked`,
  `rud_max_q`, `script_error`, `vm_error`, `suborbital`, ...). `propellant_load` = actual tank contents
  `{stage_idx: tonnes}` for live launches (None = full tanks * fuel_fraction).
* `physics.site_scenarios.run_autonomy(program, scenario, ticks, seed) -> dict` with
  `scenario, outcome (survived|degraded|lost|vm_error), ticks_run, min_health, final_health, min_bus_temp_k,
  max_bus_temp_k, min_battery_pct, events, trace`.
* `physics.propulsion.stage_dry_mass_floor(stage: dict, vacuum_built=False) -> float`,
  `physics.propulsion.isp_vac(propellant, eps)`, `nozzle_eta(p_amb, eps)`.

### physics/ astro + environment
* `physics.kepler.position_km(elements, tick) -> (x,y,z)`, `state_km(elements, tick) -> (r, v)` in the parent frame;
  `heliocentric_state_km(node_or_body_id, tick, catalog) -> (r, v)`.
* `physics.lambert.solve(r1, r2, tof_s, mu) -> (v1, v2)`;
  `physics.lambert.transfer_cost(catalog, from_node, to_node, depart_tick, tof_hours) -> dict(total_dv_ms, ...)`.
* `physics.launch_geometry.check_azimuth(spaceport, az) -> bool`, `achieved_inclination_deg(lat, az)`,
  `v_rot(lat, az)`, `dv_plane(v_orb, inc_achieved, inc_target)`.
* `physics.weather.WeatherModel(seed).sample(spaceport, tick) -> {spaceport_id, wind_shear_ms, cloud_cover,
  lightning_risk, clearance, next_clear_eta_ticks}`.
* `physics.comms.link_for(company_dishes, node, tick, catalog, relays) -> {link_tier, pass_bandwidth_kbps,
  next_pass_tick, light_lag_ticks}`.
* `physics.economy`: AMM spot pricing, macro demand curve price, uniform-price batch clearing, NEV.

### data/
* `data.spaceports.SPACEPORTS: list[dict]` (50, catalog field names from docs_physics §2).
* `data.bodies.BODY_ELEMENTS`, `data.nodes.NODES`, `data.modules.MODULES` (27), `data.commodities.COMMODITIES` (18),
  `data.recipes.RECIPES`, `data.blueprints.STARTER_BLUEPRINTS` (bp_starter_lifter_mk1), `data.economy.*`.
* `data.catalog.build_catalog() -> dict` assembles the public `/v1/catalog` document.

### models/
* `models.actions.Action` discriminated union on `kind` over all 48 action models (extra='forbid');
  `models.actions.ActionBatch {actions: list[Action] (1..64), idempotency_key: str | None}`.
* `models.packets`: envelope `StreamPacket {seq, tick, kind, data}`, 9 data models, `HelloFrame`, `StreamLaggedFrame`.
* `models.requests` / `models.responses`: REST bodies (responses allow extra fields).
