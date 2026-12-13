# Map: Cover every in-game event, NEV first

## Destination

A decision-complete coverage matrix for our live swarm: one row per in-game event, each naming its signal, owner, response and gate, with every gap decided and every decided response running on the VM. Rows are worked in order of NEV at stake.

## Notes

- **Domain:** the Space Race sim (Systems of Intelligence hackathon, Dec 12 2026). Our company is co-36926 "Ethical_&_Trustworthy_Spacemen", home pad Tanegashima. The live stack runs on `swarm-team-vm` in `/root/swarm-hackathon`: mission-control (ingest) → agent-ops (agents) → team-controller (the only sender of actions).
- **Docs:** `/root/DurableSwarm/docs/rocket-api/` on the VM, `/tmp/srdocs/` locally, and <https://mntnview-hack.durableintel.com/cookbooks>. The live server differs from them: 2.5 s per tick, a 32-tick retention window, and a project-submission endpoint. On the live server read `/SKILL.md` and `/v1/schema`; `/v1/openapi.json` is a 404 and `/docs/*` return only the web-app shell.
- **Teammates' knowledge dump:** `/root/DurableSwarm/insight-knowledge/` on the VM (snapshot 12:45 PM; local copy in `/tmp/insight-knowledge/`). Its README gives the loss chain (coolant Loop-A leak, thermal runaway, wrecks shattered in debris collisions) and what is staged but not flown: a probe bus, the `site_fdir_v4` onboard program, a controller fleet-health gate, and scrapping the spent stage. The flight stack is copied to `/root/DurableSwarm/flightCode/insight-flight-stack/`.
- **Vocabulary:** `GLOSSARY.md` at the repo root.
- **Execution is carried in this map** (overrides plan-only). A ticket resolves when its decision is made, the change is live on the VM, and the answer records how it was verified.
- **Score:** NEV at match end, tick 10080 (about 6 PM PST at 2.5 s per tick). Tools-down is 3:00 PM PST.
- **Standing preferences from charting:**
  - Work rows in order of NEV at stake; stop losses first.
  - The human gate stays for big moves (flight and site software, large builds).
  - Agents run on the Claude Agent SDK.
  - The controller stays the only sender of actions. mission-control is never restarted.
  - Keep the Anthropic key already on the VM.
- **Spend rules for every session:** no metered snapshots (`/v1/company/state`, `/v1/company/telemetry`), no test-stand runs, and no actions outside the controller, unless a ticket's answer says otherwise.
- **Teammates are changing the live stack at the same time.** agent-ops was rebuilt at 12:25 PM, and an `rfp-watch` service and manual plans appeared. Check for upstream changes before editing anything on the VM.
- **Skills:** `grilling` and `domain-modeling` for grilling tickets; `research` for research tickets.
- **Research findings** live in `research/` beside this map. No branches: the repo has no commits yet.

## Decisions so far

