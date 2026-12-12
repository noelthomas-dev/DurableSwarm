"""Controller configuration: TOML file + environment overrides.

Env overrides (12-factor, used by Docker): SPACERACE_API_URL, SPACERACE_API_TOKEN, CONTROLLER_DB,
CONTROLLER_HTTP_PORT, CONTROLLER_HTTP_HOST, CONTROLLER_HITL (0/1), CONTROLLER_PLANS_INBOX.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class LaunchCfg:
    blueprint_id: str = "bp_starter_lifter_mk1"
    assembly_id: str = "asm_starter_lifter_1"      # the free starter rocket
    destination_node: str = "leo_return"
    ascent_script: str = "flight_sw/ascent_v1.py"
    booster_script: str = "flight_sw/booster_asds_v1.py"
    allowed_clearance: list = field(default_factory=lambda: ["clear"])
    payload_t: float = 0.0
    max_step_retries: int = 2
    require_confirm: bool = False     # a human must confirm on the launch page before a relaunch mission starts
    confirm_ttl_ticks: int = 240      # a confirmation older than this is discarded (10 min)
    max_shear_ms: float = 30.0        # launch page refuses to confirm above this wind shear
    max_lightning_risk: float = 0.2


@dataclass
class PayloadCfg:
    """Revenue payload flown on the first-orbit mission (packed kit -> launch_transit kits -> deploy_kit).

    The kit is built while the rocket is fueled, rides the same flight, and on arrival is deployed, gets the
    step_site program bound (mandatory for off-Earth industry) and its policy enabled.
    """
    enabled: bool = False
    name: str = "compute-bus"         # blueprint name (per mission: "<name>-<mission_id>")
    frame: str = "frame_orbital"
    modules: list = field(default_factory=list)   # [{"kind": "compute_cluster", "count": 1}, ...]
    site_script: str = "site_sw/site_fdir_v1.py"
    insured: bool = False             # +8% premium, 45% payout on RUD
    duty_cycle: float = 1.0
    modules_format: str = "names"     # register_blueprint.modules: "names" (["solar_array", ...]) or "objects"
                                      # ([{"kind": ..., "count": n}]) -- follow triage's SCHEMA CHECK line
    first_flight: bool = True         # false = fly the free starter empty (triage NO-GO), buses from relaunch-1
    relaunch_modules: list = field(default_factory=list)   # bus for relaunch flights (bigger lifter); [] = modules
    draw_credit_usd: float = 0.0      # >0: draw this before the kit build; -1: auto (borrow only the shortfall)
    cash_reserve_usd: float = 75_000.0
    allow_credit: bool = True         # false = the controller never counts on or draws credit (waits for cash)
    cargo: dict = field(default_factory=dict)   # input cargo on the payload flight: {commodity: tonnes}, bought on
                                      # Earth with the fuel, loaded on launch_transit, left in our node inventory
    recipe: str = ""                  # set_policy recipe for a factory payload ("" = not sent)


@dataclass
class QualifyCfg:
    sweep_seeds: int = 50
    sweep_payloads: list = field(default_factory=lambda: [0.0, 13.5])
    sweep_shears: list = field(default_factory=lambda: [0.0, 15.0, 30.0])
    min_pass_rate: float = 1.0
    min_booster_rate: float = 0.95
    hitl_enabled: bool = False        # $2,000, run at most ONCE per script version, never auto-retried


@dataclass
class RelaunchCfg:
    enabled: bool = False
    mode: str = "interval"            # "interval" (every_ticks + min_cash_usd) | "afford" (as soon as cash+credit covers lifter+fuel+kit)
    blueprint_id: str = ""            # lifter for relaunches ("" = launch.blueprint_id)
    design_file: str = ""             # JSON design_parametric_vehicle action, submitted once; MUST keep the starter's stages
    max_price_ratio: float = 1.2      # custom lifter design costing more than this x the starter -> use the starter
    match_end_tick: int = 0           # 0 = /v1/health default_match_ticks; set by hand if health lacks it
    stop_before_end_ticks: int = 360  # no new launch missions this close to default_match_ticks (6 min at 1 s/tick)
    endgame_repay: bool = True        # repay all credit from cash in the last stop_before_end_ticks
    # idle repay: debt costs 0.015%/tick (DOC), a re-draw costs 2% -> repay from spare cash whenever no launch is
    # spending cash and the next relaunch bus is more than idle_repay_eta_ticks away (2% / 0.015% = 133 ticks)
    idle_repay: bool = True
    idle_repay_eta_ticks: int = 150
    idle_repay_min_usd: float = 50_000.0
    # U8: if a deployed bus is appraised at (1 + appraisal_uplift) x its build cost in NEV, the payback rule credits
    # appraisal_uplift x bus cost against the launch cost. 0 until measured (whoami NEV before/after bus 1).
    appraisal_uplift: float = 0.0
    every_ticks: int = 120
    min_cash_usd: float = 2_500_000.0
    max_missions: int = 3
    # --- fleet-health gate (plan2): a relaunch campaign may never outrun asset survival
    health_gate: bool = True
    health_gate_ticks: int = 300      # every bus of the last health_gate_last_k launches must have survived this long
    health_gate_last_k: int = 2
    max_bus_temp_k: float = 330.0     # gate: no launch while any bus is hotter (nominal band ends at 345 K)
    halt_bus_temp_k: float = 345.0    # hard stop + warn + safe-mode (thermal throttle starts here; runaway > 395 K)
    min_bus_health: float = 0.95
    max_health_drop_per_tick: float = 0.01   # hard stop on a faster health loss
    min_revenue_per_bus_tick: float = 500.0  # measured revenue_total delta / ticks / buses since the last deploy
    batch_growth: float = 2.0         # buses allowed between gate passes: 1, 2, 4, ...
    safe_duty_cycle: float = 0.3      # set_policy duty_cycle sent by the controller on a thermal alarm
    kill_bus_temp_k: float = 380.0    # set_policy enabled=false above this
    repair_below_health: float = 0.7  # repair_assembly when health is under this and the bus is cool (0 = off)
    repair_critical_health: float = 0.5   # under this, repair even when the bus is hot / faulted / halted
    repair_min_interval_ticks: int = 60   # at most one repair_assembly per bus per this many ticks
    scrap_spent_stage: bool = True    # scrap_assembly the lifter upper stage right after the bus is deployed + bound


@dataclass
class RfpCfg:
    """Deterministic bidder for orbital_delivery RFPs we can fly ourselves (LLM agents are too slow for 10-30 tick
    bid windows). Bids only when a delivery flight is affordable now; a won RFP immediately gets a delivery mission
    unless a planned launch already targets that shell."""
    enabled: bool = False
    kinds: list = field(default_factory=lambda: ["orbital_delivery"])
    max_mass_t: float = 13.5          # payload we can lift on a dedicated starter-class flight
    max_bidders: int = 1              # skip RFPs that already have more bids than this
    max_open: int = 2                 # open obligations (won, not yet delivered) at a time
    min_lead_ticks: int = 60          # delivery deadline must be at least this far after the bid deadline
    bid_at_ticks_left: int = 3        # bid late: when the bid deadline is this close (bid_count is most informative)
    ask_frac_no_bids: float = 0.83    # prepared-rival SIM asks 0.85-0.95 with no visible bids (they bid late too)
    ask_frac_contested: float = 0.63  # prepared rivals ask 0.65-0.80 against 1-2 bidders
    ask_tie_undercut_usd: float = 1777.0   # mirror match: simultaneous late bidders tie at round asks; an odd undercut wins ties
    min_margin_usd: float = 150_000.0 # ask - (fuel + lifter_nev_frac x lifter) for a dedicated flight
    lifter_nev_frac: float = 0.4      # share of the lifter's price that is really consumed (it stays in orbit as an
                                      # appraised fleet asset; a recovered booster rebuilds at -62% Stage 1)
    poll_ticks: int = 2
    bus_first_gate_ticks: int = 600   # skip bidding when the next relaunch bus is affordable within this many ticks
                                      # (cash + credit + revenue): buses beat RFP flights (MC v2: +$5-6M median)
    max_altitude_km: float = 1000.0   # direct-ascent shells only (leo_*, sso_polar)
    delivery_cargo_commodity: str = "lox"   # dedicated delivery flights carry the RFP quantity as this cargo ("" = none)


@dataclass
class MacroSellCfg:
    enabled: bool = False
    commodities: list = field(default_factory=lambda: ["refined_rare", "pgms", "thorium_isotopes", "zblan_fiber",
                                                       "zero_g_semiconductors", "zero_g_biopharma"])
    min_price_frac: float = 0.6       # sell only while macro price >= this fraction of the base price
    max_tonnes_per_tick: float = 5.0
    check_every_ticks: int = 16       # compact telemetry: 2 free pulls per 16 ticks


@dataclass
class QuotesCfg:
    enabled: bool = False
    commodity: str = "lox"
    node_id: str = ""                 # empty = home spaceport
    size_t: float = 5.0
    spread_frac: float = 0.10         # bid at mid * (1 - spread); ask at mid * (1 + spread) when we hold stock
    refresh_ticks: int = 20
    ttl_ticks: int = 40


@dataclass
class Config:
    api_url: str = "http://localhost:8100"
    token: str = ""
    db_path: str = str(ROOT / ".local" / "controller.db")
    http_host: str = "127.0.0.1"
    http_port: int = 8410
    plans_inbox: str = str(ROOT / "plans" / "inbox")
    loop_seconds: float = 1.0
    launch: LaunchCfg = field(default_factory=LaunchCfg)
    payload: PayloadCfg = field(default_factory=PayloadCfg)
    qualify: QualifyCfg = field(default_factory=QualifyCfg)
    relaunch: RelaunchCfg = field(default_factory=RelaunchCfg)
    rfp: RfpCfg = field(default_factory=RfpCfg)
    macro_sell: MacroSellCfg = field(default_factory=MacroSellCfg)
    quotes: QuotesCfg = field(default_factory=QuotesCfg)

    def path(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else ROOT / p


def _apply(obj, data: dict):
    for k, v in data.items():
        if not hasattr(obj, k):
            raise ValueError(f"unknown config key {k!r} for {type(obj).__name__}")
        cur = getattr(obj, k)
        if hasattr(cur, "__dataclass_fields__") and isinstance(v, dict):
            _apply(cur, v)
        else:
            setattr(obj, k, v)


def load(path: str | None = None) -> Config:
    cfg = Config()
    if path:
        _apply(cfg, tomllib.loads(Path(path).read_text()))
    env = os.environ
    cfg.api_url = env.get("SPACERACE_API_URL", cfg.api_url).rstrip("/")
    cfg.token = env.get("SPACERACE_API_TOKEN", cfg.token)
    cfg.db_path = env.get("CONTROLLER_DB", cfg.db_path)
    cfg.http_host = env.get("CONTROLLER_HTTP_HOST", cfg.http_host)
    cfg.http_port = int(env.get("CONTROLLER_HTTP_PORT", cfg.http_port))
    cfg.plans_inbox = env.get("CONTROLLER_PLANS_INBOX", cfg.plans_inbox)
    if env.get("CONTROLLER_HITL", "").strip() in ("0", "1"):     # empty = keep the config file's value
        cfg.qualify.hitl_enabled = env["CONTROLLER_HITL"].strip() == "1"
    return cfg
