"""Cost to first orbit and per-launch economics for the Starter Lifter Mk-I.

Spot pricing rule (docs_physics s6): buy at mid * 1.07 * AMM impact * regional mult.
"Continuous path-independent exponential AMM impact" -> we model the marginal multiplier
as exp(k*q) for cumulative q bought, so the average multiplier for a block of Q tonnes is
(exp(kQ)-1)/(kQ). Path-independent means splitting a block within one curve state does not help.
"""
import math
from assumptions import *

def avg_impact(k, q):
    return 1.0 if q == 0 else (math.exp(k * q) - 1) / (k * q)

def fuel_cost(prices, regional=1.0):
    total, rows = 0.0, []
    for c, q in STARTER_ORDER.items():
        m = SPOT_ASK_MULT * avg_impact(AMM_K_CHEM, q) * regional
        cost = prices[c] * q * m
        rows.append((c, q, prices[c], m, cost))
        total += cost
    return total, rows

print("== AMM impact on chemical propellant (k=0.00026/t) ==")
for q in (16, 91, 415, 500, 1000, 2000):
    print(f"  buy {q:5d} t : avg mult {avg_impact(AMM_K_CHEM, q):.4f}  marginal mult {math.exp(AMM_K_CHEM*q):.4f}")
print("== AMM impact on xenon/metals/parts (k=0.0052/t) ==")
for q in (5, 20, 50, 100, 200):
    print(f"  buy {q:5d} t : avg mult {avg_impact(AMM_K_HARD, q):.4f}  marginal mult {math.exp(AMM_K_HARD*q):.4f}")

print("\n== Starter Lifter full fuel load (415 t LOX, 91 t LCH4, 16 t LH2) ==")
for case, prices in SPOT_MID_ASSUMED.items():
    for reg in REGIONAL_PROP_MULT_ASSUMED:
        tot, rows = fuel_cost(prices, reg)
        print(f"  prices={case:4s} regional={reg:.2f}  fuel=${tot:,.0f}  ({tot/START_CASH*100:.1f}% of start cash)")
tot_base, rows = fuel_cost(SPOT_MID_ASSUMED["base"], 1.0)
print("  base breakdown:")
for c, q, p, m, cost in rows:
    print(f"    {c:5s} {q:6.1f} t x ${p:,.0f} x {m:.4f} = ${cost:,.0f}")

print("\n== Cost to first orbit (base case) ==")
hitl_runs = 4
first_orbit = tot_base + hitl_runs * HITL_FLIGHT
print(f"  fuel ${tot_base:,.0f} + {hitl_runs} HITL runs ${hitl_runs*HITL_FLIGHT:,.0f} = ${first_orbit:,.0f}")
print(f"  unlocks credit ceiling ${CREDIT_BASE:,.0f} -> ${CREDIT_POST_ORBIT:,.0f} (+${CREDIT_POST_ORBIT-CREDIT_BASE:,.0f} liquidity)")
print(f"  payload delivered: {STARTER_LEO_PAYLOAD_T} t -> fuel cost per kg to LEO ${tot_base/(STARTER_LEO_PAYLOAD_T*1000):,.2f}")

print("\n== Booster recovery value per relaunch (62% off Stage 1 share) ==")
for B in LIFTER_BUILD_COST_ASSUMED:
    save = BOOSTER_RECOVERY_DISCOUNT * S1_SHARE_ASSUMED * B
    print(f"  lifter build ${B:,.0f}: S1 share ${S1_SHARE_ASSUMED*B:,.0f} -> saving ${save:,.0f} per recovered relaunch"
          f"  (= {save/tot_base:.1f}x base fuel bill)")
print("  -> recovery pays for itself if the landing program costs < the saving in HITL runs/lost payload;")
print("     at $2,000 per HITL run, even 20 booster_landing runs ($40k) is small vs one saving.")

print("\n== Expendable vs reusable cadence over N launches (base lifter $2.0M) ==")
B = LIFTER_BUILD_COST_ASSUMED[1]
for n in (1, 3, 5, 10):
    exp_cost = n * (B + tot_base)
    reuse = B + tot_base + (n - 1) * ((1 - BOOSTER_RECOVERY_DISCOUNT * S1_SHARE_ASSUMED) * B + tot_base)
    print(f"  N={n:2d}: expendable ${exp_cost/1e6:5.2f}M  recovered-S1 ${reuse/1e6:5.2f}M  saved ${ (exp_cost-reuse)/1e6:4.2f}M")
