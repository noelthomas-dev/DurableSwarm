"""3-tier ground-station pass & Friis 1/r^2 link model (docs_physics §5).

Documented:
  * each operational Earth ground dish (150 Mbps) rotates 129.6 deg/tick with a
    +-118 deg visibility cone: angular_diff(lon_deg + 129.6*tick, target_ecliptic_lon_deg) <= 118;
  * high_gain_pass: BW_raw = (max(25, dish_mbps) * 1000) / (max(0.015, r_AU)^2 * 400),
    pass_bandwidth_kbps = clamp(BW_raw * (1.35 if relay_boosted else 1.0), floor_kbps, 500000),
    floor_kbps = 25000 for r_AU <= 0.02, 80 deep space;
  * round-trip light lag = ceil(2 * light_time_s / 31104) ticks;
  * low_rate_beacon: 8.0 kbps housekeeping, remote commands go to store-and-forward;
  * occluded_blackout: lunar far side (cos(lat)*cos(lon) < -0.05 or farside_relay) without a
    lunar / L2 / L4 relay, or 3.5 deg solar conjunction without a non-collinear relay.

INVENTED simplifications:
  * Earth surface and Earth-orbit nodes are always high_gain_pass (0 light lag) when the
    company owns any operational dish, else low_rate_beacon.
  * "target_ecliptic_lon_deg" is the geocentric ecliptic longitude of the target's
    body (Moon / planet / Lagrange point) from the J2000 propagator.
  * Relays that count: any company comms_relay at a lunar node, eml2_halo or eml4_hub
    (far side); any relay outside the Earth-orbit shells (conjunction); a relay in the
    target's own system boosts bandwidth x1.35.
"""

from __future__ import annotations

import math

from ..data.nodes import EARTH_SHELL_IDS, NODES_BY_ID
from . import kepler
from .constants import AU_KM, EARTH_ROT_DEG_PER_TICK, LIGHT_SPEED_KMS, SIM_SECONDS_PER_TICK

CONE_DEG = 118.0
BEACON_KBPS = 8.0
MAX_KBPS = 500_000.0
CONJUNCTION_DEG = 3.5
FARSIDE_RELAY_NODES = {"llo_depot", "moon_gateway", "eml2_halo", "eml4_hub"}
NEXT_PASS_SEARCH_TICKS = 64  # INVENTED


