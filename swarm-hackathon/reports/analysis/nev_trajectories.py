"""ILLUSTRATIVE expected-NEV paths per strategy archetype over a 270-real-minute match.
Every parameter below is ASSUMED (no catalog prices/RFP sizes are published before the match).
The point is the SHAPE: when revenue starts, how capex dips NEV, how crowding bends the curve.
NEV(t) = start cash - sunk costs + cumulative expected revenue + 0.10 x active off-Earth infra
(the 1.00x part of capex moves from cash into appraised assets, so it is NEV-neutral).
Outputs out/nev_trajectories.json and out/nev_trajectories_svg.txt (polyline points for the report).
"""
import json, os
MIN = 270
START = 4.0  # $M

def crowd(t, strength):  # price multiplier falls as the world adds supply
    return 1.0 / (1.0 + strength * t / MIN)

A = dict(name="A Utility seller", first=45, every=25, max_units=6, rev=2.6e3, crowd=1.6, sunk=0.35, infra=1.5, rel=0.85)
B = dict(name="B Landlord", first=60, every=40, max_units=4, rev=0.9e3, crowd=0.5, sunk=0.25, infra=0.9, rel=0.9)
C = dict(name="C Market maker", first=90, every=45, max_units=3, rev=0.8e3, crowd=1.0, sunk=0.40, infra=1.0, rel=0.85)
D = dict(name="D RFP specialist", first=70, every=30, max_units=6, rev=0.0, lump=0.55, crowd=0.8, sunk=0.30, infra=0.6, rel=0.75)
E = dict(name="E Lunar industrial", first=150, every=35, max_units=3, rev=5.5e3, crowd=0.3, sunk=0.9, infra=3.0, rel=0.6)
F = dict(name="F Zero-g return", first=100, every=20, max_units=8, rev=0.0, lump=1.8, crowd=0.9, sunk=0.6, infra=0.5, rel=0.7)
H = dict(name="H Fast follower", first=95, every=25, max_units=5, rev=2.6e3, crowd=1.6, sunk=0.35, infra=1.5, rel=0.9)
REC = dict(name="Hybrid (recommended)", first=45, every=25, max_units=6, rev=2.6e3, crowd=1.6, sunk=0.33, infra=1.5, rel=0.85,
           side=0.35e3, side_from=40)

def path(p):
    nev, cum, units, infra = [], 0.0, 0, 0.0
    sunk_total = 0.0
    for t in range(MIN + 1):
        if t >= p["first"] and (t - p["first"]) % p["every"] == 0 and units < p["max_units"]:
            units += 1
            sunk_total += p["sunk"] if units > 1 else p["sunk"] + 0.05  # first unit also pays HITL/learning
            infra += p["infra"] * p["rel"]
        if p.get("rev"):
            cum += units * p["rev"] * p["rel"] * crowd(t, p["crowd"]) * 60 / 1e6
        if p.get("lump") and t >= p["first"] and (t - p["first"]) % p["every"] == 0 and t > p["first"]:
            cum += p["lump"] * p["rel"] * crowd(t, p["crowd"])
        if p.get("side") and t >= p["side_from"]:
            cum += p["side"] * 60 / 1e6
        nev.append(START - sunk_total + cum + 0.10 * infra)
    return nev

series = {p["name"]: path(p) for p in (A, B, C, D, E, F, H, REC)}
os.makedirs("out", exist_ok=True)
json.dump(series, open("out/nev_trajectories.json", "w"))
ymax = max(max(v) for v in series.values()); ymin = min(min(v) for v in series.values())
W, Hh, L, T = 640, 300, 50, 10
def pts(v):
    return " ".join(f"{L + (W-L-10)*i/MIN:.1f},{T + (Hh-T-30)*(1-(y-ymin)/(ymax-ymin)):.1f}" for i, y in enumerate(v) if i % 5 == 0 or i == MIN)
with open("out/nev_trajectories_svg.txt", "w") as f:
    f.write(f"ymin={ymin:.2f} ymax={ymax:.2f}\n")
    for k, v in series.items():
        f.write(f"{k}|{pts(v)}\n")
print(f"{'archetype':45s}{'t=60':>8s}{'t=120':>8s}{'t=180':>8s}{'t=270':>8s}  ($M NEV, illustrative)")
for k, v in series.items():
    print(f"{k:45s}{v[60]:8.2f}{v[120]:8.2f}{v[180]:8.2f}{v[270]:8.2f}")
print(f"y-range {ymin:.2f}..{ymax:.2f}")
