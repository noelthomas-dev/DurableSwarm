"""INVENTED "2026 space_catalog" (catalog key named in docs_protocol §3.1).

The docs only say /v1/catalog includes a "2026 space_catalog". The entries
below are real-world-ish objects with rounded orbits, included so clients
have something to parse. None of it affects the simulation.
"""

from __future__ import annotations

SPACE_CATALOG: list[dict] = [  # INVENTED
    {"id": "iss", "name": "International Space Station", "operator": "multinational", "kind": "station",
     "node_hint": "leo_return", "altitude_km": 415.0, "inclination_deg": 51.64, "mass_t": 420.0},
    {"id": "tiangong", "name": "Tiangong", "operator": "CMSA", "kind": "station",
     "node_hint": "leo_freeflyer", "altitude_km": 385.0, "inclination_deg": 41.5, "mass_t": 100.0},
    {"id": "starlink_shell_1", "name": "Starlink Shell 1", "operator": "SpaceX", "kind": "constellation",
     "node_hint": "leo_freeflyer", "altitude_km": 550.0, "inclination_deg": 53.0, "count": 1584},
    {"id": "kuiper_shell_1", "name": "Project Kuiper Shell 1", "operator": "Amazon", "kind": "constellation",
     "node_hint": "leo_freeflyer", "altitude_km": 630.0, "inclination_deg": 51.9, "count": 578},
    {"id": "oneweb", "name": "OneWeb", "operator": "Eutelsat OneWeb", "kind": "constellation",
     "node_hint": "sso_polar", "altitude_km": 1200.0, "inclination_deg": 87.9, "count": 648},
    {"id": "gps_iii", "name": "GPS Block III", "operator": "USSF", "kind": "constellation",
     "node_hint": "meo_ring", "altitude_km": 20200.0, "inclination_deg": 55.0, "count": 31},
    {"id": "galileo", "name": "Galileo", "operator": "EUSPA", "kind": "constellation",
     "node_hint": "meo_ring", "altitude_km": 23222.0, "inclination_deg": 56.0, "count": 28},
    {"id": "goes_19", "name": "GOES-19", "operator": "NOAA", "kind": "satellite",
     "node_hint": "geo_ring", "altitude_km": 35786.0, "inclination_deg": 0.1, "mass_t": 5.2},
    {"id": "jwst", "name": "James Webb Space Telescope", "operator": "NASA/ESA/CSA", "kind": "observatory",
     "node_hint": "sel2_station", "altitude_km": None, "inclination_deg": None, "mass_t": 6.2},
    {"id": "lro", "name": "Lunar Reconnaissance Orbiter", "operator": "NASA", "kind": "satellite",
     "node_hint": "llo_depot", "altitude_km": 50.0, "inclination_deg": 90.0, "mass_t": 1.9},
    {"id": "debris_leo_band", "name": "Tracked LEO debris band", "operator": None, "kind": "debris",
     "node_hint": "leo_freeflyer", "altitude_km": 800.0, "inclination_deg": 98.0, "count": 27000},
]
