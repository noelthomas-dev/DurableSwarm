"""Starter blueprints every company owns at registration.

bp_starter_lifter_mk1 follows the quickstart exactly (docs-mirror/txt/quickstart.txt
"Inspect Starter Lifter Mk-I stage breakdown"): Stage 1 methalox 410 t,
9 x 890 kN, eps 16, reusable; Stage 2 hydrolox 110 t, 2 x 580 kN, eps 78;
fairing 4.8 m x 12.5 m with max_q_pa 54,000; 14 m^2 solar, 12 m^2 radiator;
13.5 t LEO cargo capacity.

Derived by physics.propulsion.finalize_parametric_blueprint:
* stage dry masses from the documented dry-mass floor (S1 ~31.6 t, S2 ~10.0 t)
* fairing mass 2.07 t  (INVENTED: 0.011 t/m^2 of fairing surface)
* bus mass 1.4 t       (INVENTED)
* build_cost_usd ~$1.6M and stage1_cost_share (INVENTED cost model)
"""

from __future__ import annotations

from server_impl.physics.propulsion import finalize_parametric_blueprint

_STARTER_SPEC = {
    "id": "bp_starter_lifter_mk1",
    "name": "Starter Lifter Mk-I",
    "frame": "frame_launcher",
    "stages": [
        {"name": "Booster-S1", "propellant": "methalox", "propellant_mass_t": 410.0, "engine_count": 9,
         "thrust_per_engine_kn": 890.0, "nozzle_expansion_ratio": 16.0, "reusable": True, "dry_mass_t": 0.0},
        {"name": "Upper-S2", "propellant": "hydrolox", "propellant_mass_t": 110.0, "engine_count": 2,
         "thrust_per_engine_kn": 580.0, "nozzle_expansion_ratio": 78.0, "reusable": False, "dry_mass_t": 0.0},
    ],
    "fairing": {"diameter_m": 4.8, "length_m": 12.5, "max_q_pa": 54_000.0},
    "heatshield": None,
    "modules": [],
    "solar_area_m2": 14.0,
    "radiator_area_m2": 12.0,
    "cargo_capacity_t": 13.5,
    "vacuum_only": False,
}

STARTER_LIFTER = finalize_parametric_blueprint(_STARTER_SPEC)
STARTER_LIFTER["starter"] = True

STARTER_BLUEPRINTS: dict[str, dict] = {STARTER_LIFTER["id"]: STARTER_LIFTER}
