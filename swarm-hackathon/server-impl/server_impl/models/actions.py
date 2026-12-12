"""All 48 company actions accepted by ``POST /v1/company/actions``.

Source of truth: /docs/actions §4 (docs_actions.txt) and the action table in
docs.txt. Each action is a Pydantic model with ``kind: Literal[...]`` and
``extra='forbid'`` (the real server uses serde ``deny_unknown_fields``: one
unknown key rejects the whole batch with HTTP 400). ``Action`` is the
discriminated union over ``kind``; ``ActionBatch`` is the request body.

Only static ranges are validated here (=> 400 for the whole batch). Semantic
checks (unknown assembly, insufficient cash, azimuth corridor, stage-index
dependent limits, ...) happen at the tick boundary and come back as an
``action_receipt`` with ``ok: false``.

Cost column in each docstring: "$0" means the action itself has no fee beyond
what it buys/escrows; fees quoted are from the docs.
"""

from __future__ import annotations

import copy
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .enums import Commodity, FlightPhase, ModuleKind, OrderSide, PropellantType, ServiceKind, TransferMode
from .subschemas import ConsortiumLegSpec, FairingSpec, HeatshieldSpec, P2pTerms, StageSpec, UtilityTariff

MAX_SOURCE_BYTES = 24_576
MAX_SPOT_TONNES = 500.0
MAX_ORDER_TONNES = 500.0

NonNegTonnes = Annotated[float, Field(ge=0.0)]
CargoMap = dict[Commodity, NonNegTonnes]


def _cfg(example: dict[str, Any]) -> ConfigDict:
    return ConfigDict(extra="forbid", json_schema_extra={"examples": [example]}, use_enum_values=False)


class _Action(BaseModel):
    """Base class: strict (deny_unknown_fields)."""

    model_config = ConfigDict(extra="forbid")


def _check_source(v: str) -> str:
    n = len(v.encode("utf-8"))
    if n > MAX_SOURCE_BYTES:
        raise ValueError(f"source exceeds {MAX_SOURCE_BYTES} bytes ({n} B)")
    return v


# =============================================================================
# 4.1 Vehicle & Blueprint Engineering (3)
# =============================================================================


class RegisterBlueprint(_Action):
    """Register a modular blueprint (station, outpost, relay, shipyard, rig, orbital craft).

    Domain: vehicle. Cost: $0 (cap 80 blueprints per company).
    """

    model_config = _cfg({"kind": "register_blueprint", "name": "leo-relay-1", "frame": "frame_orbital",
                         "modules": ["solar_array", "battery_bank", "radiator", "comms_relay"]})
    kind: Literal["register_blueprint"] = "register_blueprint"
    name: str = Field(..., min_length=1, max_length=64, description="Blueprint name (usable in place of bp-* id).")
    frame: ModuleKind = Field(..., description="Frame module kind (frame_static | frame_mobile | frame_orbital | frame_launcher | frame_shipyard).")
    modules: list[ModuleKind] = Field(..., max_length=64, description="Module kinds mounted on the frame (see /v1/catalog modules).")


class DesignParametricVehicle(_Action):
    """Design a continuous multi-stage parametric rocket, lander, capsule or vacuum shipyard.

    vacuum_only is auto-enforced if cargo_capacity_t > 80, solar_area_m2 > 300,
    radiator_area_m2 > 220, frame == frame_shipyard, or any nuclear/electric
    stage/module is present. Domain: vehicle. Cost: $0 (cap 80 blueprints).
    """

    model_config = _cfg({
        "kind": "design_parametric_vehicle", "name": "lifter-mk2", "frame": "frame_launcher",
        "stages": [
            {"name": "Booster-S1", "propellant": "methalox", "propellant_mass_t": 410.0, "engine_count": 9,
             "thrust_per_engine_kn": 1100.0, "nozzle_expansion_ratio": 22.0, "reusable": True, "dry_mass_t": 0.0},
            {"name": "Upper-S2", "propellant": "hydrolox", "propellant_mass_t": 110.0, "engine_count": 2,
             "thrust_per_engine_kn": 580.0, "nozzle_expansion_ratio": 78.0, "reusable": False, "dry_mass_t": 0.0},
        ],
        "fairing": {"diameter_m": 4.8, "length_m": 12.5, "max_q_pa": 54000.0},
        "cargo_capacity_t": 13.5,
    })
    kind: Literal["design_parametric_vehicle"] = "design_parametric_vehicle"
    name: str = Field(..., min_length=1, max_length=64)
    frame: ModuleKind = Field(ModuleKind.frame_launcher, description="Frame kind (default frame_launcher).")
    stages: Optional[list[StageSpec]] = Field(None, max_length=8, description="Ordered stages, Stage 1 first.")
    fairing: Optional[FairingSpec] = None
    heatshield: Optional[HeatshieldSpec] = None
    modules: Optional[list[ModuleKind]] = Field(None, max_length=64)
    solar_area_m2: Optional[float] = Field(None, ge=0.0)
    radiator_area_m2: Optional[float] = Field(None, ge=0.0)
    cargo_capacity_t: Optional[float] = Field(None, ge=0.0)
    vacuum_only: Optional[bool] = None


