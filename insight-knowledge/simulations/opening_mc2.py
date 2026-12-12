#!/usr/bin/env python3
"""Monte Carlo v2: value of the levers built overnight (minute steps, 168-min match, 60 ticks/min).

    python3 playbook/opening_mc2.py [--runs 2000] [--seed 3]

Strategies (each adds one lever to the previous):
  K    kit on flight 1, no relaunches                         (opening only)
  KC   + relaunch cadence on the starter (13.5 t bus, duty d1)
  KC20 + relaunches on Lifter-20 (full-power bus, duty 1.0, bus cost x(1+extra solar))
  KC20R + deterministic RFP bidder (LEO/SSO deliveries, dedicated flights)
  ALL  + buy fuel for the next 2 flights when the shared-AMM tripwire (R5) fires
Uncertain inputs are drawn per run (ASSUMED ranges around the practice catalog; real values come from triage at T+2):
  kit K1 1.5-5.0 $M, flight-1 bus duty d1 0.3-0.7, Lifter-20 extra solar cost 5-20% of K1, lifter L 0.6-1.6 $M,
  fuel F 0.15-0.5 $M/flight, launch cycle 4-9 min, p(RUD) 2-8%, fleet appraisal of a flown lifter 0 or 100%,
  RFP: eligible LEO/SSO deliveries Poisson 0.15-0.6 per min, ceiling 1.0-3.5 $M, win prob 0.9 before rivals fly
  (T+90) then 0.35, award paid 3 min after a dedicated flight; shared non-decaying AMM in 50% of runs: fuel price
  x exp(0.00026 * world tonnes), rivals buying ~520 t per launch attempt (SIM timing).
Revenue: duty * 4.5 PFLOP * 620 / (1 + 0.65 Q / Q_cap(t)) per tick (DOC curve), rivals' supply as in v1.
"""
from __future__ import annotations

import argparse
import math
import random
import statistics

MATCH = 168
P_BASE, PF = 620.0, 4.5


def q_cap(m):
    return 90.0 + 38.0 * min(1.0, m / MATCH)


RIVAL_FIRST = (84, 115)      # first launch attempt window (SIM personas); --rivals-early sets (10, 40)
PREPARED = False             # --prepared: rivals as prepared as us: fly T+5-25, 75% go for compute, RFPs contested


def world(rng):
    sup = [0.0] * (MATCH + 1)
    fuel_t = [0.0] * (MATCH + 1)              # world propellant tonnes bought by rivals up to minute m
    for _ in range(40):
        first = rng.uniform(*RIVAL_FIRST) + rng.expovariate(1 / 15)
        if rng.random() > (rng.uniform(0.8, 0.97) if PREPARED else rng.uniform(0.25, 0.7)):
            first += rng.uniform(15, 40)
        t = first - (rng.uniform(1, 5) if PREPARED else rng.uniform(5, 40))   # rivals buy fuel before flying
        while t < MATCH:
            for m in range(max(0, int(t)), MATCH + 1):
                fuel_t[m] += 520.0
            t += rng.uniform(25, 60)
        if rng.random() > (0.75 if PREPARED else 0.45):
            continue
        t = first + (rng.uniform(0, 10) if PREPARED else rng.uniform(25, 60))
        d = rng.uniform(0.4, 1.0)
        while t < MATCH:
            for m in range(int(t), MATCH + 1):
                sup[m] += PF * d
            t += rng.uniform(25, 50)
    return sup, fuel_t


