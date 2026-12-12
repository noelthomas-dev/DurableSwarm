"""Propulsion: Isp / nozzle backpressure, stage dry-mass floor, parametric blueprints.

Formulas from docs_physics §3 and §4.2:

    eps_norm = clamp(ln(eps / 8) / ln(15), 0, 1)
    Isp_vac  = Isp_base * (0.91 + 0.13 * eps_norm)
    loss     = clamp((p_amb / 101325) * (0.045 + 0.0072 * eps), 0, 0.72); eta_p = max(0.20, 1 - loss)
    F_max    = N * F_vac * eta_p * thrust_disp;  Isp_eff = Isp_vac * eta_p
    m_dry    = max(0.6, m_prop * tank_frac * (0.82 if vacuum_built else 1) + m_engines
                    + 0.004 * (eps - 8) + m_reusable + 0.45)

StageSpec ranges from docs_actions §3. Build costs are INVENTED (see
`estimate_build_cost`) and tuned so the Starter Lifter Mk-I costs ~$1.6M.
"""

from __future__ import annotations

import math
from copy import deepcopy

from .constants import G0_MS2, PROPELLANTS


class BlueprintError(ValueError):
    """Invalid parametric vehicle spec (-> failed action_receipt / 400 on stands)."""


def eps_norm(eps: float) -> float:
    return min(1.0, max(0.0, math.log(eps / 8.0) / math.log(15.0)))


def isp_vac(propellant: str, eps: float) -> float:
    return PROPELLANTS[propellant]["isp_vac_s"] * (0.91 + 0.13 * eps_norm(eps))


def nozzle_eta(p_amb: float, eps: float) -> float:
    loss = min(0.72, max(0.0, (p_amb / 101_325.0) * (0.045 + 0.0072 * eps)))
    return max(0.20, 1.0 - loss)


def engine_mass_t(propellant: str, f_total_kn: float, n_eng: int) -> float:
    if propellant == "lh2_ntp":
        return 3.2 + f_total_kn / 95.0
    if propellant == "xenon_hall":
        return 0.8 + 0.45 * f_total_kn
    return max(f_total_kn / 1150.0, 0.08 * n_eng)


def stage_dry_mass_floor(stage: dict, vacuum_built: bool = False) -> float:
    prop = stage["propellant"]
    m_prop = float(stage["propellant_mass_t"])
    n = int(stage["engine_count"])
    f_total = n * float(stage["thrust_per_engine_kn"])
    eps = float(stage.get("nozzle_expansion_ratio", 8.0))
    m_reuse = min(4.5, 0.6 + 0.012 * m_prop) if stage.get("reusable") else 0.0
    tank = m_prop * PROPELLANTS[prop]["tank_mass_frac"] * (0.82 if vacuum_built else 1.0)
    return max(0.6, tank + engine_mass_t(prop, f_total, n) + 0.004 * (eps - 8.0) + m_reuse + 0.45)


def validate_stage(stage: dict, idx: int) -> None:
    prop = stage.get("propellant")
    if prop not in PROPELLANTS:
        raise BlueprintError(f"stage {idx}: unknown propellant {prop!r}")
    m = float(stage.get("propellant_mass_t", 0.0))
    n = int(stage.get("engine_count", 0))
    f = float(stage.get("thrust_per_engine_kn", 0.0))
    eps = float(stage.get("nozzle_expansion_ratio", 8.0))
    if prop == "xenon_hall":
        if not 0.05 < m <= 240.0:
            raise BlueprintError(f"stage {idx}: xenon_hall propellant_mass_t must be in (0.05, 240.0]")
        if not 1 <= n <= 12:
            raise BlueprintError(f"stage {idx}: xenon_hall engine_count must be 1..=12")
        if not 0.0 < f <= 0.05:
            raise BlueprintError(f"stage {idx}: xenon_hall thrust_per_engine_kn must be in (0.0, 0.05]")
    else:
        hi = 650.0 if idx == 0 else 320.0
        if not 0.1 < m <= hi:
            raise BlueprintError(f"stage {idx}: propellant_mass_t must be in (0.1, {hi}]")
        if not 1 <= n <= 33:
            raise BlueprintError(f"stage {idx}: engine_count must be 1..=33")
        if not 0.05 < f <= 5000.0:
            raise BlueprintError(f"stage {idx}: thrust_per_engine_kn must be in (0.05, 5000.0]")
        cap = 26_000.0 if idx == 0 else 12_000.0
        if n * f > cap:
            raise BlueprintError(f"stage {idx}: total thrust {n * f:.0f} kN exceeds {cap:.0f} kN")
    if not 8.0 <= eps <= 120.0:
        raise BlueprintError(f"stage {idx}: nozzle_expansion_ratio must be 8.0..=120.0")


# INVENTED cost model (USD). Tuned: Starter Lifter Mk-I ~= $1.6M.
COST_PER_T_DRY = {"kerolox": 9_000.0, "methalox": 10_000.0, "hydrolox": 14_000.0, "lh2_ntp": 60_000.0, "xenon_hall": 90_000.0}
COST_PER_KN = 70.0
COST_REUSABLE_PREMIUM = 0.18
FAIRING_COST_PER_T = 30_000.0
BUS_COST = 120_000.0
INTEGRATION_COST = 150_000.0

# INVENTED mass items not covered by the docs
BUS_MASS_T = 1.4               # avionics + 14 m^2 solar + 12 m^2 radiator bus
FAIRING_MASS_PER_M2 = 0.011    # fairing mass if not given: 0.011 t per m^2 of surface