class DeleteBlueprint(_Action):
    """Delete an unused blueprint to free a slot (bp-* id or name). Domain: vehicle. Cost: $0."""

    model_config = _cfg({"kind": "delete_blueprint", "blueprint_id": "bp-0007"})
    kind: Literal["delete_blueprint"] = "delete_blueprint"
    blueprint_id: str


# =============================================================================
# 4.2 Onboard Flight & Edge Site Software (6)
# =============================================================================

_ASCENT_SRC = 'import math\ndef step(telem, mem):\n    return {"throttle": 1.0, "pitch_deg": 90.0}\n'
_SITE_SRC = 'def step_site(telem, mem):\n    return {"duty_cycle": 0.5}\n'


class UploadFlightSoftware(_Action):
    """Compile ``def step(telem, mem): -> dict`` for one FlightPhase; returns a gnc-* id.

    Source <= 24,576 bytes; compile errors fail the receipt. Domain: software. Cost: $0 (cap 48).
    """

    model_config = _cfg({"kind": "upload_flight_software", "name": "ascent_v1", "phase": "ascent", "source": _ASCENT_SRC})
    kind: Literal["upload_flight_software"] = "upload_flight_software"
    name: str = Field(..., min_length=1, max_length=64)
    phase: FlightPhase
    source: str = Field(..., description="Python-subset source defining def step(telem, mem).")

    _v_src = field_validator("source")(classmethod(lambda cls, v: _check_source(v)))


class BindFlightSoftware(_Action):
    """Bind a gnc-* (or program name) to an assembly (id or label) for a phase. Domain: software. Cost: $0."""

    model_config = _cfg({"kind": "bind_flight_software", "assembly_id": "asm_starter_lifter_1", "phase": "ascent", "program_id": "ascent_v1"})
    kind: Literal["bind_flight_software"] = "bind_flight_software"
    assembly_id: str
    phase: FlightPhase
    program_id: str


class DeleteFlightSoftware(_Action):
    """Delete an unused flight program. Domain: software. Cost: $0."""

    model_config = _cfg({"kind": "delete_flight_software", "program_id": "gnc-0003"})
    kind: Literal["delete_flight_software"] = "delete_flight_software"
    program_id: str


class UploadSiteAutonomy(_Action):
    """Compile ``def step_site(telem, mem): -> dict``; returns an edge-* id. Domain: software. Cost: $0 (cap 32)."""

    model_config = _cfg({"kind": "upload_site_autonomy", "name": "site_fdir_v1", "source": _SITE_SRC})
    kind: Literal["upload_site_autonomy"] = "upload_site_autonomy"
    name: str = Field(..., min_length=1, max_length=64)
    source: str = Field(..., description="Python-subset source defining def step_site(telem, mem).")

    _v_src = field_validator("source")(classmethod(lambda cls, v: _check_source(v)))


class BindSiteAutonomy(_Action):
    """Bind an edge-* program to an assembly (mandatory for off-Earth active robotics/industry). Domain: software. Cost: $0."""

    model_config = _cfg({"kind": "bind_site_autonomy", "assembly_id": "asm-002", "program_id": "site_fdir_v1"})
    kind: Literal["bind_site_autonomy"] = "bind_site_autonomy"
    assembly_id: str
    program_id: str


class DeleteSiteAutonomy(_Action):
    """Delete a site program and unbind referencing assemblies. Domain: software. Cost: $0."""

    model_config = _cfg({"kind": "delete_site_autonomy", "program_id": "edge-0002"})
    kind: Literal["delete_site_autonomy"] = "delete_site_autonomy"
    program_id: str


# =============================================================================
# 4.3 Earth Spaceports & Store-and-Forward Queue (4)
# =============================================================================


class BuildEarthPad(_Action):
    """Build a private Earth launch pad ($650,000, 12 ticks to operational) + optional
    150 Mbps ground dish (+$250,000), or add a dish to an owned pad. Domain: spaceports."""

    model_config = _cfg({"kind": "build_earth_pad", "spaceport_id": "earth_kourou", "with_ground_dish": True})
    kind: Literal["build_earth_pad"] = "build_earth_pad"
    spaceport_id: str
    with_ground_dish: bool = False


