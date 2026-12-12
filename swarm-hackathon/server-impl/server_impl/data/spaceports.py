"""The 50 rotating Earth spaceports served in /v1/catalog .earth_spaceports[].

Documented (docs_physics §2): the field list (id, name, region, archetype,
lat_deg, lon_deg, elevation_m, min_azimuth_deg, max_azimuth_deg,
manufacturing_cost_mult, propellant_cost_mult, base_clear_weather_prob), the
count (50), and Cape Canaveral's record from the quickstart
(lat 28.57, corridor 35..120). Kourou and Alcântara are named as equatorial
sites.

INVENTED: the choice of the other sites (real launch sites, real approximate
lat/lon/elevation), every other azimuth corridor, archetype, cost multiplier
and clear-weather probability, and HOME_SPACEPORT_ROTATION.
"""

from __future__ import annotations

# (id_suffix, name, region, archetype, lat, lon, elev_m, min_az, max_az, mfg_mult, prop_mult, clear_prob)
# Everything except Cape Canaveral's lat/corridor is INVENTED (real coordinates, invented corridors/costs).
# All corridors satisfy 0 <= min <= max <= 360 so naive linear scans (cookbook) work.
_ROWS: list[tuple] = [
    ("cape_canaveral", "Cape Canaveral SFS", "north_america", "coastal", 28.57, -80.65, 3, 35.0, 120.0, 1.00, 1.00, 0.78),
    ("kennedy_lc39", "Kennedy Space Center LC-39", "north_america", "coastal", 28.61, -80.60, 3, 35.0, 115.0, 1.04, 1.00, 0.78),
    ("vandenberg", "Vandenberg SFB", "north_america", "polar_coastal", 34.74, -120.57, 112, 147.0, 235.0, 1.06, 1.03, 0.82),
    ("wallops", "Wallops Flight Facility", "north_america", "coastal", 37.84, -75.48, 3, 38.0, 135.0, 0.98, 1.02, 0.72),
    ("starbase", "Starbase Boca Chica", "north_america", "coastal", 25.99, -97.16, 2, 60.0, 115.0, 0.92, 0.95, 0.80),
    ("kodiak", "Pacific Spaceport Complex Alaska", "north_america", "polar_coastal", 57.43, -152.34, 50, 110.0, 220.0, 1.12, 1.10, 0.55),
    ("spaceport_america", "Spaceport America", "north_america", "inland", 32.99, -106.97, 1400, 40.0, 140.0, 0.95, 1.06, 0.88),
    ("nova_scotia", "Spaceport Nova Scotia", "north_america", "polar_coastal", 45.31, -61.01, 20, 120.0, 210.0, 1.08, 1.05, 0.60),
    ("kwajalein", "Reagan Test Site Kwajalein", "oceania", "equatorial_island", 9.05, 167.74, 3, 40.0, 130.0, 1.25, 1.30, 0.70),
    ("kourou", "Guiana Space Centre Kourou", "south_america", "equatorial", 5.24, -52.77, 10, 0.0, 100.0, 1.05, 1.02, 0.74),
    ("alcantara", "Alcântara Launch Center", "south_america", "equatorial", -2.34, -44.42, 40, 0.0, 100.0, 0.94, 0.97, 0.76),
    ("baikonur", "Baikonur Cosmodrome", "central_asia", "inland", 45.92, 63.34, 90, 34.0, 100.0, 0.88, 0.92, 0.84),
    ("plesetsk", "Plesetsk Cosmodrome", "europe", "polar_inland", 62.93, 40.58, 130, 0.0, 70.0, 0.90, 0.94, 0.62),
    ("vostochny", "Vostochny Cosmodrome", "east_asia", "inland", 51.88, 128.33, 250, 10.0, 110.0, 0.93, 0.95, 0.70),
    ("kapustin_yar", "Kapustin Yar", "europe", "inland", 48.59, 45.72, 20, 60.0, 110.0, 0.87, 0.93, 0.80),
    ("yasny", "Yasny (Dombarovsky)", "central_asia", "inland", 51.21, 59.85, 320, 40.0, 120.0, 0.85, 0.92, 0.82),
    ("jiuquan", "Jiuquan Satellite Launch Center", "east_asia", "desert", 40.96, 100.29, 1000, 95.0, 200.0, 0.82, 0.90, 0.90),
    ("taiyuan", "Taiyuan Satellite Launch Center", "east_asia", "polar_inland", 38.85, 111.61, 1500, 120.0, 200.0, 0.84, 0.91, 0.80),
    ("xichang", "Xichang Satellite Launch Center", "east_asia", "inland", 28.25, 102.03, 1800, 85.0, 130.0, 0.83, 0.92, 0.72),
    ("wenchang", "Wenchang Space Launch Site", "east_asia", "coastal", 19.61, 110.95, 15, 70.0, 150.0, 0.86, 0.93, 0.70),
    ("haiyang", "Haiyang Sea Launch Port", "east_asia", "sea_platform", 34.94, 121.20, 0, 80.0, 180.0, 0.88, 0.95, 0.66),
    ("tanegashima", "Tanegashima Space Center", "east_asia", "coastal", 30.40, 130.97, 20, 80.0, 160.0, 1.10, 1.08, 0.66),
    ("uchinoura", "Uchinoura Space Center", "east_asia", "coastal", 31.25, 131.08, 230, 80.0, 150.0, 1.12, 1.10, 0.64),
    ("naro", "Naro Space Center", "east_asia", "coastal", 34.43, 127.54, 100, 150.0, 190.0, 1.07, 1.06, 0.68),
    ("sohae", "Sohae Satellite Launching Station", "east_asia", "coastal", 39.66, 124.71, 30, 170.0, 200.0, 0.95, 1.00, 0.72),
    ("sriharikota", "Satish Dhawan Space Centre", "south_asia", "coastal", 13.72, 80.23, 5, 100.0, 140.0, 0.80, 0.88, 0.70),
    ("kulasekarapattinam", "Kulasekarapattinam Spaceport", "south_asia", "coastal", 8.43, 78.06, 5, 150.0, 200.0, 0.79, 0.88, 0.74),
    ("thumba", "Thumba Equatorial Rocket Launching Station", "south_asia", "equatorial", 8.53, 76.87, 5, 220.0, 280.0, 0.82, 0.90, 0.68),
    ("sonmiani", "Sonmiani Spaceport", "south_asia", "coastal", 25.19, 66.75, 10, 180.0, 250.0, 0.88, 0.94, 0.86),
    ("semnan", "Semnan Spaceport", "middle_east", "desert", 35.23, 53.92, 1000, 120.0, 160.0, 0.90, 0.85, 0.88),
    ("shahroud", "Shahroud Space Center", "middle_east", "desert", 36.20, 55.33, 1100, 110.0, 160.0, 0.91, 0.86, 0.87),
    ("palmachim", "Palmachim Airbase", "middle_east", "coastal", 31.88, 34.68, 30, 260.0, 300.0, 1.15, 1.10, 0.86),
    ("hammaguir", "Hammaguir Range", "africa", "desert", 30.78, -3.06, 700, 70.0, 130.0, 0.90, 0.95, 0.92),
    ("malindi", "Broglio Space Center Malindi", "africa", "equatorial_sea_platform", -2.94, 40.21, 0, 50.0, 120.0, 0.97, 1.04, 0.72),
    ("andoya", "Andøya Spaceport", "europe", "polar_coastal", 69.29, 16.02, 20, 0.0, 30.0, 1.18, 1.12, 0.52),
    ("esrange", "Esrange Space Center", "europe", "polar_inland", 67.89, 21.10, 330, 0.0, 40.0, 1.16, 1.12, 0.58),
    ("saxavord", "SaxaVord Spaceport", "europe", "polar_coastal", 60.82, -0.78, 60, 0.0, 30.0, 1.20, 1.14, 0.48),
    ("sutherland", "Space Hub Sutherland", "europe", "polar_coastal", 58.51, -4.51, 100, 0.0, 25.0, 1.19, 1.13, 0.50),
    ("santa_maria", "Santa Maria Spaceport Azores", "europe", "island", 36.97, -25.15, 80, 90.0, 210.0, 1.10, 1.08, 0.64),
    ("el_hierro", "El Hierro Launch Site", "europe", "island", 27.75, -18.00, 100, 90.0, 200.0, 1.11, 1.08, 0.70),
    ("mahia", "Rocket Lab LC-1 Mahia", "oceania", "coastal", -39.26, 177.86, 50, 30.0, 140.0, 1.02, 1.05, 0.62),
    ("woomera", "Woomera Test Range", "oceania", "desert", -30.95, 136.50, 160, 0.0, 30.0, 0.98, 1.06, 0.92),
    ("whalers_way", "Whalers Way Orbital Launch Complex", "oceania", "polar_coastal", -34.94, 135.65, 60, 150.0, 200.0, 1.00, 1.07, 0.70),
    ("arnhem", "Arnhem Space Centre", "oceania", "equatorial", -12.37, 136.81, 20, 20.0, 110.0, 1.03, 1.09, 0.76),
    ("bowen", "Bowen Orbital Spaceport", "oceania", "coastal", -19.95, 148.11, 10, 20.0, 120.0, 1.04, 1.08, 0.74),
    ("koonibba", "Koonibba Test Range", "oceania", "desert", -31.88, 133.43, 90, 330.0, 360.0, 0.97, 1.06, 0.90),
    ("biak", "Biak Spaceport", "oceania", "equatorial_island", -1.00, 136.00, 20, 20.0, 120.0, 0.96, 1.05, 0.68),
    ("odyssey_equator", "Equatorial Pacific Sea Platform", "oceania", "sea_platform", 0.00, -154.00, 0, 45.0, 135.0, 1.20, 1.25, 0.72),
    ("kiritimati", "Kiritimati Launch Site", "oceania", "equatorial_island", 1.87, -157.43, 3, 45.0, 120.0, 1.22, 1.28, 0.78),
    ("svalrak", "SvalRak Ny-Ålesund", "europe", "polar_coastal", 78.93, 11.85, 10, 0.0, 30.0, 1.30, 1.25, 0.40),
]

