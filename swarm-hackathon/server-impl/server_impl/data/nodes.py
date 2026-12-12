"""Orbital and surface nodes (/v1/catalog .nodes[]).

Documented: the six Earth orbital shells (docs_physics §2 and sim page
"Earth Orbital Shells"): id, altitude, semi-major axis, inclination, market
hub flag; sunlit duty-cycle ranges (docs §5: ~0.66 LEO, ~0.86 MEO,
~0.88..0.98 SSO, ~0.96..0.995 GEO, ~0.60 LLO, ~0.66 LMO, 1.00 SEL-1/EML-4/
Gateway); radiative sink temperatures (40 K PSR, 95..112 K Jovian, 112..135 K
belt, 165..212 K MEO/GEO/halo/SEL-1, 245..265 K sunlit LEO); node ids
shackleton_rim, farside_relay, mars_jezero, llo_depot named in the docs; the
public catalog carries strictly zero deposits/quirks.

INVENTED: every off-Earth node beyond those names, all of their numbers, and
the hidden `deposits` / `quirks` / `survey_quirk` fields (server-only, revealed
via assay_discovery and recon_geoscan; stripped by `public_node`).
"""

from __future__ import annotations

R_EARTH = 6371.0


def _earth_shell(id_, name, alt, sma, inc, hub, sunlit, t_sink, role):
    return {
        "id": id_, "name": name, "kind": "earth_orbit", "body_id": "earth", "parent_body": "earth",
        "altitude_km": alt, "semi_major_axis_km": sma, "inclination_deg": inc, "lat_deg": None, "lon_deg": None,
        "market_hub": hub, "sunlit_fraction": sunlit, "t_sink_k": t_sink, "microgravity": True,
        "typical_role": role, "deposits": {}, "quirks": [],
    }


def _node(id_, name, kind, body, parent, *, alt=None, sma=None, inc=None, lat=None, lon=None,
          hub=False, sunlit=0.5, t_sink=200.0, micro=False, deposits=None, quirks=None):
    return {
        "id": id_, "name": name, "kind": kind, "body_id": body, "parent_body": parent,
        "altitude_km": alt, "semi_major_axis_km": sma, "inclination_deg": inc, "lat_deg": lat, "lon_deg": lon,
        "market_hub": hub, "sunlit_fraction": sunlit, "t_sink_k": t_sink, "microgravity": micro,
        "typical_role": None, "deposits": deposits or {}, "quirks": quirks or [],
    }