class SetEarthPadTariff(_Action):
    """Publish commercial launch-slot and dish-peering fees for an owned pad. Domain: spaceports. Cost: $0."""

    model_config = _cfg({"kind": "set_earth_pad_tariff", "spaceport_id": "earth_kourou", "public_access": True,
                         "launch_fee_usd": 85000.0, "dish_peering_fee_usd": 400.0})
    kind: Literal["set_earth_pad_tariff"] = "set_earth_pad_tariff"
    spaceport_id: str
    public_access: bool
    launch_fee_usd: Optional[float] = Field(None, ge=0.0)
    dish_peering_fee_usd: Optional[float] = Field(None, ge=0.0)


class EarthSurfaceTransfer(_Action):
    """Great-circle rail/sea transfer between Earth spaceports (2..=10 ticks, $0.08/tonne-km). Domain: spaceports."""

    model_config = _cfg({"kind": "earth_surface_transfer", "from_spaceport": "earth_cape_canaveral",
                         "to_spaceport": "earth_kourou", "cargo": {"lox": 120.0}})
    kind: Literal["earth_surface_transfer"] = "earth_surface_transfer"
    from_spaceport: str
    to_spaceport: str
    cargo: Optional[CargoMap] = None
    assembly_id: Optional[str] = None


class CancelQueuedCommand(_Action):
    """Cancel a pending cmd-* store-and-forward entry before its uplink pass. Domain: spaceports. Cost: $0."""

    model_config = _cfg({"kind": "cancel_queued_command", "command_id": "cmd-0041"})
    kind: Literal["cancel_queued_command"] = "cancel_queued_command"
    command_id: str


# =============================================================================
# 4.4 Manufacturing, Fueling, Lifecycle & Docking (10)
# =============================================================================


class BuildAssembly(_Action):
    """Fabricate an assembly (or a packed PayloadKit with packed=true).

    Cash builds are restricted to Earth spaceports (scaled by manufacturing_cost_mult;
    a stored RecoveredBoosterCore gives -62% on Stage 1's share). Off-Earth builds need
    use_local_fabrication=true, an operational shipyard/fabricator and local BOM ($0 cash).
    insured=true adds an 8% premium for a 45% RUD payout. Domain: manufacturing.
    """

    model_config = _cfg({"kind": "build_assembly", "blueprint_id": "bp_starter_lifter_mk1",
                         "node_id": "earth_cape_canaveral", "label": "Lifter-2"})
    kind: Literal["build_assembly"] = "build_assembly"
    blueprint_id: str
    node_id: str
    use_local_fabrication: bool = False
    label: Optional[str] = Field(None, max_length=64)
    packed: bool = False
    insured: bool = False


class DeployKit(_Action):
    """Unpack a stowed PayloadKit (kit-* or label) into an active assembly at its node. Domain: manufacturing."""

    model_config = _cfg({"kind": "deploy_kit", "kit_id": "kit-0004", "label": "LEO-Relay-1"})
    kind: Literal["deploy_kit"] = "deploy_kit"
    kit_id: str
    label: Optional[str] = Field(None, max_length=64)


class RepackAssembly(_Action):
    """Repack a healthy idle assembly into a transportable PayloadKit. Domain: manufacturing."""

    model_config = _cfg({"kind": "repack_assembly", "assembly_id": "asm-004"})
    kind: Literal["repack_assembly"] = "repack_assembly"
    assembly_id: str


class ScrapAssembly(_Action):
    """Disassemble an idle assembly into metals + structural_parts at its node. Domain: manufacturing."""

    model_config = _cfg({"kind": "scrap_assembly", "assembly_id": "asm-004"})
    kind: Literal["scrap_assembly"] = "scrap_assembly"
    assembly_id: str


class RepairAssembly(_Action):
    """Restore health with co-located structural_parts ($0) or Earth pad cash rate. Domain: manufacturing."""

    model_config = _cfg({"kind": "repair_assembly", "assembly_id": "asm-004"})
    kind: Literal["repair_assembly"] = "repair_assembly"
    assembly_id: str


class RefuelAssembly(_Action):
    """Load propellant from co-located node inventory (or from_assembly_id) into tanks. Domain: manufacturing."""

    model_config = _cfg({"kind": "refuel_assembly", "assembly_id": "asm_starter_lifter_1",
                         "lox_tonnes": 414.1, "lch4_tonnes": 90.2, "lh2_tonnes": 15.8})
    kind: Literal["refuel_assembly"] = "refuel_assembly"
    assembly_id: str
    from_assembly_id: Optional[str] = None
    lox_tonnes: Optional[NonNegTonnes] = None
    lh2_tonnes: Optional[NonNegTonnes] = None
    rp1_tonnes: Optional[NonNegTonnes] = None
    lch4_tonnes: Optional[NonNegTonnes] = None
    xenon_tonnes: Optional[NonNegTonnes] = None


