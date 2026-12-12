# Proposal: ascent_v2 replaces ascent_v1

Live flight computer no longer supplies body_mu_m3_s2 (flt-41901 destroyed at T+0: line 37 KeyError). v2 replaces both reads with the Earth constant MU_EARTH = 3.986004418e14; nothing else changes. Proven only on the local twin restricted to the live key list; not on the paid stand.

## Measured on the local twin (not the paid stand)

- better: `lint_ok` 0 -> 1
- better: `orbit_rate` 0.0 -> 1.0
- better: `propellant_margin_min_t` 0.0 -> 9.281
- worse: none (3 metrics compared)

## Human gate

`plan.json` is NOT approved and was NOT sent anywhere. To use it a teammate must: review `diff.patch`, set `approval.approved_by` to their name, replace any `FILL_IN_ASSEMBLY_ID`, then POST it to the team-controller (`/v1/plans`) or drop it into `plans/inbox/`. Qualify on the paid stand first if the change matters: the twin is a surrogate.
