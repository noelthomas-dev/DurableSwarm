# 18: Launch-chain fixes

Follow-up to [14](14-is-the-staged-launch-ready.md). Work done 21:32 to 21:38 UTC, Dec 12 2026 (ticks 3600 to 3753). Nothing was sent to the game, no stand was run, and I did not restart, recreate or reconfigure the controller. Paths are under `/root/swarm-hackathon/` on the team VM unless they start with `/`. Anything marked **inference** was not observed directly.

## Read this first

**Do not set `[relaunch] enabled = true` until you have run the check below and it prints the two expected hashes.**

The flight-software hot-fix is already live. A teammate rebuilt `team-controller:latest` and recreated the controller at 21:36:17, twenty seconds after I wrote the fixes into `team-sample/`, so that build picked them up. Check it yourself:

```bash
docker exec team-controller sh -c 'sha256sum flight_sw/ascent_v1.py flight_sw/booster_asds_v1.py | cut -c1-12,65-'
# expected:
# bc2b19105f7b  flight_sw/ascent_v1.py
# 6837e0d060af  flight_sw/booster_asds_v1.py
```

If it ever prints anything else (for example after a rollback or a rebuild from an old tree), this is the whole hot-fix:

```bash
cd /root/swarm-hackathon
cp .local/manual/ts-realvm/flight_sw/ascent_v1.py .local/manual/ts-realvm/flight_sw/booster_asds_v1.py team-sample/flight_sw/
docker build -t swarm-hackathon/team-controller:latest team-sample
CONTROLLER_HITL=0 playbook/remerge.sh      # read the remerge warning under "Go live" before running this
```

## What changed underneath me

| Time (UTC) | Who | What |
|---|---|---|
| 21:30:41 | teammate | Edited `controller/core.py`, `plans.py`, `daemon.py`, `__main__.py`, `tests/test_controller.py` (adds a launch freeze on fault events). I did not touch these. |
| 21:31:32 to 21:31:53 | teammate | Rebuilt `:latest` (`76a6e7563961`) and recreated the controller. Images `46a951c280d6` (the container that flew) and `2ff87406486d` no longer exist on the VM. |
| 21:35:42 | teammate | Added `site_sw/site_beam_v1.py`; edited `sim/site_twin.py`, `tests/test_sim.py`. |
| 21:35:54 | me | Wrote the 14 files listed below. |
| 21:36:14 to 21:36:17 | teammate | Rewrote `config/match.toml` for a **beam bus** (2 `solar_power_transmitter` + 2 `radiator`, `site_script = "site_sw/site_beam_v1.py"`, `duty_cycle = 1.0`), rebuilt `:latest` (`b37d5fb99285`) and recreated the controller. This build contains my fixes. |

Consequences:

- The rollback tag you asked for (`running-2000` on `46a951c280d6`) was impossible. I tagged the image that was live when I started, `76a6e7563961`, as `swarm-hackathon/team-controller:running-2131`. That image has the docstring flight software; it is the pre-fix state, not a known-good one.
- The old container's `qualify.py` survived only in my copy at `/tmp/r14/run/` on the Mac. Its `success` handling is now restored in `team-sample/`.
- Finding 14's answer to "which site program flies" is out of date. It is now `site_beam_v1.py`, and the kit is 12.6 t, not 11.1 t.
- At 21:38:07 the live controller was image `b37d5fb99285`, `CONTROLLER_HITL=0`, `relaunch.enabled = false`, no launch freeze, all seven missions DONE, cash $1,118,553.42.

## What I fixed

Backup of every overwritten file: `.local/pre-fix-2135/` (13 files, original modification times kept). The write was one guarded script (`/tmp/research-14/fix/apply.sh`): it aborts before writing if any target changed in the last hour or if `qualify.py` or `missions.py` differ from the copy I edited.

