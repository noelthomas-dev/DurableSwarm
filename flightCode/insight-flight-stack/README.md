# insight-flight-stack: flight computer + flight controller (snapshot 2026-12-12 ~20:30 UTC)

Copied from `swarm-hackathon/team-sample` on the team's `insight` machine. No tokens or keys inside.

## Flight computer (programs that run in the game's onboard VM)
| File | Runs where | Status on the REAL server |
|---|---|---|
| `flight_computer/ascent_and_booster/ascent_v1.py` | rocket ascent, explicit engine cutoff in orbit | flown 7 times: 7/7 reached orbit (e.g. 181 x 237 km, max-Q 30 kPa, 3.7 g) |
| `flight_computer/ascent_and_booster/booster_asds_v1.py` | first-stage landing | 7/7 boosters recovered (rebuilds billed with the recovered-core discount) |
| `flight_computer/onboard_site_autonomy/site_fdir_v1.py` | compute bus in orbit (step_site) | FAILED: ran both coolant loops while Loop-A leaked, shed load only after overheating; all 6 buses were lost |
| `flight_computer/onboard_site_autonomy/site_fdir_v4.py` | compute bus, survival-first | passed the real $750 autonomy stand 3/3 (high_heat, kessler_debris, orbital_conjunction: health 1.0, 0 overheat ticks). A 70% compute cap was added after those runs. NOT yet flown. |
| `flight_computer/onboard_site_autonomy/lifter_safe_v1.py` | spent upper stage | untested on the real server (the controller scraps the stage instead) |
| `flight_computer/lint_vm.py` | local linter for the VM's Python subset | `python3 lint_vm.py <file> [step_site]` |

## Flight controller (deterministic ground loop, no LLM)
`flight_controller/*.py`: `missions.py` (launch state machine: qualify -> build -> fuel -> upload/bind -> weather -> launch ->
recover -> deploy kit -> bind site program -> scrap spent stage), `policy.py` (relaunch cadence, fleet-health gate, credit),
`config.py` (all knobs), `daemon.py`, `core.py`, `stream.py`, `api.py`, `catalog_compat.py` (real-server data shapes),
`qualify.py` (local sweep + one real test-stand run), `plans.py`/`http_api.py` (human-approved one-off actions).
`flight_controller/sim_twin/`: local RK4 ascent twin (`python -m sim.ascent_sweep`). `flight_controller/tests/`: 73 unit tests.

## Config
- `config/match_AS_FLOWN_7_launches.toml`: what flew (2 clusters + 3 solar + 2 radiators, site_fdir_v1, 6 relaunches).
- `config/match_overrides.toml`: the staged PROBE (1 cluster + 4 radiators + 2 solar, site_fdir_v4, exactly one launch, health gate).

## What is proven and what is not
- Proven on the real server: ascent, orbit insertion, booster recovery, kit deploy, program upload/bind (7/7).
- Proven only on the real test stand (not in orbit): site_fdir_v4 against heat and debris scenarios.
- Not proven: v4 on a real bus in orbit (coolant leaks arrive within ~15 ticks; an unexplained 0.5-1.7%/tick health
  loss was seen on cool buses under the earlier programs), the scrap step, the fleet-health gate against live telemetry.

## Evidence
`evidence/`: the t0 opening log of the real flights, twin sweep logs at Tanegashima (750/750), the real-catalog
end-to-end test, and the three real autonomy stand results for v4.
