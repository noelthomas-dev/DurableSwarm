"""orbit_twin: a fault-injecting digital twin of an orbital site (compute bus) for step_site() controllers.

Provenance of every number (so nobody mistakes a guess for a measurement):
  DOC   = docs/spec/physics.md (the organizers' published model)
  REAL  = measured on the real match server: our 6 compute buses (assembly_vitals/events, ticks 1382-1729)
          or the 2 paid autonomy-stand traces (ops-console/data/stand/*.json)
  ASSUM = assumption; flagged in reports; to be replaced by a measurement (stand run or flight) when we have one

One tick = 8.64 h of sim time. There is NO ground in the loop: once deployed, only step_site() acts (the ground
station sees telemetry late and can only uplink on a pass, so the controller must be autonomous).
"""
from __future__ import annotations

import math
import random

SB_REF = 9.190e9                 # DOC: Q_rad = P_cap * louver * (T^4 - Ts^4) / 9.190e9
T_SINK_SUN, T_SINK_UMBRA = 255.0, 195.0   # DOC: 245..265 K sunlit LEO, 195 K umbra
SUNLIT_FRAC_LEO = 0.66           # DOC: LEO sunlit duty-cycle per tick
SUBSTEPS = 8                     # DOC: 8 substeps/tick
FREEZE_K, RUNAWAY_K = 218.0, 395.0          # DOC
FREEZE_DMG = 0.30                # REAL: lunar_night stand, -0.30 health/tick below 218 K
RUNAWAY_DMG = 0.28               # DOC + REAL: (-0.2567 mean on our buses' >395 K ticks)
SEL_DMG = 0.002                  # REAL: cme_storm stand, -0.002/tick while sel_latched unhandled
WEAR_PER_TICK = 0.0055           # REAL: our buses lost 0.003-0.008/tick at every temperature; fitted mean
WRECK_H = 0.05                   # DOC: health <= 0.05 -> wreck / debris
LOOP_NOMINAL_KPA = 240.0         # REAL: stand traces, both loops 240 kPa
LEAK_KPA_PER_TICK = (17.0, 21.0) # REAL: events "leak 17.7 / 19.4 / 20.5 kPa/tick"
LOOP_MIN_KPA = 60.0              # ASSUM: below this a loop moves no heat
SINGLE_LOOP_SHARE = 0.60         # ASSUM: one healthy loop carries 60% of radiator capacity
REPAIR_PER_TICK = 0.03           # ASSUM: auto_repair restores 0.03 health/tick ...
REPAIR_PARTS_T = 0.04            # ASSUM: ... consuming 0.04 t co-located structural_parts per tick
SEU_DMG = 0.001                  # ASSUM: unscrubbed SEUs cost 0.001/tick
CONJ_HIT_DMG = 0.35              # ASSUM: an un-evaded conjunction (risk > 1.2%) costs 35% health
HEAT_CAP_KJ_PER_K = 9000.0       # ASSUM: fitted so the bus settles within ~1 tick (REAL: temps swing tick-to-tick)

# Real compute-bus blueprint bp-37773 (what we flew): 2 compute, 3 solar, 2 radiators on frame_orbital.
MODULES = {  # REAL: /v1/catalog modules (heat_gen_kw, heat_reject_kw, power)
    "frame_orbital": dict(heat=3.0, reject=6.0, solar=0.0, draw=0.0),
    "compute_cluster": dict(heat=176.0, reject=24.0, solar=0.0, draw=180.0),
    "solar_array": dict(heat=4.0, reject=0.0, solar=120.0, draw=0.0),
    "radiator": dict(heat=0.0, reject=180.0, solar=0.0, draw=0.0),
    "battery_bank": dict(heat=1.0, reject=0.0, solar=0.0, draw=0.0, kwh=400.0),
}


def bus_from_modules(mods: list[str], battery_kwh: float = 130.0) -> dict:
    b = dict(heat_fixed=0.0, heat_compute=0.0, reject=0.0, solar_kw=0.0, compute_kw=0.0, n_compute=0,
             battery_kwh=battery_kwh, modules=list(mods))
    for m in mods:
        s = MODULES[m]
        b["reject"] += s["reject"]
        b["solar_kw"] += s["solar"]
        if m == "compute_cluster":
            b["heat_compute"] += s["heat"]
            b["compute_kw"] += s["draw"]
            b["n_compute"] += 1
        else:
            b["heat_fixed"] += s["heat"]
        b["battery_kwh"] += s.get("kwh", 0.0)
    return b


