"""Thermal bus, cryogenics and battery primitives (docs_physics §5).

Documented formulas:
    Q_rad  = P_rad_cap * louver(T_bus) * (T_bus^4 - T_sink^4) / 9.190e9
    louver = clamp((T_bus - 268) / 18, 0.045, 1.0)
    Q_mli  = (0.011 + 0.00075 * m_proxy) * (T_bus - T_env)
    COP_i  = clamp(0.28 * T_boil_i / max(15, T_hot - T_boil_i), 0.005, 1.20)
    P_zbo  = Q_leak / COP
    battery derate below 238 K: 1 / (1 + 0.22 d + 0.045 d^2), d = 238 - T_bus
    bus limits: freeze < 218 K, nominal 238..345 K, thermal throttle 345..410 K,
                runaway > 395 K (-28 % health / tick)
    cryocooler rejects 1.15 * cryocooler_kw into the bus radiator
    relief valves vent above 285 kPa (H_fg = 59.2 / 123.9 / 141.7 kWh/t)

The tick is integrated in 8 substeps (docs: "8 substeps/tick").

INVENTED (README): bus heat capacity, thermal-throttle duty scaling, tank heat
leak coefficients, ullage pressure model.
"""

from __future__ import annotations

from .constants import CRYO_BOIL_K, CRYO_HFG_KWH_PER_T, CRYO_RELIEF_KPA, SIM_HOURS_PER_TICK

SUBSTEPS = 8
SUBSTEP_HOURS = SIM_HOURS_PER_TICK / SUBSTEPS
BUS_HEAT_CAPACITY_KWH_PER_K = 25.0          # INVENTED
TANK_LEAK_KW_PER_K = {"lox": 0.012, "lh2": 0.020, "lch4": 0.010}  # INVENTED
ULLAGE_KPA_PER_BOILOFF_FRACTION = 400.0     # INVENTED: kPa rise per (boiled t / tank t)
COOLANT_LOOP_FACTOR = {"stowed": 0.12, "loop_a": 0.60, "loop_b": 0.60, "dual": 1.00}  # INVENTED
COOLANT_LOOP_CODES = {0: "stowed", 1: "loop_a", 2: "loop_b", 3: "dual"}


def louver(t_bus: float) -> float:
    return min(1.0, max(0.045, (t_bus - 268.0) / 18.0))


def radiator_rejection_kw(p_rad_cap_kw: float, t_bus: float, t_sink: float, loop_factor: float = 1.0) -> float:
    return p_rad_cap_kw * loop_factor * louver(t_bus) * (t_bus ** 4 - t_sink ** 4) / 9.190e9


def mli_leak_kw(m_proxy: float, t_bus: float, t_env: float) -> float:
    return (0.011 + 0.00075 * m_proxy) * (t_bus - t_env)


def carnot_cop(t_boil: float, t_hot: float) -> float:
    return min(1.20, max(0.005, 0.28 * t_boil / max(15.0, t_hot - t_boil)))


def zbo_power_kw(q_leak_kw: float, t_boil: float, t_hot: float) -> float:
    return q_leak_kw / carnot_cop(t_boil, t_hot)


def battery_derate(t_bus: float) -> float:
    if t_bus >= 238.0:
        return 1.0
    d = 238.0 - t_bus
    return 1.0 / (1.0 + 0.22 * d + 0.045 * d * d)


def thermal_throttle(t_bus: float) -> float:
    """Duty multiplier in the 345..410 K thermal-throttle band (INVENTED linear)."""
    if t_bus <= 345.0:
        return 1.0
    if t_bus >= 410.0:
        return 0.0
    return (410.0 - t_bus) / 65.0


def normalize_coolant(v) -> str:
    if isinstance(v, bool):
        return "dual"
    if isinstance(v, (int, float)):
        return COOLANT_LOOP_CODES.get(int(v), "dual")
    if isinstance(v, str) and v in COOLANT_LOOP_FACTOR:
        return v
    return "dual"


def bus_substep(t_bus: float, heat_in_kw: float, p_rad_cap_kw: float, t_sink: float, m_proxy: float, t_env: float,
                loop_factor: float, hours: float = SUBSTEP_HOURS,
                heat_capacity: float = BUS_HEAT_CAPACITY_KWH_PER_K) -> tuple[float, float]:
    """Advance the bus temperature one substep. Returns (new_T, heat_rejected_kw)."""
    q_rad = radiator_rejection_kw(p_rad_cap_kw, t_bus, t_sink, loop_factor)
    q_mli = mli_leak_kw(m_proxy, t_bus, t_env)
    rejected = q_rad + q_mli
    t_new = t_bus + (heat_in_kw - rejected) * hours / heat_capacity
    return max(3.0, t_new), rejected


def cryo_substep(tanks: dict, ullage: dict, t_hot: float, cryo_kw: float, hours: float = SUBSTEP_HOURS) -> dict:
    """Boil-off + active ZBO for lox/lh2/lch4 tanks.

    tanks: {"lox": t, ...} ; ullage: {"lox": kPa, ...} (mutated).
    Returns {"vented_t": {...}, "zbo_cooling_kw": float}.
    """
    leaks = {}
    for k, mass in tanks.items():
        if mass > 1e-6:
            leaks[k] = TANK_LEAK_KW_PER_K[k] * max(0.0, t_hot - CRYO_BOIL_K[k])
    total_leak = sum(leaks.values())
    vented = {}
    cooling_used = 0.0
    for k, q_leak in leaks.items():
        share = cryo_kw * (q_leak / total_leak) if total_leak > 0 else 0.0
        cooling = share * carnot_cop(CRYO_BOIL_K[k], t_hot)
        cooling_used += min(cooling, q_leak)
        net_kw = q_leak - cooling
        boil_t = net_kw * hours / CRYO_HFG_KWH_PER_T[k]
        if boil_t > 0:
            ullage[k] = ullage.get(k, 120.0) + boil_t / max(tanks[k], 0.5) * ULLAGE_KPA_PER_BOILOFF_FRACTION
        else:
            ullage[k] = max(100.0, ullage.get(k, 120.0) + boil_t / max(tanks[k], 0.5) * ULLAGE_KPA_PER_BOILOFF_FRACTION)
        if ullage[k] > CRYO_RELIEF_KPA:
            excess = (ullage[k] - CRYO_RELIEF_KPA) / ULLAGE_KPA_PER_BOILOFF_FRACTION * max(tanks[k], 0.5)
            excess = min(excess, tanks[k])
            tanks[k] -= excess
            vented[k] = vented.get(k, 0.0) + excess
            ullage[k] = CRYO_RELIEF_KPA
    return {"vented_t": vented, "zbo_cooling_kw": cooling_used}


__all__ = [
    "SUBSTEPS", "SUBSTEP_HOURS", "louver", "radiator_rejection_kw", "mli_leak_kw", "carnot_cop", "zbo_power_kw",
    "battery_derate", "thermal_throttle", "normalize_coolant", "bus_substep", "cryo_substep", "COOLANT_LOOP_FACTOR",
]
