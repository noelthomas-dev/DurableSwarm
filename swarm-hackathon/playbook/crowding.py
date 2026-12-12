#!/usr/bin/env python3
"""How crowded is compute, and does another bus still pay? (free endpoints only; run on the droplet via bin/dr)

    python3 playbook/crowding.py            # prints the numbers + appends a snapshot to .local/crowding.jsonl

Reads /v1/market/macro, /v1/company/whoami, /v1/health, mission-control's leaderboard and the controller's status.
Each run appends a snapshot; the trend lines compare with the snapshot closest to 10 and 30 minutes ago.
Numbers marked "est" are arithmetic on public formulas, not measurements.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

URL = os.environ.get("SPACERACE_API_URL", "").rstrip("/")
TOK = os.environ.get("SPACERACE_API_TOKEN", "")
MC = os.environ.get("MC_LOCAL", "http://localhost:8200")
TC = os.environ.get("TC_LOCAL", "http://localhost:8410")
HIST = Path(".local/crowding.jsonl")
PFLOPS_PER_CLUSTER = 4.5


def get(url: str, auth: bool = True):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    if auth and TOK:
        req.add_header("Authorization", f"Bearer {TOK}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    except Exception as exc:  # noqa: BLE001
        return {"_error": str(exc)}


def curve(macro: dict, name: str) -> dict:
    c = dict((macro.get("curves") or {}).get(name) or {})
    me = (macro.get("macro_economy") or {}).get(name) or {}
    for k in ("p_base", "q_cap", "elasticity"):
        c.setdefault(k, me.get(k))
    return c


def main() -> int:
    if not URL:
        print("crowding: source .env first (SPACERACE_API_URL)")
        return 2
    macro, who, health = get(f"{URL}/v1/market/macro"), get(f"{URL}/v1/company/whoami"), get(f"{URL}/v1/health")
    lb = get(f"{MC}/api/leaderboard", auth=False)
    st = get(f"{TC}/v1/status", auth=False)
    tick = int(who.get("tick") or health.get("tick") or 0)
    end = int(health.get("default_match_ticks") or 0)
    tick_ms = float(health.get("tick_ms") or 1000)
    c = curve(macro, "orbital_compute")
    p_base = float(c.get("p_base") or 620.0)
    q_cap = float(c.get("q_cap") or 90.0)
    el = float(c.get("elasticity") or 0.65)
    price = float(c.get("current_price") or macro.get("orbital_compute_usd_per_pflop_tick") or p_base)
    f = price / p_base if p_base else 1.0
    q = c.get("q_world_last_tick")
    q = float(q) if q is not None else max(0.0, (1.0 / max(f, 1e-6) - 1.0) * q_cap / el)
    # single-tick Q swings with dish passes: average the last 60 ticks from mission-control's macro history
    try:
        body = json.dumps({"sql": "select avg(q_world_last_tick) q, avg(current_price) p, count(*) n from macro_curves "
                                  f"where market='orbital_compute' and tick > {int(who.get('tick') or 0) - 60}"}).encode()
        req = urllib.request.Request(f"{MC}/api/sql", data=body, headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            row = json.loads(r.read().decode())["rows"][0]
        if row[0] is not None and row[2] >= 5:
            q, price = float(row[0]), float(row[1])
            f = price / p_base
    except Exception:  # noqa: BLE001
        pass
    clusters = q / PFLOPS_PER_CLUSTER
    latest = (lb.get("latest") or []) if isinstance(lb, dict) else []
    in_orbit = sum(1 for r in latest if r.get("reached_orbit") in (1, True))
    me = next((r for r in latest if r.get("me") in (1, True)), {})
    missions = st.get("missions") or []
    missions = missions if isinstance(missions, list) else list(missions.values())
    buses = sum(1 for m in missions if (m.get("data") or {}).get("payload_asm") and m.get("state") == "DONE") or None
    rev_total = float(who.get("orbital_compute_revenue_usd") or 0.0)
    snap = {"ts": time.time(), "tick": tick, "price": price, "f": round(f, 4), "q": round(q, 3), "teams": len(latest),
            "in_orbit": in_orbit, "rev_total": rev_total, "buses": buses, "nev": who.get("net_economic_value")}
    hist = []
    if HIST.exists():
        hist = [json.loads(x) for x in HIST.read_text().splitlines() if x.strip()]
    HIST.parent.mkdir(parents=True, exist_ok=True)
    with HIST.open("a") as fh:
        fh.write(json.dumps(snap) + "\n")

    def ago(minutes: float):
        target = tick - minutes * 60_000 / tick_ms
        older = [h for h in hist if h["tick"] <= tick - 30]
        return min(older, key=lambda h: abs(h["tick"] - target)) if older else None

    left = max(0, end - tick) if end else None
    print(f"compute price ${price:,.2f}/PFLOP-tick = {f:.2f} of base   world Q {q:.1f} PFLOP-tick (60-tick avg) "
          f"(~{clusters:.1f} clusters; Q_cap {q_cap:.1f})")
    print(f"teams {len(latest)}, in orbit {in_orbit}; us: rank {me.get('rank', '?')}, NEV ${float(who.get('net_economic_value') or 0):,.0f}, "
          f"buses {buses if buses is not None else '?'}")
    prev = ago(5) or (hist[-1] if hist else None)
    if prev and tick > prev["tick"] and buses:
        rate = (rev_total - prev["rev_total"]) / (tick - prev["tick"])
        per_bus = rate / buses
        print(f"revenue {rate:,.0f} $/tick over {tick - prev['tick']} ticks = {per_bus:,.0f} $/tick per bus "
              f"(base would be {PFLOPS_PER_CLUSTER * p_base:,.0f} before pass gating)")
        if price > 0 and rate > 0:
            q_bus = rate / price / buses                    # PFLOP-tick one of OUR buses actually sells per tick
            print(f"est: one bus sells ~{q_bus:.2f} PFLOP-tick/tick -> world Q {q:.1f} = ~{q / q_bus:.1f} bus-equivalents "
                  f"in the field (ours {buses})")
        if left:
            print(f"est: a bus deployed now earns ~${per_bus * max(0, left - 60):,.0f} by the end at today's price "
                  f"({left} ticks left); the controller's payback rule needs > 1.1 x (fuel + 40% lifter)")
    for m in (10, 30):
        h = ago(m)
        if h and tick - h["tick"] > 120:
            dt_min = (tick - h["tick"]) * tick_ms / 60_000
            dq = (q - h["q"]) / dt_min * 10
            print(f"trend vs {dt_min:.0f} min ago: f {h['f']:.2f} -> {f:.2f}, world Q {h['q']:.1f} -> {q:.1f} "
                  f"({dq:+.1f} PFLOP-tick per 10 min = {dq / PFLOPS_PER_CLUSTER:+.1f} clusters/10 min), "
                  f"in orbit {h['in_orbit']} -> {in_orbit}")
            if left and dq > 0:
                q_end = q + dq * (left * tick_ms / 60_000) / 10
                print(f"est: if that continues, compute ends near {1 / (1 + el * q_end / q_cap):.2f} of base "
                      f"(Q {q_end:.0f}); a bus bought now earns ~the average of {f:.2f} and that")
    b = curve(macro, "beamed_energy")
    if b.get("p_base"):
        bp = float(b.get("current_price") or b["p_base"])
        print(f"beamed energy ${bp:,.0f}/MWh = {bp / float(b['p_base']):.2f} of base (Q {float(b.get('q_world_last_tick') or 0):.1f})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
