#!/usr/bin/env python3
"""Monte Carlo of the opening: which first-hour plan maximises end-of-match NEV under catalog uncertainty.

    python3 playbook/opening_mc.py [--runs 4000] [--seed 1]

Model (per real minute; 60 ticks/min; match 168 min = 10,080 ticks):
  * Revenue: each compute bus earns duty * 4.5 PFLOP * P(t) per tick, P = 620 / (1 + 0.65 Q_world / Q_cap(t)),
    Q_cap 90 -> 128 linearly (documented curve, practice-server growth). Revenue starts the minute the bus deploys.
  * NEV = cash + 1.10 x (kit build cost) for buses in orbit - debt. Fuel, lifter rebuilds, credit fees,
    interest are leakage (docs: physics 6; actions 4.6).
  * Rivals (40 teams): first-launch minute and success odds drawn from the 8 Haiku rival-persona runs
    (first launch 84-110 min, p 0.25-0.7); ~45% of teams ever put compute up (4 of 8 personas target it),
    first bus 25-60 min after their first orbit, then one more bus every 25-50 min.
  * Our launches: cycle time per launch drawn 4-9 min (build + fuel + weather hold + 9-tick flight) and
    p(RUD) 2-8% (twin: 100% across 360 runs; the server stand matched the twin).
Uncertain catalog numbers are drawn per run (ASSUMED ranges around the practice catalog): kit cost, duty, lifter
rebuild, fuel per flight.

Strategies:
  A  cookbook-fast: flight 1 empty at T+5, bus on flight 2 once post-orbit credit is available.
  B  kit-on-flight-1: draw pre-orbit credit, bus rides flight 1.
  C  B + cadence: after flight 1, relaunch a bus whenever cash+credit headroom covers lifter+fuel+kit.
  D  C but stop new buses when the marginal bus no longer pays back its launch cost before the end.
"""
from __future__ import annotations

import argparse
import random
import statistics

MATCH_MIN = 168
P_BASE = 620.0
PFLOPS = 4.5


def q_cap(minute):
    return 90.0 + (128.0 - 90.0) * min(1.0, minute / MATCH_MIN)


def rivals_pflops_by_minute(rng):
    """PFLOP online from rivals for each minute (one draw of the field)."""
    online = [0.0] * (MATCH_MIN + 1)
    for _ in range(40):
        first = rng.uniform(84, 115) + rng.expovariate(1 / 15)      # first launch attempt
        if rng.random() > rng.uniform(0.25, 0.7):                    # first launch fails -> retry later
            first += rng.uniform(15, 40)
        if rng.random() > 0.45:
            continue                                                 # never does compute
        t = first + rng.uniform(25, 60)
        duty = rng.uniform(0.4, 1.0)
        while t < MATCH_MIN:
            for m in range(int(t), MATCH_MIN + 1):
                online[m] += PFLOPS * duty
            t += rng.uniform(25, 50)
    return online