<!-- one line per resolved ticket: gist, then the link -->
- [Where did our NEV go?](issues/01-where-did-our-nev-go.md): hardware $2.01M (six bus kits, six lifter rebuilds), propellant $876k and data fees $185k, against $203k of revenue. All 13 off-Earth assemblies were destroyed by tick 1730. Data fees are still leaking at a few dollars per tick.
- [What does the server lock at tools-down?](issues/04-what-locks-at-tools-down.md): only the project submission (repo and video links), by an organizer switch. Game actions are not documented as locked. The match ends about 6:00 PM, with 43% of its ticks after 3:00 PM.
- [What are the leaders doing that we aren't?](issues/02-what-the-leaders-do.md): compute satellites. Banjo is at $27M and gaining about $23k per tick. Fifteen idle companies sit at $4.16M, above us. Our six compute buses were destroyed at `leo_return`.
- [Does the booster's 319 km miss cost NEV?](issues/05-booster-miss-value.md): no. It is a drone-ship landing and recovery is pass/fail, so accuracy is worth $0. A stored core is worth about $41k in NEV and about $72k off the next lifter. The later launch-readiness review corrected one point: the controller prices the lifter at $0, not too high, so this does not block a launch.
- [Every in-game event and who owns it today](issues/03-in-game-event-inventory.md): 68 rows in [`docs/coverage-matrix.md`](../../docs/coverage-matrix.md). Only the controller and a bound site program respond without a person. Every agent only reports, and 37 of 40 cards expired unapproved. Nothing is bound now, because we have no assemblies.
- [Do our site programs survive all seven hazards?](issues/06-site-programs-vs-seven-hazards.md): the flown program handled the seven and still lost the fleet to a coolant Loop-A leak, which is not one of them. The staged v4 passes the leak replay and 3 real stand runs, but the file on disk differs from the one tested and has never flown.
- [Is the staged launch ready to fly?](issues/14-is-the-staged-launch-ready.md): no-go as staged. The newest controller image carries flight software the real server rejects and would spend about $436k before failing on the pad; its paid stand check is also broken. Relaunch is off in config and the fleet gate is closed. The cash floor in force is $260k.
- [What does a self-healing, self-upgrading agent swarm look like for us?](issues/15-self-healing-self-upgrading-swarm.md): we have saved state machines, receipt gates, restart policies and a shadow-tested agent build. Missing: a watchdog on tick progress, reconciliation after a stream gap, an evaluation step before promotion, and any automatic execute step. Six additions are ordered there.
- [Which strategy earns the most NEV from here, unattended?](issues/16-nev-strategy.md): beam buses rank first, then a mix, then compute; holding cash ranks last. A launch costs about $413k cash and $281k of NEV on the day. Compute is $145 and falling. The beam output is inferred and has never been flown, and survival matters more than price.
- [Agent SDK switchover](issues/07-agent-sdk-switchover.md): live since 1:42 PM. Every agent runs on `claude-fable-5-2` with adaptive thinking through the Agent SDK. The human gate is unchanged, and rollback is one retag.
- [Prepare the flight engineer agent](issues/17-prepare-the-flight-engineer-agent.md): built on the VM at `/root/DurableSwarm/flightCode/flight-engineer/`. Its test battery reproduces the known results, and one improve run produced a proposal for $0.95. It only proposes.
- [Can we fly a zero-g manufacturing mission and sell the product?](issues/19-zero-g-manufacturing-mission.md): a conditional go. Two launches, about $847k, return 4.45 t of biopharma for about $1.06M, leaving NEV near $1.49M; each later cycle adds about $0.31M. The return leg is undocumented and unflown, feedstock supply is unverified, and a failed reentry leaves about $0.43M.
- **Launch day, 12 Dec, facts established on the real server:**
  - A server change removed `body_mu_m3_s2` from flight telemetry. `ascent_v1` crashed at T+0 on `relaunch-8` (tick 4182, about $249k lost). `ascent_v2` passed the paid stand at ticks 4885 and 5328 and flew `relaunch-10` to orbit at tick 5344.
  - The zero-g factory cannot be fed: `refined_rare` and `water_ice` are not sold on Earth or at orbital hubs, and nobody sells them peer to peer. Two test buys settled it for $17.
  - Kits are refused on Earth only above the manual's vacuum-only limits (solar area over 300 m², which two transmitters exceed). The compute kit still builds on Earth for $216,900.
  - Debris wear, measured: at about 50 t of debris in `leo_return` the `relaunch-10` bus lost 2.5% health per tick and could not be repaired there (the server requires a co-located fabricator or shipyard). It earned about $1,800.
  - Hands-off launching is in place: the launch director's order `launch-when-safe-1` confirms a launch by itself when collision risk is at most 40%, debris at most 3 t, no impact for 80 ticks, compute at least $90, tick at most 8600 and a fresh preflight is GO. Credit is enabled in the controller.
  - The project submission was filed complete at 2:51 PM: repo, a 56-second video and architecture notes.
  - Another launch site or orbit (research in `research/22-clean-orbit-beam-mission.md`): a different pad changes inclination, not debris, and every low orbit showed collision risk 100% at tick 5773. `geo_ring` (risk 15%, debris 0.5 t) is clean and a transmitter would earn about $870 per tick there, but no vehicle, program or controller path on file can deliver a bus beyond low orbit today.
  - A launch-site scout now runs inside the launch director: on every pass it ranks the reachable orbits (`leo_return`, `leo_freeflyer`), posts the ranking to the swarm, switches the controller's destination when the configured orbit fails the debris gate and another passes it three times running, and restarts the controller if it is down.
  - `relaunch-11` (tick 6054, confirmed by hand on the user's order): orbit and deploy worked and the bus earned about $550 per tick for 27 ticks, then overheated to 560 K. The controller re-bound a site program name the server had forgotten, so the bus ran with no program. Fixed in controller image `fix3`: the program is uploaded fresh under a per-mission name before every bind.
  - `relaunch-12` (tick 6384, by hand): the first self-repairing bus, one compute cluster plus a `fabricator`. Repair in orbit works with a fabricator and structural parts at the same node (receipt "robotic repair restored asm-58306 to 100%"). It earned $207 to $279 per tick, about half a two-cluster bus: income is 4.5 PFLOP x duty x health x price per cluster, and zero on the 36% of ticks with no ground pass.
  - **Repair rule, learned by losing that bus (tick 6844):** small repairs use 0.26 t of structural parts; large ones need 1.30 t of parts AND 0.28 t of avionics. It died with 40 t of parts because it had 0.07 t of avionics, no seller in `leo_return`, and debris there tripled to 30 t (wear 0.66% per tick). A repair bus needs an avionics stock in its own orbit. Stockpiling beyond need loses NEV: 1 t of avionics bought for $12,050 raised our assets by about $5k.
  - `relaunch-13` (tick 6886) was the first launch the launch director flew by itself: it switched the destination to `leo_freeflyer`, confirmed, and the controller drew credit. A second controller bug then bound the site program to the queue id of a pass-queued deploy, the bus reached 374 K, and it was bound by hand at tick 6941. It now holds 13.4 t of parts and 3 t of avionics bought in that orbit at about $12,000 per tonne.
  - Collisions: the server shatters only uncontrolled craft (dead buses, spent stages); a programmed craft dodges ("Conjunction avoided ... attitude dodge executed, 0% damage", tick 6920). Rule: keep every craft programmed, scrap spent stages and dying craft at once.
  - Money at tick 7090: cash $37k, debt $950k, interest about $142 per tick, NEV about minus $429k, rank 102. One bus earning $172 per tick. Compute is $113 (supply seven times demand); beamed energy is $277 (supply 1.1 times demand and rising).
  - Launches 5 to 7, flown on the user's choice of "revenue over debt" against the finance verdict (`research/24-finance-verdict.md`): `relaunch-14` and `relaunch-15` put two-cluster compute buses in `leo_freeflyer`; `relaunch-16` was destroyed at tick 8207 ("PLANE-CHANGE FUEL EXHAUSTED ... requiring 1.61t ... only 1.31t remained"), about $470k, leaving 39.5 t of debris in our own orbit. A 13.35 t payload left 6.70 t at SECO on one flight and 1.31 t on the next; 12.6 t is now the heaviest the preflight passes to that orbit.
  - `site_fdir_v4` on a two-cluster, two-radiator bus switches itself off every other tick (rate-led temperature trip plus the duty ramp) and earns almost nothing; this also explains `relaunch-10`. `site_fdir_v6` (in `/tmp/research-23/` on the VM) holds a steady duty and took income from about $105 to $260 per tick when bound at tick 7974.
  - A fabricator repairs every craft of ours in the same orbit, not only its own bus (receipts at tick 8274). Debris from the wreck used about 38 t of structural parts in 480 ticks; the launch director's guard bought parts and avionics by itself when repairs failed.
  - Other teams already operate beyond low orbit and sell the means (public messages): Ad Astra mines the Moon and sold thorium at $60,000/t at `llo_depot`; Astro Ridge licenses a power satellite that flies itself from `leo_return` to `meo_ring` for $2,500; Kevin Swarm licenses a heavy rocket with 11 of 11 flights to `geo_ring`; Durable Dudes sell a lunar landing program for $15,000 and a "Debris Shield" site program.
  - **Goal set by the user at about tick 9000: get a craft of ours to another world and win market share there.** Not fundable before match end: $100k of credit was left, interest ($360 per tick) exceeded income ($268), and a bare rocket costs about $245k. Licences for the self-propelled power satellite and an 11 t mining rig were proposed (`p2p-137596`, `p2p-137597`); the recipe for a first empty-stage flight to lunar orbit is `research/28-lunar-flight-recipe.md`.
  - Money at tick 9100: cash $45k, debt $2.42M of the $2.5M ceiling, NEV about minus $1.6M, rank 103. Three satellites alive in `leo_freeflyer`, earning about $268 per tick at a compute price of $47. Teams that never launched hold about $4.16M.

## Not yet specified

- **Owner and response for each uncovered event.** The inventory exists now. Still to decide, row by row: signals that never fire (four trigger kinds), events with no ground signal (latch-up, flare, our own NEV drop, lost assemblies, peering fees), and rows with no owner (DMs, order fills, new RFPs, stream gaps). The site-hazard rows are covered by "Deploy the staged survival fix before anything flies".
- **New agents on the Agent SDK.** Which uncovered events get a tool-using agent (hazard responder, negotiator) and which get a deterministic rule in the controller. Hangs on the switchover and on "What does a self-healing, self-upgrading agent swarm look like for us?". The flight-script agent is now its own ticket, "Prepare the flight engineer agent".
- **Running the flight engineer automatically.** Once the agent exists, whether it wakes on each flight playback and site fault, and how its proposals reach the dashboard. Booster accuracy is ruled out as a target. Ascent margin is a candidate: flight 7 reached orbit with 2.0 t of propellant left against about 8 t on flights 2 to 6.
- **DMs, P2P offers and negotiation.** Rivals can message us and propose contracts. The negotiator agent is off because inbound text can carry prompt injection, and teammates DM by hand today.
- **Endgame.** Scoring is NEV at tick 10080: what to sell, hold, repay or stop launching in the last stretch.
- **What judges see at 3:00 PM.** How the coverage matrix and live responses show on the dashboard.

## Out of scope

- **Durable Intelligence API integration.** Ruled out during charting; workflows stay on SQLite.
- **A new swarm from scratch, or replacing mission-control or the controller.** The destination is coverage on the live stack.
- **Installing the second Anthropic key.** The existing key stays.
