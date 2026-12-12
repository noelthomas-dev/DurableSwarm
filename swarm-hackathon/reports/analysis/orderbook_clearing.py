"""Uniform-price batch clearing (docs_physics s6): once per tick per (node, commodity), a single price P*
that maximizes executed volume; 50 bps fee; physical custody; self-trade blocked.
ASSUMED tie-break: among volume-maximizing prices, take the midpoint of the feasible interval.
Purpose: show (1) price-takers pay P*, not their limit; (2) in a thin book one quote sets P*.
"""
def clear(bids, asks):
    prices = sorted({p for p, _ in bids} | {p for p, _ in asks})
    best_v, best_ps = 0.0, []
    for p in prices:
        d = sum(q for bp, q in bids if bp >= p)
        s = sum(q for ap, q in asks if ap <= p)
        v = min(d, s)
        if v > best_v + 1e-9:
            best_v, best_ps = v, [p]
        elif abs(v - best_v) < 1e-9 and v > 0:
            best_ps.append(p)
    if best_v == 0:
        return None, 0.0
    return (min(best_ps) + max(best_ps)) / 2, best_v

cases = {
    "thin LEO lox book, one seller": ([(1400, 20), (1100, 30)], [(900, 40)]),
    "add our ask undercut at 1050": ([(1400, 20), (1100, 30)], [(900, 40), (1050, 25)]),
    "we bid 'at market' (limit 5000) for 10 t": ([(5000, 10), (1400, 20), (1100, 30)], [(900, 40)]),
    "two sellers compete": ([(1400, 50)], [(900, 20), (1000, 40)]),
}
for name, (b, a) in cases.items():
    p, v = clear(b, a)
    print(f"{name:45s} -> P* = {p}  volume = {v} t  fee per side @0.5% = ${0.005*(p or 0)*v:,.0f}")
print()
print("Reading: a high limit does not raise what you pay; P* is set by the marginal pair. In a thin book")
print("a single resting order defines the price for everyone that tick, which is the market-maker's edge.")