class TransferPropellant(_Action):
    """Direct ship-to-ship propellant transfer (own fleet or trusted peer). Domain: manufacturing."""

    model_config = _cfg({"kind": "transfer_propellant", "from_assembly_id": "asm-depot-1",
                         "to_assembly_id": "asm-005", "lox_tonnes": 40.0})
    kind: Literal["transfer_propellant"] = "transfer_propellant"
    from_assembly_id: str
    to_assembly_id: str
    to_company_id: Optional[str] = None
    lox_tonnes: Optional[NonNegTonnes] = None
    lh2_tonnes: Optional[NonNegTonnes] = None
    rp1_tonnes: Optional[NonNegTonnes] = None
    lch4_tonnes: Optional[NonNegTonnes] = None
    xenon_tonnes: Optional[NonNegTonnes] = None


class DockAssemblies(_Action):
    """Mate two co-located idle assemblies (in orbit runs the 2D CW RK4 orbital_docking flight). Domain: manufacturing."""

    model_config = _cfg({"kind": "dock_assemblies", "primary_assembly_id": "asm-001", "secondary_assembly_id": "asm-005"})
    kind: Literal["dock_assemblies"] = "dock_assemblies"
    primary_assembly_id: str
    secondary_assembly_id: str


class UndockAssembly(_Action):
    """Detach the most recently docked child assembly. Domain: manufacturing."""

    model_config = _cfg({"kind": "undock_assembly", "assembly_id": "asm-001"})
    kind: Literal["undock_assembly"] = "undock_assembly"
    assembly_id: str


class CommissionShipyardBuild(_Action):
    """Fabricate a blueprint at a rival's public orbital shipyard with your co-located BOM + $/t berth fee. Domain: manufacturing."""

    model_config = _cfg({"kind": "commission_shipyard_build", "shipyard_assembly_id": "asm-yard-1",
                         "blueprint_id": "bp-0009", "max_fee_per_t": 20000.0, "label": "Tug-1"})
    kind: Literal["commission_shipyard_build"] = "commission_shipyard_build"
    shipyard_assembly_id: str
    blueprint_id: str
    max_fee_per_t: float = Field(..., ge=0.0)
    label: Optional[str] = Field(None, max_length=64)


# =============================================================================
# 4.5 Astrogation, Mass Drivers, Prospecting & Policy (4)
# =============================================================================


class LaunchTransit(_Action):
    """Launch from an Earth pad or depart an orbital/body node.

    Earth surface launches require explicit launch_azimuth_deg inside the spaceport
    corridor; orbital and inter-body transfers require explicit tof_hours (1..=200000).
    Supply destination_node, or target_body + target_lat_deg + target_lon_deg to land
    anywhere (creates site:<body>:<lat>:<lon>). weather_override=true launches through
    a scrub (1.65x shear + lightning RUD risk). Domain: astrogation. Max 4 surface launches per tick.
    """

    model_config = _cfg({"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1",
                         "destination_node": "leo_return", "launch_azimuth_deg": 45.0})
    kind: Literal["launch_transit"] = "launch_transit"
    assembly_id: str
    destination_node: Optional[str] = None
    target_body: Optional[str] = None
    target_lat_deg: Optional[float] = Field(None, ge=-89.9, le=89.9)
    target_lon_deg: Optional[float] = Field(None, ge=-180.0, le=180.0)
    launch_azimuth_deg: Optional[float] = Field(None, ge=0.0, le=360.0, description="Required for Earth surface launches.")
    tof_hours: Optional[float] = Field(None, ge=1.0, le=200000.0, description="Required for orbital / inter-body legs.")
    cargo: Optional[CargoMap] = None
    kits: Optional[list[str]] = Field(None, max_length=60)
    transfer_mode: Optional[TransferMode] = None
    entry_fpa_deg: Optional[float] = Field(None, ge=-89.0, le=-0.1)
    weather_override: Optional[bool] = None

    @model_validator(mode="after")
    def _one_destination_form(self) -> "LaunchTransit":
        surface = [self.target_body, self.target_lat_deg, self.target_lon_deg]
        has_surface = all(v is not None for v in surface)
        partial_surface = any(v is not None for v in surface) and not has_surface
        if partial_surface:
            raise ValueError("target_body, target_lat_deg and target_lon_deg must be supplied together")
        if self.destination_node is None and not has_surface:
            raise ValueError("supply destination_node or (target_body + target_lat_deg + target_lon_deg)")
        if self.destination_node is not None and has_surface:
            raise ValueError("supply either destination_node or target_body/lat/lon, not both")
        return self


class FireMassDriver(_Action):
    """Fire unpowered bulk cargo pods (<= 25 t per mass_driver module) from an airless low-g body
    into an orbital catch node using electrical energy only. Domain: astrogation."""

    model_config = _cfg({"kind": "fire_mass_driver", "assembly_id": "asm-md-1", "destination_node": "llo_depot",
                         "cargo": {"water_ice": 20.0}})
    kind: Literal["fire_mass_driver"] = "fire_mass_driver"
    assembly_id: str
    destination_node: str
    cargo: CargoMap