def run(strat, rng, p, sup, fuel_world):
    gate = strat == "GATE"
    lever = {"K": 0, "KC": 1, "KC20": 2, "KC20R": 3, "ALL": 4, "GATE": 3}[strat]
    cash, debt, cap = 4e6, 0.0, 1e6
    buses = []          # (start_minute, duty)
    assets = 0.0        # appraised value in orbit
    pending = None
    pad_free = 3.0
    launches = 0
    awards = []         # (pay_minute, amount)
    rfp_flight_busy_until = -1
    stock_flights = 0   # pre-bought fuel loads
    our_fuel_t = 0.0

    def fuel_price(m):
        if not p["shared_amm"]:
            return p["F"]
        return p["F"] * math.exp(0.00026 * (fuel_world[min(MATCH, int(m))] + our_fuel_t))

    def draw(x):
        nonlocal cash, debt
        x = max(0.0, min(x, cap - debt))
        cash += 0.98 * x
        debt += x

    for m in range(MATCH):
        ours = sum(PF * d for s, d in buses if s <= m)
        if ours:
            cash += ours * P_BASE / (1 + 0.65 * (sup[m] + ours) / q_cap(m)) * 60
        cash -= debt * 0.00015 * 60
        for a in [a for a in awards if a[0] <= m]:
            cash += a[1]
            awards.remove(a)
        if pending and m >= pending[0]:
            _, carry, ok, duty, kit = pending
            if ok:
                cap = 2.5e6
                assets += p["L"] * p["fleet_frac"]
                if carry:
                    buses.append((m, duty))
                    assets += kit * 1.10
            pending = None
        # RFP bidder: a dedicated flight when an eligible RFP is won and the pad is free
        bus_need = p["L"] + fuel_price(m) + p["K1"] * (1 + p["extra"])
        bus_soon = cash + (cap - debt) * 0.98 + PF * sum(d for s, d in buses) * 500 * 60 * 10 >= bus_need + 5e4
        if lever >= 3 and launches > 0 and not pending and m >= pad_free and m < MATCH - 8 and not (gate and bus_soon):
            if rng.random() < p["rfp_rate"]:
                ceiling = rng.uniform(1.0e6, 3.5e6)
                win = rng.random() < (0.3 if PREPARED else (0.9 if m < RIVAL_FIRST[0] + 5 else 0.35))
                need = p["L"] + fuel_price(m)
                if win and 0.97 * ceiling - (p["L"] * (1 - p["fleet_frac"]) + fuel_price(m)) > 1.5e5:
                    if cash < need + 5e4:
                        draw((need + 5e4 - cash) / 0.98)
                    if cash >= need + 5e4:
                        cash -= p["L"] + (0 if stock_flights else fuel_price(m))
                        stock_flights = max(0, stock_flights - 1)
                        our_fuel_t += 520.0
                        ok = rng.random() > p["rud"]
                        pending = (m + p["cycle"], False, ok, 0.0, 0.0)
                        pad_free = m + p["cycle"]
                        launches += 1
                        if ok:
                            awards.append((m + p["cycle"] + 3, 0.97 * ceiling))
                        continue
        # tripwire R5: shared AMM -> pre-buy 2 flights of fuel once the price is up 20%
        if lever >= 4 and p["shared_amm"] and stock_flights == 0 and fuel_price(m) > 1.2 * p["F"] and cash > 3 * fuel_price(m):
            cash -= 2 * fuel_price(m) * 1.05
            our_fuel_t += 1040.0
            stock_flights = 2
        if pending or m < pad_free or m > MATCH - 6:
            continue
        first = launches == 0
        if lever == 0 and not first:
            continue
        if lever >= 2 and not first:
            duty, kit = 1.0, p["K1"] * (1 + p["extra"])
        else:
            duty, kit = p["d1"], p["K1"]
        f = 0.0 if stock_flights else fuel_price(m)
        need = f + (0 if first else p["L"]) + kit
        # payback stop: a bus must earn back lifter + fuel before the end
        if not first:
            left = MATCH - (m + p["cycle"])
            price = P_BASE / (1 + 0.65 * (sup[m] + PF * duty * (len(buses) + 1)) / q_cap(m))
            if PF * duty * price * 60 * left < (p["L"] * (1 - p["fleet_frac"]) + f) * 1.1:
                continue
        if cash < need + 5e4:
            if cash + (cap - debt) * 0.98 < need + 5e4:
                continue
            draw((need + 5e4 - cash) / 0.98)
        cash -= need
        if stock_flights:
            stock_flights -= 1
        our_fuel_t += 520.0
        launches += 1
        dur = 2.0 if first else p["cycle"]
        pending = (m + dur, True, rng.random() > p["rud"], duty, kit)
        pad_free = m + dur
    if debt:
        pay = min(debt, max(0.0, cash))
        cash -= pay
        debt -= pay
    return cash + assets - debt, len(buses), launches


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--rivals-early", action="store_true", help="rivals first launch at T+10-40 instead of T+84-115")
    ap.add_argument("--prepared", action="store_true", help="rivals as prepared as us (T+5-25, 75%% compute, RFP win 30%%)")
    a = ap.parse_args(argv)
    global RIVAL_FIRST, PREPARED
    if a.rivals_early:
        RIVAL_FIRST = (10, 40)
    if a.prepared:
        RIVAL_FIRST, PREPARED = (5, 25), True
    rng = random.Random(a.seed)
    strats = ["K", "KC", "KC20", "KC20R", "ALL", "GATE"]
    res = {s: [] for s in strats}
    nb = {s: [] for s in strats}
    amm = {s: [] for s in strats}
    for _ in range(a.runs):
        p = {"K1": rng.uniform(1.5e6, 5e6), "d1": rng.uniform(0.3, 0.7), "extra": rng.uniform(0.05, 0.2),
             "L": rng.uniform(0.6e6, 1.6e6), "F": rng.uniform(0.15e6, 0.5e6), "cycle": rng.uniform(4, 9),
             "rud": rng.uniform(0.02, 0.08), "fleet_frac": rng.choice([0.0, 1.0]), "rfp_rate": rng.uniform(0.15, 0.6),
             "shared_amm": rng.random() < 0.5}
        sup, fw = world(rng)
        run_seed = rng.random()                       # same launch/RFP luck for every strategy in this run (paired)
        for s in strats:
            nev, n, _ = run(s, random.Random(run_seed), p, sup, fw)
            res[s].append(nev / 1e6)
            nb[s].append(n)
            if p["shared_amm"]:
                amm[s].append(nev / 1e6)
    print(f"{a.runs} runs, end NEV in $M (start $4.0M)")
    print(f"{'strategy':8s} {'p10':>7} {'median':>7} {'p90':>7} {'mean':>7} {'buses med':>9} {'median | shared AMM':>20}")
    for s in strats:
        xs = sorted(res[s])
        q = lambda f: xs[int(f * (len(xs) - 1))]
        print(f"{s:8s} {q(.1):7.1f} {q(.5):7.1f} {q(.9):7.1f} {statistics.mean(xs):7.1f} {statistics.median(nb[s]):9.0f} "
              f"{statistics.median(amm[s]):20.1f}")
    for x, y in list(zip(strats, strats[1:5])) + [("KC20", "GATE"), ("KC20R", "GATE")]:
        w = sum(1 for i in range(a.runs) if res[y][i] > res[x][i]) / a.runs
        d = statistics.median([res[y][i] - res[x][i] for i in range(a.runs)])
        print(f"{y:6s} vs {x:6s}: better in {w:.0%} of runs, median gain {d:+.1f} $M")


if __name__ == "__main__":
    main()