def estimate_build_cost(bp: dict) -> tuple[float, float]:
    """Return (build_cost_usd, stage1_cost_share)."""
    stage_costs = []
    for st in bp["stages"]:
        c = st["dry_mass_t"] * COST_PER_T_DRY[st["propellant"]] + st["engine_count"] * st["thrust_per_engine_kn"] * COST_PER_KN
        if st.get("reusable"):
            c *= 1.0 + COST_REUSABLE_PREMIUM
        stage_costs.append(c)
    other = INTEGRATION_COST + BUS_COST
    if bp.get("fairing"):
        other += bp["fairing"]["mass_t"] * FAIRING_COST_PER_T
    hs = bp.get("heatshield")
    if hs and hs.get("diameter_m", 0) > 0:
        other += 40_000.0 * hs.get("ablator_mass_t", 0.0) + 60_000.0
    other += sum(m.get("build_cost_usd", 0.0) for m in bp.get("module_specs", []))
    total = sum(stage_costs) + other
    share = (stage_costs[0] / total) if stage_costs else 0.0
    return round(total, 2), round(share, 4)


def finalize_parametric_blueprint(spec: dict) -> dict:
    """Validate a design_parametric_vehicle spec and compute derived fields.

    Input keys (docs_actions §4.1): name, frame?, stages?, fairing?, heatshield?, modules?,
    solar_area_m2?, radiator_area_m2?, cargo_capacity_t?, vacuum_only?.
    """
    bp = deepcopy(spec)
    bp.setdefault("frame", "frame_launcher")
    stages = bp.get("stages") or []
    bp["stages"] = stages
    modules = bp.get("modules") or []
    bp["modules"] = modules
    solar = float(bp.get("solar_area_m2") or 0.0)
    rad = float(bp.get("radiator_area_m2") or 0.0)
    cargo = float(bp.get("cargo_capacity_t") or 0.0)
    nuclear_or_electric = any(s.get("propellant") in ("lh2_ntp", "xenon_hall") for s in stages) or any(
        (m if isinstance(m, str) else m.get("kind")) in ("nuclear_core", "ntp_thruster", "ion_thruster") for m in modules
    )
    auto_vac = cargo > 80 or solar > 300 or rad > 220 or bp["frame"] == "frame_shipyard" or nuclear_or_electric
    bp["vacuum_only"] = bool(bp.get("vacuum_only") or auto_vac)
    vac = bp["vacuum_only"]
    for i, st in enumerate(stages):
        validate_stage(st, i)
        st.setdefault("name", f"Stage-{i + 1}")
        st.setdefault("nozzle_expansion_ratio", 8.0)
        st.setdefault("reusable", False)
        if not st.get("dry_mass_t"):
            st["dry_mass_t"] = round(stage_dry_mass_floor(st, vacuum_built=vac), 4)
        else:
            floor = stage_dry_mass_floor(st, vacuum_built=vac)
            if st["dry_mass_t"] < floor - 1e-9:
                raise BlueprintError(f"stage {i}: dry_mass_t {st['dry_mass_t']} below physical floor {floor:.3f}")
        p = PROPELLANTS[st["propellant"]]
        st["isp_vac_s"] = round(isp_vac(st["propellant"], st["nozzle_expansion_ratio"]), 3)
        st["lox_capacity_t"] = round(st["propellant_mass_t"] * p["lox_frac"], 4)
        st["fuel_commodity"] = p["fuel"]
        st["fuel_capacity_t"] = round(st["propellant_mass_t"] * (1.0 - p["lox_frac"]), 4)
        st["vacuum_only_engine"] = p["vacuum_only"]
    f = bp.get("fairing")
    if f:
        if f.get("diameter_m", 0) > 9.5 and not vac:
            raise BlueprintError("fairing diameter_m must be <= 9.5 on Earth")
        f.setdefault("max_q_pa", 52_000.0)
        if not f.get("mass_t"):
            d, L = float(f["diameter_m"]), float(f["length_m"])
            f["mass_t"] = round(FAIRING_MASS_PER_M2 * math.pi * d * L, 3)  # INVENTED
    hs = bp.get("heatshield")
    if hs:
        ld = float(hs.get("lift_to_drag", 0.0))
        if not 0.0 <= ld <= 0.65:
            raise BlueprintError("heatshield lift_to_drag must be 0.0..=0.65")
    bp["bus_mass_t"] = BUS_MASS_T if (solar or rad or stages) else 0.0
    bp["solar_area_m2"] = solar
    bp["radiator_area_m2"] = rad
    bp["cargo_capacity_t"] = cargo
    dry = sum(s["dry_mass_t"] for s in stages) + bp["bus_mass_t"]
    if f:
        dry += f["mass_t"]
    if hs:
        dry += float(hs.get("ablator_mass_t", 0.0)) + 0.18 * float(hs.get("diameter_m", 0.0)) ** 2  # INVENTED shield structure
    bp["dry_mass_t"] = round(dry, 4)
    bp["propellant_capacity_t"] = round(sum(s["propellant_mass_t"] for s in stages), 4)
    bp["wet_mass_t"] = round(bp["dry_mass_t"] + bp["propellant_capacity_t"], 4)
    cost, share = estimate_build_cost(bp)
    bp["build_cost_usd"] = cost
    bp["stage1_cost_share"] = share
    bp["kind"] = "parametric"
    return bp


def tsiolkovsky_dv(isp_s: float, m0: float, mf: float) -> float:
    return isp_s * G0_MS2 * math.log(m0 / mf) if mf > 0 and m0 > mf else 0.0
