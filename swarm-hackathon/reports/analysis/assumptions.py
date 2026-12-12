"""Shared constants for the strategy analysis.

DOC = stated in docs-mirror/txt (page cited). ASSUMED = our estimate, not in the docs.
Edit the ASSUMED values on match day once GET /v1/catalog is available.
"""

# ---- DOC: clock (sim.txt, docs_physics.txt s1) ----
TICK_REAL_S = 1.0                 # 1 tick per real second
SIM_HOURS_PER_TICK = 8.64
TICKS_PER_REAL_MIN = 60
STANDARD_MATCH_TICKS = 10_080     # docs_physics s1 "standard match horizon"
BUILD_WINDOW_TICKS = int(4.5 * 3600)   # 10:30 -> 15:00 = 16,200 ticks (index.txt schedule)

# ---- DOC: start state (docs_skill s4, sim.txt) ----
START_CASH = 4_000_000.0
CREDIT_BASE = 1_000_000.0
CREDIT_POST_ORBIT = 2_500_000.0
CREDIT_ORIGINATION = 0.02
CREDIT_INTEREST_PER_TICK = 0.00015   # docs_actions 4.6 ("0.00015/tick"; docs.txt says 0.015%/tick)

# ---- DOC: starter lifter (quickstart.txt step 3) ----
STARTER_S1_METHALOX_T = 410.0     # 319.8 lox + 90.2 lch4
STARTER_S2_HYDROLOX_T = 110.0     # 94.27 lox + 15.73 lh2
STARTER_ORDER = {"lox": 415.0, "lch4": 91.0, "lh2": 16.0}
STARTER_LEO_PAYLOAD_T = 13.5

# ---- DOC: market mechanics (docs_physics s6) ----
SPOT_ASK_MULT = 1.07              # 1 + spread/2
AMM_K_CHEM = 0.00026              # per tonne, chemical propellants
AMM_K_HARD = 0.0052               # xenon / metals / parts
SCRAP_HAIRCUT = 0.50
P2P_FEE = 0.005
MACRO = {  # name: (P_base, Q_cap_start, Q_cap_end, unit)
    "beamed_energy": (480.0, 115.0, 161.0, "MWh/tick"),
    "orbital_compute": (620.0, 90.0, 128.0, "PFLOP/tick"),
    "zero_g_manufacturing": (175_000.0, 62.0, 223.0, "t"),
    "rare_metals": (105_000.0, 135.0, 432.0, "t"),
}
MACRO_ALPHA = 0.65
NEV_ACTIVE_OFF_EARTH_MULT = 1.10
NEV_WRECK_MULT = 0.05
BOOSTER_RECOVERY_DISCOUNT = 0.62  # on Stage 1's share of build cost

# ---- DOC: fees ----
HITL_FLIGHT = 2_000.0
HITL_AUTONOMY = 750.0
EARTH_PAD = 650_000.0
GROUND_DISH = 250_000.0
EARTH_PAD_BUILD_TICKS = 12
DSN_FULL_OVERAGE = (2_500.0, 25_000.0)
DSN_COMPACT_OVERAGE = (150.0, 5_000.0)
INSURANCE_PREMIUM = 0.08          # +8% build cost
INSURANCE_PAYOUT = 0.45           # 45% of value on RUD
COMPUTE_CLUSTER_PFLOPS = 4.5      # docs_physics s5, 180 kWe

# ---- ASSUMED: Earth spot mid prices, $/t (not published in docs; read spot_prices_by_hub) ----
SPOT_MID_ASSUMED = {
    "low":  {"lox": 120.0, "lch4": 450.0, "lh2": 4_000.0},
    "base": {"lox": 200.0, "lch4": 800.0, "lh2": 6_500.0},
    "high": {"lox": 400.0, "lch4": 1_500.0, "lh2": 10_000.0},
}
REGIONAL_PROP_MULT_ASSUMED = (0.85, 1.0, 1.30)
# ASSUMED: replacement build cost of a starter-class lifter and Stage 1 share of it
LIFTER_BUILD_COST_ASSUMED = (1_200_000.0, 2_000_000.0, 3_500_000.0)
S1_SHARE_ASSUMED = 0.60
