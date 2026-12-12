# diagnostic probe only (never proposed): does a fixed 5 kW cryocooler change the twin result?
import math


def step_site(telem, mem):
    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 5.0,
           "coolant_loop": 3, "auto_repair": False, "repair_kw": 0.0}
    return cmd
