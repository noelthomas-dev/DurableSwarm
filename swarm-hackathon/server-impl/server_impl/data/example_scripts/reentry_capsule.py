# Lifting reentry: hold +15 deg angle of attack, lift vector up (bank 0); chutes auto-deploy.
def step(telem, mem):
    return {"aoa_cmd_deg": 15.0, "bank_deg": 0.0}
