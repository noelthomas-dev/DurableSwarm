"""Convert mission timescales to ticks and real minutes (1 tick = 8.64 sim h = 1 real s).
Orbital periods/Hohmann times are textbook values (ASSUMED, not from the docs); use /v1/catalog
elements and a Lambert solver on match day.
"""
import math
TICK_H = 8.64
MU_SUN = 1.32712440018e11
AU = 149_597_870.7

def hohmann_days(a1_au, a2_au):
    a = (a1_au + a2_au) / 2 * AU
    return math.pi * math.sqrt(a ** 3 / MU_SUN) / 86400

def synodic_days(p1, p2):
    return 1 / abs(1 / p1 - 1 / p2)

rows = [
    ("LEO orbit period (92 min)", 92 / 60 / 24),
    ("Earth rotation per tick = 129.6 deg", TICK_H / 24),
    ("Earth->Moon transfer (~3-5 d)", 4.0),
    ("Lunar day/night cycle (29.5 d)", 29.53),
    ("Lunar night (~14.8 d)", 14.77),
    ("Earth->Mars Hohmann", hohmann_days(1.0, 1.524)),
    ("Earth-Mars synodic period (launch-window spacing)", synodic_days(365.25, 686.98)),
    ("Earth->Ceres Hohmann", hohmann_days(1.0, 2.77)),
    ("Earth->Jupiter Hohmann", hohmann_days(1.0, 5.203)),
    ("Earth-Jupiter synodic period", synodic_days(365.25, 4332.6)),
    ("Standard match horizon 10,080 ticks", 10_080 * TICK_H / 24),
    ("Build window 10:30-15:00 (16,200 ticks)", 16_200 * TICK_H / 24),
]
print(f"{'event':52s}{'sim days':>10s}{'ticks':>9s}{'real min':>10s}")
for name, d in rows:
    ticks = d * 24 / TICK_H
    print(f"{name:52s}{d:10.1f}{ticks:9.1f}{ticks/60:10.1f}")
print("\nReading: Moon trips take seconds of wall-clock; Mars is ~12 real minutes one way with windows")
print("every ~36 real minutes; Jupiter is ~45 real minutes. A 4.5 h match spans ~16 sim years.")
