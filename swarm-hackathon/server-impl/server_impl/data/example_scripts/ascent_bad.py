# Deliberately bad ascent: full throttle straight up, never commands SECO.
def step(telem, mem):
    return {"throttle": 1.0, "pitch_deg": 90.0}