FLOWN_BUS = ["frame_orbital", "compute_cluster", "compute_cluster", "solar_array", "solar_array", "solar_array",
             "radiator", "radiator"]


def louver(t):
    return min(1.0, max(0.045, (t - 268.0) / 18.0))   # DOC


def junction(t):   # DOC: compute thermal junction factor
    if t < 218.0 or t > 385.0:
        return 0.0
    if t <= 335.0:
        return 1.0
    return 1.0 - (t - 335.0) / 50.0


class Faults:
    """A scenario = a schedule of injected faults. Everything random comes from one seeded RNG."""

    def __init__(self, name: str, seed: int, ticks: int, spec: dict):
        self.name, self.seed, self.ticks, self.spec = name, seed, ticks, spec
        self.rng = random.Random(seed)


class OrbitSite:
    def __init__(self, bus: dict, faults: Faults, parts_t: float = 0.0, start_temp: float = 300.0):
        self.bus, self.f, self.rng = bus, faults, faults.rng
        sp = faults.spec
        self.k = 0
        self.T = start_temp
        self.health = 1.0
        self.batt = bus["battery_kwh"]
        self.loop = {"a": LOOP_NOMINAL_KPA, "b": LOOP_NOMINAL_KPA}
        self.leak = dict(sp.get("leaks", {}))          # {"a": start_tick, ...}
        self.leak_rate = {k: self.rng.uniform(*LEAK_KPA_PER_TICK) for k in ("a", "b")}
        self.parts = parts_t
        self.sel = False
        self.seu = 0
        self.cme_eta = -1.0
        self.flare = False
        self.risk = 0.0
        self.last_cmd = {"enabled": True, "duty_cycle": 1.0, "coolant_loop": "dual", "heater_kw": 0.0,
                         "cryocooler_kw": 0.0}
        self.latched = False
        self.dead = False
        self.log = []
        self.pflop_ticks = 0.0
        self.anomaly = ""
        self.ullage = 150.0
        self.rad_derate = 1.0
        self.sunlit_frac = SUNLIT_FRAC_LEO
        self.heat_gen = 0.0
        self.heat_rej = 0.0
        self.power_ratio = 1.0
        self.wear = sp.get("wear", WEAR_PER_TICK)
        self.vm_errors = 0
        self.max_T = start_temp
        self.min_T = start_temp
        self.ticks_hot = 0
        self.hidden = set()

    # ------------------------------------------------------------------ environment
    def _env(self):
        sp, k, r = self.f.spec, self.k, self.rng
        for name, (t0, t1) in sp.get("windows", {}).items():
            pass
        self.anomaly = ""
        # coolant leaks (REAL behaviour: one loop's header pressure decays ~17-21 kPa/tick)
        for lp, t0 in self.leak.items():
            if k >= t0:
                self.loop[lp] = max(0.0, self.loop[lp] - self.leak_rate[lp])
                if self.loop[lp] < LOOP_NOMINAL_KPA - 20:
                    self.anomaly = "coolant_loop"
        # radiator degradation (micrometeoroid / coating loss), ASSUM
        for t0, frac in sp.get("rad_hits", []):
            if k == t0:
                self.rad_derate *= (1.0 - frac)
        # eclipse season / beta angle changes the sunlit fraction
        self.sunlit_frac = sp.get("sunlit_frac", SUNLIT_FRAC_LEO)
        for t0, t1, fr in sp.get("eclipse_season", []):
            if t0 <= k < t1:
                self.sunlit_frac = fr
        # space weather
        self.flare = any(t0 <= k < t1 for t0, t1 in sp.get("flares", []))
        self.cme_eta = -1.0
        for t0 in sp.get("cmes", []):
            if t0 - 6 <= k < t0:
                self.cme_eta = float(t0 - k)
            if t0 <= k < t0 + 3 and r.random() < 0.5:
                self.sel = True                      # CME arrival can latch avionics (DOC)
        if r.random() < sp.get("sel_rate", 0.0):
            self.sel = True
        if r.random() < sp.get("seu_rate", 0.02):
            self.seu += 1
        # debris conjunctions
        self.risk = 0.0
        for t0 in sp.get("conjunctions", []):
            if k == t0:
                self.risk = r.uniform(1.5, 6.0)
        # sensor dropouts: keys missing from telemetry this tick
        self.nulled = set()
        for t0, t1, keys in sp.get("nulls", []):
            if t0 <= k < t1:
                self.nulled |= set(keys)
        self.hidden = set()
        for t0, t1, keys in sp.get("dropouts", []):
            if t0 <= k < t1:
                self.hidden |= set(keys)
        if self.ullage < 300:
            self.ullage += sp.get("boiloff_kpa", 0.0)
        if self.T > 300:
            self.anomaly = self.anomaly or ("thermal_bus" if self.T > 345 else "")
        if self.seu > 0 and not self.anomaly:
            self.anomaly = "avionics_seu"

    def telem(self) -> dict:
        b = self.bus
        duty = float(self.last_cmd.get("duty_cycle", 1.0) or 0.0)
        t = {
            "tick": self.k, "node_id": "leo_return", "in_transit": False,
            "solar_flux": round(self.sunlit_frac, 3), "ticks_to_lighting_change": 1.0,
            "env_temp_k": T_SINK_SUN, "ambient_temp_k": T_SINK_SUN, "bus_temp_k": round(getattr(self, "T_report", self.T), 2),
            "solar_gen_kw": round(b["solar_kw"] * self.sunlit_frac, 1), "nuclear_gen_kw": 0.0,
            "base_draw_kw": 0.0, "recipe_energy_mult": 1.0, "full_duty_draw_kw": b["compute_kw"],
            "heat_gen_kw": round(self.heat_gen, 1), "heat_reject_kw": round(self.heat_rej, 1),
            "battery_kwh": round(self.batt, 1), "battery_cap_kwh": b["battery_kwh"],
            "battery_pct": round(self.batt / max(1.0, b["battery_kwh"]), 3),
            "last_power_ratio": round(self.power_ratio, 3), "last_thermal_ratio": round(junction(self.T), 3),
            "loop_a_kpa": round(self.loop["a"], 1), "loop_b_kpa": round(self.loop["b"], 1),
            "coolant_loop_cmd": self.last_cmd.get("coolant_loop", "dual"),
            "heater_kw_cmd": self.last_cmd.get("heater_kw", 0.0), "cryocooler_kw_cmd": self.last_cmd.get("cryocooler_kw", 0.0),
            "lox_ullage_kpa": round(self.ullage, 1), "lh2_ullage_kpa": 110.0, "lch4_ullage_kpa": 110.0,
            "fuel_lox_t": 0.0, "fuel_lh2_t": 0.0, "fuel_lch4_t": 0.0, "drill_rpm": 0.0, "drill_bit_temp_k": self.T,
            "auger_glaze_mm": 0.0, "auger_motor_amps": 0.0, "stack_fouling": 0.0, "stack_temp_k": self.T,
            "cell_voltage_v": 28.0, "solar_dust_coat": 0.0, "gimbal_az_deg": 0.0, "edac_seu_count": self.seu,
            "sel_latched": self.sel, "health": round(self.health, 4), "tps_integrity": 1.0,
            "repair_parts_needed_t": round((1.0 - self.health) * 2.0, 3), "flare_active": self.flare,
            "cme_eta_ticks": self.cme_eta, "in_conjunction": self.risk > 0, "has_active_fault": bool(self.anomaly),
            "anomaly_code": self.anomaly, "fault_stress": 0.0, "recipe_streak": 0, "orbital_debris_t": 0.0,
            "collision_risk_pct": round(self.risk, 2), "public_beacon": False, "storage_used_t": self.parts,
            "storage_cap_t": 50.0, "inv_structural_parts": round(self.parts, 3), "duty_cycle_cmd": duty,
        }
        for key in self.hidden:
            t.pop(key, None)
        for key in getattr(self, "nulled", set()):
            if key in t:
                t[key] = None                      # sensor present but no value this tick
        return t

    # ------------------------------------------------------------------ one tick of physics
    def begin_tick(self):
        """Advance the fault environment; call before telem() each tick."""
        if not self.dead:
            self._env()

    def step(self, cmd: dict | None, err: str | None):
        if self.dead:
            return
        if err is not None:                       # DOC + REAL: VmError -> previous actuators latched at FULL power
            self.vm_errors += 1
            self.latched = True
            cmd = dict(self.last_cmd)
            cmd["duty_cycle"] = 1.0
        elif self.sel:                            # DOC: sel_latched freezes actuators until power-cycled
            if cmd.get("avionics_power_cycle"):
                self.sel = False
                cmd = {"enabled": True, "duty_cycle": 0.0, "coolant_loop": "dual"}
            else:
                cmd = dict(self.last_cmd)
                cmd["duty_cycle"] = 1.0
                self.health -= SEL_DMG
        self.last_cmd = cmd
        b = self.bus
        duty = max(0.0, min(1.5, float(cmd.get("duty_cycle", 1.0) or 0.0))) if cmd.get("enabled", True) else 0.0
        heater = max(0.0, min(150.0, float(cmd.get("heater_kw", 0.0) or 0.0)))
        cryo = max(0.0, min(120.0, float(cmd.get("cryocooler_kw", 0.0) or 0.0)))
        if cmd.get("edac_scrub"):
            self.seu = 0
        mode = cmd.get("coolant_loop", "dual")
        mode = {0: "stowed", 1: "loop_a", 2: "loop_b", 3: "dual"}.get(mode, mode)
        eff = {k: max(0.0, min(1.0, (p - LOOP_MIN_KPA) / (200.0 - LOOP_MIN_KPA))) for k, p in self.loop.items()}
        if mode == "dual":
            cool = 0.5 * (eff["a"] + eff["b"])
        elif mode == "loop_a":
            cool = SINGLE_LOOP_SHARE * eff["a"]
        elif mode == "loop_b":
            cool = SINGLE_LOOP_SHARE * eff["b"]
        else:
            cool = 0.10                                   # stowed: structure conduction only (ASSUM)
        cap = b["reject"] * cool * self.rad_derate
        dt_h = 8.64 / SUBSTEPS
        pr_sum = 0.0
        pf = 0.0
        hg = hr = 0.0
        n_sun = round(self.sunlit_frac * SUBSTEPS)
        t_peak, t_low = self.T, self.T
        for s in range(SUBSTEPS):
            sun = s < n_sun
            sink = T_SINK_SUN if sun else T_SINK_UMBRA
            gen_kw = b["solar_kw"] * (1.0 if sun else 0.0)
            demand = b["compute_kw"] * duty + heater + cryo + 6.0
            avail_kw = gen_kw + self.batt / dt_h
            pr = 1.0 if demand <= 0 else min(1.0, avail_kw / demand)
            used = demand * pr
            self.batt = max(0.0, min(b["battery_kwh"], self.batt + (gen_kw - used) * dt_h))
            q_gen = b["heat_fixed"] + b["heat_compute"] * duty * pr + heater + 1.15 * cryo
            micro = 12                                   # stiff T^4 balance: integrate in 0.09 h micro-steps
            for _ in range(micro):
                q_rad = cap * louver(self.T) * (self.T ** 4 - sink ** 4) / SB_REF
                q_mli = (0.011 + 0.00075 * 12.0) * (self.T - sink)
                self.T += (q_gen - q_rad - q_mli) * (dt_h / micro) * 3600.0 / HEAT_CAP_KJ_PER_K
                self.T = max(40.0, min(700.0, self.T))
                t_peak, t_low = max(t_peak, self.T), min(t_low, self.T)
            pr_sum += pr
            pf += 4.5 * b["n_compute"] * duty * pr * junction(self.T) / SUBSTEPS
            hg += q_gen / SUBSTEPS
            hr += q_rad / SUBSTEPS
        self.power_ratio = pr_sum / SUBSTEPS
        self.heat_gen, self.heat_rej = hg, hr
        self.pflop_ticks += min(pf, 4.5 * b["n_compute"])
        self.max_T, self.min_T = max(self.max_T, t_peak), min(self.min_T, t_low)
        self.t_peak, self.t_low = t_peak, t_low
        # REAL: live telemetry alternated sunlit-peak / umbra-low readings tick to tick (e.g. 358 K / 268 K)
        self.T_report = t_peak if self.k % 2 == 0 else t_low
        # ---- damage / repair (damage uses the in-tick extremes, not the sampled reading)
        dmg = self.wear
        if t_peak > RUNAWAY_K:
            dmg += RUNAWAY_DMG
        if t_low < FREEZE_K:
            dmg += FREEZE_DMG
        if t_peak > 345.0:
            self.ticks_hot += 1
        if self.seu > 3:
            dmg += SEU_DMG
        if self.risk > 1.2 and not cmd.get("evade_conjunction"):
            dmg += CONJ_HIT_DMG
        if self.ullage > 285.0:
            self.ullage = 285.0
            dmg += 0.002                                    # ASSUM: venting stress
        if cryo > 0:
            self.ullage = max(110.0, self.ullage - cryo * 0.8)
        self.health -= dmg
        if cmd.get("auto_repair") and self.parts > 0.0 and self.health < 1.0:
            use = min(self.parts, REPAIR_PARTS_T)
            self.parts -= use
            self.health = min(1.0, self.health + REPAIR_PER_TICK * (use / REPAIR_PARTS_T))
        self.health = max(0.0, self.health)
        if self.health <= WRECK_H:
            self.dead = True
        self.k += 1


