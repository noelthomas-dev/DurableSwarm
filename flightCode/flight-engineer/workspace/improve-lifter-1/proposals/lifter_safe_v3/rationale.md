# Proposal: lifter_safe_v3 replaces lifter_safe_v1

WHAT CHANGED (vs lifter_safe_v1; all existing FDIR logic - loop isolation, SEL power-cycle early return, heater below 240 K, EDAC scrub, conjunction evasion - is kept verbatim):
1. Cryocooler: when a tank still holds propellant and its ullage is above 180 kPa, command a small cryocooler, ramping to a hard cap of 6 kW at 260 kPa (below the 285 kPa relief point; well under the ~9 kW that SKILL 4.3 item 1 says cooks a Starter Lifter Mk-I bus). Bus temperature is the margin signal: full authority below 310 K, linear to zero at 325 K, off below 240 K (heater regime), off if battery_pct < 0.3, off on the SEL-latched path.
2. Vent: commands vent {lh2, lox} for the stage's residuals, but ONLY when not in transit and the node inventory reading for that commodity is present and zero - because the spec says vent drains node inventory before the assembly's tanks, and I did not want the hulk dumping the team's stock.

TWIN EVIDENCE (compare verdict: better, 47 metrics, none worse): min_health cryo_boiloff 0.899 -> 0.905; lunar_night 0.992 -> 0.998; cme_storm, kessler_debris, orbital_conjunction, silica_glaze, coolant_leak 0.995 -> 0.998. All 9 scenarios still PASS, 0 faults, 0 ticks above 335 K added, battery 1.0 everywhere.

WHAT IT DID NOT ACHIEVE: spent_stage_boiloff min_health is unchanged at 0.899. On that stage the bus already sits at 312 K, so the temperature backoff throttles the cooler to under 2 kW (bus peaks 320.8 K vs 312.0 K baseline, still below 335 K). A diagnostic probe with a fixed 5 kW cooler did reach 0.905 there, but it held the bus above 335 K for 55 ticks; I chose not to trade thermal margin on a small radiator for a 0.006 surrogate health gain. The gains are small (0.003-0.006) throughout.

WHAT THE TWIN CANNOT MEASURE:
- The vent path is entirely unverified. A probe that vented unconditionally changed no twin metric (the twin does not model vent), and the twin supplies no inv_lh2/inv_lox telemetry, so the guarded vent never fired in any scenario. Its live behaviour rests on the spec text alone, including the assumption that the commodity keys are "lh2"/"lox" and that inv_lh2/inv_lox exist live as the site contract says.
- If the node holds any lh2/lox inventory, this program will never vent and relies on the capped cryocooler only. A human should decide whether to vent anyway (losing node stock) or scrap_assembly the stage.
- Ullage pressure rates, health damage rates other than runaway, and rig heat capacity are ASSUMED in the twin; the ullage thresholds (180/260 kPa) and bus backoff (310/325 K) come from the spec's relief point and thermal envelope, not from fitting the twin. Qualify on the stand before trusting the magnitudes.
- An earlier variant (v2) that sized the cooler from heat_reject_kw/heat_gen_kw telemetry produced no change on the twin, so v3 does not use those keys; I did not confirm what the twin reports for them.

CONTEXT FROM LOGS: the latest vitals for relaunch-5-lifter (asm-37842, leo_return, ticks 1576-1583) show health 0.0, bus 400.1 K, 5.22 t fuel aboard - i.e. a stage already wrecked in the over-temperature regime this change is designed to stay out of. This program cannot recover that hulk.

NOTE: throwaway diagnostic candidates lifter_probe_a/b/c and lifter_probe_p1-p4 exist in the candidates folder; they fail scenarios by design and must not be uploaded. lifter_safe_v2 is superseded by v3.

## Measured on the local twin (not the paid stand)

- better: `cme_storm.min_health` 0.995 -> 0.998
- better: `coolant_leak.min_health` 0.995 -> 0.998
- better: `cryo_boiloff.min_health` 0.899 -> 0.905
- better: `kessler_debris.min_health` 0.995 -> 0.998
- better: `lunar_night.min_health` 0.992 -> 0.998
- better: `orbital_conjunction.min_health` 0.995 -> 0.998
- better: `silica_glaze.min_health` 0.995 -> 0.998
- worse: none (47 metrics compared)

## Human gate

`plan.json` is NOT approved and was NOT sent anywhere. To use it a teammate must: review `diff.patch`, set `approval.approved_by` to their name, replace any `FILL_IN_ASSEMBLY_ID`, then POST it to the team-controller (`/v1/plans`) or drop it into `plans/inbox/`. Qualify on the paid stand first if the change matters: the twin is a surrogate.
