# Prepare the zero-g launch package in simulation

Type: research
Status: resolved
Blocked by: none

## Question

The user wants the zero-g mission from [ticket 19](19-zero-g-manufacturing-mission.md) prepared so they can be asked for permission before launch. In simulation only, with nothing sent to the game:

1. A factory site program with the recipe selection, linted and run on the local site twin.
2. The capsule's `design_parametric_vehicle` body, checked against the live schema, and the reentry program on the local twin at the loaded mass.
3. The ascent sweep for launch 1 at the real stack mass, and whether the upper stage covers the plane change and the climb to `leo_freeflyer`.
4. Plan files and stand requests a teammate can approve and send.
5. The controller configuration for launch 1, and what the controller cannot do.
6. A one-page go/no-go sheet.

Findings go in `../research/21-zero-g-launch-package.md`; the package is under `/tmp/zg-package/` on the Mac.

## Answer

Findings: [21-zero-g-launch-package](../research/21-zero-g-launch-package.md). Nothing was sent to the game.

- **Site program** `site_zg_fab_v1.py`: passes the strict linter and all eight local twin scenarios. It evades less often than `site_fdir_v4.py` to keep microgravity undisturbed; a teammate should accept that trade. The twin models no recipe, inventory or microgravity.
- **Capsule** `zg-capsule-v1`: every field valid against the live schema. Reentry lands 30 of 30 seeds at 9.1, 10.1 and 12.0 t: at most 4.95 g (limit 14.5), 6.5 m/s touchdown (limit 8.0), 0.525 t of 0.6 t ablator left.
- **Ascent** at azimuth 90°: 90 of 90 to orbit at 13.5 t and at 11.5 t. Worst case leaves 6.46 t, 1,018 m/s against 470 m/s needed. A repeat of flight 7 (1.98 t left) gives 338 m/s: enough for the 251 m/s plane change, not for the climb. The 11.5 t stack survives that case.
- **For approval:** three plan files (`approved_by` null) and two stand requests ($2,000 and $750), none sent.
- **Controller:** the launch-1 `[payload]` keys load. Apply them by editing `match.toml` directly, not through `playbook/remerge.sh`. The controller cannot add feedstock cargo from configuration, build the capsule, or fly the return leg.
- **Cost:** about $3.4K of checks, $422.5K for launch 1, $424.6K for launch 2. Ask for launch permission by tick 5369.
- **Only a real action resolves:** buying `refined_rare` on Earth, whether the factory produces at `leo_freeflyer`, and whether the return transit and sale are accepted.