# --------------------------------------------------------------------------- scenario catalogue
def scenarios(ticks: int = 200) -> dict:
    """Named fault scenarios. Each returns a spec dict; campaign.py randomises timing by seed."""
    return {
        "nominal": lambda r: {},
        "leak_loop_a": lambda r: {"leaks": {"a": r.randint(5, 40)}},                   # REAL failure
        "leak_loop_b": lambda r: {"leaks": {"b": r.randint(5, 40)}},
        "leak_both_staggered": lambda r: {"leaks": {"a": r.randint(5, 30), "b": r.randint(60, 120)}},
        "radiator_hit": lambda r: {"rad_hits": [(r.randint(10, 80), r.uniform(0.2, 0.45))]},
        "leak_plus_radiator_hit": lambda r: {"leaks": {"a": r.randint(5, 40)},
                                             "rad_hits": [(r.randint(40, 120), r.uniform(0.15, 0.3))]},
        "eclipse_season": lambda r: {"eclipse_season": [(r.randint(20, 60), r.randint(90, 150), 0.55)]},
        "cme_storm": lambda r: {"cmes": [r.randint(20, 150)], "flares": [(r.randint(10, 150), r.randint(151, 170))]},
        "sel_random": lambda r: {"sel_rate": 0.03},
        "seu_heavy": lambda r: {"seu_rate": 0.3},
        "debris_conjunctions": lambda r: {"conjunctions": sorted(r.sample(range(5, ticks - 5), 4))},
        "sensor_dropout": lambda r: {"dropouts": [(r.randint(10, 100), r.randint(101, 130),
                                                   r.sample(["loop_a_kpa", "loop_b_kpa", "heat_gen_kw", "heat_reject_kw",
                                                             "battery_pct", "anomaly_code", "cme_eta_ticks",
                                                             "repair_parts_needed_t", "collision_risk_pct"], 4))]},
        "cryo_boiloff": lambda r: {"boiloff_kpa": 12.0},
        "sensor_null": lambda r: {"leaks": {"a": r.randint(5, 40)},
                                  "nulls": [(r.randint(10, 60), r.randint(61, 90),
                                             r.sample(["bus_temp_k", "loop_a_kpa", "loop_b_kpa", "collision_risk_pct",
                                                       "health", "battery_pct", "edac_seu_count", "cme_eta_ticks",
                                                       "lox_ullage_kpa", "solar_flux", "anomaly_code", "sel_latched"], 6))]},
        "everything": lambda r: {"leaks": {"a": r.randint(5, 40)}, "cmes": [r.randint(40, 150)], "sel_rate": 0.02,
                                 "seu_rate": 0.1, "conjunctions": sorted(r.sample(range(5, ticks - 5), 3)),
                                 "rad_hits": [(r.randint(60, 150), 0.2)],
                                 "dropouts": [(r.randint(10, 100), r.randint(101, 120), ["loop_a_kpa", "heat_gen_kw"])]},
    }
