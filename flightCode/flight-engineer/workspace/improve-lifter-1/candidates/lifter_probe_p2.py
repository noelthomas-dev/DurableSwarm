# diagnostic probe only (never proposed): ullage telemetry > 0?
def step_site(telem, mem):
    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0, "coolant_loop": 3}
    a = telem.get("lh2_ullage_kpa", 0.0)
    b = telem.get("lox_ullage_kpa", 0.0)
    if a == None:
        a = 0.0
    if b == None:
        b = 0.0
    if a > 0.0 or b > 0.0:
        cmd["heater_kw"] = 10.0
    return cmd
