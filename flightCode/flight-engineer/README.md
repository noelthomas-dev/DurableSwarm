# flight-engineer

An agent that updates flight and site programs (the Python-subset VM scripts `step(telem, mem)` and
`step_site(telem, mem)`) and tests them on the team's local twins. It works on its own snapshot, never edits the
teammates' files, never talks to the match server, and only ever **proposes**: a diff, two test reports and a plan
that still needs the human gate.

## Commands (on the VM, in `/root/DurableSwarm/flightCode/flight-engineer/`)

```bash
./run.sh test site_fdir_v4                                  # lint + site twin: 7 hazard scenarios + coolant_leak
./run.sh test ascent_v1 --payload-t 11.1 --azimuth 46       # lint + ascent sweep (default 20 seeds, Tanegashima)
./run.sh test booster_asds_v1 --kind booster --seeds 10     # booster landing behind the baseline ascent_v1
./run.sh compare site_fdir_v1 site_fdir_v4                  # no worse on every metric and better on one?
./run.sh improve --target lifter_safe_v1 --goal "..."       # one Agent SDK session; [--max-usd 4.0] [--max-turns 14]
                                                            # [--model claude-fable-5-2] [--effort low|medium|high|xhigh|max]
./run.sh selftest                                           # pytest for the tool itself
./run.sh --run-id my-run test site_probe_v5                 # choose the workspace name
```

`test` and `compare` make **no model call**. They print a JSON report on stdout (per scenario: pass or fail,
minimum health, maximum bus temperature, ticks above 335 K; for ascent: orbit rate and propellant margin) and a
short summary on stderr. `pass` needs lint and twin; `twin_pass` is the twin alone. Exit code 0 = pass / better.

A program is named by its stem (`site_fdir_v4`, `ascent_v1`, `site_beam_v5`) or by a `.py` path under this
directory (it is copied into the run's `candidates/`).

## What a run does

1. **Snapshot.** Every run copies `team-sample/{flight_sw,site_sw,sim,tools,config}` and `.local/site_*_v5.py`
   into `workspace/<run-id>/baseline/` (with a `MANIFEST.json` of hashes). Tests always use the snapshot's own
   copy of the twins and of `tools/lint_vm.py`, so a run is reproducible while teammates keep editing.
2. **Lint.** The repo's `tools/lint_vm.py`, plus `vm_check`: no leading docstring or triple-quoted string (that is
   what failed the real upload in plan `thermal-fix-v2-1`: `line 1: unterminated string literal`), and none of the
   constructs the VM bans (`is`, `lambda`, `class`, `try`, `with`, `global`, `del`, `assert`, `yield`, `//=`,
   comprehensions, f-strings, keyword arguments, imports other than `math`, I/O).
3. **Twin.** Site programs: `sim/site_twin.py` on its seven hazard scenarios plus the `coolant_leak` replay and its
   contract check. Programs named `lifter_*` (or `--spent-stage`) also run `spent_stage_boiloff`, flight-engineer's
   own rig: the twin's cryo-boiloff leak on a Starter Lifter Mk-I sized bus (15 kW radiator, 4 kW base heat; ASSUMED).
   Ascent and booster programs: `sim/flight_twin.py` over dispersion seeds. Other flight phases: lint only.
4. **Improve.** One Claude Agent SDK session (default model `claude-fable-5-2`, adaptive thinking, no fixed effort)
   whose only tools are eight in-process MCP tools: `list_programs`, `read_program`, `read_spec`, `query_logs`
   (read-only SELECT on mission-control, 40-row cap, 12 calls), `write_candidate`, `run_tests`, `compare`,
   `propose`. Every built-in Claude Code tool is disabled and user/project settings are kept out. The session
   stops at the cost cap, the turn cap, or right after an accepted `propose`. Cost, turns and every tool call are
   recorded in `workspace/<run-id>/reports/improve_session.json`.
5. **Propose.** `workspace/<run-id>/proposals/<candidate>/` gets `diff.patch`, `baseline_report.json`,
   `candidate_report.json`, `comparison.json`, `rationale.md`, `candidate.py`, `baseline.py` and `plan.json`.
   `propose` refuses a candidate that fails lint, is worse than the baseline on any metric, or is not measurably
   better on at least one. A run that finds nothing ends with `NO IMPROVEMENT FOUND`.

## Safety limits

- **No match server, ever.** No game token in the container (`run.sh` passes only `ANTHROPIC_API_KEY`, and only
  for `improve`). The Python process has a socket guard that refuses every peer except mission-control and
  loopback. There is no stand code: `--allow-stand` only prints a refusal.
- **Writes only inside the workspace.** All writes go through `Workspace.path()`, which rejects any path that
  resolves outside `workspace/<run-id>/`; candidate names are `[a-z][a-z0-9_]*` and may not reuse a baseline name.
  The container adds a second fence: sources mounted read-only, root filesystem read-only, `/tmp` a tmpfs, only
  this directory writable, `--memory 2g --cpus 1 --pids-limit 256 --cap-drop ALL`.
