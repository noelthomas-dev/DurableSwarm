"""Mutable world-state records (plain dataclasses).

These are the server's private records. Public JSON views are produced by
`engine/views.py`, so field names here can differ from the wire format.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

PROPELLANT_COMMODITIES = ("lox", "lh2", "rp1", "lch4", "xenon")


@dataclass
class Program:
    program_id: str          # gnc-* / edge-*
    name: str
    kind: str                # "flight" | "site"
    phase: str | None        # FlightPhase for flight programs
    source: str
    compiled: Any            # vm.Program
    uploaded_tick: int


@dataclass
class StageTank:
    """Propellant currently loaded in one stage, by commodity (tonnes)."""
    propellant: str
    capacity_t: float
    loaded: dict[str, float] = field(default_factory=dict)

    def usable_t(self, lox_frac: float, fuel: str) -> float:
        lox = self.loaded.get("lox", 0.0)
        f = self.loaded.get(fuel, 0.0)
        if lox_frac <= 0.0:
            return f
        if lox_frac >= 1.0:
            return lox
        return min(lox / lox_frac, f / (1.0 - lox_frac))


@dataclass
class Assembly:
    assembly_id: str
    company_id: str
    label: str
    blueprint_id: str
    node_id: str
    created_tick: int
    status: str = "idle"           # idle | in_transit | wreck | building
    health: float = 1.0
    battery_kwh: float = 0.0
    battery_cap_kwh: float = 0.0
    bus_temp_k: float = 290.0
    has_fault: bool = False
    insured: bool = False
    in_transit: bool = False
    transit_id: str | None = None
    stage_idx: int = 0              # first stage still attached
    tanks: list[StageTank] = field(default_factory=list)   # per stage
    aux_tanks: dict[str, float] = field(default_factory=dict)  # propellant_tank modules
    aux_capacity_t: float = 0.0
    flight_software: dict[str, str] = field(default_factory=dict)   # phase -> program_id
    site_program: str | None = None
    site_mem: dict = field(default_factory=dict)
    policy: dict[str, Any] = field(default_factory=lambda: {"duty_cycle": 1.0, "enabled": True, "priority": 3})
    docked: list[str] = field(default_factory=list)   # child assembly ids, most recent last
    docked_to: str | None = None
    tariff: dict | None = None
    cargo: dict[str, float] = field(default_factory=dict)
    kits: list[str] = field(default_factory=list)
    latched: bool = False
    last_cmd: dict = field(default_factory=dict)
    recipe_streak: int = 0
    build_cost_usd: float = 0.0
    arrived_tick: int = -1

    def fuel_t(self) -> float:
        return sum(sum(t.loaded.values()) for t in self.tanks[self.stage_idx:]) + sum(self.aux_tanks.values())


@dataclass
class Kit:
    kit_id: str
    company_id: str
    label: str
    blueprint_id: str
    node_id: str          # where it is stored (node inventory) or "assembly:<id>" when stowed in a rocket
    mass_t: float
    build_cost_usd: float


@dataclass
class EarthPad:
    pad_id: str
    company_id: str
    spaceport_id: str
    operational_tick: int
    has_dish: bool = False
    public_access: bool = False
    launch_fee_usd: float | None = None
    dish_peering_fee_usd: float | None = None


@dataclass
class Transit:
    transit_id: str
    company_id: str
    assembly_id: str
    from_node: str
    to_node: str
    depart_tick: int
    arrival_tick: int
    tof_hours: float
    transfer_mode: str
    dv_ms: float
    landing: dict | None = None    # {"body_id","lat","lon"} for land-anywhere / surface arrivals
    cargo: dict[str, float] = field(default_factory=dict)   # node-inventory cargo moved by surface transfers
    kind: str = "space"            # space | earth_surface


@dataclass
class Order:
    order_id: str
    company_id: str
    node_id: str
    commodity: str
    side: str
    limit_price: float
    quantity: float
    remaining: float
    placed_tick: int
    expires_tick: int
    escrow_cash: float = 0.0
    escrow_goods: float = 0.0


@dataclass
class QueuedCommand:
    command_id: str
    company_id: str
    action: Any
    target_node: str
    queued_tick: int
    queued_for_pass_tick: int
    execute_tick: int


@dataclass
class Company:
    company_id: str
    name: str
    email: str
    members: list[str]
    token: str
    home_spaceport_id: str
    cash: float
    registered_tick: int
    is_bot: bool = False
    credit_debt: float = 0.0
    reached_orbit: bool = False
    escrow_cash: float = 0.0
    beamed_power_revenue_usd: float = 0.0
    orbital_compute_revenue_usd: float = 0.0
    export_revenue_usd: float = 0.0
    contract_revenue_usd: float = 0.0
    assemblies: dict[str, Assembly] = field(default_factory=dict)
    kits: dict[str, Kit] = field(default_factory=dict)
    blueprints: dict[str, dict] = field(default_factory=dict)
    flight_programs: dict[str, Program] = field(default_factory=dict)
    site_programs: dict[str, Program] = field(default_factory=dict)
    pads: dict[str, EarthPad] = field(default_factory=dict)
    inventories: dict[str, dict[str, float]] = field(default_factory=dict)  # node_id -> commodity -> t
    recovered_boosters: dict[str, list[str]] = field(default_factory=dict)  # spaceport -> [blueprint_id]
    command_queue: dict[str, QueuedCommand] = field(default_factory=dict)
    pending: list = field(default_factory=list)       # actions waiting for next tick boundary
    idempotency: dict[str, dict] = field(default_factory=dict)
    trusted_peers: set[str] = field(default_factory=set)
    allow_all_transfers: bool = False
    peering_policy: dict = field(default_factory=lambda: {"max_auto_relay_fee": 0.0, "max_auto_pad_fee": 0.0})
    survey_levels: dict[str, int] = field(default_factory=dict)
    power_subscriptions: dict[str, dict] = field(default_factory=dict)
    launches_this_tick: int = 0
    # metering
    compact_pulls: deque = field(default_factory=deque)    # ticks of compact snapshot pulls
    full_pulls: deque = field(default_factory=deque)
    dsn_fees_paid_usd: float = 0.0
    hitl_runs: deque = field(default_factory=deque)       # ticks of completed/started stand runs
    hitl_inflight: int = 0
    hitl_fees_paid_usd: float = 0.0
    # rate limit bucket
    rl_tokens: float = 60.0
    rl_last: float = 0.0
    ws_sockets: int = 0
    # private ring for /v1/company/events (16 ticks)
    private_events: deque = field(default_factory=deque)

    def inv(self, node_id: str) -> dict[str, float]:
        return self.inventories.setdefault(node_id, {})
