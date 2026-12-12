"""Industrial processes / recipes (/v1/catalog .recipes and .processes).

Documented: the existence of recipes selected via set_policy.recipe /
step_site "recipe", the zero-g manufacturing rule (needs undisturbed orbital
microgravity and physical reentry return to Earth for export settlement),
Sabatier (Mars methalox) and electrolysis (lunar ice hydrolox) as named
propellant pathways (propellant table "Flight Regime").

INVENTED: every recipe id, ratio, rate, and power figure below. Rates are
tonnes per tick at duty_cycle 1.0; power_kw is the continuous draw while
running (multiplied by recipe_energy_mult in step_site telemetry).
"""

from __future__ import annotations

# All values INVENTED.
RECIPES: list[dict] = [
    {"id": "ice_mining", "name": "Water-ice excavation", "module": "extractor", "inputs": {}, "outputs": {"water_ice": 6.0},
     "power_kw": 120.0, "requires": "dep_water_ice", "environment": "surface"},
    {"id": "regolith_mining", "name": "Regolith excavation", "module": "extractor", "inputs": {}, "outputs": {"regolith": 10.0},
     "power_kw": 90.0, "requires": "dep_regolith", "environment": "surface"},
    {"id": "rare_earth_mining", "name": "Rare-earth ore extraction", "module": "extractor", "inputs": {}, "outputs": {"rare_earths": 0.4},
     "power_kw": 140.0, "requires": "dep_rare_earths", "environment": "surface"},
    {"id": "pgm_mining", "name": "PGM-bearing metal extraction", "module": "extractor", "inputs": {}, "outputs": {"pgms": 0.05, "metals": 2.0},
     "power_kw": 160.0, "requires": "dep_pgms", "environment": "surface"},
    {"id": "thorium_mining", "name": "Thorium ore extraction", "module": "extractor", "inputs": {}, "outputs": {"thorium_isotopes": 0.02},
     "power_kw": 150.0, "requires": "dep_thorium_isotopes", "environment": "surface"},
    {"id": "electrolysis", "name": "Water electrolysis + liquefaction (hydrolox)", "module": "processor",
     "inputs": {"water_ice": 4.5}, "outputs": {"lox": 3.55, "lh2": 0.45}, "power_kw": 220.0, "environment": "any"},
    {"id": "sabatier", "name": "Sabatier CO2 + H2 -> methalox", "module": "processor",
     "inputs": {"water_ice": 3.0}, "outputs": {"lox": 2.4, "lch4": 0.65}, "power_kw": 240.0, "environment": "co2_atmosphere"},
    {"id": "regolith_smelting", "name": "Molten regolith electrolysis", "module": "processor",
     "inputs": {"regolith": 8.0}, "outputs": {"metals": 1.6, "silicon": 1.0, "lox": 2.0}, "power_kw": 260.0, "environment": "any"},
    {"id": "rare_refining", "name": "Rare-earth refining", "module": "processor",
     "inputs": {"rare_earths": 1.0}, "outputs": {"refined_rare": 0.35}, "power_kw": 180.0, "environment": "any"},
    {"id": "structural_fab", "name": "Structural parts fabrication", "module": "fabricator",
     "inputs": {"metals": 1.2}, "outputs": {"structural_parts": 1.0}, "power_kw": 120.0, "environment": "any"},
    {"id": "avionics_fab", "name": "Rad-hard avionics fabrication", "module": "fabricator",
     "inputs": {"silicon": 0.3, "rare_earths": 0.05, "metals": 0.1}, "outputs": {"avionics": 0.05}, "power_kw": 140.0, "environment": "any"},
    {"id": "zero_g_semiconductors", "name": "Zero-g semiconductor crystal growth", "module": "fabricator",
     "inputs": {"silicon": 0.4}, "outputs": {"zero_g_semiconductors": 0.06}, "power_kw": 160.0, "environment": "orbital_microgravity"},
    {"id": "zblan_fiber", "name": "ZBLAN optical fiber draw", "module": "fabricator",
     "inputs": {"rare_earths": 0.08, "silicon": 0.1}, "outputs": {"zblan_fiber": 0.05}, "power_kw": 150.0, "environment": "orbital_microgravity"},
    {"id": "zero_g_biopharma", "name": "Zero-g protein crystallisation", "module": "fabricator",
     "inputs": {"water_ice": 0.2}, "outputs": {"zero_g_biopharma": 0.03}, "power_kw": 130.0, "environment": "orbital_microgravity"},
]

RECIPES_BY_ID: dict[str, dict] = {r["id"]: r for r in RECIPES}
