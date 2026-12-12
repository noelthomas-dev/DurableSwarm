# 22: Can a beam bus fly to MEO or GEO today?

**NOT FEASIBLE today with the vehicles, programs and controller on file.** It becomes feasible only with a new upper stage design, a retuned ascent, and a second transit leg the controller does not have.

Read-only study, 23:06 to 23:20 UTC Dec 12 2026 (tick about 5850). Nothing sent to the game. Twin runs were local on the Mac. "Manual" is `/tmp/main-scratch/SKILL.live.md`. **Inference** marks anything not observed.

## 1. Vehicles

| Design | Stages (propellant t, engines × kN) | Upper dry / Isp | Δv left in low orbit, 7.8 t / 9.8 t kit | MEO (3.5 km/s) | GEO (4.3 km/s) |
|---|---|---|---|---|---|
| Starter Mk-I | S1 410 methalox, 9 × 890; S2 110 hydrolox, 2 × 580 | 9.99 t / 463.8 s | about 2.2 km/s at 7.8 t (Main's fit from two flights) | no | no |
| `designs/lifter20.json` | identical stages; only `cargo_capacity_t = 20` | same | same as Starter | no | no |
| `designs/lifter32.json`, booster recovered | S1 650 methalox, 13 × 1250 (dry 50.3 t); S2 180 hydrolox, 3 × 700 | 16.06 t / 463.8 s | min 2.5 / 2.2, median 3.1 / 2.8 km/s (az 46); min 2.6 / 2.3, median 3.3 / 3.0 (az 90) | no | no |
| lifter32, booster expended (`S1_RESERVE_T = 2`, untuned) | same | same | min 3.0 / 2.7, median 4.2 / 3.9 km/s (az 46); min 3.1 / 2.8, median 4.3 / 4.0 (az 90) | median yes, worst case no | no margin |

- Dry masses and Isp are from the manual's formulas (lines 260 and 329); they reproduce the Starter's catalog values exactly.
- Lifter-32 numbers are from the twin in section 3. The low figures are the 30 m/s shear runs.
- **Cost of lifter32 is unknown on the live server**: it has never been designed there, and the manual gives no price formula. **Inference**, scaling the Starter's $179,180 by dry mass: about $286k at Tanegashima, with no reuse discount because our stored core is a Starter core. Fuel at today's asks (661 t LOX, 143 t LCH4, 25.7 t LH2): about $169k.

## 2. Transit to a high orbit

- Manual line 312: "Surface launches from bodies with low parking orbits (`earth_*`, `moon`, `mars`, `venus`) must insert into low parking orbit first".
- `/v1/schema` note on `launch_transit`: "Executes closed-loop RK4 ascent/departure … and initiates Keplerian/Lambert transit; Earth launches stage through LEO first." It takes `tof_hours` and `transfer_mode` (`hohmann | lambert | fast_burn | low_energy`).
- Manual line 211 lists the plane-change penalty only for the four low shells. Line 317 is the Tsiolkovsky rule for the burn.
- So the trip is two legs: ascent to a low shell, then a second `launch_transit` from that node, paid from the upper stage's own leftover propellant. In our mock server (`server-impl/.../astrogation.py:239-262`) the second leg needs no flight program and fails if propellant is short. **Inference** that the live server matches; nobody on the team has flown it.
- The stage and kit would sit in a low shell at 100% collision risk between the two legs.

What breaks in the controller (`team-sample/controller`):
- **No second leg.** After the playback it goes straight to `deploy_kit` at `destination`; it never sends an orbit-to-orbit `launch_transit` and has no `tof_hours` or `transfer_mode`.
- **Budget check is wrong for a high shell.** PLANNED only checks `plane_change_budget >= 1.1 × dv_plane`; the 3.4 to 4.3 km/s transfer is not counted.
- **Custom lifter is treated as a Starter.** `policy._relaunch_blueprint` copies the Starter's stages into the new blueprint, so `fuel_order` buys 520 t instead of 830 t. `local_qualify` sweeps the Starter vehicle (`sim/ascent_sweep.py` passes no vehicle).
- **One `[launch] ascent_script` for every blueprint**, and `ascent_lifter32.py` / `booster_lifter32.py` still read `body_mu_m3_s2` (lines 37 and 118).

## 3. Twin

- Proposal file: `/tmp/r22/ascent_lifter32_v2.py` (`mu = MU_EARTH`, strict lint passes, 6,507 B). Not installed anywhere.
- Harness: `/tmp/r22/run.py`, team-sample twin with telemetry filtered to the manual's section 6.2 keys, lifter32 vehicle, latitude 30.4, 8 seeds × shear 0 and 30. I did not use the flight engineer's container; its sweep has no custom-vehicle option.
- Result: orbit 16 of 16 and booster landed 16 of 16 at 7.8 t, 9.8 t and 30 t, at azimuth 46 and 90. Upper-stage fuel left at 7.8 t: 18.9 t minimum, 25.1 t median. GEO needs about 39.8 t and MEO about 29.3 t.

## 4. Money (all **inference** until a design receipt exists)

- One launch: lifter about $286k + fuel $169k + kit about $100k to $148k + stand $2k to $4k = about $560k to $610k. On $350k cash that needs about $215k to $265k of credit (2% fee, 0.015% per tick).
- Revenue: GEO $870 per tick today, $435 at half price; MEO $675 and $338.
- Break-even on $560k: GEO about 645 ticks (1,290 at half price); MEO about 830 (1,660).
- Latest launch tick that pays back by 10080: GEO about 9,400 (8,750 at half price); MEO about 9,200 (8,400).
- Wear: if loss scales with debris from 2.5% per tick at 50 t, GEO at 0.5 t is about 0.025% per tick and MEO at 12.1 t about 0.6% per tick, which kills a bus in roughly 160 ticks. MEO does not pay back at that rate.

## What a launch would need

1. A new design JSON with a larger hydrolox upper stage, re-tuned with `playbook/lifter_tune.py` for an 8 to 10 t kit, giving at least 4.7 km/s after low orbit in the worst seed.
2. Ascent and booster programs for it without `body_mu_m3_s2`, passed on the paid stand.
3. Controller: real stages in the design blueprint, the sweep run on that vehicle, and a second-leg step (`launch_transit` from the low shell to `geo_ring` with `tof_hours`) before `deploy_kit`.
4. Config: `[relaunch] design_file`, `[launch] destination_node`, `ascent_script`, `booster_script`, `[payload] modules` (one transmitter per kit).
5. One free check first: ask the server what an Earth launch with `destination_node = "geo_ring"` does, by reading another team's public receipts rather than by trying it.
