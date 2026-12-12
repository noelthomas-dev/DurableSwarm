"""J2000 orbital elements for the bodies in the solar-system model.

Documented (docs_physics §3): the element set (semi-major axis, eccentricity,
inclination, ascending node, argument of periapsis, epoch mean anomaly, period),
propagation rule M(t) = M0 + 2*pi*t_hours/T_hours with t_hours = tick*8.64,
and the hierarchical parent frames (Sun, Earth, Moon, Mars, Jupiter, Lagrange).
Planet radius values for the bodies in the planetary table come from docs §4.

INVENTED (as far as this mock is concerned): the actual element values below.
They are approximate real J2000 values (JPL mean elements, rounded), so planet
geometry is realistic, but the real server's numbers may differ. Moons use
mean elements in their parent's equatorial-ish frame; that frame choice is
INVENTED too.
"""

from __future__ import annotations

import math

_MU_SUN = 1.32712440018e11


def _period_h(a_km: float, mu: float) -> float:
    return 2.0 * math.pi * math.sqrt(a_km**3 / mu) / 3600.0


def _el(a, e, i, raan, argp, m0, parent, mu_parent):
    return {
        "semi_major_axis_km": a,
        "eccentricity": e,
        "inclination_deg": i,
        "lon_asc_node_deg": raan,
        "arg_periapsis_deg": argp,
        "mean_anomaly_epoch_deg": m0,
        "orbital_period_hours": round(_period_h(a, mu_parent), 4),
        "parent": parent,
    }


AU = 149_597_870.7
MU_EARTH = 398_600.4418
MU_MARS = 42_828.37
MU_JUPITER = 126_686_534.0

# id -> {name, mu_km3_s2, radius_km, orbital_elements}
BODY_ELEMENTS: dict[str, dict] = {
    "sun": {"name": "Sun", "mu_km3_s2": _MU_SUN, "radius_km": 695_700.0, "orbital_elements": None},
    # Planets (approx. J2000 mean elements; INVENTED for this mock).
    "mercury": {"name": "Mercury", "mu_km3_s2": 22_032.09, "radius_km": 2439.7,
                "orbital_elements": _el(0.387098 * AU, 0.205630, 7.005, 48.331, 29.124, 174.796, "sun", _MU_SUN)},
    "venus": {"name": "Venus", "mu_km3_s2": 324_859.0, "radius_km": 6051.8,
              "orbital_elements": _el(0.723332 * AU, 0.006772, 3.39458, 76.680, 54.884, 50.115, "sun", _MU_SUN)},
    "earth": {"name": "Earth", "mu_km3_s2": MU_EARTH, "radius_km": 6371.0,
              "orbital_elements": _el(1.000001 * AU, 0.016709, 0.00005, -11.26064, 114.20783, 358.617, "sun", _MU_SUN)},
    "mars": {"name": "Mars", "mu_km3_s2": MU_MARS, "radius_km": 3389.5,
             "orbital_elements": _el(1.523679 * AU, 0.0934, 1.850, 49.558, 286.502, 19.412, "sun", _MU_SUN)},
    "jupiter": {"name": "Jupiter", "mu_km3_s2": MU_JUPITER, "radius_km": 69_911.0,
                "orbital_elements": _el(5.2044 * AU, 0.0489, 1.303, 100.464, 273.867, 20.020, "sun", _MU_SUN)},
    "belt_ceres": {"name": "1 Ceres", "mu_km3_s2": 62.6325, "radius_km": 469.7,
                   "orbital_elements": _el(2.7675 * AU, 0.0760, 10.594, 80.305, 73.597, 77.372, "sun", _MU_SUN)},
    "belt_vesta": {"name": "4 Vesta", "mu_km3_s2": 17.288, "radius_km": 262.7,
                   "orbital_elements": _el(2.3615 * AU, 0.0887, 7.142, 103.851, 151.198, 205.548, "sun", _MU_SUN)},
    "belt_psyche": {"name": "16 Psyche", "mu_km3_s2": 1.53, "radius_km": 111.0,
                    "orbital_elements": _el(2.924 * AU, 0.134, 3.096, 150.04, 229.0, 125.0, "sun", _MU_SUN)},
    # Moons.
    "moon": {"name": "Moon", "mu_km3_s2": 4904.8695, "radius_km": 1737.4,
             "orbital_elements": _el(384_400.0, 0.0549, 5.145, 125.08, 318.15, 135.27, "earth", MU_EARTH)},
    "mars_phobos": {"name": "Phobos", "mu_km3_s2": 0.0007087, "radius_km": 11.27,
                    "orbital_elements": _el(9_376.0, 0.0151, 1.093, 16.946, 157.116, 91.059, "mars", MU_MARS)},
    "mars_deimos": {"name": "Deimos", "mu_km3_s2": 0.0000962, "radius_km": 6.2,
                    "orbital_elements": _el(23_463.2, 0.00033, 0.93, 49.0, 260.7, 325.329, "mars", MU_MARS)},
    "jupiter_io": {"name": "Io", "mu_km3_s2": 5959.916, "radius_km": 1821.6,
                   "orbital_elements": _el(421_700.0, 0.0041, 0.050, 43.977, 84.129, 342.021, "jupiter", MU_JUPITER)},
    "jupiter_europa": {"name": "Europa", "mu_km3_s2": 3202.739, "radius_km": 1560.8,
                       "orbital_elements": _el(671_034.0, 0.009, 0.470, 219.106, 88.970, 171.016, "jupiter", MU_JUPITER)},
    "jupiter_ganymede": {"name": "Ganymede", "mu_km3_s2": 9887.834, "radius_km": 2634.1,
                         "orbital_elements": _el(1_070_412.0, 0.0013, 0.200, 63.552, 192.417, 317.540, "jupiter", MU_JUPITER)},
    "jupiter_callisto": {"name": "Callisto", "mu_km3_s2": 7179.289, "radius_km": 2410.3,
                         "orbital_elements": _el(1_882_709.0, 0.0074, 0.192, 298.848, 52.643, 181.408, "jupiter", MU_JUPITER)},
}


def parent_of(body_id: str) -> str | None:
    el = BODY_ELEMENTS[body_id]["orbital_elements"]
    return el["parent"] if el else None


def mu_of(body_id: str) -> float:
    return BODY_ELEMENTS[body_id]["mu_km3_s2"]
