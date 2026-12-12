# Is the staged launch ready to fly?

Type: research
Status: resolved
Blocked by: none

## Question

Teammates are preparing the next launch by hand. At 1:14 PM (tick 3187) the probe config is merged into `team-sample/config/match.toml`, new site programs `site_probe_v5.py` and `site_beam_v5.py` sit in `.local/` with real stand results, and a newer controller image exists. The running controller is still the old container from 12:00 PM.

1. Which site program would fly after a controller restart, and how do v4, `site_probe_v5` and `site_beam_v5` differ? What do the linter, the local twin (seven scenarios plus the coolant-leak replay) and the real stand results say about each?
2. If the controller restarts on the newest image with the current config, what will it do step by step, and what will it spend? Does its own cost check (cash floor $650k, booster-discount detection) allow the launch at today's cash of $1.12M?
3. Does the ascent still close with the probe payload, and what explains flight 7's thin margin (2.0 t of propellant left against about 8 t)?
4. What is not ready? List blockers and unknowns in order, each with its evidence and the smallest fix.

Findings go in `../research/14-is-the-staged-launch-ready.md`.

## Answer

No-go as staged. Findings: [14-is-the-staged-launch-ready](../research/14-is-the-staged-launch-ready.md).

1. `site_fdir_v4` would fly (the image's copy, uploaded as `site-4fce2860`). `site_probe_v5` and `site_beam_v5` are only in `.local/` and need a rebuild to fly. All pass both linters and the twin. No real stand run exists for the staged v4 bytes; v5 has `high_heat` and `kessler_debris` only, with duty 0 for 70 of 72 ticks and 23 to 34 brownout ticks.
2. A restart on the newest image launches nothing: `[relaunch] enabled = false`, and the fleet-health gate refuses until the six dead buses are cleared. The cost check itself passes; the floor in force is $260k, not $650k.
3. If both are cleared, it spends about $436k and fails at `upload_flight_software`: the image carries the docstring flight software the real server rejects. Its stand check also rejects the real `success` outcome.
4. Restarting the existing container crash-loops on the new `health_gate` config key.
5. The ascent closes locally for the 11.1 t kit (60 of 60, at least 7.7 t left). Flight 7 had about 12% less Stage-1 thrust from liftoff; the cause is unknown and the same core flies next.
6. The booster-discount text fix is in no version. It does not change the decision, because the controller prices the lifter at $0.
