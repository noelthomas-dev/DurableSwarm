# 00 — Game rules digest (from the public docs only)

Source of truth: `~/swarm-hackathon/docs-mirror/txt/*.txt` (mirror of https://mntnview-hack.durableintel.com, identical to the live site on 2026-12-11). On match day the server also serves `/SKILL.md`, `/docs/{protocol,actions,physics,flight-vm}`, `/v1/openapi.json`, `/v1/schema` — **read `/v1/schema` and `/v1/catalog` from the real server before trusting anything below that is marked (mock)**.

## Clock and match
- 1 tick = 1 real second = 8.64 simulated hours. Standard horizon `default_match_ticks` = 10,080 ticks ≈ **2 h 48 min** (physics §1). Read `/v1/health` at T+0 for the real value.
- Event: build begins 10:30 (URL + passcode in Discord), lunch 12:30, **submissions close / judges walk 15:00**, finalists 16:30. The match may end before judging (10:30 + 2 h 48 ≈ 13:18).
- Server keeps only **16 ticks** of company stream; anything not ingested is gone (skill §2).

## Starting state (quickstart, skill §4)
- $4,000,000 cash; Venture Credit $1.0M ceiling, **$2.5M after first Earth orbit**; `draw_credit` 2% origination + 0.015%/tick interest (≈ 0.9% per real minute); debt is subtracted from NEV.
- One pad + 150 Mbps dish at an assigned home spaceport (1 of 50; real latitudes, azimuth corridors, weather).
- One **dry** Starter Lifter Mk-I `asm_starter_lifter_1` / `bp_starter_lifter_mk1`: S1 methalox 410 t (319.8 lox + 90.2 lch4), 9 × 890 kN, eps 16, reusable (recovered S1 → −62% on Stage 1's share of the next build of that blueprint); S2 hydrolox 110 t (94.27 lox + 15.73 lh2), 2 × 580 kN, eps 78; fairing 4.8 × 12.5 m, max_q 54 kPa; **13.5 t cargo** to LEO; 14 m² solar, 12 m² radiator.
- Full fuel order (quickstart): buy 415 t LOX, 91 t LCH4, 16 t LH2; refuel 414.1 / 90.2 / 15.8. RP-1 does not fuel it.

## Launch rules (actions §4.5, physics §2)
- Every Earth launch needs `launch_azimuth_deg` inside the pad's `[min_azimuth_deg, max_azimuth_deg]`. cos(inc) = cos(lat)·sin(az). Plane change penalty dv = 2·v·sin(Δi/2).
- Surface launches reach LEO/SSO shells: `leo_equatorial` 400 km 2.5°, `leo_return` 400 km 51.64°, `leo_freeflyer` 560 km 28.5° (no market hub), `sso_polar` 620 km 97.6°, then orbital transfers (with explicit `tof_hours`) to `meo_ring` 20,200 km 55° and `geo_ring` 35,786 km 0.2°.
- Weather: clear | caution | scrub. On scrub the launch holds safely unless `weather_override: true` (1.65× shear ≥ 52 m/s + lightning RUD risk). **We never override.**
- No auto-SECO: the flight program must command throttle 0 inside a valid orbit (periapsis ≥ 145 km on Earth, e < 0.22, apoapsis < 4× target). Booster landing needs > 0.1 t S1 fuel at separation, touchdown ≤ 3.5 m/s, RTLS ≤ 1,500 m or ASDS 20–680 km downrange, Q ≤ 72 kPa, ≤ 14.5 g.
- Flight VM: Python subset (`== None` not `is`, no try/lambda/class/with/import except math), 4,000 ops/step, 24,576 B source, 0.5 s step.

## Vehicles and payloads (actions §3, §4.1, §4.4)
- `design_parametric_vehicle`: StageSpec S1 prop ≤ 650 t, total thrust ≤ 26,000 kN; S2+ ≤ 320 t, ≤ 12,000 kN; engines 1–33; eps 8–120; `dry_mass_t: 0` → physical floor. **`cargo_capacity_t` is a design field**; vacuum_only forced if cargo > 80 t, solar > 300 m², radiator > 220 m², shipyard frame or nuclear/electric propulsion.
- `register_blueprint(name, frame, modules)` for stations/buses; `build_assembly(blueprint_id, node_id, packed: true)` → a PayloadKit; `launch_transit(..., kits: [...])` carries it; `deploy_kit(kit_id)` unpacks it at the destination. Off-Earth industry needs a bound `step_site` program (mandatory) and `set_policy`.
- `build_assembly(..., insured: true)`: +8% premium, 45% payout on RUD (break-even P(RUD) ≈ 18%).
- 27 module kinds; **masses, costs and power are only in the real `/v1/catalog`** (documented: compute_cluster 180 kWe, 4.5 PFLOPs; mass_driver 25 t/shot; solar_power_transmitter coupling GEO 1.00 / MEO,SSO 0.88 / LEO 0.62; relay ×1.35 bandwidth).

## Markets and score (physics §6)
- Earth spot buys: ask = 1.07 × mid × exponential AMM impact (k = 0.00026/t chemical propellants; 0.0052/t xenon/metals/parts) × regional multiplier; one trade ≤ 500 t. Selling non-export goods to Earth: 0.50× haircut.
- Four export curves P = P_base / (1 + 0.65·Q_world/Q_cap(tick)): **orbital_compute $620/PFLOP-tick (Q_cap 90 → ~128)**, beamed_energy $480/MWh (115 → ~161), zero_g_manufacturing $175k/t index (needs physical reentry; 62 → ~223), rare_metals $105k/t index (135 → ~432). Compute output is capped by high-gain-pass downlink (pass_bandwidth_kbps / 1200).
- Uniform-price batch orderbooks per (node, commodity), clear every tick, 50 bps fee, custody enforced, self-trade blocked.
- **NEV = cash + escrow + appraised active off-Earth infrastructure (1.10×; ≤ 5% health wrecks 0.05×) + active fleets, stowed kits, recovered boosters, secondary Earth pads + conservative hub stockpiles − credit debt.**
- Sealed reverse-auction RFPs: ask 35–100% of ceiling, 10% bond escrowed, `bid_count` public while open, rival asks hidden.

## Protocol limits (protocol, actions §1)
- 64 actions per batch / per tick; deny_unknown_fields (one bad key rejects the batch); HTTP 200 = queued only — the result is the `action_receipt` on the stream (no action id in it).
- Free snapshots: 2 compact per 16 ticks, 1 full per 32 ticks; beyond that $150–$5,000 (compact) and $2,500–$25,000 (full). Never poll `/v1/company/state`.
- HITL flight stand $2,000/run, autonomy stand $750/run, max 2 concurrent, 16 runs per 10 ticks; never auto-retry a stand call.
- Hosted `/mcp` is for docs/inspection only, not live ops (skill: "Do NOT play Space Race via an interactive chat or tool-call loop").
