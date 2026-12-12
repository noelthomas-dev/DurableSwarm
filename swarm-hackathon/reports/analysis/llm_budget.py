"""$500 Anthropic credit plan for match day.
Prices: Anthropic first-party list prices per 1M tokens (claude-api skill table cached 2026-11-03;
cache-read rates for Opus/Sonnet 5.5 corroborated on platform.claude.com/docs/en/about-claude/pricing).
Cache read = 5% of input on Opus/Sonnet 5.5 (doc); Haiku 5.5 cache read ASSUMED 10% of input.
Cache write ASSUMED 1.25x input (5-minute TTL).
Token counts per call are ESTIMATES.
"""
PRICE = {  # in, out, cache_read, cache_write  ($ per 1M)
    "haiku-5-5":  (0.10, 0.50, 0.01, 0.125),
    "sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "opus-5-5":   (4.00, 20.00, 0.20, 5.00),
    "fable-5-2":  (8.00, 40.00, 0.20, 10.00),
}
def cost(model, fresh_in, cached_in, out, write=0):
    p = PRICE[model]
    return (fresh_in * p[0] + cached_in * p[2] + out * p[1] + write * p[3]) / 1e6

# role, model, calls per real hour, fresh input, cached input (static system+schema), output incl. thinking
ROSTER = [
    ("market_analyst",        "haiku-5-5",  60, 6_000, 4_000, 1_200),
    ("contracts_scout",       "haiku-5-5",  40, 5_000, 4_000, 1_200),
    ("flight_ops_watcher",    "haiku-5-5",  30, 8_000, 4_000, 1_000),
    ("competitor_intel",      "haiku-5-5",  20, 10_000, 4_000, 1_500),
    ("survey_analyst",        "sonnet-5-5",  6, 20_000, 5_000, 3_000),
    ("transfer_window_scout", "haiku-5-5",  12, 4_000, 4_000, 800),
    ("negotiator_comms",      "sonnet-5-5", 10, 8_000, 5_000, 2_500),
    ("crash_diagnostician",   "sonnet-5-5",  4, 40_000, 6_000, 8_000),
    ("coordinator",           "opus-5-5",   15, 30_000, 10_000, 8_000),
]
HOURS_OPERATE = 4.0   # operate phase overlaps build; tools-down at 3 PM but swarm runs to ~5 PM

total = 0.0
print(f"{'role':24s}{'model':12s}{'calls/h':>8s}{'$/call':>9s}{'$/hour':>9s}{'$ total':>9s}")
for role, m, cph, fin, cin, out in ROSTER:
    c = cost(m, fin, cin, out)
    tot = c * cph * HOURS_OPERATE
    total += tot
    print(f"{role:24s}{m:12s}{cph:8d}{c:9.4f}{c*cph:9.2f}{tot:9.2f}")
print(f"{'runtime agents total':53s}{total:9.2f}")

# Claude Code build phase (largest line item). ASSUMED per active developer-hour on Opus 5.5:
# 0.6M fresh input, 6M cache reads, 0.12M output, 0.5M cache writes.
cc_hour = cost("opus-5-5", 600_000, 6_000_000, 120_000, write=500_000)
for devs, hours in ((2, 4.5), (3, 4.5), (4, 4.5)):
    print(f"Claude Code on Opus 5.5: {devs} devs x {hours} h x ${cc_hour:.2f}/dev-h = ${devs*hours*cc_hour:,.0f}")
cc_fable = cost("fable-5-2", 600_000, 6_000_000, 120_000, write=500_000)
print(f"(same usage on Fable 5.2 = ${cc_fable:.2f}/dev-h)")

cc_heavy = cost("opus-5-5", 1_500_000, 15_000_000, 300_000, write=1_200_000)
print(f"HEAVY Claude Code (2.5x tokens): ${cc_heavy:.2f}/dev-h -> 4 devs x 4.5 h = ${4*4.5*cc_heavy:,.0f}  <- the real budget risk")
plan = {"Claude Code build cap (4 devs, between normal and heavy)": 4 * 4.5 * (cc_hour + cc_heavy) / 2,
        "runtime monitor agents + coordinator (x2 safety)": 2 * total,
        "crash/what-if deep dives (Opus, 20 x ~$0.75)": 15.0}
spent = sum(plan.values())
print("\nBudget plan:")
for k, v in plan.items():
    print(f"  {k:55s} ${v:7.0f}")
print(f"  {'subtotal':55s} ${spent:7.0f}")
print(f"  {'reserve (hard stop for new spend when reached)':55s} ${500-spent:7.0f}  ({(500-spent)/500*100:.0f}% margin)")