SPACEPORTS: list[dict] = [
    {
        "id": f"earth_{r[0]}",
        "name": r[1],
        "region": r[2],
        "archetype": r[3],
        "lat_deg": r[4],
        "lon_deg": r[5],
        "elevation_m": float(r[6]),
        "min_azimuth_deg": r[7],
        "max_azimuth_deg": r[8],
        "manufacturing_cost_mult": r[9],
        "propellant_cost_mult": r[10],
        "base_clear_weather_prob": r[11],
    }
    for r in _ROWS
]

SPACEPORTS_BY_ID: dict[str, dict] = {s["id"]: s for s in SPACEPORTS}

assert len(SPACEPORTS) == 50, len(SPACEPORTS)

# INVENTED: order in which newly registered companies are assigned a home spaceport.
HOME_SPACEPORT_ROTATION: list[str] = [
    "earth_cape_canaveral",
    "earth_kourou",
    "earth_baikonur",
    "earth_vandenberg",
    "earth_alcantara",
    "earth_wenchang",
    "earth_sriharikota",
    "earth_tanegashima",
    "earth_mahia",
    "earth_starbase",
    "earth_jiuquan",
    "earth_wallops",
    "earth_andoya",
    "earth_arnhem",
    "earth_kwajalein",
    "earth_esrange",
] + [s["id"] for s in SPACEPORTS if s["id"] not in {
    "earth_cape_canaveral", "earth_kourou", "earth_baikonur", "earth_vandenberg", "earth_alcantara",
    "earth_wenchang", "earth_sriharikota", "earth_tanegashima", "earth_mahia", "earth_starbase",
    "earth_jiuquan", "earth_wallops", "earth_andoya", "earth_arnhem", "earth_kwajalein", "earth_esrange",
}]


def azimuth_in_corridor(spaceport: dict, az_deg: float) -> bool:
    """Corridor check that handles wrap-around corridors (min > max, e.g. 345..100)."""
    lo, hi = spaceport["min_azimuth_deg"] % 360.0, spaceport["max_azimuth_deg"] % 360.0
    a = az_deg % 360.0
    if lo <= hi:
        return lo <= a <= hi
    return a >= lo or a <= hi
