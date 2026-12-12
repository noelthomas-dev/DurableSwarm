# diagnostic probe only (never proposed): which telemetry does the twin supply?
import math


def step_site(telem, mem):
    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0,
           "coolant_loop": 3, "auto_repair": False, "repair_kw": 0.0}
    # heater encodes findings: visible as bus temp shifts
    h = 0.0
    if telem.get("inv_lh2", None) != None:
        h = h + 1.0
    if telem.get("inv_lox", None) != None:
        h = h + 2.0
    if telem.get("fuel_lh2_t", None) != None and telem.get("fuel_lh2_t", 0.0) > 0.0:
        h = h + 4.0
    if telem.get("fuel_lox_t", None) != None and telem.get("fuel_lox_t", 0.0) > 0.0:
        h = h + 8.0
    if telem.get("lh2_ullage_kpa", None) != None and telem.get("lh2_ullage_kpa", 0.0) > 200.0:
        h = h + 16.0
    if telem.get("inv_lh2", 0.0) != None and telem.get("inv_lh2", 0.0) > 0.0:
        h = h + 32.0
    mem["h"] = h
    cmd["heater_kw"] = h
    return cmd
