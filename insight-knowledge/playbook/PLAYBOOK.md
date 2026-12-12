# Space Race: match-day playbook (v2.8)

Prepared overnight Fri 2026-12-11 → Sat 2026-12-12. Sources: the public game docs, our practice server, eight Haiku "rival team" simulations, a 3,000-run Monte Carlo, a 50-spaceport flight sweep, five timed rehearsals, live tests of agent-ops on the Anthropic API, and a five-seat Haiku red team of draft v1.

**T+0 = the moment the match URL and passcode appear in Discord (planned 10:30).** One tick = one real second = 8.64 simulated hours.

Tags: **DOC** = public game docs. **MOCK** = our practice server, whose prices, module stats and RFP rules are invented. **SIM** = simulation. **TESTED** = ran it tonight.

---

## 1. The plan in seven lines

**Base assumption: rivals are as prepared as we are.** Being first buys seconds, not an hour. Our edges are the ones a strong team can still get wrong: a payload on the free rocket, zero failed or stalled flights, stopping when compute is crowded, and a second revenue engine (RFP deliveries) that does not depend on the compute price.

1. **Flight 1 carries a revenue payload.** The starter rocket is free, so flying it empty wastes it. At T+1 the triage tool reads the real catalog and picks the compute bus that fits 13.5 t and our cash plus the $1M pre-orbit credit. The controller builds the bus as a packed kit after fueling and launches it with the rocket.
2. **Earning by ~T+1.** TESTED: registration → bus deployed and earning in 22–49 s at 1x. Expect strong rivals in orbit within minutes too, so compute crowds early; the payoff of more buses depends on how fast (§2).
3. **Relaunch buses as fast as cash allows.** Cash is the bottleneck, not the pad. The controller relaunches automatically (`relaunch.mode = "afford"`, capped at 6 until checkpoint 2). Relaunches fly **Lifter-20**: the starter's stages with a 20 t cargo limit, carrying a full-power bus.
4. **Win the early RFPs nobody else can fly, but buses come first.** A deterministic bidder in the controller bids late on LEO/SSO delivery RFPs. It flies each delivery itself, only bids after our own first orbit, and stays out while the next bus is affordable within 10 minutes. TESTED (MOCK): it won a 4.8 t LEO delivery at $2.33M with 0 rival bids, then delivered it.
5. **Code executes, agents observe, humans hold the big levers.** The controller owns launches, fuel, credit, kits, weather holds and RFP bids. Haiku monitors write findings; a Sonnet coordinator writes a memo. Humans make the flight-1 go/no-go, raise the relaunch cap, clear a failed flight, and approve anything an agent proposes.
6. **Sell to the weak, not the strong.** Prepared rivals have their own flight code, so withholding licenses gains little; weaker teams (still on the ground at T+60) will pay for a working ascent license or a rideshare. Price above our crowding cost: about 3% of our compute revenue per extra rival bus.
7. **Measure the eight unknowns in the first 10 minutes** (§8) and switch branches on what we see, not on what the practice server did. Three branches come out of triage at T+2: **A** bus on flight 1 (expected), **B** flight 1 empty and a Lifter-20 bus once affordable, **C** compute out of reach (in 148 of 300 randomized catalogs): RFP deliveries first, re-triage after each award.

---

## 2. Why (evidence)

