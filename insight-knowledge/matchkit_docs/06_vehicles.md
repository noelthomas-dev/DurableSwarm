# 06 — Vehicles, flight code, twin and sweeps

## Vehicles

| Vehicle | What | Cargo to LEO | Price | Status |
|---|---|---|---|---|
| Starter Lifter Mk-I (`bp_starter_lifter_mk1`, `asm_starter_lifter_1`) | free, dry, on our pad at T+0. S1 methalox 410 t, 9 × 890 kN, reusable; S2 hydrolox 110 t, 2 × 580 kN | 13.5 t | free first; rebuild MOCK $1,588,059 (−62% on S1 with a recovered booster) | flight 1. TESTED 50/50 pads |
| **Lifter-20** (`team-sample/designs/lifter20.json`) | the starter's exact stages with `cargo_capacity_t: 20` | 20 t (15 t from retrograde-SSO pads, triage caps it) | MOCK $1,588,059 (same as starter) | every relaunch. Submitted once after first orbit; the controller falls back to the starter if the price > 1.2 × starter. TESTED twin 108/108 at Cape, Baikonur, Kourou; Kodiak 75/108 at 16–20 t |
| Lifter-32 (`designs/lifter32.json`, `flight_sw/ascent_lifter32.py`, `booster_lifter32.py`) | tuned bigger stack | 32 t | MOCK $2,639,912 | **not wired into the controller.** 100% orbit + landing in the full twin sweep. Needs: a vehicle-aware qualify sweep (today `sweep()` always simulates the starter), a blueprint synthesized from the design's stages, per-design flight programs. Only worth it when cash covers two buses per launch. A Claude Code task, ~1 h, only if the Captain asks. |

Weather: launches hold on `scrub` and on high `caution` shear; nobody sends `weather_override` (1.65× shear + lightning RUD risk).

## Flight software (`team-sample/flight_sw/`)

| Program | Phase | Notes |
|---|---|---|
| `ascent_v1.py` | ascent | explicit SECO (no auto-cutoff in the game): throttle 0 inside a valid orbit (periapsis ≥ 145 km, e < 0.22) |
| `booster_asds_v1.py` | booster_landing | RTLS/ASDS; `ENTRY_ENGINES = 3` (starter re-verified 40/40) |
| `site_sw/site_fdir_v1.py` (site autonomy, not in flight_sw/) | step_site | bus FDIR; bound to every deployed bus (mandatory for off-Earth active assemblies) |
| `ascent_lifter32.py`, `booster_lifter32.py` | — | Lifter-32 only |
| `reentry_capsule_v1.py`, `lunar_descent_v1.py`, `docking_vbar_v1.py` | — | samples; not qualified for the match |

VM limits: Python subset (`== None`, no try/lambda/class/with/import except math), 4,000 ops per step, 24,576 B source, 0.5 s step. Lint: `uv run python -m tools.lint_vm <file>` or `python3 tools/lint_vm.py <file>` (in team-sample).

## Qualification (the controller does this per mission)

1. 50-seed local sweep (~9 s on the droplet) at the real pad latitude, azimuth and payload mass, with shear dispersions; the max of swept shear and 30 m/s is the guard.
2. One HITL stand run ($2,000) per unique (scripts, site, azimuth, blueprint, payload). A stand that **errors** still flies; a stand that **runs and misses orbit** fails the mission (R3).
3. Upload + bind ascent and booster programs, then wait for weather.

## The twin (local RK4) — reproduce anything

```bash
cd ~/swarm-hackathon/team-sample
uv run python -m sim.ascent_sweep --seeds 50 --payload 0 13.5 20 --shear 0 12 25 --lat <pad lat> --az <azimuth> --elev <m> --require-booster
#   exit 0 only when every run reaches orbit (and every booster lands)
uv run python -m sim.ascent_sweep --ascent flight_sw/ascent_v1.py --booster flight_sw/booster_asds_v1.py --json /tmp/out.json
python3 ../playbook/spaceport_sweep.py      # all 50 pads (Python 3.14: has a __main__ guard)
```

Pad latitude/corridor: `GET /v1/catalog` → `spaceports[]` (`lat_deg`, `min_azimuth_deg`, `max_azimuth_deg`). Triage §2 prints our home pad and the azimuth it picked per shell (it prefers shells with zero plane change).

## Crash data

`flight_playback` packets in mission-control (`/api/flights`, `/api/flights/{epoch}/{seq}`), the controller's mission history (`/v1/missions/<id>`), and `GET /v1/company/events` for a playback the stream missed. Skill `crash-diagnosis` walks through it.
