"""Economy parameters: spot pricing, macro demand curves, credit, fees, metering.

Documented (docs_physics §6, docs_protocol §3, docs_actions §4, docs_flight-vm §4,
docs_skill §4):
  * spot buys at ask = 1.07x mid (bid_ask_spread 0.14), AMM k = 0.00026
    (chemical propellants) / 0.0052 (xenon, metals, parts), regional
    spaceport multiplier, 0.50x scrap haircut for non-export sells;
  * macro curves P = P_base / (1 + 0.65 * Q_world / Q_cap(tick)) with
    P_base / Q_cap start -> end: beamed_energy $480/MWh 115->~161,
    orbital_compute $620/PFLOP-tick 90->~128, zero_g_manufacturing $175,000/t
    62->~223, rare_metals $105,000/t 135->~432;
  * batch_clearing_interval_ticks 1, clearing_fee_bps 50;
  * Venture Credit $1.0M base / $2.5M post-orbit, 2% origination,
    0.00015/tick interest;
  * DSN: 2 free compact pulls / 16 ticks, 1 free full pull / 32 ticks,
    overage compact $150..$5,000, full $2,500..$25,000, up to 90% off with
    active comms_relay bandwidth;
  * pad $650,000 / 12 ticks, ground dish $250,000 (150 Mbps),
    earth_surface_transfer $0.08 / tonne-km over 2..10 ticks;
  * HITL fees $2,000 flight / $750 autonomy; quotas Semaphore(2), 16 runs / 10 ticks;
  * starting cash $4,000,000; RFP bids 35%..100% of ceiling with a 10% bond;
  * insurance +8% premium, 45% RUD payout; recovered Stage-1 build discount 62%.

INVENTED: Q_cap growth shape (linear over the 10,080-tick horizon), the DSN
overage escalation (doubling per extra pull within the window), the relay
discount step (30% per active relay, capped at 90%), the `rfp` generator
knobs, and the Earth hub regional multipliers (taken from spaceport
propellant_cost_mult).
"""

from __future__ import annotations

from .commodities import COMMODITIES
from .spaceports import SPACEPORTS

MATCH_TICKS = 10_080  # documented standard horizon
STARTING_CASH_USD = 4_000_000.0  # documented

BID_ASK_SPREAD = 0.14  # documented (ask = mid * 1.07)
SCRAP_HAIRCUT = 0.50  # documented
CLEARING_FEE_BPS = 50  # documented
BATCH_CLEARING_INTERVAL_TICKS = 1  # documented
MAX_SPOT_TRADE_T = 500.0  # documented

MACRO_CURVES: dict[str, dict] = {
    # documented P_base and Q_cap endpoints; unit strings INVENTED wording
    "beamed_energy": {"p_base": 480.0, "unit": "usd_per_mwh", "q_cap_start": 115.0, "q_cap_end": 161.0, "elasticity": 0.65},
    "orbital_compute": {"p_base": 620.0, "unit": "usd_per_pflop_tick", "q_cap_start": 90.0, "q_cap_end": 128.0, "elasticity": 0.65},
    "zero_g_manufacturing": {"p_base": 175_000.0, "unit": "usd_per_t", "q_cap_start": 62.0, "q_cap_end": 223.0, "elasticity": 0.65,
                             "commodity_prices": {"zero_g_semiconductors": 137_700.0, "zblan_fiber": 175_000.0, "zero_g_biopharma": 241_800.0}},
    "rare_metals": {"p_base": 105_000.0, "unit": "usd_per_t", "q_cap_start": 135.0, "q_cap_end": 432.0, "elasticity": 0.65,
                    "commodity_prices": {"refined_rare": 58_500.0, "thorium_isotopes": 92_000.0, "pgms": 105_000.0}},
}

CREDIT = {
    "base_ceiling_usd": 1_000_000.0,  # documented
    "post_orbit_ceiling_usd": 2_500_000.0,  # documented
    "origination_fee_frac": 0.02,  # documented
    "interest_per_tick": 0.00015,  # documented
}

DSN = {
    "compact_free_per_window": 2, "compact_window_ticks": 16,  # documented
    "full_free_per_window": 1, "full_window_ticks": 32,  # documented
    "compact_overage_min_usd": 150.0, "compact_overage_max_usd": 5_000.0,  # documented range
    "full_overage_min_usd": 2_500.0, "full_overage_max_usd": 25_000.0,  # documented range
    "overage_escalation": 2.0,  # INVENTED: fee doubles per extra pull inside the window
    "relay_discount_per_relay": 0.30,  # INVENTED
    "relay_discount_max": 0.90,  # documented "up to 90% off"
}

