"""The 27 ModuleKind values (docs_actions §2) with physical/economic stats.

Documented: the 27 ids and their grouping; vacuum_only for frame_shipyard,
nuclear_core, ntp_thruster, ion_thruster; mass_driver <= 25 t per module per
shot; compute_cluster 180 kWe continuous draw and 4.5 PFLOPs nominal;
solar_power_transmitter orbital coupling (geo 1.00, meo/sso 0.88, LEO 0.62);
the 150 Mbps Earth ground dish.

INVENTED: every dry mass, power, heat rejection, build cost, BOM and capacity
value not listed above. The catalog says "see GET /v1/catalog for exact dry
mass, power draw, heat rejection, vacuum_only flag, and build costs per
module" but does not publish them in the docs.
"""

from __future__ import annotations


def _m(kind, category, dry_t, draw_kw, gen_kw, heat_kw, vacuum_only, cost, bom, desc, **caps):
    d = {
        "kind": kind, "category": category, "dry_mass_t": dry_t, "power_draw_kw": draw_kw,
        "power_gen_kw": gen_kw, "heat_rejection_kw": heat_kw, "vacuum_only": vacuum_only,
        "build_cost_usd": cost, "bom": bom, "description": desc,
    }
    d.update(caps)
    return d


# All numbers INVENTED unless the docstring says otherwise.
_MODULES = [
    # Frames (5)
    _m("frame_static", "frames", 4.0, 1.0, 0.0, 0.0, False, 180_000, {"structural_parts": 3.0, "metals": 1.0},
       "Fixed surface frame for outposts, rigs and pads.", slots=8),
    _m("frame_mobile", "frames", 3.0, 4.0, 0.0, 0.0, False, 260_000, {"structural_parts": 2.0, "metals": 1.0, "avionics": 0.05},
       "Wheeled/legged rover frame.", slots=5),
    _m("frame_orbital", "frames", 2.5, 1.5, 0.0, 0.0, False, 220_000, {"structural_parts": 2.0, "avionics": 0.05},
       "Pressurised orbital bus frame for stations, depots, relays.", slots=10),
    _m("frame_launcher", "frames", 1.2, 0.5, 0.0, 0.0, False, 120_000, {"structural_parts": 1.0, "metals": 0.2},
       "Launch-vehicle interstage/airframe; default frame for design_parametric_vehicle.", slots=6),
    _m("frame_shipyard", "frames", 40.0, 25.0, 0.0, 0.0, True, 6_500_000, {"structural_parts": 30.0, "metals": 10.0, "avionics": 0.5},
       "Vacuum-only orbital shipyard truss (vacuum_only documented).", slots=24),
    # Power & thermal (5)
    _m("solar_array", "power_thermal", 1.0, 0.0, 60.0, 0.0, False, 300_000, {"silicon": 0.6, "metals": 0.3, "structural_parts": 0.1},
       "Deployable array; generation scales with node solar flux and eclipse duty.", area_m2=200.0, kw_per_m2_1au=0.30),
    _m("nuclear_core", "power_thermal", 12.0, 0.0, 400.0, 0.0, True, 9_000_000, {"thorium_isotopes": 0.4, "metals": 8.0, "structural_parts": 3.0},
       "Fission core, vacuum_only (documented).", thermal_kw=1600.0),
    _m("battery_bank", "power_thermal", 2.0, 0.0, 0.0, 0.0, False, 220_000, {"metals": 1.2, "rare_earths": 0.2, "avionics": 0.02},
       "Li-ion bank; derates below 238 K (documented rule).", battery_kwh=1200.0),
    _m("radiator", "power_thermal", 1.5, 0.0, 0.0, 180.0, False, 160_000, {"metals": 1.0, "structural_parts": 0.5},
       "Louvered radiator panel (Stefan-Boltzmann rejection).", area_m2=120.0),
    _m("power_beamer", "power_thermal", 6.0, 30.0, 0.0, 40.0, False, 2_400_000, {"metals": 3.0, "avionics": 0.3, "silicon": 1.0},
       "Wireless microwave/laser power beamer for local grid subscribers.", beam_kw=500.0),
    # Industry (4)
    _m("extractor", "industry", 8.0, 120.0, 0.0, 20.0, False, 1_200_000, {"metals": 5.0, "structural_parts": 2.5, "avionics": 0.1},
       "Drill/excavator; extracts dep_<commodity> at duty_cycle.", extract_t_per_tick=6.0),
    _m("processor", "industry", 10.0, 200.0, 0.0, 30.0, False, 1_800_000, {"metals": 6.0, "structural_parts": 3.0, "avionics": 0.2},
       "Chemical processing plant (electrolysis, Sabatier, smelting).", throughput_t_per_tick=8.0),
    _m("fabricator", "industry", 9.0, 150.0, 0.0, 25.0, False, 2_200_000, {"metals": 5.0, "structural_parts": 3.0, "avionics": 0.4},
       "Additive/subtractive fab for parts, avionics, zero-g goods; enables local builds.", throughput_t_per_tick=2.0),
    _m("shipyard_core", "industry", 18.0, 260.0, 0.0, 40.0, False, 4_800_000, {"metals": 10.0, "structural_parts": 6.0, "avionics": 1.0},
       "Assembly core enabling use_local_fabrication builds and commission_shipyard_build.", build_t_per_tick=12.0),
    # Propulsion & storage (7)
    _m("thruster", "propulsion_storage", 1.5, 0.5, 0.0, 0.0, False, 450_000, {"metals": 1.0, "structural_parts": 0.3, "avionics": 0.02},
       "Chemical in-space engine.", thrust_kn=110.0, isp_vac_s=360.0),
    _m("heavy_booster", "propulsion_storage", 7.0, 0.5, 0.0, 0.0, False, 1_900_000, {"metals": 5.0, "structural_parts": 1.5},
       "High-thrust first-stage engine cluster.", thrust_kn=2200.0, isp_vac_s=350.0),
    _m("ntp_thruster", "propulsion_storage", 9.0, 2.0, 0.0, 30.0, True, 7_500_000, {"metals": 6.0, "thorium_isotopes": 0.2, "structural_parts": 2.0},
       "Nuclear-thermal rocket, vacuum_only (documented; 880 s Isp lh2_ntp).", thrust_kn=330.0, isp_vac_s=880.0),
    _m("ion_thruster", "propulsion_storage", 0.8, 60.0, 0.0, 10.0, True, 1_600_000, {"metals": 0.4, "rare_earths": 0.1, "avionics": 0.05},
       "Hall thruster, vacuum_only (documented; xenon_hall 2900 s, power limited).", thrust_kn=0.004, isp_vac_s=2900.0),
    _m("cargo_bay", "propulsion_storage", 2.0, 0.5, 0.0, 0.0, False, 140_000, {"structural_parts": 1.5, "metals": 0.5},
       "Pressurised/unpressurised cargo volume.", cargo_t=40.0),
    _m("propellant_tank", "propulsion_storage", 3.0, 1.0, 0.0, 0.0, False, 200_000, {"metals": 2.0, "structural_parts": 1.0},
       "Insulated cryogenic tank (ZBO with cryocooler).", tank_t=120.0),
    _m("heatshield", "propulsion_storage", 2.5, 0.0, 0.0, 0.0, False, 380_000, {"structural_parts": 1.0, "silicon": 1.0},
       "Ablative heatshield for atmospheric reentry.", ablator_t=1.2, diameter_m=5.0),
    # Sensors, comms & macro infrastructure (6)
    _m("sensor_suite", "sensors_comms_infra", 0.9, 15.0, 0.0, 5.0, False, 650_000, {"avionics": 0.2, "silicon": 0.2, "metals": 0.3},
       "Multi-spectral imager for scan_surface_swathe (5x5 GeoScanCell grid).", scan_radius_deg_max=25.0),
    _m("comms_relay", "sensors_comms_infra", 1.2, 10.0, 0.0, 5.0, False, 900_000, {"avionics": 0.3, "silicon": 0.2, "metals": 0.5},
       "Optical relay: x1.35 pass bandwidth (documented), far-side/conjunction coverage, DSN fee discount.", relay_boost=1.35),
    _m("landing_pad", "sensors_comms_infra", 15.0, 5.0, 0.0, 0.0, False, 700_000, {"regolith": 10.0, "structural_parts": 4.0},
       "Prepared off-Earth landing pad (leasable via pad_fee_per_landing)."),
    _m("mass_driver", "sensors_comms_infra", 30.0, 50.0, 0.0, 20.0, False, 5_200_000, {"metals": 20.0, "structural_parts": 8.0, "avionics": 0.5},
       "Electromagnetic catapult, <= 25 t per module per shot (documented), 0 t propellant.", max_shot_t=25.0, v_launch_ms=2400.0),
    _m("compute_cluster", "sensors_comms_infra", 6.0, 180.0, 0.0, 180.0, False, 3_500_000, {"avionics": 1.5, "silicon": 2.0, "metals": 1.5},
       "180 kWe continuous, 4.5 PFLOPs nominal (documented); sells into orbital_compute.", pflops=4.5),
    _m("solar_power_transmitter", "sensors_comms_infra", 14.0, 20.0, 0.0, 60.0, False, 6_000_000, {"silicon": 4.0, "metals": 6.0, "avionics": 0.5},
       "Beams power to Earth; coupling geo 1.00 / meo,sso 0.88 / LEO 0.62 (documented).", beam_mwh_per_tick=6.0),
]

MODULES: dict[str, dict] = {m["kind"]: m for m in _MODULES}
MODULE_KINDS: list[str] = list(MODULES)
assert len(MODULES) == 27, len(MODULES)

MODULE_CATEGORIES = {
    "frames": ["frame_static", "frame_mobile", "frame_orbital", "frame_launcher", "frame_shipyard"],
    "power_thermal": ["solar_array", "nuclear_core", "battery_bank", "radiator", "power_beamer"],
    "industry": ["extractor", "processor", "fabricator", "shipyard_core"],
    "propulsion_storage": ["thruster", "heavy_booster", "ntp_thruster", "ion_thruster", "cargo_bay", "propellant_tank", "heatshield"],
    "sensors_comms_infra": ["sensor_suite", "comms_relay", "landing_pad", "mass_driver", "compute_cluster", "solar_power_transmitter"],
}

# Documented: solar_power_transmitter orbital coupling.
SPT_COUPLING = {"geo_ring": 1.00, "meo_ring": 0.88, "sso_polar": 0.88, "leo_equatorial": 0.62, "leo_return": 0.62, "leo_freeflyer": 0.62}

GROUND_DISH_MBPS = 150.0  # documented
