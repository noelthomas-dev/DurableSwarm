# Launch director: simulate before every launch

Type: task
Status: resolved
Blocked by: none

## Question

The user wants a launch agent whose workflow tests the launch in simulation before anything flies.

Build a preflight workflow that takes exactly what the live controller would fly (its config, payload, flight programs and site program) and runs it through the local simulators before a go:

1. Strict lint of every program the config uploads.
2. The ascent sweep at the real payload mass and azimuth.
3. The site twin on all seven hazards plus the coolant-leak replay.
4. A money check: cash after launch against the floor, and payback at the current market price against the ticks left.
5. One verdict, go or no-go, with the failing items, posted where teammates see it.

If a program fails, the flight engineer may try an improved candidate in simulation and report it. Nothing is uploaded or launched by this workflow; the launch itself stays behind the human gate.

Done when `preflight` runs against the current live config on the VM and returns a verdict with evidence.

## Answer

- `./run.sh preflight [--seeds N] [--post]` and `./run.sh launch-check [--max-usd 3]` are in `/root/DurableSwarm/flightCode/flight-engineer/` (`preflight.py`; README section "Preflight: simulate before launch"). No model call in `preflight`; nothing is sent to the game.
- Verdict on the live config at tick 4075 (run `preflight-live-3`): **NO-GO**, one failing item: the twin's contract check on `site_sw/site_beam_v1.py`, "creep: duty climbs to 1.0 after 60 calm ticks on one loop".
- Passing: strict lint of `ascent_v1`, `booster_asds_v1`, `site_beam_v1`; ascent 20 of 20 to orbit at 12.6 t, minimum margin 10.05 t; booster 10 of 10 on the twin; all seven hazards plus `coolant_leak` (high_heat survives but sits 72 ticks above 335 K).
- Money: cash $1,117,983, estimated launch cost $463,736 (kit $182,736, fuel $148K and lifter $133K are estimates), $654,247 after launch against the $260,000 floor. Beamed energy at $223.6 per MWh (saturation 1.76): about $1,071 per tick, payback about 433 ticks with 6,002 left.
- Warning: `leo_freeflyer` is at 28.5 degrees, below the pad latitude 30.4, so the sweep used azimuth 90 and the upper stage owes a 1.9 degree plane change (about 254 m/s); the controller's own solver decides the real azimuth.
- Not visible to the workflow: fleet and health gate state, weather hold, live collision risk, queued spend, the paid stand (requests are printed, never sent).
- `--post` works: idea `idea-001` by `launch-director` arrived in agent-ops as card `card-4075-human_launch_director-01`.
- `launch-check` is implemented but was not run within the time limit.