def run(strategy, rng, params, rivals):
    """Minute-stepped: revenue accrues every minute; launches happen when money and the pad allow."""
    kit, duty, lifter, fuel, cyc, p_rud = (params[k] for k in ("kit", "duty", "lifter", "fuel", "cycle", "p_rud"))
    insure = params.get("insure", False)
    cash, debt, credit_cap = 4_000_000.0, 0.0, 1_000_000.0
    buses = []                       # deploy minute of each live bus
    in_orbit_value = 0.0
    launches = 0
    pad_free_at = 3.0                # T+3: registration, triage, local qualify done
    pending = None                   # (arrive_minute, carries_kit, ok)
    rev_total = interest = 0.0
    stop = False

    def draw(amount):
        nonlocal cash, debt
        amount = max(0.0, min(amount, credit_cap - debt))
        cash += amount * 0.98
        debt += amount

    for m in range(MATCH_MIN):
        # revenue this minute
        ours = PFLOPS * duty * sum(1 for b in buses if b <= m)
        if ours:
            price = P_BASE / (1 + 0.65 * (rivals[m] + ours) / q_cap(m))
            r = ours * price * 60
            cash += r
            rev_total += r
        i_min = debt * 0.00015 * 60
        interest += i_min
        cash -= i_min
        # arrivals
        if pending and m >= pending[0]:
            arr, carry, ok, cost_kit = pending
            if ok:
                credit_cap = 2_500_000.0
                if carry:
                    buses.append(arr)
                    in_orbit_value += cost_kit * 1.10
            elif insure and carry:
                cash += cost_kit * 0.45
            pending = None
        # repay debt once no further launch is planned, or before scoring (last 6 min)
        done = stop or (strategy in ("A", "B") and buses) or m > MATCH_MIN - 6
        if debt > 0 and done and not pending:
            pay = min(debt, max(0.0, cash))
            cash -= pay
            debt -= pay
        if stop or pending or m < pad_free_at or m > MATCH_MIN - 6:
            continue
        first = launches == 0
        carry = not (strategy == "A" and first)
        if strategy in ("A", "B") and buses:
            continue
        if strategy == "B" and launches >= 1:
            continue
        if strategy == "A" and launches >= 2:
            continue
        kit_cost = kit * (1.08 if insure else 1.0)
        need = fuel + (0 if first else lifter) + (kit_cost if carry else 0)
        if strategy == "D" and not first:
            mins_left = MATCH_MIN - (m + cyc)
            p_now = P_BASE / (1 + 0.65 * (rivals[m] + PFLOPS * duty * (len(buses) + 1)) / q_cap(m))
            if PFLOPS * duty * p_now * 60 * mins_left < (lifter + fuel) * 1.1:
                stop = True
                continue
        if cash < need + 50_000:
            headroom = (credit_cap - debt) * 0.98
            if (strategy == "A" and first) or cash + headroom < need + 50_000:
                continue                     # never borrow for a launch we still cannot afford
            draw((need + 50_000 - cash) / 0.98)
        cash -= need
        launches += 1
        dur = 2.0 if first else cyc
        pending = (m + dur, carry, rng.random() > p_rud, kit_cost)
        pad_free_at = m + dur
    nev = cash + in_orbit_value - debt
    return nev, len(buses), (buses[0] if buses else None), launches


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=4000)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    res = {s: [] for s in "ABCD"}
    first_bus = {s: [] for s in "ABCD"}
    nbus = {s: [] for s in "ABCD"}
    early_minute_value = []
    for _ in range(a.runs):
        params = {"kit": rng.uniform(1.5e6, 5.0e6), "duty": rng.uniform(0.4, 1.0), "lifter": rng.uniform(0.6e6, 1.6e6),
                  "fuel": rng.uniform(0.15e6, 0.5e6), "cycle": rng.uniform(4, 9), "p_rud": rng.uniform(0.02, 0.08)}
        rivals = rivals_pflops_by_minute(rng)
        for s in "ABCD":
            seed = rng.random()
            nev, n, fb, _ = run(s, random.Random(seed), params, rivals)
            res[s].append(nev)
            nbus[s].append(n)
            if fb is not None:
                first_bus[s].append(fb)
        # value of bringing one bus online one minute earlier at minute 6 (price uncrowded)
        early_minute_value.append(PFLOPS * params["duty"] * P_BASE / (1 + 0.65 * PFLOPS * params["duty"] / 90) * 60)
    print(f"runs {a.runs}  (NEV in $M at match end; start NEV $4.0M)")
    print(f"{'strategy':32s} {'p10':>7} {'median':>7} {'p90':>7} {'mean':>7}  buses(median)  first bus min(median)")
    names = {"A": "A cookbook-fast (empty flight 1)", "B": "B kit on flight 1", "C": "C kit-1 + max cadence",
             "D": "D kit-1 + cadence w/ payback stop"}
    for s in "ABCD":
        xs = sorted(res[s])
        q = lambda p: xs[int(p * (len(xs) - 1))] / 1e6
        fb = statistics.median(first_bus[s]) if first_bus[s] else float("nan")
        print(f"{names[s]:32s} {q(.1):7.2f} {q(.5):7.2f} {q(.9):7.2f} {statistics.mean(xs)/1e6:7.2f}  "
              f"{statistics.median(nbus[s]):>12}  {fb:>10.1f}")
    wins = sum(1 for i in range(a.runs) if res["B"][i] > res["A"][i])
    print(f"B beats A in {wins/a.runs:.0%} of runs; D beats C in "
          f"{sum(1 for i in range(a.runs) if res['D'][i] > res['C'][i])/a.runs:.0%}; "
          f"C beats B in {sum(1 for i in range(a.runs) if res['C'][i] > res['B'][i])/a.runs:.0%}")
    print(f"value of one real minute of an uncrowded bus: median ${statistics.median(early_minute_value):,.0f}")


if __name__ == "__main__":
    main()
