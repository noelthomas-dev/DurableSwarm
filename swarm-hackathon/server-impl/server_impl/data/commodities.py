"""The 18 commodities (docs_actions §2 canonical enum).

Documented: the 18 ids; AMM impact constants k = 0.00026 for chemical
propellants and k = 0.0052 for xenon / metals / parts (docs_physics §6);
export-curve membership and index prices for zero-g goods
(zero_g_semiconductors $137,700/t, zblan_fiber $175,000/t, zero_g_biopharma
$241,800/t) and rare metals (refined_rare $58,500/t, thorium_isotopes
$92,000/t, pgms $105,000/t); 0.50x scrap haircut for non-export sales.

INVENTED: every Earth mid price, categories, the amm_k values of the
commodities the docs do not classify, densities, and the earth_buyable flags.
With these prices the quickstart fuel order (415 t lox + 91 t lch4 + 16 t lh2)
costs about $0.25M at Cape Canaveral.
"""

from __future__ import annotations

K_PROPELLANT = 0.00026  # documented
K_HEAVY = 0.0052  # documented (xenon / metals / parts)

# id -> fields. earth_mid_price_usd_per_t is INVENTED unless noted.
COMMODITIES: dict[str, dict] = {
    "regolith":              {"category": "raw",          "earth_mid_price_usd_per_t": 40.0,      "amm_k": 0.0010,     "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},   # INVENTED
    "water_ice":             {"category": "raw",          "earth_mid_price_usd_per_t": 120.0,     "amm_k": 0.0010,     "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},   # INVENTED
    "lox":                   {"category": "propellant",   "earth_mid_price_usd_per_t": 220.0,     "amm_k": K_PROPELLANT, "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},  # price INVENTED
    "lh2":                   {"category": "propellant",   "earth_mid_price_usd_per_t": 5200.0,    "amm_k": K_PROPELLANT, "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},  # price INVENTED
    "rp1":                   {"category": "propellant",   "earth_mid_price_usd_per_t": 1100.0,    "amm_k": K_PROPELLANT, "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},  # price INVENTED
    "lch4":                  {"category": "propellant",   "earth_mid_price_usd_per_t": 650.0,     "amm_k": K_PROPELLANT, "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},  # price INVENTED
    "xenon":                 {"category": "propellant",   "earth_mid_price_usd_per_t": 1_800_000.0, "amm_k": K_HEAVY,  "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},  # price INVENTED
    "metals":                {"category": "refined",      "earth_mid_price_usd_per_t": 2_400.0,   "amm_k": K_HEAVY,    "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},   # price INVENTED
    "silicon":               {"category": "refined",      "earth_mid_price_usd_per_t": 3_100.0,   "amm_k": 0.0030,     "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},   # INVENTED
    "rare_earths":           {"category": "raw",          "earth_mid_price_usd_per_t": 18_000.0,  "amm_k": 0.0030,     "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},   # INVENTED
    "refined_rare":          {"category": "export",       "earth_mid_price_usd_per_t": 58_500.0,  "amm_k": 0.0030,     "export_curve": "rare_metals", "export_price_usd_per_t": 58_500.0, "earth_buyable": False},  # price documented
    "structural_parts":      {"category": "manufactured", "earth_mid_price_usd_per_t": 9_500.0,   "amm_k": K_HEAVY,    "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},   # price INVENTED
    "avionics":              {"category": "manufactured", "earth_mid_price_usd_per_t": 160_000.0, "amm_k": 0.0030,     "export_curve": None, "export_price_usd_per_t": None, "earth_buyable": True},   # INVENTED
    "thorium_isotopes":      {"category": "export",       "earth_mid_price_usd_per_t": 92_000.0,  "amm_k": 0.0030,     "export_curve": "rare_metals", "export_price_usd_per_t": 92_000.0, "earth_buyable": False},  # price documented
    "pgms":                  {"category": "export",       "earth_mid_price_usd_per_t": 105_000.0, "amm_k": 0.0030,     "export_curve": "rare_metals", "export_price_usd_per_t": 105_000.0, "earth_buyable": False},  # price documented
    "zero_g_semiconductors": {"category": "export",       "earth_mid_price_usd_per_t": 137_700.0, "amm_k": 0.0030,     "export_curve": "zero_g_manufacturing", "export_price_usd_per_t": 137_700.0, "earth_buyable": False},  # documented
    "zblan_fiber":           {"category": "export",       "earth_mid_price_usd_per_t": 175_000.0, "amm_k": 0.0030,     "export_curve": "zero_g_manufacturing", "export_price_usd_per_t": 175_000.0, "earth_buyable": False},  # documented
    "zero_g_biopharma":      {"category": "export",       "earth_mid_price_usd_per_t": 241_800.0, "amm_k": 0.0030,     "export_curve": "zero_g_manufacturing", "export_price_usd_per_t": 241_800.0, "earth_buyable": False},  # documented
}

COMMODITY_IDS: list[str] = list(COMMODITIES)
assert len(COMMODITY_IDS) == 18

PROPELLANT_COMMODITIES = ("lox", "lh2", "rp1", "lch4", "xenon")
SCRAP_HAIRCUT = 0.50  # documented
