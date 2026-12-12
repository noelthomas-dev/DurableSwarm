# Prepare the flight engineer agent

Type: task
Status: resolved
Blocked by: none

## Question

Build an agent that updates flight and site programs and tests them, without touching anything live.

- It works on its own copy of the programs and never edits the teammates' files.
- It reads evidence from flight logs, writes a candidate program, lints it, and runs it on the local twins against the current program.
- It only proposes: a diff, a test report and a ready-to-approve plan. Uploading stays behind the human gate.
- Its test battery also runs on its own, with no model call.

Done when it is on the VM under `/root/DurableSwarm/flightCode/flight-engineer/`, its test battery reproduces the known results (the flown site program fails the coolant-leak replay, v4 passes), and one real improvement run has produced a proposal package.

## Answer

- Built and deployed at `/root/DurableSwarm/flightCode/flight-engineer/` (`flight_engineer.py`, `run.sh`, `README.md`, `tests/`, `docs/`, `.deps/`); local copy in `/tmp/flight-engineer/`.
- `./run.sh test site_fdir_v1`: coolant_leak FAIL (43 ticks above 335 K, peak 350 K). `./run.sh test site_fdir_v4`: coolant_leak PASS (peak 313 K). `./run.sh test ascent_v1 --payload-t 11.1 --azimuth 46`: orbit rate 1.00 (20 of 20), propellant margin min 10.5 t.
- Lint is `tools/lint_vm.py` plus an own check; the own check fails every program with a leading docstring (site_fdir_v1, ascent_v1), the cause of the failed upload in plan `thermal-fix-v2-1`.
- Improve run `improve-lifter-1` on `lifter_safe_v1` (model `claude-fable-5-2`, adaptive thinking, cap $4): 27 tool calls, $0.95, 122 s, ended with proposal `lifter_safe_v3` (cryocooler capped at 6 kW with bus-temperature back-off, guarded vent). Twin gain is small: min health 0.995 to 0.998 on six scenarios, 0.899 to 0.905 on cryo_boiloff; nothing worse.
- The site twin does not model `vent` or tank inventory, so the vent half of the change is unmeasured; the rationale says so.
- Human gate: `plan.json` has `approved_by: null` and `FILL_IN_ASSEMBLY_ID`; nothing was sent.
- Evidence in `evidence/`: the container opened TCP only to api.anthropic.com and mission-control, none to the match server; container filesystem diff shows mount points only; no source file changed.
- `./run.sh selftest`: 7 pytest tests pass (grammar check, comparator, proposal refusal, path confinement, SELECT-only, stand refusal).