def angular_diff_deg(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def _resolve(node) -> tuple[str, dict | None]:
    if isinstance(node, dict):
        return node["id"], node
    return node, NODES_BY_ID.get(node)


def is_earth_local(node_id: str) -> bool:
    return node_id == "earth" or node_id.startswith("earth_") or node_id in EARTH_SHELL_IDS or node_id.startswith("site:earth")


def _geo_vector(node_id: str, tick: float) -> tuple[float, float, float]:
    er, _ = kepler.heliocentric_state_km("earth", tick)
    tr, _ = kepler.heliocentric_state_km(node_id, tick)
    return (tr[0] - er[0], tr[1] - er[1], tr[2] - er[2])


def target_geometry(node_id: str, tick: float) -> dict:
    g = _geo_vector(node_id, tick)
    r_km = math.sqrt(g[0] ** 2 + g[1] ** 2 + g[2] ** 2)
    lon = math.degrees(math.atan2(g[1], g[0])) % 360.0
    er, _ = kepler.heliocentric_state_km("earth", tick)
    sun_dir = (-er[0], -er[1], -er[2])
    sn = math.sqrt(sum(c * c for c in sun_dir))
    sep = 180.0
    if r_km > 1.0:
        cosang = sum(a * b for a, b in zip(g, sun_dir)) / (r_km * sn)
        sep = math.degrees(math.acos(max(-1.0, min(1.0, cosang))))
    return {"r_km": r_km, "r_au": r_km / AU_KM, "ecliptic_lon_deg": lon, "sun_sep_deg": sep}


def friis_kbps(r_au: float, dish_mbps: float = 150.0, relay_boosted: bool = False) -> float:
    bw_raw = (max(25.0, dish_mbps) * 1000.0) / (max(0.015, r_au) ** 2 * 400.0)
    floor = 25_000.0 if r_au <= 0.02 else 80.0
    return max(floor, min(MAX_KBPS, bw_raw * (1.35 if relay_boosted else 1.0)))


def light_lag_ticks(r_km: float) -> int:
    if r_km <= 0.0:
        return 0
    return int(math.ceil(2.0 * (r_km / LIGHT_SPEED_KMS) / SIM_SECONDS_PER_TICK))


def _farside(node_id: str, node: dict | None) -> bool:
    if node_id == "farside_relay":
        return True
    if node is None or node.get("body_id") != "moon" or node.get("lat_deg") is None:
        return False
    lat, lon = math.radians(node["lat_deg"]), math.radians(node["lon_deg"])
    return math.cos(lat) * math.cos(lon) < -0.05


def _system(node_id: str) -> str:
    b = kepler.body_of(node_id)
    if b in ("moon",):
        return "earth_moon"
    el = NODES_BY_ID.get(node_id)
    if el and el.get("parent_body") in ("mars", "jupiter"):
        return el["parent_body"]
    return b


def _occluded(node_id: str, node: dict | None, geom: dict, relay_nodes: set[str]) -> bool:
    if _farside(node_id, node) and not (relay_nodes & FARSIDE_RELAY_NODES):
        return True
    if geom["sun_sep_deg"] <= CONJUNCTION_DEG and geom["r_au"] > 0.02:
        non_collinear = {r for r in relay_nodes if r not in EARTH_SHELL_IDS and _system(r) != _system(node_id)}
        if not non_collinear:
            return True
    return False


def _visible(dish_lons: list[float], tick: int, target_lon: float) -> bool:
    for lon in dish_lons:
        if angular_diff_deg(lon + EARTH_ROT_DEG_PER_TICK * tick, target_lon) <= CONE_DEG:
            return True
    return False


def link_for(dish_lons: list[float], node, tick: int, relay_nodes: set[str] | None = None,
             dish_mbps: float = 150.0) -> dict:
    """Link tier for a company (operational dish longitudes) to a node at `tick`."""
    relay_nodes = set(relay_nodes or ())
    node_id, node_d = _resolve(node)
    if is_earth_local(node_id):
        if dish_lons:
            return {"link_tier": "high_gain_pass", "pass_bandwidth_kbps": MAX_KBPS, "next_pass_tick": tick, "light_lag_ticks": 0}
        return {"link_tier": "low_rate_beacon", "pass_bandwidth_kbps": BEACON_KBPS, "next_pass_tick": None, "light_lag_ticks": 0}
    geom = target_geometry(node_id, tick)
    lag = light_lag_ticks(geom["r_km"])
    boosted = any(_system(r) == _system(node_id) for r in relay_nodes if not is_earth_local(r))
    if _occluded(node_id, node_d, geom, relay_nodes):
        tier = "occluded_blackout"
        kbps = 0.0
    elif dish_lons and _visible(dish_lons, tick, geom["ecliptic_lon_deg"]):
        tier = "high_gain_pass"
        kbps = friis_kbps(geom["r_au"], dish_mbps, boosted)
    else:
        tier = "low_rate_beacon"
        kbps = BEACON_KBPS
    nxt = tick if tier == "high_gain_pass" else next_pass_tick(dish_lons, node_id, tick, relay_nodes)
    return {"link_tier": tier, "pass_bandwidth_kbps": round(kbps, 2), "next_pass_tick": nxt, "light_lag_ticks": lag}


def next_pass_tick(dish_lons: list[float], node, tick: int, relay_nodes: set[str] | None = None) -> int | None:
    relay_nodes = set(relay_nodes or ())
    node_id, node_d = _resolve(node)
    if not dish_lons:
        return None
    for k in range(1, NEXT_PASS_SEARCH_TICKS + 1):
        t = tick + k
        geom = target_geometry(node_id, t)
        if _occluded(node_id, node_d, geom, relay_nodes):
            continue
        if _visible(dish_lons, t, geom["ecliptic_lon_deg"]):
            return t
    return None