| File in `team-sample/` | Source | Lines +/− | What it fixes |
|---|---|---|---|
| `flight_sw/ascent_v1.py` | `.local/manual/ts-realvm/` (same bytes as the flown container) | +29 −27 | Docstring became `#` comments; three tuples became lists. sha256 `bc2b19105f7b`, program name `ascent-a8eb507f`, already stored on the server. |
| `flight_sw/booster_asds_v1.py` | same | +23 −24 | Docstring became comments. sha256 `6837e0d060af`, program name `booster-d482e8b8`. |
| `flight_sw/ascent_lifter32.py`, `booster_lifter32.py`, `docking_vbar_v1.py`, `lunar_descent_v1.py`, `reentry_capsule_v1.py` | same | +93 −95 in total | Same conversion. None is uploaded by the current config. |
| `site_sw/site_fdir_v1.py` | same | +18 −19 | Docstring became comments (the bytes that flew as `site-8e97aaf2`). Not uploaded by the current config. |
| `tools/lint_vm.py` | same | +29 −3 | Strict linter: rejects triple-quoted strings, tuples, and `+` on list or string literals. `controller/qualify.py` runs it before every launch, so a docstring script now fails local qualification for free. |
| `sim/vm_exec.py` | same | +56 −1 | Local VM faults on arithmetic with non-numbers, as the real VM does. |
| `tests/test_lint_vm.py` | same | +30 −1 | Tests for the strict rules. |
| `controller/qualify.py` | edited by me | +8 −1 | Diff below. |
| `controller/missions.py` | edited by me | +3 | Diff below. |
| `tests/test_launch_chain_fixes.py` | new | 113 lines | Tests below. |

All eleven ported files are byte-identical between `.local/manual/ts-realvm/` and my copy of the old container (sha256 compared).

Fixes that existed only in the old container, file by file: the seven flight programs, `site_fdir_v1.py`, `lint_vm.py`, `vm_exec.py` and the `success` line in `qualify.py`. Nothing else. `config.py`, `policy.py`, `missions.py`, `core.py`, `plans.py`, `__main__.py`, `api.py`, `catalog_compat.py`, `http_api.py`, `store.py`, `stream.py` and `workflow.py` have no line that is only in the old container. `daemon.py` has two, both replaced by the teammate's newer launch-freeze code.

### `controller/qualify.py`

```diff
@@ -44,6 +44,12 @@
+def _is_compile_error(body) -> bool:
+    if isinstance(body, dict):
+        return body.get("error") == "compile_error"
+    return "compile_error" in str(body)
+
+
 def hitl_once(ctx, ascent_path: Path, booster_path: Path, site_id: str, az: float, payload_t: float,
@@ -59,13 +65,18 @@
         res = ctx.api.flight_stand(body)
-        out = {"status": "done", "outcome": res.get("outcome"), "ok": res.get("outcome") == "orbit_achieved",
+        # the real stand reports a good ascent as "success" (the mock said "orbit_achieved")
+        out = {"status": "done", "outcome": res.get("outcome"), "ok": res.get("outcome") in ("success", "orbit_achieved"),
     except ApiError as exc:
         out = {"status": "error", "ok": False, "http": exc.status, "error": str(exc.body)[:500]}
+        if exc.status == 400 and _is_compile_error(exc.body):
+            # the stand DID answer: the server cannot compile this source ($0). upload_flight_software uses the same
+            # compiler, so this is a failed qualification, not "the stand did not run"
+            out["status"] = "compile_error"
```

### `controller/missions.py`

```diff
@@ -266,6 +266,9 @@
                 ctx.store.log(v.tick, v.cash, "hitl", f"{self.id}: HITL {h}", h)
+                if h.get("status") == "compile_error":
+                    return self.fail("HITL stand rejected the flight script (compile_error): the server would reject "
+                                     "the same source at upload; nothing was bought (human decision)", h)
                 if not h.get("ok") and h.get("status") == "done":
```

- This runs in state PLANNED, before `build_assembly`, the fuel buys and the kit.
- Other 400 replies (for example `bad_request`) keep the old behaviour: warn and fly on the local sweep. The existing test `test_stand_error_still_flies_but_stand_failure_grounds` still passes.
- A FAILED qualification still uses up the mission. With `max_missions = 7` and six flown, a teammate must clear it (`POST /v1/clear/relaunch-7`) and raise `max_missions` to try again.

