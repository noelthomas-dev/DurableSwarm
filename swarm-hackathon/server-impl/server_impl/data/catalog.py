"""Assemble the public /v1/catalog document.

Documented keys (docs.txt sample + docs_protocol §3.1): bodies, commodities,
earth_spaceports, modules, nodes, orbital_elements, recipes, processes,
economy, spot_prices_by_hub, macro_economy, space_catalog. Nodes carry
strictly zero deposits / quirks / rival dynamic sites.

INVENTED: extra keys propellants, earth_orbital_shells, blueprints,
catalog_version, and the exact nesting of each value.
"""

from __future__ import annotations

import copy

from ..physics.constants import BODIES as PLANETARY, PROPELLANTS
from . import economy as econ
from .bodies import BODY_ELEMENTS
from .commodities import COMMODITIES
from .modules import MODULES
from .nodes import EARTH_SHELL_IDS, NODES, public_node
from .recipes import RECIPES
from .space_catalog import SPACE_CATALOG
from .spaceports import SPACEPORTS

CATALOG_VERSION = "mock-2026.12.11"  # INVENTED


def q_cap(curve_id: str, tick: int) -> float:
    c = econ.MACRO_CURVES[curve_id]
    frac = max(0.0, min(1.0, tick / econ.MATCH_TICKS))
    return c["q_cap_start"] + (c["q_cap_end"] - c["q_cap_start"]) * frac


def macro_economy(tick: int = 0) -> dict:
    out = {}
    for cid, c in econ.MACRO_CURVES.items():
        d = {"p_base": c["p_base"], "unit": c["unit"], "q_cap": round(q_cap(cid, tick), 3),
             "elasticity": c["elasticity"], "formula": "P = P_base / (1 + 0.65 * Q_world / Q_cap(tick))"}
        if "commodity_prices" in c:
            d["commodity_prices"] = dict(c["commodity_prices"])
        out[cid] = d
    out["batch_clearing_interval_ticks"] = econ.BATCH_CLEARING_INTERVAL_TICKS
    out["clearing_fee_bps"] = econ.CLEARING_FEE_BPS
    return out


def _bodies() -> list[dict]:
    rows = []
    for bid, b in BODY_ELEMENTS.items():
        row = {"id": bid, "name": b["name"], "mu_km3_s2": b["mu_km3_s2"], "radius_km": b["radius_km"],
               "parent": b["orbital_elements"]["parent"] if b["orbital_elements"] else None}
        if bid in PLANETARY:
            p = PLANETARY[bid]
            row.update({k: p[k] for k in ("g0", "rot_vel_ms", "temp0_k", "rho0", "h_scale_m", "atm_top_km",
                                         "k_sg", "parking_alt_km", "min_safe_peri_km", "v_circ_ms")})
            row["g0_ms2"] = p["g0"]
        rows.append(row)
    return rows


def build_catalog(tick: int = 0) -> dict:
    try:
        from .blueprints import STARTER_BLUEPRINTS  # owned by another module; optional
        blueprints = copy.deepcopy(STARTER_BLUEPRINTS)
    except Exception:  # pragma: no cover - blueprints module not present yet
        blueprints = {}
    if isinstance(blueprints, dict):
        blueprints = list(blueprints.values()) if blueprints and all(isinstance(v, dict) for v in blueprints.values()) else blueprints

    orbital_elements = {bid: copy.deepcopy(b["orbital_elements"]) for bid, b in BODY_ELEMENTS.items() if b["orbital_elements"]}
    return {
        "catalog_version": CATALOG_VERSION,
        "tick": tick,
        "bodies": _bodies(),
        "commodities": [{"id": cid, **copy.deepcopy(c)} for cid, c in COMMODITIES.items()],
        "earth_spaceports": copy.deepcopy(SPACEPORTS),
        "modules": [copy.deepcopy(m) for m in MODULES.values()],
        "nodes": [public_node(n) for n in NODES],
        "earth_orbital_shells": [public_node(n) for n in NODES if n["id"] in EARTH_SHELL_IDS],
        "orbital_elements": orbital_elements,
        "recipes": copy.deepcopy(RECIPES),
        "processes": copy.deepcopy(RECIPES),
        "propellants": {k: dict(v) for k, v in PROPELLANTS.items()},
        "economy": {
            "starting_cash_usd": econ.STARTING_CASH_USD,
            "bid_ask_spread": econ.BID_ASK_SPREAD,
            "scrap_haircut": econ.SCRAP_HAIRCUT,
            "max_spot_trade_t": econ.MAX_SPOT_TRADE_T,
            "clearing_fee_bps": econ.CLEARING_FEE_BPS,
            "batch_clearing_interval_ticks": econ.BATCH_CLEARING_INTERVAL_TICKS,
            "credit": dict(econ.CREDIT),
            "dsn": dict(econ.DSN),
            "fees": dict(econ.FEES),
            "match_ticks": econ.MATCH_TICKS,
        },
        "spot_prices_by_hub": econ.spot_prices_by_hub(),
        "macro_economy": macro_economy(tick),
        "space_catalog": copy.deepcopy(SPACE_CATALOG),
        "blueprints": blueprints,
    }
