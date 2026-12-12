# 04 — Unknowns: what the practice server invented, and how to measure the real value

Our practice server (MOCK) had to invent everything the public docs leave out. Every number below is a guess until measured on the real server. Measure in the first 10 minutes, write the result in the team channel, and switch rules on what we see.

| # | Unknown | MOCK value | Measure (free) | When | If different |
|---|---|---|---|---|---|
| U1 | Module masses, costs, power (compute_cluster, solar_array, radiator, frame_orbital, …) | compute_cluster $3.5M, 6 t | triage §4 (`bin/dr 'sed -n "/4. MODULES/,/5. BUS/p" .local/triage.txt'`) | T+1 | triage already decides the bus from the real values; just report them |
| U2 | Lifter-20 price (`cargo_capacity_t: 20` on starter stages) | $1,588,059 (= starter) | timeline `relaunch lifter lifter20 = …$<price>` | ~T+8 | > 1.2 × starter → the controller falls back to the starter and the flight-1 bus (automatic) |
| U3 | RFP kinds, fields, delivery rule | `orbital_delivery` (NOT in the docs; `commodity_delivery` is, as a consortium leg kind), cargo stays aboard | `GET /v1/rfps` at T+10 (skill `rfp-desk`); first award + settlement | T+10, first award | bidder off; it handles `orbital_delivery` only; anything else is a code task (Claude Code) |
| U4 | Compute revenue gating by dish pass | ~80% of nominal | `rev_per_tick` (check.sh) vs triage's estimate per bus | T+7 | < 50% → second pad + dish discussion at T+60 |
| U5 | Spot AMM: shared across teams? decaying? | shared, non-decaying | fuel `lox_ask/lch4_ask/lh2_ask` at T+4, T+6, T+10 | T+4..10 | R5 |
| U6 | Match length; what happens after it | 10,080 ticks | `/v1/health` (`default_match_ticks`, `tick`) | T+0 (t0 prints it) | the controller reads it; if absent set `[relaunch] match_end_tick` (R10) |
| U7 | Recovered-booster discount on a different blueprint (Lifter-20 is a new blueprint id) | −62% applies | the first rebuild's receipt (MOCK: "Built … for $889,706 (recovered booster -62% S1)" vs $1,588,059 list) | first rebuild | The controller costs a lifter at the observed discounted price while a recovered booster of that blueprint is in stock (0.69 × list until one is seen); a full-price rebuild with a booster in stock switches it back to list price and logs a `warn` (U7). Lifter-20 still wins. |
| U8 | NEV appraisal basis for active infrastructure (1.10× of build cost?) | build cost | `whoami.net_economic_value` and `physical_off_earth_assets_value` just before and after bus 1 deploys | T+5..7 | if a bus adds ≈ 1.10 × its cost to NEV at once, buying buses is NEV-positive before any revenue: tell the Captain; with a yes set `[relaunch] appraisal_uplift = 0.10` (the measured uplift) and remerge — the payback rule then credits it |
| U9 | whoami fields (`credit_debt`, `reached_orbit` are not in the documented whoami); catalog `blueprints` (not a documented key) | present | check.sh shows `null`; triage prints WARN "no starter blueprint" | T+1 | the controller reads debt from `telemetry_pulse`, judges orbit from the flight, and falls back to the quickstart starter numbers |
| U10 | Site password gate (`site_password_enabled`) | off | `GET /v1/gate/status` (t0's bootstrap checks it) | T+0 | everything we call sends the team token; registration adds `?gate=<SPACERACE_GATE_PASSWORD or passcode>` |
| U11 | Real rival speed | — | `/v1/leaderboard`: how many teams have `reached_orbit` at T+5, T+10, T+20; their asset counts | T+5..30 | feeds the compute-crowding estimate (skill `market-pivot`) |

## How to report

One message at T+10, one line per unknown: `U1 compute_cluster $X, Y t, Z kWe (MOCK $3.5M, 6 t)`. Mark anything you could not measure as "not measured" with the reason.