## Verification

### Image `swarm-hackathon/team-controller:fixed` (`97de709c285a`, plain `docker build`, 21:36:35)

`:latest` was not retagged by me. The teammate's `:latest` (`b37d5fb99285`) has byte-identical Python in `controller/`, `flight_sw/`, `site_sw/`, `sim/`, `tools/` and `astro/` (combined hash `1e59a2fce7f9afb2` in both) and the same baked `match.toml`.

Checked inside `:fixed` with throwaway containers (`/tmp/research-14/fix/prove.sh`):

| Check | Result |
|---|---|
| Flight-software hashes | `ascent_v1.py` `bc2b19105f7b`, name `ascent-a8eb507f`; `booster_asds_v1.py` `6837e0d060af`, name `booster-d482e8b8`; no triple quotes in either. |
| Strict lint, all 13 programs | 12 pass. `site_sw/site_fdir_v2.py` fails: docstring on line 1. |
| Config loader on the live `match.toml` (mounted read-only) | Loads. `relaunch.enabled False`, `health_gate True`, `scrap_spent_stage True`, `max_missions 7`, `hitl_enabled True`, `site_script site_sw/site_beam_v1.py`. |
| Unit tests (tests mounted read-only, pytest installed in the throwaway container) | **95 passed, 1 failed.** |

The one failure is `tests/test_lint_vm.py::test_all_team_scripts_pass`, caused by the `site_fdir_v2.py` docstring. I left it: the current config does not upload v2, and you told me to report such programs rather than fix them. Converting its docstring to comments makes the suite green.

Before my change the suite was 76 passed on the 21:33 tree (local copy, Python 3.15).

### New tests (`tests/test_launch_chain_fixes.py`, all pass)

- A stand reply of `success` or `orbit_achieved` qualifies and the mission flies to DONE.
- A stand reply of `rud_max_q` fails the mission with no purchase sent.
- A 400 `compile_error`, as a parsed body and as raw text, fails the mission with exactly one stand call and none of `build_assembly`, `spot_trade`, `refuel_assembly`, `register_blueprint`, `draw_credit`, `upload_flight_software`, `bind_flight_software`, `launch_transit` sent.
- `hitl_once` marks `compile_error` apart from other 400s.
- The linter under test rejects a docstring and a tuple.
- For every `config/*.toml`, the ascent script, the booster script and (when the payload is enabled) the site script pass the strict linter. With today's `match.toml` that covers `ascent_v1.py`, `booster_asds_v1.py` and `site_beam_v1.py`.

### Not verified

- No program was sent to the real server. `site_beam_v1.py` (name not yet stored, so it will be uploaded after deploy) has never been compiled there.
- I did not run the fixed controller against the game.

## What remains from finding 14's blocker list

| # | Blocker | Status now |
|---|---|---|
| 1 | Docstring flight software | **Fixed and live** (see the check at the top). |
| 2 | Stand check rejects `success` | **Fixed and live.** |
| 3 | Restarting the old container crash-loops | Gone: that container no longer exists. |
| 4 | `[relaunch] enabled = false` | Unchanged, on purpose. This is the launch switch. |
| 5 | Fleet-health gate closed by six uncleared dead buses | Unchanged, on purpose. |
| 6 | Site program has no real-server evidence | Open, and the program changed. `site_beam_v1.py` (21:35:42) passes both linters. In the local twin it survives all eight scenarios (minimum health 0.899 in `cryo_boiloff`, 72 ticks above 335 K in `high_heat`), but the twin's contract check fails: "creep: duty climbs to 1.0 after 60 calm ticks on one loop". There is no stand file for it in `.local/`. |
| 7 | Site program is uploaded only after `deploy_kit` | Open. |
| 8 | Flight 7's 12% Stage-1 thrust loss is unexplained | Open, and the margin is thinner. The beam kit is 12.6 t (3.0 + 2 × 3.8 + 2 × 1.0) against 12.35 t flown. Local sweep at 12.6 t: 60 of 60 orbit, 6.5 / 10.7 / 11.1 t left (min / median / max). Flight 7 arrived with 2.0 t at 12.35 t. |
| 9 | The $650k floor is not applied | Open. `cash_reserve_usd = 260000`. Expected spend is now about $450k (**inference**: lifter $133k, fuel $148k, kit $169k at the 0.72 × list ratio the last kit paid), leaving about $668k. |
| 10 | Controller prices the lifter at $0; discount text never matches | Open, harmless for this launch. |
| 11 | Shear hold reads a stale value | Open. |