class ScanSurfaceSwathe(_Action):
    """Powered sensor_suite pass producing a 5x5 GeoScanCell grid, flushed in recon_geoscan
    during a high_gain_pass. radius_deg 2.0..=25.0 (default 12.0). Domain: astrogation."""

    model_config = _cfg({"kind": "scan_surface_swathe", "assembly_id": "asm-sat-1", "body_id": "moon",
                         "center_lat_deg": -89.0, "center_lon_deg": 120.0, "radius_deg": 6.0})
    kind: Literal["scan_surface_swathe"] = "scan_surface_swathe"
    assembly_id: str
    body_id: str
    center_lat_deg: float = Field(..., ge=-90.0, le=90.0)
    center_lon_deg: float = Field(..., ge=-180.0, le=180.0)
    radius_deg: float = Field(12.0, ge=2.0, le=25.0)


class SetPolicy(_Action):
    """Set baseline operational policy, industrial recipe, or wireless power-beam target. Domain: astrogation."""

    model_config = _cfg({"kind": "set_policy", "assembly_id": "asm-002", "duty_cycle": 0.8, "recipe": "ice_electrolysis",
                         "priority": 2, "enabled": True})
    kind: Literal["set_policy"] = "set_policy"
    assembly_id: str
    duty_cycle: Optional[float] = Field(None, ge=0.0, le=1.5)
    recipe: Optional[str] = None
    extract_target: Optional[str] = None
    priority: Optional[int] = Field(None, ge=1, le=5)
    enabled: Optional[bool] = None
    power_beam_target_node: Optional[str] = None
    power_beam_target_company: Optional[str] = None


# =============================================================================
# 4.6 Markets, Credit & Sealed RFPs (6)
# =============================================================================


