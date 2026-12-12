"""NEV accounting quirks and Venture Credit math (docs_physics s6, docs_actions 4.6).

NEV = cash + escrow + 1.10 x active off-Earth infra (0.05x wrecks) + fleets/kits/recovered boosters/
      secondary Earth pads + conservative hub stockpiles - credit debt.
ASSUMED: infra/kits are appraised at build cost (the doc does not say what the 1.00 base is).
ASSUMED: interest accrues on outstanding principal each tick; we show simple and compounding.
"""
import math
from assumptions import *

print("== Credit cost: draw D at tick t0, hold H ticks ==")
for D in (1_000_000, 2_500_000):
    for H in (60, 600, 1800, 3600, 7200, 14400):
        simple = D * (CREDIT_ORIGINATION + CREDIT_INTEREST_PER_TICK * H)
        comp = D * CREDIT_ORIGINATION + D * ((1 + CREDIT_INTEREST_PER_TICK) ** H - 1)
        print(f"  D=${D/1e6:3.1f}M hold {H:6d} ticks ({H/60:5.0f} real-min): simple ${simple:>11,.0f}  compounding ${comp:>12,.0f}")
    print()
print(f"  per-tick hurdle rate: {CREDIT_INTEREST_PER_TICK*100:.3f}%/tick = {CREDIT_INTEREST_PER_TICK*60*100:.2f}%/real-min"
      f" = {CREDIT_INTEREST_PER_TICK*3600*100:.0f}%/real-hour (simple)")

print("\n== What credit can pay for: break-even holding time against a compute cluster ==")
rev = 1_658.0  # $/tick, crowded case from econ_macro (20 rival clusters)
for D in (1_000_000, 2_500_000):
    interest = D * CREDIT_INTEREST_PER_TICK
    print(f"  D=${D/1e6:.1f}M interest ${interest:,.0f}/tick vs one crowded cluster ${rev:,.0f}/tick ->"
          f" {'cluster covers interest' if rev > interest else 'cluster does NOT cover interest'}")

print("\n== 1.10x appraisal of active off-Earth infrastructure ==")
for X in (500_000, 1_000_000, 2_000_000):
    for F in (150_000, 284_115, 500_000):
        d_nev = (NEV_ACTIVE_OFF_EARTH_MULT - 1.0) * X - F
        print(f"  build ${X/1e6:3.1f}M of kit, launch fuel ${F/1e3:5.0f}k -> NEV change from appraisal alone ${d_nev/1e3:+8.0f}k")
print("  rule of thumb: the +10% uplift alone repays launch fuel only if kit value > 10x fuel bill;")
print("  the uplift is a bonus on revenue assets, not a reason to launch on its own.")

print("\n== Late-match leverage play (only if appraisal is at cost; verify with whoami before/after) ==")
for H in (120, 300, 600):
    D = CREDIT_POST_ORBIT
    cost = D * (CREDIT_ORIGINATION + CREDIT_INTEREST_PER_TICK * H)
    gain = D * (NEV_ACTIVE_OFF_EARTH_MULT - 1.0)
    print(f"  draw $2.5M {H} ticks before scoring, convert to active orbital infra: +${gain/1e3:.0f}k appraisal"
          f" - ${cost/1e3:.0f}k credit cost = ${ (gain-cost)/1e3:+.0f}k (before launch fuel)")

print("\n== NEV leak checklist (cash that leaves NEV permanently) ==")
leaks = [
    ("propellant burned", "per launch, see econ_launch"),
    ("buying at ask 1.07x + AMM impact, then holding as stockpile", "stockpile is 'conservative' -> at most mid, likely less: ~7-15% instant loss"),
    ("HITL stand runs", f"${HITL_FLIGHT:,.0f} flight / ${HITL_AUTONOMY:,.0f} autonomy each"),
    ("DSN overage pulls", f"${DSN_FULL_OVERAGE[0]:,.0f}-{DSN_FULL_OVERAGE[1]:,.0f} per extra full snapshot"),
    ("credit origination + interest", "2% + 0.015%/tick"),
    ("RUD / wreck", "active 1.10x -> wreck 0.05x: a 95% write-down; insurance +8% premium returns 45%"),
    ("selling non-export goods to Earth", "0.50x scrap haircut"),
    ("P2P clearing fee", "0.5% per fill"),
]
for a, b in leaks:
    print(f"  - {a}: {b}")

print("\n== Insurance break-even ==")
p_break = INSURANCE_PREMIUM / INSURANCE_PAYOUT
print(f"  premium 8% of build vs payout 45% on RUD -> worth it if P(RUD) > {p_break*100:.1f}% (risk-neutral)")
