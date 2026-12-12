"""Organizer-side RFP generator (entirely INVENTED: the docs only say sealed-bid RFPs exist,
show bid_count + caller's my_bid while open, accept 35%..100% of ceiling bids with a 10% bond, and close on
hard tick deadlines).

Every GENERATE_EVERY_TICKS ticks, if fewer than MAX_OPEN RFPs are open, one new RFP is drawn
deterministically (seeded by WORLD_SEED and tick) from TEMPLATES.
"""

from __future__ import annotations

import random

from .world import World

GENERATE_EVERY_TICKS = 6       # INVENTED
MAX_OPEN = 6                   # INVENTED
BID_WINDOW_TICKS = (12, 30)    # INVENTED
DELIVERY_WINDOW_TICKS = (60, 240)  # INVENTED

ISSUERS = ["Terran Civil Space Office", "Orbital Logistics Guild", "Helios Power Authority",
           "Deep Survey Institute", "Lunar Settlement Trust", "Free-Flyer Research Network"]

# (kind, weight, builder)
TEMPLATES = [
    ("orbital_delivery", 4, lambda r: {"node_id": r.choice(["leo_return", "leo_equatorial", "sso_polar", "leo_freeflyer"]),
                                       "quantity": round(r.uniform(2, 13.5), 1), "ceiling_usd": r.choice([1.8e6, 2.4e6, 3.2e6])}),
    ("orbital_delivery", 1, lambda r: {"node_id": r.choice(["meo_ring", "geo_ring"]), "quantity": round(r.uniform(1, 5), 1),
                                       "ceiling_usd": r.choice([4.5e6, 6.0e6])}),
    ("commodity_delivery", 3, lambda r: {"node_id": r.choice(["leo_return", "llo_depot", "leo_equatorial"]),
                                         "commodity": r.choice(["lox", "lh2", "lch4", "water_ice", "structural_parts"]),
                                         "quantity": float(r.choice([5, 10, 20, 40])), "ceiling_usd": r.choice([0.9e6, 1.5e6, 2.5e6])}),
    ("body_survey", 1, lambda r: {"node_id": r.choice(["shackleton_rim", "mars_jezero", "ceres_surface"]),
                                  "ceiling_usd": r.choice([3.0e6, 5.0e6, 8.0e6])}),
    ("sustained_power", 1, lambda r: {"node_id": r.choice(["geo_ring", "sso_polar"]), "min_kw": float(r.choice([100, 250])),
                                      "sustain_ticks": r.choice([20, 40]), "ceiling_usd": r.choice([4.0e6, 7.0e6])}),
    ("relay_coverage", 1, lambda r: {"node_id": r.choice(["eml2_halo", "farside_relay", "meo_ring"]),
                                     "sustain_ticks": r.choice([20, 40]), "ceiling_usd": r.choice([3.0e6, 5.0e6])}),
]

TITLES = {
    "orbital_delivery": "Deliver a {quantity} t payload to {node_id}",
    "commodity_delivery": "Deliver {quantity:.0f} t {commodity} to {node_id}",
    "body_survey": "Survey {node_id} (survey_level >= 1)",
    "sustained_power": "Sustain {min_kw:.0f} kW beamed power at {node_id} for {sustain_ticks} ticks",
    "relay_coverage": "Provide relay coverage at {node_id} for {sustain_ticks} ticks",
}


def maybe_generate(world: World, force: bool = False) -> dict | None:
    if not force and world.tick % GENERATE_EVERY_TICKS != 0:
        return None
    open_count = sum(1 for r in world.rfps.values() if r["status"] == "open")
    if open_count >= MAX_OPEN and not force:
        return None
    rng = random.Random(world.settings.world_seed * 1_000_003 + world.tick)
    kinds = [t for t in TEMPLATES for _ in range(t[1])]
    kind, _, build = rng.choice(kinds)
    spec = build(rng)
    rid = world.new_id("rfp")
    bid_deadline = world.tick + rng.randint(*BID_WINDOW_TICKS)
    r = {"rfp_id": rid, "kind": kind, "title": TITLES[kind].format(**spec), "issuer": rng.choice(ISSUERS),
         "node_id": spec["node_id"], "commodity": spec.get("commodity"), "quantity": spec.get("quantity"),
         "min_kw": spec.get("min_kw"), "sustain_ticks": spec.get("sustain_ticks"),
         "ceiling_usd": spec["ceiling_usd"], "min_ask_usd": round(0.35 * spec["ceiling_usd"], 2), "bond_pct": 10.0,
         "opened_tick": world.tick, "bid_deadline_tick": bid_deadline,
         "delivery_deadline_tick": bid_deadline + rng.randint(*DELIVERY_WINDOW_TICKS),
         "status": "open", "bids": {}, "winner_company_id": None, "award_usd": None}
    world.rfps[rid] = r
    world.comms.append({"id": world.new_id("msg"), "tick": world.tick, "sender_id": "organizer", "sender_name": r["issuer"],
                        "topic": "rfp_open", "body": f"{rid}: {r['title']} (ceiling ${r['ceiling_usd']:,.0f}, bids close tick {bid_deadline})"})
    return r


def public_view(r: dict, caller_id: str | None) -> dict:
    out = {k: v for k, v in r.items() if k not in ("bids", "_state")}
    out["bid_count"] = len(r["bids"])
    mine = r["bids"].get(caller_id) if caller_id else None
    out["my_bid"] = {"bid_id": mine["bid_id"], "ask_payout": mine["ask_payout"], "bond": mine["bond"]} if mine else None
    if r["status"] != "open":
        out["bids"] = [{"company_id": b["company_id"], "ask_payout": b["ask_payout"]} for b in
                       sorted(r["bids"].values(), key=lambda b: b["ask_payout"])]
    return out