class SpotTrade(_Action):
    """Trade with the Earth spaceport market ("earth" aliases home_spaceport_id).

    delta_tonnes > 0 buys at ask + AMM impact + regional multiplier; < 0 sells
    provenance-backed space exports into Earth demand curves (non-exports take a
    0.50x scrap haircut). abs(delta_tonnes) <= 500. Domain: markets.
    """

    model_config = _cfg({"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 415.0})
    kind: Literal["spot_trade"] = "spot_trade"
    node_id: str
    commodity: Commodity
    delta_tonnes: float = Field(..., ge=-MAX_SPOT_TONNES, le=MAX_SPOT_TONNES, description="+buy / -sell, abs <= 500 t.")

    @field_validator("delta_tonnes")
    @classmethod
    def _nonzero(cls, v: float) -> float:
        if v == 0.0:
            raise ValueError("delta_tonnes must be non-zero")
        return v


class PostMarketOrder(_Action):
    """Post a resting limit order on a node's uniform-price batch orderbook (clears once per
    tick in Stage 7, 50 bps fee, physical custody, self-trade blocked). Max 32 resting
    orders per company. Domain: markets."""

    model_config = _cfg({"kind": "post_market_order", "node_id": "llo_depot", "commodity": "lox", "side": "sell",
                         "limit_price": 1280.0, "quantity": 12.5, "ttl_ticks": 240})
    kind: Literal["post_market_order"] = "post_market_order"
    node_id: str
    commodity: Commodity
    side: OrderSide
    limit_price: float = Field(..., gt=0.0)
    quantity: float = Field(..., gt=0.0, le=MAX_ORDER_TONNES)
    ttl_ticks: int = Field(240, ge=1, le=1000)


class CancelMarketOrder(_Action):
    """Cancel a resting order and refund remaining escrow. Domain: markets."""

    model_config = _cfg({"kind": "cancel_market_order", "order_id": "ord-0102"})
    kind: Literal["cancel_market_order"] = "cancel_market_order"
    order_id: str


class DrawCredit(_Action):
    """Draw Venture Credit ($1.0M ceiling, $2.5M after first Earth orbit; 2% origination
    + 0.00015/tick interest; debt is subtracted from NEV). Domain: markets."""

    model_config = _cfg({"kind": "draw_credit", "amount": 250000.0})
    kind: Literal["draw_credit"] = "draw_credit"
    amount: float = Field(..., gt=0.0)


class RepayCredit(_Action):
    """Repay Venture Credit principal. Domain: markets."""

    model_config = _cfg({"kind": "repay_credit", "amount": 250000.0})
    kind: Literal["repay_credit"] = "repay_credit"
    amount: float = Field(..., gt=0.0)


class SubmitRfpBid(_Action):
    """Submit a sealed reverse-auction bid (35%..100% of ceiling) before bid_deadline_tick;
    escrows a 10% performance bond. Domain: markets."""

    model_config = _cfg({"kind": "submit_rfp_bid", "rfp_id": "rfp-0012", "ask_payout": 640000.0})
    kind: Literal["submit_rfp_bid"] = "submit_rfp_bid"
    rfp_id: str
    ask_payout: float = Field(..., gt=0.0)


# =============================================================================
# 4.7 P2P Utilities, Contracts, Consortiums & Comms (15)
# =============================================================================


class SetUtilityTariff(_Action):
    """Publish a UtilityTariff on a depot, power_beamer, comms_relay, landing_pad or shipyard. Domain: p2p."""

    model_config = _cfg({"kind": "set_utility_tariff", "assembly_id": "asm-depot-1",
                         "tariff": {"public_access": True, "depot_price_per_t": {"lox": 1400.0, "lh2": 4800.0}}})
    kind: Literal["set_utility_tariff"] = "set_utility_tariff"
    assembly_id: str
    tariff: UtilityTariff


class BuyDepotFuel(_Action):
    """Atomically refuel spacecraft_id from a rival's co-located public fuel depot. Domain: p2p.

    ``propellant`` accepts a commodity (lox, lh2, lch4, rp1, xenon) or a PropellantType
    (the docs do not pin down which; both are accepted).
    """

    model_config = _cfg({"kind": "buy_depot_fuel", "spacecraft_id": "asm-005", "depot_assembly_id": "asm-depot-1",
                         "propellant": "lox", "max_unit_price": 1500.0})
    kind: Literal["buy_depot_fuel"] = "buy_depot_fuel"
    spacecraft_id: str
    depot_assembly_id: str
    propellant: Union[Commodity, PropellantType]
    max_unit_price: float = Field(..., ge=0.0)


class SubscribePowerGrid(_Action):
    """Subscribe a node's assemblies to a public wireless power_beamer (max_kw 0 unsubscribes). Domain: p2p."""

    model_config = _cfg({"kind": "subscribe_power_grid", "target_node": "shackleton_rim",
                         "provider_assembly_id": "asm-beam-1", "max_kw": 120.0, "max_price_per_kwh": 0.9})
    kind: Literal["subscribe_power_grid"] = "subscribe_power_grid"
    target_node: str
    provider_assembly_id: str
    max_kw: float = Field(..., ge=0.0)
    max_price_per_kwh: float = Field(..., ge=0.0)


class SetPeeringPolicy(_Action):
    """Fee ceilings for automatic public ground-dish/relay peering and landing-pad leases. Domain: p2p."""

    model_config = _cfg({"kind": "set_peering_policy", "max_auto_relay_fee": 500, "max_auto_pad_fee": 25000})
    kind: Literal["set_peering_policy"] = "set_peering_policy"
    max_auto_relay_fee: float = Field(..., ge=0.0)
    max_auto_pad_fee: float = Field(..., ge=0.0)


class PublishServiceListing(_Action):
    """Advertise a commercial service on /v1/p2p/listings (cap 24 per company). Domain: p2p."""

    model_config = _cfg({"kind": "publish_service_listing", "service_kind": "launch_rideshare",
                         "node_id": "earth_kourou", "destination_node": "leo_equatorial", "unit_price": 9500.0,
                         "capacity": 10.0, "description": "Rideshare to leo_equatorial, $/kg-class pricing per tonne"})
    kind: Literal["publish_service_listing"] = "publish_service_listing"
    service_kind: ServiceKind
    node_id: str
    unit_price: float = Field(..., ge=0.0)
    capacity: float = Field(..., ge=0.0)
    description: str = Field(..., max_length=512)
    destination_node: Optional[str] = None


class CancelListing(_Action):
    """Remove an active service listing. Domain: p2p."""

    model_config = _cfg({"kind": "cancel_listing", "listing_id": "lst-0007"})
    kind: Literal["cancel_listing"] = "cancel_listing"
    listing_id: str


class ProposeP2pContract(_Action):
    """Escrow ``payment`` and propose a bilateral P2pTerms contract (cap 16 open proposals). Domain: p2p."""

    model_config = _cfg({"kind": "propose_p2p_contract", "counterparty_id": "co_07",
                         "terms": {"kind": "commodity_delivery", "node_id": "llo_depot", "commodity": "lox", "quantity": 40.0},
                         "payment": 46000.0, "duration_ticks": 60})
    kind: Literal["propose_p2p_contract"] = "propose_p2p_contract"
    counterparty_id: str
    terms: P2pTerms
    payment: float = Field(..., ge=0.0)
    duration_ticks: int = Field(..., ge=1)


class AcceptP2pContract(_Action):
    """Accept a proposed contract as counterparty. Domain: p2p."""

    model_config = _cfg({"kind": "accept_p2p_contract", "contract_id": "ctr-0011"})
    kind: Literal["accept_p2p_contract"] = "accept_p2p_contract"
    contract_id: str


class CancelP2pProposal(_Action):
    """Cancel an unaccepted proposal and refund escrow. Domain: p2p."""

    model_config = _cfg({"kind": "cancel_p2p_proposal", "contract_id": "ctr-0011"})
    kind: Literal["cancel_p2p_proposal"] = "cancel_p2p_proposal"
    contract_id: str


class ProposeConsortium(_Action):
    """Propose a multi-company contract with basis-point payout splits (sum(share_bps) == 10000). Domain: p2p."""

    model_config = _cfg({
        "kind": "propose_consortium", "title": "Lunar rare-earth chain", "target_rfp_id": "rfp-0012",
        "sponsor_bounty": 0.0, "duration_ticks": 1200,
        "legs": [
            {"description": "Deliver 12t refined_rare to earth", "kind": "commodity_delivery", "node_id": "earth",
             "commodity": "refined_rare", "quantity": 12.0, "share_bps": 5000},
            {"description": "Power the refinery", "kind": "sustained_power", "node_id": "shackleton_rim",
             "min_kw": 150.0, "sustain_ticks": 40, "share_bps": 5000},
        ],
    })
    kind: Literal["propose_consortium"] = "propose_consortium"
    title: str = Field(..., min_length=1, max_length=128)
    legs: list[ConsortiumLegSpec] = Field(..., min_length=1, max_length=16)
    target_rfp_id: Optional[str] = None
    sponsor_bounty: Optional[float] = Field(None, ge=0.0)
    duration_ticks: int = Field(1200, ge=1)

    @model_validator(mode="after")
    def _shares_sum(self) -> "ProposeConsortium":
        total = sum(leg.share_bps for leg in self.legs)
        if total != 10000:
            raise ValueError(f"sum(share_bps) must equal 10000 (got {total})")
        return self


class ClaimConsortiumLeg(_Action):
    """Claim an open or assigned consortium leg. Domain: p2p."""

    model_config = _cfg({"kind": "claim_consortium_leg", "consortium_id": "cons-0003", "leg_index": 1})
    kind: Literal["claim_consortium_leg"] = "claim_consortium_leg"
    consortium_id: str
    leg_index: int = Field(..., ge=0)


class SetTrustedPeers(_Action):
    """Whitelist companies for direct incoming cargo/propellant/power transfers (no required fields). Domain: p2p."""

    model_config = _cfg({"kind": "set_trusted_peers", "trusted_companies": ["co_07", "co_12"], "allow_all_transfers": False})
    kind: Literal["set_trusted_peers"] = "set_trusted_peers"
    trusted_companies: Optional[list[str]] = Field(None, max_length=256)
    allow_all_transfers: Optional[bool] = None


class TransferCargo(_Action):
    """Transfer node inventory and/or stowed kits to another company. Domain: p2p."""

    model_config = _cfg({"kind": "transfer_cargo", "node_id": "leo_return", "to_company_id": "co_07",
                         "cargo": {"lox": 20.0}})
    kind: Literal["transfer_cargo"] = "transfer_cargo"
    node_id: str
    to_company_id: str
    cargo: CargoMap
    kits: Optional[list[str]] = Field(None, max_length=60)


class TransferPower(_Action):
    """Transfer battery energy between co-located assemblies. Domain: p2p."""

    model_config = _cfg({"kind": "transfer_power", "from_assembly_id": "asm-001", "to_assembly_id": "asm-009", "kwh": 120.0})
    kind: Literal["transfer_power"] = "transfer_power"
    from_assembly_id: str
    to_assembly_id: str
    kwh: float = Field(..., gt=0.0)
    to_company_id: Optional[str] = None


class SendComms(_Action):
    """Broadcast publicly to /v1/comms (recipient_id omitted/null) or DM a company (dm_received). Domain: p2p."""

    model_config = _cfg({"kind": "send_comms", "topic": "llo_lox_supply",
                         "body": "Offering 40t LOX at llo_depot for $1,150/t.", "recipient_id": None})
    kind: Literal["send_comms"] = "send_comms"
    topic: str = Field(..., min_length=1, max_length=64)
    body: str = Field(..., max_length=2000)
    recipient_id: Optional[str] = None


# =============================================================================
# Union, batch, registry
# =============================================================================

ACTION_MODELS: list[type[BaseModel]] = [
    # vehicle (3)
    RegisterBlueprint, DesignParametricVehicle, DeleteBlueprint,
    # software (6)
    UploadFlightSoftware, BindFlightSoftware, DeleteFlightSoftware,
    UploadSiteAutonomy, BindSiteAutonomy, DeleteSiteAutonomy,
    # spaceports (4)
    BuildEarthPad, SetEarthPadTariff, EarthSurfaceTransfer, CancelQueuedCommand,
    # manufacturing (10)
    BuildAssembly, DeployKit, RepackAssembly, ScrapAssembly, RepairAssembly,
    RefuelAssembly, TransferPropellant, DockAssemblies, UndockAssembly, CommissionShipyardBuild,
    # astrogation (4)
    LaunchTransit, FireMassDriver, ScanSurfaceSwathe, SetPolicy,
    # markets (6)
    SpotTrade, PostMarketOrder, CancelMarketOrder, DrawCredit, RepayCredit, SubmitRfpBid,
    # p2p (15)
    SetUtilityTariff, BuyDepotFuel, SubscribePowerGrid, SetPeeringPolicy, PublishServiceListing,
    CancelListing, ProposeP2pContract, AcceptP2pContract, CancelP2pProposal, ProposeConsortium,
    ClaimConsortiumLeg, SetTrustedPeers, TransferCargo, TransferPower, SendComms,
]

_DOMAIN_SIZES = [("vehicle", 3), ("software", 6), ("spaceports", 4), ("manufacturing", 10),
                 ("astrogation", 4), ("markets", 6), ("p2p", 15)]

ACTION_KINDS: list[str] = [m.model_fields["kind"].default for m in ACTION_MODELS]
ACTION_DOMAINS: dict[str, str] = {}
_i = 0
for _domain, _n in _DOMAIN_SIZES:
    for _m in ACTION_MODELS[_i:_i + _n]:
        ACTION_DOMAINS[_m.model_fields["kind"].default] = _domain
    _i += _n
ACTION_MODEL_BY_KIND: dict[str, type[BaseModel]] = dict(zip(ACTION_KINDS, ACTION_MODELS))

assert len(ACTION_KINDS) == 48 and len(set(ACTION_KINDS)) == 48

Action = Annotated[
    Union[
        RegisterBlueprint, DesignParametricVehicle, DeleteBlueprint,
        UploadFlightSoftware, BindFlightSoftware, DeleteFlightSoftware,
        UploadSiteAutonomy, BindSiteAutonomy, DeleteSiteAutonomy,
        BuildEarthPad, SetEarthPadTariff, EarthSurfaceTransfer, CancelQueuedCommand,
        BuildAssembly, DeployKit, RepackAssembly, ScrapAssembly, RepairAssembly,
        RefuelAssembly, TransferPropellant, DockAssemblies, UndockAssembly, CommissionShipyardBuild,
        LaunchTransit, FireMassDriver, ScanSurfaceSwathe, SetPolicy,
        SpotTrade, PostMarketOrder, CancelMarketOrder, DrawCredit, RepayCredit, SubmitRfpBid,
        SetUtilityTariff, BuyDepotFuel, SubscribePowerGrid, SetPeeringPolicy, PublishServiceListing,
        CancelListing, ProposeP2pContract, AcceptP2pContract, CancelP2pProposal, ProposeConsortium,
        ClaimConsortiumLeg, SetTrustedPeers, TransferCargo, TransferPower, SendComms,
    ],
    Field(discriminator="kind"),
]


class ActionBatch(BaseModel):
    """Body of ``POST /v1/company/actions``: 1..=64 actions plus an optional idempotency key.

    Duplicate idempotency_key (per company) returns ``queued: 0, deduplicated: true``.
    """

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "idempotency_key": "boot-01-fuel-starter",
                    "actions": [
                        {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 415.0},
                        {"kind": "spot_trade", "node_id": "earth", "commodity": "lch4", "delta_tonnes": 91.0},
                        {"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": 16.0},
                        {"kind": "refuel_assembly", "assembly_id": "asm_starter_lifter_1",
                         "lox_tonnes": 414.1, "lch4_tonnes": 90.2, "lh2_tonnes": 15.8},
                    ],
                }
            ]
        },
    )

    actions: list[Action] = Field(..., min_length=1, max_length=64, description="1..=64 typed actions.")
    idempotency_key: Optional[str] = Field(None, max_length=128, description="Deterministic key; retries with the same key are deduplicated.")


def example_for(kind: str) -> dict[str, Any]:
    """Return the documented example payload for an action kind."""
    model = ACTION_MODEL_BY_KIND[kind]
    return copy.deepcopy(model.model_config["json_schema_extra"]["examples"][0])  # type: ignore[index]


__all__ = [
    "Action",
    "ActionBatch",
    "ACTION_KINDS",
    "ACTION_DOMAINS",
    "ACTION_MODELS",
    "ACTION_MODEL_BY_KIND",
    "MAX_SOURCE_BYTES",
    "example_for",
] + [m.__name__ for m in ACTION_MODELS]