- **Never sends a plan.** `plan.json` is written with `approval.approved_by: null`; the controller rejects a plan
  without it.
- **Spend.** `--max-usd` (default 4.0, hard ceiling 8.0) and `--max-turns` (default 14) bound the one session.
- **The twin is a surrogate.** It does not model the `vent` actuator or tank inventory; a change that only vents
  cannot be measured here. Qualify anything that matters on the paid stand, through the controller.

## How a proposal reaches the controller (human gate)

1. A teammate reads `rationale.md`, `diff.patch` and `comparison.json` in the proposal directory.
2. They set `approval.approved_by` in `plan.json` to their name and replace `FILL_IN_ASSEMBLY_ID` with the
   assembly to bind (the actions are `upload_site_autonomy` + `bind_site_autonomy`, or `upload_flight_software` +
   `bind_flight_software` with the phase).
3. They hand it to the team-controller, the only sender of game actions: `POST /v1/plans` on the controller, or
   drop the file into its `plans/inbox/` (see `team-sample/README.md`, "Approved-plans contract").
   flight-engineer has no route to the controller and no token for it.

## Waking it automatically (later)

The battery is one command with a JSON result, so a watcher outside the container can start it:

- **Flight playback.** When mission-control ingests a `flight_playback` packet with a non-success outcome (or a
  propellant margin under a threshold), start `./run.sh improve --target <the bound ascent/booster program>
  --goal "<outcome + diagnostic from the playback row>"`. The agent reads the playback through `query_logs`.
- **Site fault.** When telemetry shows `has_active_fault`, `sel_latched`, `bus_temp_k > 335` for several ticks, or a
  loop pressure dropping, start `improve` on the bound site program with the anomaly code in the goal.
- The existing `trigger-relay` / mission-control `triggers` table is the natural source; the watcher needs only
  `docker run` rights, a per-hour run limit and a budget line. The result stays a proposal card for a teammate:
  waking is automatic, uploading is not.

## Preflight: simulate before launch

```bash
./run.sh preflight [--seeds 20] [--post]     # no model call; exit 0 = GO, 1 = NO-GO
./run.sh launch-check [--max-usd 3]          # preflight; on a program failure one improve run; preflight again
```

`preflight` answers: if the controller launched right now with its live config, would the flight and the payload
survive in simulation, and can we afford it? It re-snapshots the sources, then:

1. Reads `config/controller.toml` overridden by `config/match.toml`: target node, payload modules, programs, duty,
   cash floor (`payload.cash_reserve_usd`), `max_missions`, relaunch switch. Module mass and import cost come from
   mission-control's `catalog_modules`; the azimuth from the node's inclination (`asin(cos i / cos lat)`, or due
   east with a plane-change warning when the inclination is below the pad latitude).
2. Strict lint of the ascent, booster and site programs (hash and modification time of each file in the report).
3. Ascent sweep at that mass and azimuth; booster landing on the twin (10 seeds, a warning only).
4. Site program on the seven hazards plus `coolant_leak`, plus the twin's `check_contract`.
5. Money: latest cash, launch cost (kit 0.9 x import cost, x1.08 when insured; fuel $148K and lifter $133K are
   labelled estimates), cash after launch against the floor, payback at the current macro price against ticks left.
6. Verdict: **GO only if lint, ascent, every site scenario, the contract check and the cash floor all pass.** A value
   a check needs but cannot resolve is listed under "could not be resolved" and fails that check; it is never guessed.

Outputs: `workspace/<run-id>/reports/preflight.json` and `preflight.md`. `--post` sends a summary under 600
characters to agent-ops (`POST /api/ideas`, author `launch-director`), which shows on the dashboard as an idea card
for the coordinator. `launch-check` substitutes the improve run's candidate and reports both verdicts; it still
only proposes.

**What a GO does not cover** (printed as "check by hand"): the fleet/health gate inside the controller, the
weather hold, the controller's own azimuth solver, live collision risk at arrival, queued spend and credit, and the
paid stand. The report prints the exact stand requests a teammate could approve; it never sends them. A GO is a
simulation result on a surrogate twin, not permission to launch: the launch stays behind the human gate.

## Files

`flight_engineer.py` (battery, improve, propose), `preflight.py` (preflight and verdict), `run.sh` (container wrapper), `tests/` (pytest: grammar check, comparator,
proposal refusal, path confinement, SELECT-only, stand refusal), `docs/` (VM spec, live SKILL.md, mission-control
schema: what `read_spec` serves), `.deps/` (pytest, installed with `pip --target`), `workspace/` (runs),
`evidence/` (packet capture and `docker diff` of the acceptance improve run).