NODES: list[dict] = [
    # --- Documented Earth shells (alt/sma/inc/hub documented; sunlit & t_sink from §5 ranges) ---
    _earth_shell("leo_equatorial", "LEO Equatorial", 400.0, 6778.0, 2.5, True, 0.66, 255.0,
                 "Equatorial launches (Kourou, Alcântara) and low-inclination depots"),
    _earth_shell("leo_return", "LEO Return", 400.0, 6778.0, 51.64, True, 0.66, 255.0,
                 "Mid-latitude first orbit, zero-g foundries, and Earth return"),
    _earth_shell("leo_freeflyer", "LEO Free-Flyer", 560.0, 6938.0, 28.5, False, 0.66, 250.0,
                 "US coastal azimuths and quiet microgravity assembly"),
    _earth_shell("sso_polar", "Sun-Synchronous Polar", 620.0, 6998.0, 97.6, True, 0.93, 245.0,
                 "88% to 98% sunlit orbits for compute and beamed power"),
    _earth_shell("meo_ring", "MEO Ring", 20200.0, 26578.0, 55.0, True, 0.86, 190.0,
                 "86% sunlit, 0.88 power-beaming coupling, and relay hubs"),
    _earth_shell("geo_ring", "GEO Ring", 35786.0, 42164.0, 0.2, True, 0.98, 175.0,
                 "96% to 99.5% sunlit with 1.00 solar_power_transmitter coupling"),
    # --- Moon (INVENTED numbers; llo_depot / shackleton_rim / farside_relay named in docs) ---
    _node("llo_depot", "Low Lunar Orbit Depot", "lunar_orbit", "moon", "moon", alt=100.0, sma=1837.4, inc=90.0,
          hub=True, sunlit=0.60, t_sink=200.0, micro=True),
    _node("moon_gateway", "Lunar Gateway (NRHO)", "lunar_orbit", "moon", "moon", alt=3000.0, sma=4737.4, inc=90.0,
          hub=True, sunlit=1.00, t_sink=190.0, micro=True),
    _node("shackleton_rim", "Shackleton Crater Rim", "surface", "moon", "moon", lat=-89.4, lon=122.0,
          sunlit=0.86, t_sink=40.0,
          deposits={"water_ice": 0.058, "regolith": 0.92, "rare_earths": 0.004},
          quirks=["polar_perpetual_ridge", "psr_cold_trap"]),
    _node("farside_relay", "Lunar Far-Side Relay Site", "surface", "moon", "moon", lat=5.0, lon=180.0,
          sunlit=0.50, t_sink=95.0,
          deposits={"regolith": 0.88, "thorium_isotopes": 0.002, "rare_earths": 0.006},
          quirks=["radio_quiet_zone"]),
    _node("mare_tranquillitatis", "Mare Tranquillitatis", "surface", "moon", "moon", lat=8.5, lon=31.4,
          sunlit=0.50, t_sink=100.0,
          deposits={"regolith": 0.95, "metals": 0.08, "silicon": 0.12},
          quirks=["ilmenite_rich"]),
    # --- Earth-Moon & Sun-Earth Lagrange (INVENTED) ---
    _node("eml1_halo", "Earth-Moon L1 Halo", "lagrange", "eml1", "earth", sma=326_400.0, inc=5.1,
          hub=True, sunlit=0.99, t_sink=190.0, micro=True),
    _node("eml2_halo", "Earth-Moon L2 Halo", "lagrange", "eml2", "earth", sma=448_900.0, inc=5.1,
          hub=False, sunlit=0.99, t_sink=185.0, micro=True),
    _node("eml4_hub", "Earth-Moon L4 Hub", "lagrange", "eml4", "earth", sma=384_400.0, inc=5.1,
          hub=False, sunlit=1.00, t_sink=180.0, micro=True),
    _node("eml5_hub", "Earth-Moon L5 Hub", "lagrange", "eml5", "earth", sma=384_400.0, inc=5.1,
          hub=False, sunlit=1.00, t_sink=180.0, micro=True),
    _node("sel1_station", "Sun-Earth L1 Station", "lagrange", "sel1", "sun", sma=1_500_000.0,
          hub=False, sunlit=1.00, t_sink=200.0, micro=True),
    _node("sel2_station", "Sun-Earth L2 Station", "lagrange", "sel2", "sun", sma=1_500_000.0,
          hub=False, sunlit=0.99, t_sink=165.0, micro=True),
    # --- Mars (INVENTED; mars_jezero named in docs) ---
    _node("lmo_depot", "Low Mars Orbit Depot", "planet_orbit", "mars", "mars", alt=250.0, sma=3639.5, inc=25.0,
          hub=True, sunlit=0.66, t_sink=210.0, micro=True),
    _node("mars_jezero", "Jezero Crater", "surface", "mars", "mars", lat=18.4, lon=77.5, sunlit=0.50, t_sink=210.0,
          deposits={"regolith": 0.90, "water_ice": 0.015, "metals": 0.05, "silicon": 0.10},
          quirks=["co2_atmosphere", "dust_storms"]),
    _node("phobos_base", "Phobos Stickney Base", "asteroid_surface", "mars_phobos", "mars", lat=1.0, lon=-49.0,
          sunlit=0.70, t_sink=150.0, micro=True,
          deposits={"regolith": 0.94, "water_ice": 0.01, "metals": 0.06},
          quirks=["microgravity_anchor_required"]),
    # --- Venus / Mercury (INVENTED) ---
    _node("venus_orbit", "Venus Orbit", "planet_orbit", "venus", "venus", alt=300.0, sma=6351.8, inc=10.0,
          hub=False, sunlit=0.62, t_sink=260.0, micro=True),
    _node("mercury_orbit", "Mercury Orbit", "planet_orbit", "mercury", "mercury", alt=150.0, sma=2589.7, inc=80.0,
          hub=False, sunlit=0.70, t_sink=280.0, micro=True),
    # --- Main belt (INVENTED) ---
    _node("ceres_orbit", "Ceres Orbit", "asteroid_orbit", "belt_ceres", "belt_ceres", alt=50.0, sma=519.7, inc=80.0,
          hub=False, sunlit=0.85, t_sink=125.0, micro=True),
    _node("ceres_surface", "Occator Crater, Ceres", "asteroid_surface", "belt_ceres", "belt_ceres", lat=19.8, lon=-120.7,
          sunlit=0.50, t_sink=120.0, micro=False,
          deposits={"water_ice": 0.12, "regolith": 0.80, "rare_earths": 0.01},
          quirks=["brine_deposits"]),
    _node("psyche_surface", "16 Psyche Surface", "asteroid_surface", "belt_psyche", "belt_psyche", lat=0.0, lon=0.0,
          sunlit=0.50, t_sink=118.0, micro=True,
          deposits={"metals": 0.60, "pgms": 0.004, "rare_earths": 0.02, "regolith": 0.30},
          quirks=["metallic_core_exposed", "microgravity_anchor_required"]),
    _node("vesta_orbit", "Vesta Orbit", "asteroid_orbit", "belt_vesta", "belt_vesta", alt=200.0, sma=462.7, inc=85.0,
          hub=False, sunlit=0.85, t_sink=130.0, micro=True),
    # --- Jupiter system (INVENTED) ---
    _node("io_orbit", "Io Orbit", "planet_orbit", "jupiter_io", "jupiter_io", alt=100.0, sma=1921.6, inc=10.0,
          hub=False, sunlit=0.80, t_sink=105.0, micro=True),
    _node("europa_orbit", "Europa Orbit", "planet_orbit", "jupiter_europa", "jupiter_europa", alt=100.0, sma=1660.8, inc=85.0,
          hub=False, sunlit=0.80, t_sink=100.0, micro=True),
    _node("ganymede_surface", "Ganymede Surface", "surface", "jupiter_ganymede", "jupiter_ganymede", lat=10.0, lon=0.0,
          sunlit=0.50, t_sink=98.0,
          deposits={"water_ice": 0.45, "regolith": 0.55}, quirks=["intrinsic_magnetosphere"]),
    _node("callisto_surface", "Callisto Valhalla Basin", "surface", "jupiter_callisto", "jupiter_callisto", lat=15.0, lon=-56.0,
          sunlit=0.50, t_sink=95.0,
          deposits={"water_ice": 0.35, "regolith": 0.60, "rare_earths": 0.008}, quirks=["low_radiation"]),
]

NODES_BY_ID: dict[str, dict] = {n["id"]: n for n in NODES}

EARTH_SHELL_IDS = ["leo_equatorial", "leo_return", "leo_freeflyer", "sso_polar", "meo_ring", "geo_ring"]

_HIDDEN = ("deposits", "quirks")


def public_node(node: dict) -> dict:
    """Catalog view: strictly zero deposits / quirks (docs_protocol §3.1)."""
    return {k: v for k, v in node.items() if k not in _HIDDEN}


def is_surface(node: dict) -> bool:
    return node["kind"] in ("surface", "asteroid_surface")