| Question | Answer | Source |
|---|---|---|
| Match length | `default_match_ticks` 10,080 × 1 s = **2 h 48 min**: ends ~13:18 if it starts at 10:30. Judging is 15:00. Read `/v1/health` at T+0. | DOC physics §1 |
| When do rivals fly? | Prepared-rival personas (SIM, the base case): first launch at minute 6–11, 4 launches in the first hour, a 40 t custom rocket by minute 25, compute expected at 55% of base by T+30. An earlier persona round that role-played weak teams (first launch T+84–110) is NOT used for planning. | SIM: 3 prepared Haiku personas |
| Kit on flight 1 vs empty | Kit on flight 1 wins in 92% of 3,000 runs (MC v1); in the prepared-rival MC the flight-1 bus alone takes median NEV from $4M to $11.3M, the largest single gain. | SIM |
| Rival-speed scenarios (paired MC, median end NEV, start $4M) | **Prepared rivals (T+5–25, 75% do compute, RFP wins 30%) — the BASE CASE:** kit on flight 1 $11.3M; + cadence $12.3M; + Lifter-20 $13.9M; + always-on RFP bidder **$17.9M** (mean $26M); bus-first gate $17.0M. Rivals at T+10–40: $14–20M. Role-played rivals (T+84–115): $16.5M → $80M. In a strong field every lever is non-negative but the median gains are small; the upside (p90 $51–62M) comes from compute staying uncrowded longer than expected. | SIM `opening_mc2.py --prepared` |
| Our flight code at every pad | 50/50 pads × 32 runs each (0 and 13.5 t, 0 and 25 m/s shear): all orbit, every booster lands. | TESTED twin |
| Starter stack at 20 t | 108/108 orbit + booster at Cape, Baikonur, Kourou. Retrograde SSO (Kodiak) only 75/108 at 16–20 t → triage caps those buses at 15 t. | TESTED twin |
| Kit pipeline end to end | register → triage → qualify → fuel → credit → blueprint → kit → launch → deploy → bind step_site → earning, at 1x and 10x on 6 different pads. Full cycle on a practice world with a cheaper compute cluster: bus 1 → won RFP delivery flown → relaunch-1 on Lifter-20 with a 15 t full-power bus (stand run at 15 t passed) → next RFP. A cash collision found there (an RFP flight spent the relaunch's kit money and the Lifter-20 flew empty) is fixed: launches now spend cash one at a time and a relaunch never flies empty. | TESTED MOCK |
| The playbook's own commands | Docker dress rehearsal of §4–§5 verbatim on a fresh world: **T+0 → bus earning in 37 s** (Cape). A Haiku agent given only this playbook then ran it cold: register → first orbit DONE in 44 s, revenue rising at 49 s (Kourou). Both runs found command bugs, all fixed (HITL env override, jq escaping in a table, missing check commands). | TESTED |
| RFP fast path | LLM cards arrive 10–30 ticks late for 10–30 tick windows → deterministic bidder. It won and delivered rfp-0931 at 0.97 × ceiling. | TESTED |
| Agents on Anthropic | Haiku monitors: 2–6 s/call, ~$0.12/h. Sonnet coordinator: 14 s, $0.026/call (~$1.5/h). 0 API errors in ~200 calls. | TESTED real API |
| Droplet speed | 50-seed qualification sweep: 8.5 s on 2 vCPU. | TESTED |

---

## 3. Roles

| Role | Owns | Watches |
|---|---|---|
| **Captain** (primary approver) | registration, triage go/no-go, relaunch cap, clearing failed flights, RFP policy, checkpoints, judge walkthrough | mission-control Overview, controller timeline |
| **Flight** | triage, controller config, flight 1, Lifter-20, crash diagnosis, hand deploy | controller `/v1/status`, mission-control Flights |
| **Ground** | droplet, `.env`, builds, restarts, backups, ingestor health | mission-control Ingestor, `docker compose logs` |
| **Agents** | agent-ops, card triage, budget ledger, reading DMs/comms by hand | agent-ops board + ledger |

Anyone can approve; the Captain breaks ties. **Nobody ever sends `weather_override`.**

---

## 4. Before T+0 (9:30–10:30)

All on the droplet (`ssh swarm`, then `cd ~/swarm-hackathon`) unless marked.

| When | Who | Do | Check |
|---|---|---|---|
| 9:30 | Captain | Send teammates the hub instructions + the `swarm_droplet` key on a private channel; everyone runs `~/swarm-tunnel.sh` (or the doc's ssh line) and opens http://localhost:8400. | all four see the hub |
| 9:30 | all | Join Discord. Collect passcode, Anthropic key, Durable token, Azure voucher. | |
| 9:35 | Ground | **Code freeze check.** `sha256sum team-sample/controller/missions.py playbook/catalog_triage.py docker-compose.yml` matches the laptop copy (overnight changes synced). `free -h` (swap present), `df -h`. | hashes match |
| 9:36 | Ground | Pre-build all images (no start): `COMPOSE_PARALLEL_LIMIT=1 docker compose -f docker-compose.yml -f scripts/droplet/docker-compose.droplet.yml --profile team build mission-control agent-ops team-controller` | `docker images` shows fresh times |
| 9:40 | Flight | Dry-run triage on the still-running mock (if it is not running: `docker compose up -d server-impl`): `python3 playbook/catalog_triage.py --url http://localhost:8100 --out .local/triage-dry` | prints a verdict |
| 9:42 | Ground | Stop the mock for good: `docker compose stop server-impl && docker update --restart=no server-impl` | `docker ps` has no server-impl |
| 9:45 | Agents | In `.env` (never committed, never pasted in chat): `AGENT_OPS_PROVIDER=anthropic`, `ANTHROPIC_API_KEY=…`, `CONTROLLER_HTTP_TOKEN=$(openssl rand -hex 24)`, `COMPOSE_FILE=docker-compose.yml:scripts/droplet/docker-compose.droplet.yml`, `COMPOSE_PROFILES=team`, and **`CONTROLLER_HITL=` (empty: a 0 here silently cancels the stand run in the match config)**. One-call key check: `curl -s https://api.anthropic.com/v1/messages -H "x-api-key: $KEY" -H "anthropic-version: 2023-06-01" -H content-type:application/json -d '{"model":"claude-haiku-5-5","max_tokens":5,"messages":[{"role":"user","content":"ok"}]}'` | 200 |
| 9:50 | Captain | Read §1, §5, §7 and §8 aloud. Agree on the go/no-go rule (T+0:02) and the relaunch cap (6). | |
| 10:00 | all | Kickoff. Four terminals open: (1) droplet shell with `cd ~/swarm-hackathon`, (2) controller timeline, (3) mission-control, (4) agent-ops. Laptops on power, sleep off. | |

---

## 5. Minute by minute: T+0 → T+30

**Fastest path (v2.8): `playbook/t0.sh --url URL --passcode PASS --name TEAM` (or `matchkit/bin/t0 …` from a laptop) does rows 0:00–0:03 in one command (TESTED: 1.6 s to controller start). The Claude Code operator kit is `matchkit/` (MEGAPROMPT.md). The rows below are the manual equivalent.**

`T+ 0:07` = match minute 7 (h:mm); 1 tick = 1 s. Every shell starts with `cd ~/swarm-hackathon; set -a; . ./.env; set +a`. `URL` and `PASS` come from Discord. **Every `up` uses `--no-deps`** (otherwise compose restarts the mock).

| T+ | Who | Action | Command | Done when | If not |
|---|---|---|---|---|---|
| 0:00 | Captain | Register **once**, wiping practice volumes. | `scripts/bootstrap_team.sh --force --reset-team-volumes --url "$URL" --passcode "$PASS" --name "<team>"` then `set -a; . ./.env; set +a` | `.env` has `SPACERACE_API_TOKEN` and `SPACERACE_API_URL`; no "volumes hold data" warning | never re-register; if it errors, check `curl -s -H "Authorization: Bearer <printed token>" "$URL/v1/company/whoami"` |
| 0:00 | Ground | Read the clock. | `curl -s "$URL/v1/health"` | Captain says the end time out loud (ticks left × tick_ms) | |
| 0:01 | Ground | Start the ingestor. | `docker compose up -d --no-deps --no-build mission-control`, then `playbook/check.sh` | first line says `"ingestor":"streaming","seq_lag":0` | `docker compose logs -f mission-control` |
| 0:01 | Flight | Triage (its section 0 checks every field the controller sends against `/v1/schema`: `MISMATCH` → stop and fix with Claude Code before 0:03; if `modules items` are objects, set `[payload] modules_format = "objects"`). | `python3 playbook/catalog_triage.py --url "$URL" --token "$SPACERACE_API_TOKEN" --out .local/triage` | section 6 VERDICT printed; `.local/triage/payload.toml` written | paste the output into Claude Code if a field is missing |
| 0:02 | Captain | **Go/no-go on the flight-1 kit.** Read the triage line starting `>>>`: `GO: branch A` = go. `CAPTAIN CHECK` names the failed criterion (payback > 15 min, credit > $950k, or WARN lines): decide in 10 s, default NO-GO. | read the `>>>` line | said out loud | NO-GO (branch B): the triage already wrote `first_flight = false` (never set `enabled = false`: that kills every relaunch bus too). Verdict says `COMPUTE OUT OF REACH` (branch C): fly empty, RFP bidder at T+10, re-run triage after each award |
| 0:02 | Flight | Merge + validate the controller config. | `python3 playbook/merge_config.py team-sample/config/controller.toml .local/triage/payload.toml playbook/match_overrides.toml -o team-sample/config/match.toml` | prints launch/payload/relaunch/rfp/qualify with `relaunch enabled=True mode='afford'` | the tool exits non-zero on any bad key: fix, rerun |
| 0:03 | Flight | Start the controller on the match config. | `CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps --no-build team-controller` | `playbook/check.sh` shows `first-orbit: -> QUALIFIED` within seconds | `docker compose logs -f team-controller` |
| 0:03–0:04 | (controller) | 50-seed sweep (~9 s), one $2,000 stand run at the kit mass, fuel buy, credit draw (shortfall only), blueprint, packed kit, upload/bind ascent + booster. | automatic | SOFTWARE_READY | a payload step failing 3× drops the kit and the rocket flies empty (timeline `warn`) |
| 0:04 | Ground | **U5 fuel check.** `playbook/check.sh` now, at T+0:06 and at T+0:10: note `lox_ask/lch4_ask/lh2_ask` and `fuel batch: … cost` against the triage fuel bill. | | | ask or batch cost up > 20% without our buying: R5 |
| 0:04–0:06 | (controller) | Weather hold → launch in the corridor. Never overrides. | automatic | LAUNCHED | scrub with ETA > 30 ticks: wait (R2) |
| 0:05–0:07 | (controller) | ~9-tick ascent, booster landing, deploy kit, upload + bind `site_fdir_v1`, set_policy. | automatic | first-orbit DONE; `whoami.reached_orbit` true | timeline `HUMAN: deploy/bind by hand` → Flight sends `deploy_kit` / `bind_site_autonomy` via a plan |
| 0:07 | Captain | **Revenue check (U4).** `compute_rev` grows. | `playbook/check.sh` twice, 10 s apart | rising | R1 |
| 0:08 | Agents | Start agent-ops. | `docker compose up -d --no-deps --no-build agent-ops` | header pill `anthropic`; first findings within 2 min | |
| 0:08 | Flight | Lifter-20 receipt (the controller submits the design once after orbit). | timeline: `relaunch lifter lifter20 = bp-…: … $<price>` | price ≤ 1.2 × starter `build_cost_usd` (triage §3) | the controller falls back to the starter design + flight-1 bus on its own; confirm the `warn` line |
| 0:10 | Captain | **U3 RFP check, then the bidder.** Run the RFP command under this table. If LEO/SSO delivery RFPs exist: in `playbook/match_overrides.toml` set `[rfp] enabled = true` (keep `max_bidders = 0`, `max_open = 1`), re-merge (0:02 command), then **`CONTROLLER_CONFIG=config/match.toml docker compose up -d --no-deps --no-build --force-recreate team-controller`** (without `--force-recreate` compose sees no change and keeps the old config; TESTED). | see below | timeline shows `rfp bid …` | leave it off |
| 0:15 | Ground | Backup (consistent SQLite copies): `scripts/match_backup.sh` | | `.local/backups/*.db` | |
| 0:20 | Agents | Card pass: reject junk; edit `[policy] capabilities` if the fleet changed. | agent-ops | < 1 junk card in 5 | |
| 0:30 | Captain | **Checkpoint 1** (2 min): write down `rev_per_tick` (check.sh), next-bus ETA (controller `hold` lines show the cash gap), RFP awards, agent ledger. Nothing binding is decided here; act only on a tripwire. | `playbook/check.sh` | three numbers written in the team channel | |


RFP check (T+0:10):

```bash
curl -s -H "Authorization: Bearer $SPACERACE_API_TOKEN" "$SPACERACE_API_URL/v1/rfps" \
  | jq -c '.rfps[] | select(.status=="open") | {rfp_id,kind,node_id,quantity,ceiling_usd,bid_count,deadline:.bid_deadline_tick}' | head -20
```

---

## 6. T+30 → end

| When | What | Rule |
|---|---|---|
| 0:30–1:30 | **Cadence.** The controller flies the next bus as soon as cash + credit covers lifter + fuel + bus, and only while a new bus pays back its launch before the end at the measured revenue per bus (timeline `relaunch skipped: …` when crowded or late). | It stops on its own after a FAILED flight (R3) and 6 min before the end. Credit is repaid automatically in the last 6 min. |
| 0:30–1:30 | **RFPs.** After the first award settles as expected: `max_bidders = 2`, `max_open = 2` (R10). | Delivery flights carry the RFP tonnage as LOX cargo. |
| 0:45 | **Second pad + dish?** $650k + $250k MOCK, 12 ticks. | Build if > 20% of the last 300 ticks had `clearance != "clear"` at home, or if compute revenue shows pass gaps (U4). Put it ~180° of longitude from home. |
| 1:00 | **Checkpoint 2.** Flights clean → `relaunch.max_missions = 12` (R10). | Re-run triage: it prints the compute price and implied world supply. Keep flying compute buses while triage still shows a relaunch bus paying back before the end; we have no beamed-power designer, so a switch to power is a Claude Code task the Captain must ask for explicitly. |
| from 0:10 | **Watch the crowd.** Re-run triage every 20–30 min: compute price and implied world supply. | Expect strong rivals in compute from minute ~6 and prices near 55% of base by T+30 (SIM). The controller keeps flying only while a new bus pays back at the measured revenue per bus; when it stops, RFP flights take the cash. |
| 2:00 | **Checkpoint 3.** Licenses/rideshares now OK. | software_license ~$40k (rival WTP $15–50k, SIM); rideshare ≥ 1.3 × our flight cost. |
| end − 0:15 | **Pre-scoring.** A launch started now must earn back lifter + fuel in the minutes left (re-run triage: fuel payback ≤ minutes left − 4). | Controller: no new launches after end − 6 min, then repays credit. Humans: cancel stale orders, no risky flights. Debt is subtracted from NEV; wrecks score 0.05×. |
| after end | Keep the stack up for 15:00 judging and 16:30 finals. | Show: controller timeline + mission history (`/v1/missions/first-orbit`), agent-ops board and ledger, mission-control flights. |

---

## 7. Tripwires

| # | If | Then |
|---|---|---|
| R1 | `rev_per_tick` = 0 in check.sh while a bus is deployed | check.sh `bus …` line: `link` not `high_gain_pass` = pass gap, wait up to 60 ticks. `temp` outside 218–335 K = thermal: next bus gets one more radiator (`relaunch_modules` in match.toml, then R10). Otherwise ask Claude Code to read the bus's step_site and the server's telemetry. (MOCK reports `power=0.0` on an earning bus: do not trust power alone.) |
| R2 | Home pad scrub, `next_clear_eta_ticks` > 30 | Wait (the controller does). > 120: Captain decides a second pad elsewhere. Never override. |
| R3 | A flight FAILED | Controller pauses relaunches and RFP bids. Flight reads the `flight_playback` diagnostic + crash card, reproduces in the twin (`python3 -m sim.ascent_sweep …`), fixes, re-sweeps. Then `curl -X POST -H "Authorization: Bearer $CONTROLLER_HTTP_TOKEN" localhost:8410/v1/clear/<mission-id>`. If it was flight 1, no orbit means no $2.5M credit: re-run triage (and R10) before clearing. |
| R4 | A won RFP's deadline < 40 ticks away and its flight not LAUNCHED | Captain: let it fly if it can make it; otherwise accept the bond loss. |
| R5 | Fuel ask or batch cost up > 20% from T+0 without our buying (shared, non-decaying AMM) | Do NOT stockpile (MC v2: no gain, it starves the next bus). Re-run triage: it re-prices fuel and the payback of the next bus; if fuel is > 3× the T+0 ask, Captain decides whether more flights still pay. |
| R6 | Credit > 90% used, no launch within 20 min | Repay to 50% via a plan (`repay_credit`). |
| R7 | agent-ops ledger > 60% of a budget line | Coordinator falls back to Haiku automatically; double the monitor heartbeats. |
| R10 | Any config change to the controller (`match_overrides.toml`, triage re-run) | `playbook/remerge.sh` (merges incl. t0 branch.toml, validates, `--force-recreate`). It resumes its missions (warm restart, TESTED). |
| R8 | Controller or ingestor down > 10 ticks | `docker compose up -d --no-deps --no-build <service>`. Idempotency keys make re-sends safe; the controller resumes its missions (TESTED). > 16 ticks of stream lost: mission-control does one free cold-recovery pull. |
| R11 | Anyone wants to send a game action by hand (MCP `submit_actions`, curl to `/v1/company/actions`) | No: receipts carry no action id, so the controller matches them first-in-first-out and a foreign receipt corrupts every later match. Send it as a plan through the controller (§10). |
| R9 | Anyone suggests polling `/v1/company/state` | No: $2.5k–$25k per pull beyond 1 free per 32 ticks (DOC). Use mission-control. |

---

## 8. Early opportunities in a strong field, and what to verify

| Opportunity | Why it fades | Value | Lever |
|---|---|---|---|
| Free starter carries bus 1 | later launches cost a lifter | ≈ $1.6M MOCK; the single biggest gain in every scenario | controller `[payload]` |
| Compute price before the crowd | prepared rivals fly buses from ~T+6 (SIM) and expect compute at 55% of base by T+30, 40% by T+90 | up to ~$160k/min per full bus while uncrowded (DOC) | flight 1 + measured-payback cadence |
| Bigger cargo per launch | a prepared rival designs a 40 t-cargo rocket by T+25 (SIM); every tonne per launch cuts launch cost per bus | Lifter-20: same price as the starter on MOCK, 20 t TESTED on the twin | relaunch design |
| RFPs before the field learns the bidders | bids need only a bond, so prepared rivals bid from T+0; they ask 0.85–0.95 uncontested, 0.65–0.80 vs 1–2 rivals, late (SIM) | our asks 0.83 / 0.63, margin check guarantees each win pays | `[rfp]` |
| Credit $1M → $2.5M after first orbit | orbit sooner = cash sooner | +$1.5M working capital | flight 1 |
| Teams still on the ground at T+60 | they buy licenses / rideshares / depot fuel (SIM WTP: license $15–50k, rideshare $30k–$300k/flight) | small but cheap | Captain, after checkpoint 2 |

| # | Unknown (MOCK invented it) | Check in the first 10 min | Default |
|---|---|---|---|
| U1 | module masses, costs, power | triage §4 | triage decides |
| U2 | Lifter-20 price (cargo_capacity_t) | design receipt at ~T+8 | auto fallback > 1.2× |
| U3 | RFP kinds, fields, delivery rule (`orbital_delivery` is NOT in the docs; `commodity_delivery` is, as a consortium leg kind) | `GET /v1/rfps` at T+10; first award + settlement. For commodity deliveries: does cargo from a surface launch land in the node's inventory? (MOCK: no, it stays aboard) | bidder off; then `max_bidders 0`, `max_open 1`; bidder handles `orbital_delivery` only |
| U4 | compute revenue gating by dish pass | revenue per tick vs triage estimate (MOCK: 80%) | second-dish decision at 0:45 |
| U5 | spot AMM shared / decaying | fuel ask at T+4, T+6, T+10 | R5 |
| U6 | match length, what happens after it | `/v1/health` | plan for ticks left × tick_ms |
| U7 | recovered-booster discount on a different blueprint | relaunch-1 build receipt (`-62% S1`?) | Lifter-20 still wins (~$6M of extra revenue vs ~$0.6M discount, MOCK) |
| U9 | whoami fields (docs list no `credit_debt`, `reached_orbit`); catalog `blueprints` (not in the documented keys) | check.sh shows `null`; triage WARN "no starter blueprint" | the controller reads debt from telemetry_pulse and judges orbit from the flight; it falls back to the quickstart's starter numbers |
| U8 | NEV appraisal of fleet/pads/stock | `whoami.net_economic_value` before/after one purchase | manage on cash flow |

---

## 9. Dashboard and swarm architecture

```
 match server ──WS + free GETs──► mission-control (ingestor → SQLite; UI :8201)
      ▲                                  │ /api/sql + triggers
      │                                  ▼
      │                        agent-ops (Haiku monitors → findings; Sonnet coordinator → memo + draft plans; UI :8301)
      │                                  │ human clicks "approve"
      │                                  ▼
      └──── POST /v1/company/actions ◄── team-controller (1 s loop, no LLM; :8410)
                                          missions · relaunch cadence · credit · RFP bids · weather · endgame repay
```

| Layer | Decides | Speed | Model / cost |
|---|---|---|---|
| Controller (deterministic) | everything that must happen within ticks | every tick | none |
| Monitors (market, contracts, flight, competitor) | findings only: crowding, fuel ask, RFP inventory, anomalies, rivals | 2–6 s | Haiku 5.5, ~$0.12/h |
| Crash diagnostician | root cause on a failed flight | on failure | Sonnet 5.5 (Opus on a 2nd failure) |
| Coordinator | ranks cards, 5-line memo, drafts plans for humans | 14 s, every 300 ticks or urgent card | Sonnet 5.5 (~$1.5/h), Haiku fallback |
| Humans | go/no-go, caps, clears, approvals | minutes | |
| Claude Code (Opus 5.5) | code fixes against the real API | as needed | the bulk of the $500 |

Off for the match: survey analyst, negotiator (prompt-injection surface; humans read DMs), transfer-window scout. Rival text reaches agents only as `*_untrusted` fields. Budget lines: runtime $20, coordinator $10, deep dive $10, Claude Code $360, reserve $100.

Access: everything binds 127.0.0.1 on the droplet. Teammates use `~/swarm-tunnel.sh` (8400 hub, 8201 mission-control, 8301 agent-ops, 8410 controller).

---

## 10. Reference

```bash
# controller
curl -s localhost:8410/v1/status | jq '.missions'
curl -s localhost:8410/v1/timeline | jq -r '.timeline[-25:][] | "\(.tick) \(.kind) \(.msg)"'
curl -s -X POST -H "Authorization: Bearer $CONTROLLER_HTTP_TOKEN" localhost:8410/v1/clear/<mission-id>
# plan (any action, human-approved), e.g. repay credit
curl -s -X POST -H "Authorization: Bearer $CONTROLLER_HTTP_TOKEN" -H content-type:application/json localhost:8410/v1/plans -d \
 '{"plan_id":"repay-1","mission_id":"finance","approval":{"required":true,"approved_by":"captain"},
   "steps":[{"step_name":"repay","target_tick":null,"preconditions":[],"actions":[{"kind":"repay_credit","amount":500000}],
             "confirm":{"packet":"action_receipt","ok":true}}]}'
# rehearse the opening on a fresh practice world (never the real server)
playbook/rehearse.sh http://127.0.0.1:18931 /tmp/rehearsal-X 18935
```
