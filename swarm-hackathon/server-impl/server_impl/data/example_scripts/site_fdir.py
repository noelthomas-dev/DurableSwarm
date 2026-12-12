# Off-Earth FDIR controller from the "Off-Earth step_site() FDIR" cookbook
# (VM-legal Python subset). Priority: latch-up, debris, power, thermal, cryo, dust/glaze.
def step_site(telem, mem):
    cmd = {
        "enabled": True,
        "duty_cycle": 1.0,
        "heater_kw": 0.0,
        "cryocooler_kw": 0.0,
        "coolant_loop": "dual",
        "edac_scrub": telem["edac_seu_count"] > 0,
        "auto_repair": telem["health"] < 0.92 and telem["repair_parts_needed_t"] > 0.0,
    }

    # 1. Clear radiation latch-up immediately
    if telem["sel_latched"]:
        cmd["avionics_power_cycle"] = True
        cmd["duty_cycle"] = 0.0
        return cmd

    # 2. Evade orbital debris conjunctions
    if telem["collision_risk_pct"] > 1.2:
        cmd["evade_conjunction"] = True

    # 3. Shed load during active flares, incoming CMEs (cme_eta_ticks is -1.0 when none), or low battery
    batt = telem["battery_pct"]
    cme_eta = telem["cme_eta_ticks"]
    flare = telem["flare_active"] or (cme_eta >= 0.0 and cme_eta <= 2.0)
    if flare:
        cmd["duty_cycle"] = 0.15
    elif batt < 0.25:
        cmd["duty_cycle"] = 0.10
    elif batt < 0.45 and telem["solar_flux"] < 0.1:
        cmd["duty_cycle"] = 0.35

    # 4. Maintain 245..335 K thermal envelope (freeze < 218 K, runaway > 395 K)
    t_bus = telem["bus_temp_k"]
    if t_bus < 248.0:
        cmd["heater_kw"] = clamp((252.0 - t_bus) * 3.5, 5.0, 90.0)
        cmd["coolant_loop"] = "stowed"
    elif t_bus > 332.0:
        cmd["duty_cycle"] = min(cmd["duty_cycle"], 0.45 if t_bus < 360.0 else 0.0)
        cmd["coolant_loop"] = "dual"

    # 5. Active ZBO cryocooling before 285 kPa relief venting
    max_ullage = max(telem["lox_ullage_kpa"], telem["lh2_ullage_kpa"], telem["lch4_ullage_kpa"])
    if max_ullage > 225.0 and batt > 0.30 and t_bus < 340.0:
        cmd["cryocooler_kw"] = clamp((max_ullage - 220.0) * 1.4, 8.0, 95.0)

    # 6. Clear lunar/Martian dust and auger glaze when power is healthy
    if telem["solar_dust_coat"] > 0.12 and batt > 0.50:
        cmd["eds_dust_sweep_kw"] = 12.0
    if telem["auger_glaze_mm"] > 0.8 and batt > 0.50:
        cmd["bakeout_kw"] = 20.0
        cmd["drill_rpm"] = -40.0

    return cmd