New since finding 14:

- With `CONTROLLER_HITL=0`, as the live container has, no paid stand runs. The compile-error and reaches-orbit checks then rest on the strict local lint and the local sweep.
- A beam bus earns only with a power-beam target. I did not check that `site_beam_v1.py` or the controller sets one.

## Go live

The controller code is already the fixed code. These steps are what turns a launch on. Run them in this order and stop after any surprise.

```bash
cd /root/swarm-hackathon

# 0. Confirm the fixed code is live (two hashes as at the top of this report).
docker exec team-controller sh -c 'sha256sum flight_sw/ascent_v1.py flight_sw/booster_asds_v1.py | cut -c1-12,65-'

# 1. If :latest has drifted from the tested image, put the tested image back first.
docker tag swarm-hackathon/team-controller:fixed swarm-hackathon/team-controller:latest

# 2. Clear the six dead buses so the fleet-health gate can open.
TOKEN=$(docker exec team-controller printenv CONTROLLER_HTTP_TOKEN)
for a in asm-37788 asm-37809 asm-37822 asm-37836 asm-37851 asm-37871; do
  curl -s -X POST -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8410/v1/clear/bus-$a; echo
done

# 3. Choose the stand: CONTROLLER_HITL=0 skips it; CONTROLLER_HITL=1 pays $2,000 once before anything is bought.
# 4. Enable relaunch. THIS STARTS THE LAUNCH within seconds if the weather is clear.
#    Edit .local/triage/branch.toml:  [relaunch] enabled = true
CONTROLLER_HITL=0 playbook/remerge.sh --check     # merge only, no restart: inspect match.toml first
CONTROLLER_HITL=0 playbook/remerge.sh             # recreate the controller on config/match.toml

# 5. Watch.
curl -s http://127.0.0.1:8410/v1/timeline | python3 -c 'import sys,json; [print(r) for r in json.load(sys.stdin)["timeline"][-15:]]'
```

**Remerge warning.** `playbook/remerge.sh` rebuilds `match.toml` from `config/controller.toml`, `.local/triage/payload.toml`, `playbook/match_overrides.toml` and `.local/triage/branch.toml`. None of those mentions the beam bus, so the current `match.toml` was written some other way, and a remerge would put the compute probe payload back. Either move the beam payload into `playbook/match_overrides.toml` first and confirm with `--check`, or set `enabled = true` directly in `team-sample/config/match.toml` and recreate with:

```bash
CONTROLLER_CONFIG=config/match.toml CONTROLLER_HITL=0 docker compose up -d --no-deps --no-build --force-recreate team-controller
```

Without `CONTROLLER_CONFIG=config/match.toml` the controller starts on `config/controller.toml`. `.env` leaves `CONTROLLER_HITL` empty, which means the config's `hitl_enabled = true` applies.

## Roll back

```bash
cd /root/swarm-hackathon
# source: restore the 13 files I overwrote and remove the one I added
cp -a .local/pre-fix-2135/. team-sample/
rm team-sample/tests/test_launch_chain_fixes.py

# image: return to what was live at 21:31
docker tag swarm-hackathon/team-controller:running-2131 swarm-hackathon/team-controller:latest
CONTROLLER_CONFIG=config/match.toml CONTROLLER_HITL=0 docker compose up -d --no-deps --no-build --force-recreate team-controller
```

Both rollbacks bring the docstring flight software back. Keep relaunch disabled while rolled back.