FEES = {
    "earth_pad_usd": 650_000.0, "earth_pad_build_ticks": 12, "ground_dish_usd": 250_000.0, "ground_dish_mbps": 150.0,  # documented
    "earth_transfer_usd_per_t_km": 0.08, "earth_transfer_min_ticks": 2, "earth_transfer_max_ticks": 10,  # documented
    "earth_transfer_km_per_tick": 2_000.0,  # INVENTED (great-circle speed => 2..10 ticks)
    "hitl_flight_usd": 2_000.0, "hitl_autonomy_usd": 750.0,  # documented
    "hitl_concurrency": 2, "hitl_runs_per_window": 16, "hitl_window_ticks": 10,  # documented
    "insurance_premium_frac": 0.08, "insurance_rud_payout_frac": 0.45,  # documented
    "recovered_booster_stage1_discount": 0.62,  # documented
    "rfp_bid_min_frac": 0.35, "rfp_bid_max_frac": 1.00, "rfp_bond_frac": 0.10,  # documented
    "earth_pad_repair_usd_per_health": 400_000.0,  # INVENTED cash pad repair rate (per 1.0 health)
    "build_cost_per_dry_t_usd": 45_000.0,  # INVENTED parametric vehicle build cost per dry tonne
    "build_cost_per_engine_kn_usd": 60.0,  # INVENTED
    "build_ticks": 3,  # INVENTED Earth build lead time
}

# INVENTED organizer RFP generator knobs (engine/rfp_generator.py consumes them).
RFP_GENERATOR = {
    "interval_ticks": 24,
    "max_open": 6,
    "bid_window_ticks": 36,
    "delivery_window_ticks": 240,
    "templates": [
        {"kind": "orbit_delivery", "title": "Deliver {qty:.0f} t payload to {node}", "nodes": ["leo_return", "leo_equatorial", "sso_polar"],
         "qty": (2.0, 12.0), "ceiling_per_t": 180_000.0},
        {"kind": "commodity_delivery", "title": "Deliver {qty:.0f} t {commodity} to {node}", "nodes": ["leo_return", "llo_depot", "geo_ring"],
         "commodities": ["lox", "lh2", "water_ice", "structural_parts"], "qty": (5.0, 60.0), "ceiling_per_t": 40_000.0},
        {"kind": "sustained_power", "title": "Sustain {qty:.0f} kW at {node}", "nodes": ["leo_return", "geo_ring", "shackleton_rim"],
         "qty": (50.0, 400.0), "ceiling_per_t": 3_000.0},
        {"kind": "relay_coverage", "title": "Relay coverage at {node}", "nodes": ["eml2_halo", "farside_relay", "llo_depot"],
         "qty": (1.0, 1.0), "ceiling_per_t": 1_800_000.0},
        {"kind": "body_survey", "title": "Survey {node} to level 2", "nodes": ["shackleton_rim", "mars_jezero", "psyche_surface"],
         "qty": (1.0, 1.0), "ceiling_per_t": 1_200_000.0},
    ],
}


def regional_mult(spaceport_id: str) -> float:
    for s in SPACEPORTS:
        if s["id"] == spaceport_id:
            return s["propellant_cost_mult"]
    return 1.0


def spot_prices_by_hub() -> dict[str, dict[str, dict[str, float]]]:
    """Mid/bid/ask per Earth spaceport hub for every Earth-buyable commodity (+ 'earth' generic)."""
    out: dict[str, dict[str, dict[str, float]]] = {}

    def row(mult: float) -> dict[str, dict[str, float]]:
        r = {}
        for cid, c in COMMODITIES.items():
            mid = c["earth_mid_price_usd_per_t"] * mult
            r[cid] = {
                "mid": round(mid, 2),
                "ask": round(mid * (1 + BID_ASK_SPREAD / 2), 2),
                "bid": round(mid * (1 - BID_ASK_SPREAD / 2), 2),
                "earth_buyable": c["earth_buyable"],
            }
        return r

    out["earth"] = row(1.0)
    for s in SPACEPORTS:
        out[s["id"]] = row(s["propellant_cost_mult"])
    return out
