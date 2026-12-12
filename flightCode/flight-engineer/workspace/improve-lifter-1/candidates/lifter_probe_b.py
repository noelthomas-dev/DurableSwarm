# diagnostic probe only (never proposed): does unconditional venting change the twin result?
import math


def step_site(telem, mem):
    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0,
           "coolant_loop": 3, "auto_repair": False, "repair_kw": 0.0}
    lh2 = telem.get("fuel_lh2_t", 0.0)
    lox = telem.get("fuel_lox_t", 0.0)
    if lh2 == None:
        lh2 = 0.0
    if lox == None:
        lox = 0.0
    cmd["vent"] = {"lh2": lh2, "lox": lox}
    return cmd
