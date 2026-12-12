# diagnostic probe only (never proposed): node inventory telemetry present?
def step_site(telem, mem):
    cmd = {"enabled": True, "duty_cycle": 0.0, "heater_kw": 0.0, "cryocooler_kw": 0.0, "coolant_loop": 3}
    if telem.get("inv_lh2", None) != None or telem.get("inv_lox", None) != None:
        cmd["heater_kw"] = 10.0
    return cmd
