# Do our site programs survive all seven hazards?

Type: research
Status: resolved
Blocked by: none

## Question

Off-Earth infrastructure counts 1.10× toward NEV while active and 0.05× once wrecked. So far 44 `assembly_fault` and 416 `event_warning` triggers have fired.

1. Which site-autonomy programs are bound to which of our off-Earth assemblies, and what is each assembly's health now?
2. For each of the seven hazards (lunar_night, cme_storm, cryo_boiloff, silica_glaze, high_heat, kessler_debris, orbital_conjunction), does the bound program respond the way the FDIR cookbook and the flight-VM spec require?
3. Has each program passed a local-twin run or a stand run for each hazard?
4. Which faults and warnings have actually hit our assemblies, and did the program's response work?

Findings go in `../research/06-site-programs-vs-seven-hazards.md`.

## Answer

Findings: [../research/06-site-programs-vs-seven-hazards.md](../research/06-site-programs-vs-seven-hazards.md). Read at ticks 2359 to 2573.

1. Nothing is bound now: all 13 off-Earth assemblies (6 compute buses, 7 spent upper stages, all at `leo_return`) were wrecked and shattered between ticks 1477 and 1730. `assembly_count` is 0; the $26,927 off-Earth value is salvage stock. Four programs remain on the server (v1 `site-8e97aaf2`, v2, v3, `site-safe-200638`). The upper stages never had one.
2. v1 matches the cookbook template for all seven hazards and still lost the fleet. Its `high_heat` response is wrong for the real bus (sheds one tick late), its cryocooler response would cook an upper stage, and it has no response to the Coolant Loop-A leak, which hit every assembly and is not one of the seven.
3. All six programs pass all seven scenarios in both local twins, so those say nothing. The new local `coolant_leak` replay fails v1, v2, v3 and site-safe and passes v4. Only v4 has real stand runs (`high_heat`, `kessler_debris`, `orbital_conjunction`, survived at health 1.0), and they ran a version without the 0.7 duty cap now on disk. The controller has no site-qualification step.
4. Hit live: Loop-A leak (13 of 13), overheating and thermal runaway (12 of 13 wrecked by heat, bus 3 by wear), cryo overpressure and memory errors on the unprogrammed stages, 6 debris strikes, 13 collisions on wrecks, and a slow health loss that rose to 1.7% per tick (cause unproven, probably our own 143.6 t of debris). Conjunction evasion worked 8 of 8 times. v2 fixed the leak, v3 fixed the heat but released full duty after a flare shed and killed three buses at ticks 1582 to 1584; re-binding a program without the cap at tick 1606 killed the last three.
5. Staged v4 has no response to `cryo_boiloff`, `silica_glaze` or the slow wear; no real-server evidence for `lunar_night`, `cme_storm` or the leak at live rates; and has never been uploaded.
6. Open risk: `config/match.toml` still names `site_fdir_v1.py` and the old 2-cluster, 2-radiator bus, and the running controller image holds only v1 and has no fleet-health gate or stage scrap. Relaunch is off, so nothing flies today, but re-enabling it on this container repeats the loss.
