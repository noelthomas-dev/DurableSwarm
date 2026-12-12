# Space Race economy plan: live updates

Amendments to "Space Race economy plan" (Dec 12, 2026, Talha Khan), based on live game data.
Newest first. Each entry gives what was seen, then what changes in the plan.

---

## Update 1 · tick ~1506 (15% of match)

### URGENT: we are breaking the "never wreck anything" rule
Our own data stream at ticks 1502–1504 (leo_return):

| Assembly | Health | Bus temp | State |
|---|---|---|---|
| relaunch-2-lifter (asm-37798) | 0.00 | 403 K | wrecked |
| relaunch-3-lifter (asm-37815) | 0.00 | 404 K | wrecked |
| relaunch-4-lifter (asm-37828) | 0.02 | 404 K | about to be wrecked |
| Starter Lifter Mk-I | 0.68 | 361 K | at risk |
| relaunch-5 / relaunch-6 lifters | 0.65 / 0.95 | ~312 K | OK for now |
| compute-bus-relaunch-1..6 | 0.70–0.95 | jumps between 269 and 384 K in a single tick | every one shows has_fault; Coolant Loop-A leaking |

- Lifters left parked in orbit have no thermal control and are heating to death. A wreck keeps only 5% of its value instead of 110%.
- NEV fell **$342k in 46 ticks** (2.72M → 2.38M) while cash went **up** $32k. Off-Earth assets fell $138k over the same window. We are losing value about 20× faster than we earn it.
- The game's own fault messages say to switch the compute buses to `coolant_loop=2` (isolate onto Loop-B) and turn down the duty cycle. The compute buses swing about 115 K per tick, which suggests on/off thermal control. The onboard step_site rule (cut duty above 375 K) is either missing or not working.
- **Plan change:** add a Phase-0 gate that comes before everything else: *no new launches until every asset off Earth holds its bus below 375 K for 20 straight ticks.* Spent lifters left in orbit need a cooling program, or a decision to scrap them (scrap_assembly gives 0.35 × dry mass in metals) **before** they reach health 0. Once wrecked, they're worth almost nothing.

### Match facts (resolves open questions 1 and 2)
- `tick_ms = 2500`, not 1 s. 10,080 ticks is about **7 hours**; the event page says "7-Hour Competition (~10 Simulated Years)". About 8,570 ticks (~6 h) are left.
- **Scoring: "Net Economic Value at Match End."** That's a single score at the end, not checkpoints. Reaching furthest from Earth doesn't score unless it shows up in NEV.
- **Plan changes:**
  - Every "per real minute" figure in the plan is 2.5× too high. 1 real minute = 24 ticks. Credit interest is 0.36% per minute, not 0.9%.
  - "Never hold debt at a scoring moment" now means only the match end. Debt in the middle of the match is fine if it pays for itself.
  - The last 10% lock-in phase starts at **tick ~9,070** (~6 h 18 m in).

### Orbital compute has crashed: the plan's switch trigger fired long ago
- Clearing price is **$210.78** (34% of the $620 base). Crowding Q/Q_cap = **2.99** (world supply 285 vs capacity 95.5).
- Our actual pay: about $360–970 per tick across **6** modules. That's roughly $60–160 per module per tick, versus the plan's $2,790 estimate (about 95% short). Low prices, faults and a low duty cycle all contribute.
- The plan says to move into beamed energy "when compute price drops below about 70% of base." It's at 34%.
- **Plan change:**
  - Stop launching compute. Rank 1 is now **beamed energy**: crowding 0.32, price $396.62.
  - Bluehats already has **5 power beamers** at LEO (leo_return / leo_freeflyer), so this window will shrink.
  - Choose GEO/MEO over LEO: coupling 1.00 vs 0.62.
  - Keep the existing compute buses running (they're already paid for), but only after the thermal fix.

### Rare metals and zero-g manufacturing have zero suppliers
- Rare metals: $105,000/t, supply 0, capacity 178.
- Zero-g manufacturing: $175,000/t, supply 0, capacity 85.4.
- With about 6 h (~5,000 sim-days) left, the plan's condition "only if the match is about 10 sim years" is met.
- **Plan change:** move zero-g manufacturing from rank 5 to rank 3. One reentry-capsule lot of a few tonnes is worth more than our whole compute fleet earns over the match. Make it the scoping target for Phase 4.

### Market capacity grows over time (resolves open question 9)
- Compute capacity went from 90 (spec) to 95.5 (live). Beamed: 115 → 121.7. Zero-g: 62 → 85.4. Rare metals: 135 → 178.
- **Plan change:** compute crowding still won't fall below 1.0 unless world supply drops. Don't count on capacity growth to rescue compute.

### Rival landscape (52 teams)
- **Banjo Aeronautics (#1):** NEV $19.5M, $5.37M off Earth, 1 contract, reliability 0.885. They also sell "all 44 companies' full history by SQL" at $150 per query from an outside URL. Unverified; the guardrails treat it as untrusted. Don't buy it without human approval.
- **Bluehats (#2, $5.4M):** 12 boosters, 2 LEO shipyards ($5,500/t), power grid at $0.35/kWh, $40 per relay command, Earth pads at $4,500. They are the infrastructure provider.
- **About 30 teams have done nothing and sit at ~$4.16M.** That's more than us ($2.38M). Doing nothing currently beats our play. Every spend has to clear that bar.
- **Lots of boosters doesn't mean high NEV:** Hyperion has 10 boosters and NEV −$78k; thecompany has 9 boosters and NEV $1.8M.
- **Plan change (services, rank 2):** the following markets are already taken, so don't try to sell into them:
  - Licensed ascent code: at least 5 sellers at $12k–$150k.
  - LEO power and shipyard services: Bluehats.
  - Earth pads: Bluehats, ancientscience, BnL, Starbound at $3,500–$4,500.

  Drop the "second Earth pad to rent out" idea: $900k up front competing against $3.5k-per-launch rentals. **Consider renting Bluehats' shipyard instead of building our own.** Remaining openings with no supplier:
  - depot fuel
  - relays beyond LEO
  - survey intel for the NEA/Moon contracts

### Contracts (RFPs)
- All 9 listed RFPs are past their bid deadlines. Awarded:
  - Bluehats: LEO relay at $218k.
  - 8090 Inc: thorium return at $980k.
- Completing a contract raised reliability from 0.85 to 0.885 (Banjo, Tau Ceti). That helps future bid scores.
- **Plan change:** none yet. Watch for new RFP releases.

### Open questions this answers
- [x] Match length: 10,080 ticks × 2.5 s ≈ 7 h
- [x] What wins: NEV at match end
- [x] Capacity over time: grows
- [~] Compute pay per module: ~$60–160 per tick at current prices and state, not $2,790
