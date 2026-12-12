"""Earth export demand curves P(Q) = P_base / (1 + 0.65 * Q_world / Q_cap(tick))  (docs_physics s6).

Key facts derived here:
  * world revenue R(Q) = P*Q is increasing in Q but bounded: R_max = P_base*Q_cap/0.65.
  * the price halves when Q_world = Q_cap/0.65 = 1.54 Q_cap.
  * a single supplier's revenue q*P(Q_rest+q) is what matters; crowding by rivals lowers it.
ASSUMED: Q is a per-tick flow for energy/compute (units in the doc are MWh/tick, PFLOP/tick).
Zero-g and rare-metal Q may be a rolling or cumulative figure; their numbers below are per unit of Q.
"""
from assumptions import MACRO, MACRO_ALPHA, COMPUTE_CLUSTER_PFLOPS, TICKS_PER_REAL_MIN

def price(pb, q, cap):
    return pb / (1 + MACRO_ALPHA * q / cap)

print("== Price as a fraction of P_base vs world supply / Q_cap ==")
for x in (0, 0.25, 0.5, 1, 1.54, 2, 3, 5, 10):
    print(f"  Q/Q_cap={x:5.2f}  P/P_base={1/(1+MACRO_ALPHA*x):.3f}")

print("\n== Total world revenue ceiling per tick, R_max = P_base*Q_cap/0.65 ==")
for k, (pb, c0, c1, u) in MACRO.items():
    print(f"  {k:22s} start ${pb*c0/MACRO_ALPHA:>14,.0f}/tick  end ${pb*c1/MACRO_ALPHA:>14,.0f}/tick   (Q in {u})")

print("\n== Orbital compute: one compute_cluster (4.5 PFLOPs) earns P * 4.5 per tick ==")
pb, c0, c1, _ = MACRO["orbital_compute"]
for n_rival_clusters in (0, 5, 10, 20, 40, 80):
    qrest = n_rival_clusters * COMPUTE_CLUSTER_PFLOPS
    for ours in (1, 2, 4):
        q = ours * COMPUTE_CLUSTER_PFLOPS
        p = price(pb, qrest + q, c0)
        rev = p * q
        print(f"  rivals={n_rival_clusters:3d} clusters ours={ours}: P=${p:6.1f}/PFLOP-tick"
              f"  our rev ${rev:8,.0f}/tick = ${rev*TICKS_PER_REAL_MIN:10,.0f}/real-min")
    print()

print("== Marginal value of our k-th compute cluster with 20 rival clusters online ==")
qrest = 20 * COMPUTE_CLUSTER_PFLOPS
prev = 0
for k in range(1, 9):
    q = k * COMPUTE_CLUSTER_PFLOPS
    rev = price(pb, qrest + q, c0) * q
    print(f"  cluster #{k}: total ${rev:7,.0f}/tick  marginal ${rev-prev:7,.0f}/tick")
    prev = rev

print("\n== Beamed energy: a transmitter delivering X MW continuous = 8.64*X MWh per tick ==")
pb, c0, c1, _ = MACRO["beamed_energy"]
for mw in (0.1, 0.5, 1.0, 2.0):
    q = 8.64 * mw
    for rest in (0, 50, 150):
        p = price(pb, rest + q, c0)
        print(f"  {mw:3.1f} MW (GEO coupling 1.0) world_rest={rest:3d} MWh/tick: P=${p:5.0f}/MWh  rev ${p*q:8,.0f}/tick")

print("\n== Time value: revenue lost per real minute of delay before the first cluster ==")
p0 = price(MACRO['orbital_compute'][0], COMPUTE_CLUSTER_PFLOPS, MACRO['orbital_compute'][1])
print(f"  uncrowded cluster: ${p0*COMPUTE_CLUSTER_PFLOPS:,.0f}/tick -> ${p0*COMPUTE_CLUSTER_PFLOPS*60:,.0f} per real minute")
for remaining_min in (240, 180, 120, 60):
    t = remaining_min * TICKS_PER_REAL_MIN
    print(f"  cluster online with {remaining_min:3d} real-min left ({t:,} ticks): uncrowded lifetime ${p0*COMPUTE_CLUSTER_PFLOPS*t/1e6:5.1f}M,"
          f" crowded (P=$200) ${200*COMPUTE_CLUSTER_PFLOPS*t/1e6:5.1f}M")

print("\n== Zero-g / rare metals: price per tonne at different saturation ==")
for k in ("zero_g_manufacturing", "rare_metals"):
    pb, c0, c1, _ = MACRO[k]
    for x in (0.1, 0.5, 1, 2):
        print(f"  {k:22s} Q/Q_cap={x:3.1f}: ${pb/(1+MACRO_ALPHA*x):>9,.0f}/t   13.5 t return capsule worth ${13.5*pb/(1+MACRO_ALPHA*x)/1e6:5.2f}M")

print("\n== Symmetric Cournot equilibrium in orbital compute (capacity race) ==")
print("ASSUMED amortized cost c per PFLOP-tick: delivered cluster cost / (4.5 PFLOP * remaining ticks).")
pb, cap = MACRO["orbital_compute"][0], MACRO["orbital_compute"][1]
def best_response(Q_rest, c):
    lo, hi = 0.0, 5000.0
    for _ in range(100):  # maximize q*P(Q_rest+q) - c*q by bisection on FOC
        q = (lo + hi) / 2
        x = 1 + MACRO_ALPHA * (Q_rest + q) / cap
        foc = pb / x - q * pb * (MACRO_ALPHA / cap) / x ** 2 - c
        lo, hi = (q, hi) if foc > 0 else (lo, q)
    return (lo + hi) / 2
def symmetric_eq(n, c):
    # symmetric FOC: P(Q) - q * P(Q) * (a/cap) / x = c with Q = n q, x = 1 + a Q / cap
    lo, hi = 0.0, 1e5
    for _ in range(200):
        q = (lo + hi) / 2
        x = 1 + MACRO_ALPHA * n * q / cap
        foc = pb / x - q * pb * (MACRO_ALPHA / cap) / x ** 2 - c
        lo, hi = (q, hi) if foc > 0 else (lo, q)
    return (lo + hi) / 2
for c in (33.0, 150.0):
    for n in (5, 10, 20, 45):
        q = symmetric_eq(n, c)
        Q = n * q
        P = pb / (1 + MACRO_ALPHA * Q / cap)
        print(f"  c=${c:5.0f} N={n:2d}: per-team {q:6.1f} PFLOP ({q/4.5:5.1f} clusters)  world {Q:7.0f}  P=${P:6.1f}  per-team profit ${q*(P-c):8,.0f}/tick")
print("Reading: with cheap amortized capacity the equilibrium price collapses toward cost; in practice")
print("world supply is capped by launch capability and reliability, so being EARLY matters more than being BIG.")
