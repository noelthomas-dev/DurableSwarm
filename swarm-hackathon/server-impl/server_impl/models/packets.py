"""Company stream packets (docs_protocol §4-§5).

Every data frame on ``WS /ws/company/stream`` and every element of
``GET /v1/company/stream .packets[]`` uses the envelope
``{"seq", "tick", "kind", "data"}``. There are nine packet kinds. Two control
frames carry no ``seq``: ``hello`` (always first on a socket) and
``stream_lagged`` (slow consumer).

Data models use ``extra='allow'`` because the server may add fields; the
examples are the exact JSON from the docs.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from .enums import Clearance, FlightPhase, LinkTier

PACKET_KINDS = [
    "action_receipt",
    "command_queued",
    "telemetry_pulse",
    "recon_geoscan",
    "assay_discovery",
    "flight_playback",
    "order_fill",
    "event",
    "dm_received",
]


def _allow(example: Optional[dict[str, Any]] = None) -> ConfigDict:
    if example is None:
        return ConfigDict(extra="allow")
    return ConfigDict(extra="allow", json_schema_extra={"examples": [example]})


# --- 5.1 action_receipt -----------------------------------------------------


class ActionReceiptData(BaseModel):
    """Emitted when a queued action executes (or fails / enters store-and-forward).

    When deferred into the command_queue, also carries command_id, target_node,
    queued_for_pass_tick and execute_tick.
    """

    model_config = _allow({
        "company_id": "co-a1b2c3", "ok": True,
        "summary": "Launched asm_starter_lifter_1 -> leo_return (azimuth 51.6 deg, transit tr-9f2a)",
        "created_id": "tr-9f2a", "tick": 813,
    })
    company_id: str
    ok: bool
    summary: str
    created_id: Optional[str] = None
    tick: int
    command_id: Optional[str] = None
    target_node: Optional[str] = None
    queued_for_pass_tick: Optional[int] = None
    execute_tick: Optional[int] = None


# --- 5.2 command_queued -----------------------------------------------------


class CommandQueuedData(BaseModel):
    """A remote off-Earth action queued in store-and-forward awaiting an AOS pass."""

    model_config = _allow({"command_id": "cmd-0041", "target_node": "shackleton_rim", "queued_tick": 813,
                           "queued_for_pass_tick": 815, "execute_tick": 816})
    command_id: str
    target_node: str
    queued_tick: int
    queued_for_pass_tick: int
    execute_tick: int


# --- 5.3 telemetry_pulse ----------------------------------------------------


class HomeWeather(BaseModel):
    """Live synoptic weather at a spaceport."""

    model_config = _allow({"spaceport_id": "earth_kourou", "wind_shear_ms": 11.4, "cloud_cover": 0.28,
                           "lightning_risk": 0.04, "clearance": "clear", "next_clear_eta_ticks": 0})
    spaceport_id: str
    wind_shear_ms: float
    cloud_cover: float
    lightning_risk: float
    clearance: Clearance
    next_clear_eta_ticks: int


class AssemblyTelemetryHighGain(BaseModel):
    """Per-assembly vitals at Tier-1 ``high_gain_pass`` (full detail)."""

    model_config = _allow({"assembly_id": "asm-001", "label": "LEO-Shipyard-1", "node_id": "leo_return",
                           "in_transit": False, "link_tier": "high_gain_pass", "health": 0.99, "battery_kwh": 420.5,
                           "fuel_t": 18.25, "power_ratio": 1.0, "bus_temp_k": 294.3, "has_fault": False})
    assembly_id: str
    label: Optional[str] = None
    blueprint_id: Optional[str] = None
    node_id: Optional[str] = None
    in_transit: bool
    link_tier: Literal["high_gain_pass"]
    health: float
    battery_kwh: float
    fuel_t: float
    power_ratio: float
    bus_temp_k: float
    has_fault: bool


class AssemblyTelemetryBeacon(BaseModel):
    """Per-assembly vitals at Tier-2 ``low_rate_beacon`` (8 kbps housekeeping)."""

    model_config = _allow({"assembly_id": "asm-002", "label": "Luna-Rig-1", "blueprint_id": "bp-rig",
                           "node_id": "shackleton_rim", "in_transit": False, "link_tier": "low_rate_beacon",
                           "alive": True, "health_bucket": "nominal", "power_ok": True, "fault_flag": False,
                           "next_pass_tick": 815})
    assembly_id: str
    label: Optional[str] = None
    blueprint_id: Optional[str] = None
    node_id: Optional[str] = None
    in_transit: bool
    link_tier: Literal["low_rate_beacon"]
    alive: bool
    health_bucket: str
    power_ok: bool
    fault_flag: bool
    next_pass_tick: Optional[int] = None


class AssemblyTelemetryBlackout(BaseModel):
    """Per-assembly entry at Tier-3 ``occluded_blackout`` (no vitals)."""

    model_config = _allow({"assembly_id": "asm-003", "label": "Farside-Miner", "node_id": "farside_relay",
                           "in_transit": False, "link_tier": "occluded_blackout", "status": "blackout",
                           "next_pass_tick": 821})
    assembly_id: str
    label: Optional[str] = None
    blueprint_id: Optional[str] = None
    node_id: Optional[str] = None
    in_transit: bool
    link_tier: Literal["occluded_blackout"]
    status: str = "blackout"
    next_pass_tick: Optional[int] = None


AssemblyTelemetry = Annotated[
    Union[AssemblyTelemetryHighGain, AssemblyTelemetryBeacon, AssemblyTelemetryBlackout],
    Field(discriminator="link_tier"),
]


class TelemetryPulseData(BaseModel):
    """Once per tick per company: cash, debt, macro revenue, home weather, counts, pass-gated assemblies."""

    model_config = _allow({
        "tick": 813, "cash": 3421850.5, "credit_debt": 0.0, "beamed_power_revenue_usd": 12480.0,
        "orbital_compute_revenue_usd": 0.0, "home_spaceport_id": "earth_kourou",
        "home_weather": {"spaceport_id": "earth_kourou", "wind_shear_ms": 11.4, "cloud_cover": 0.28,
                         "lightning_risk": 0.04, "clearance": "clear", "next_clear_eta_ticks": 0},
        "in_transit_count": 2, "command_queue_len": 1,
        "assemblies": [
            {"assembly_id": "asm-001", "label": "LEO-Shipyard-1", "node_id": "leo_return", "in_transit": False,
             "link_tier": "high_gain_pass", "health": 0.99, "battery_kwh": 420.5, "fuel_t": 18.25,
             "power_ratio": 1.0, "bus_temp_k": 294.3, "has_fault": False},
            {"assembly_id": "asm-002", "label": "Luna-Rig-1", "blueprint_id": "bp-rig", "node_id": "shackleton_rim",
             "in_transit": False, "link_tier": "low_rate_beacon", "alive": True, "health_bucket": "nominal",
             "power_ok": True, "fault_flag": False, "next_pass_tick": 815},
            {"assembly_id": "asm-003", "label": "Farside-Miner", "node_id": "farside_relay", "in_transit": False,
             "link_tier": "occluded_blackout", "status": "blackout", "next_pass_tick": 821},
        ],
    })
    tick: int
    cash: float
    credit_debt: float
    beamed_power_revenue_usd: float
    orbital_compute_revenue_usd: float
    home_spaceport_id: str
    home_weather: HomeWeather
    in_transit_count: int
    command_queue_len: int
    assemblies: list[AssemblyTelemetry]


# --- 5.4 recon_geoscan ------------------------------------------------------


class GeoScanCell(BaseModel):
    """One cell of a 5x5 scan_surface_swathe grid."""

    model_config = _allow({"body_id": "moon", "lat_deg": -89.4, "lon_deg": 122.0, "scanned_tick": 812,
                           "noise_sigma": 0.08, "grades": {"water_ice": 0.062, "regolith": 0.91, "rare_earths": 0.004},
                           "terrain_slope_deg": 6.4, "boulder_hazard": 0.14, "horizon_sun_mask": 0.86,
                           "co2_atm_available": False})
    body_id: str
    lat_deg: float
    lon_deg: float
    scanned_tick: int
    noise_sigma: float
    grades: dict[str, float]
    terrain_slope_deg: float
    boulder_hazard: float
    horizon_sun_mask: float
    co2_atm_available: bool = False


class ReconGeoscanData(BaseModel):
    """Buffered scan cells flushed during a Tier-1 high_gain_pass (persist immediately)."""

    model_config = _allow({"body_id": "moon", "pass_bandwidth_kbps": 148200.0, "cells_count": 1, "cells": [
        GeoScanCell.model_config["json_schema_extra"]["examples"][0]]})  # type: ignore[index]
    body_id: str
    pass_bandwidth_kbps: float
    cells_count: int
    cells: list[GeoScanCell]


# --- 5.5 assay_discovery ----------------------------------------------------


class AssayDiscoveryData(BaseModel):
    """A node's survey_level advanced and downlinked during a Tier-1 pass."""

    model_config = _allow({"node_id": "shackleton_rim", "survey_level": 2, "direct_survey": True,
                           "revealed_deposits": {"water_ice": 0.058, "regolith": 0.92},
                           "discovered_quirk": "polar_perpetual_ridge"})
    node_id: str
    survey_level: int
    direct_survey: bool
    revealed_deposits: dict[str, float]
    discovered_quirk: Optional[str] = None


# --- 5.6 flight_playback ----------------------------------------------------


class FlightPlaybackData(BaseModel):
    """Complete 0.5 s RK4 flight trace, downlinked over a Tier-1 pass (persist immediately)."""

    model_config = _allow({
        "id": "flt-0089", "tick": 813, "company_id": "co-a1b2c3", "company_name": "Acme Aerospace",
        "assembly_id": "asm_starter_lifter_1", "assembly_label": "Starter Lifter Mk-I", "body_id": "earth",
        "from_node": "earth_kourou", "to_node": "leo_return", "phase": "ascent", "outcome": "success",
        "diagnostic": "Orbit achieved at T+476.5s: 162.4 x 224.8 km (Max-Q 31.2 kPa, peak 4.1g, Δv 9140 m/s)",
        "flight_time_s": 476.5, "peak_q_pa": 31200.0, "peak_mach": 24.3, "peak_g_load": 4.1,
        "peak_heat_wm2": 8400.0, "achieved_apoapsis_m": 224800.0, "achieved_periapsis_m": 162400.0,
        "booster_recovered": True, "booster_touchdown_ms": 1.9, "booster_pad_error_m": 820.0,
        "delta_v_expended_ms": 9140.0, "propellant_used_t": 491.2, "propellant_remaining_t": 28.8,
        "events": ["T+148.0s Stage 1 separation...", "T+476.5s SECO — Stable orbit achieved!"],
        "telemetry": [], "booster_telemetry": [],
    })
    id: str
    tick: int
    company_id: str
    company_name: Optional[str] = None
    assembly_id: str
    assembly_label: Optional[str] = None
    body_id: str
    from_node: Optional[str] = None
    to_node: Optional[str] = None
    phase: FlightPhase
    outcome: str
    diagnostic: str
    flight_time_s: float
    peak_q_pa: Optional[float] = None
    peak_mach: Optional[float] = None
    peak_g_load: Optional[float] = None
    peak_heat_wm2: Optional[float] = None
    achieved_apoapsis_m: Optional[float] = None
    achieved_periapsis_m: Optional[float] = None
    booster_recovered: Optional[bool] = None
    booster_touchdown_ms: Optional[float] = None
    booster_pad_error_m: Optional[float] = None
    delta_v_expended_ms: Optional[float] = None
    propellant_used_t: Optional[float] = None
    propellant_remaining_t: Optional[float] = None
    events: list[str] = Field(default_factory=list)
    telemetry: list[dict[str, Any]] = Field(default_factory=list)
    booster_telemetry: list[dict[str, Any]] = Field(default_factory=list)


# --- 5.7 order_fill ---------------------------------------------------------


class OrderFillData(BaseModel):
    """Your limit order filled in the per-tick uniform-price batch clearing (Stage 7)."""

    model_config = _allow({"id": "trd-1024", "tick": 813, "node_id": "llo_depot", "commodity": "lox",
                           "buyer_id": "co-a1b2c3", "seller_id": "co-z9y8x7", "price": 1280.0, "quantity": 12.5})
    id: str
    tick: int
    node_id: str
    commodity: str
    buyer_id: str
    seller_id: str
    price: float
    quantity: float


# --- 5.8 event --------------------------------------------------------------


class EventData(BaseModel):
    """Company-targeted alert (thermal runaway, RUD, fault, contract settlement, RFP award ...)."""

    model_config = _allow({"tick": 813, "company_id": "co-a1b2c3", "severity": "warning",
                           "category": "thermal_runaway",
                           "message": "Assembly asm-004 at leo_return exceeded 395 K (402.1 K); hull damaged."})
    tick: int
    company_id: Optional[str] = None
    severity: str
    category: str
    message: str


# --- 5.9 dm_received --------------------------------------------------------


class DmReceivedData(BaseModel):
    """Private inter-company direct message."""

    model_config = _allow({"id": "msg-512", "tick": 813, "sender_id": "co-z9y8x7", "recipient_id": "co-a1b2c3",
                           "topic": "llo_lox_supply",
                           "body": "Offering 40t LOX at llo_depot for $1,150/t on bilateral contract."})
    id: str
    tick: int
    sender_id: str
    recipient_id: str
    topic: str
    body: str


# --- Envelopes ---------------------------------------------------------------


class StreamPacket(BaseModel):
    """Generic envelope used by every stream data frame."""

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [
        {"seq": 4411, "tick": 813, "kind": "action_receipt", "data": ActionReceiptData.model_config["json_schema_extra"]["examples"][0]}  # type: ignore[index]
    ]})
    seq: int = Field(..., description="Monotonic per-company sequence number within stream_epoch.")
    tick: int
    kind: Literal[
        "action_receipt", "command_queued", "telemetry_pulse", "recon_geoscan", "assay_discovery",
        "flight_playback", "order_fill", "event", "dm_received",
    ]
    data: dict[str, Any]


def _typed(kind: str, data_model: type[BaseModel], name: str) -> type[BaseModel]:
    ex = data_model.model_config.get("json_schema_extra", {}).get("examples", [{}])[0]  # type: ignore[union-attr]
    cls = type(
        name,
        (BaseModel,),
        {
            "__annotations__": {"seq": int, "tick": int, "kind": Literal[kind], "data": data_model},  # type: ignore[valid-type]
            "__doc__": f"Typed `{kind}` stream packet.",
            "model_config": ConfigDict(extra="forbid", json_schema_extra={"examples": [{"seq": 1, "tick": 1, "kind": kind, "data": ex}]}),
            "__module__": __name__,
        },
    )
    return cls


ActionReceiptPacket = _typed("action_receipt", ActionReceiptData, "ActionReceiptPacket")
CommandQueuedPacket = _typed("command_queued", CommandQueuedData, "CommandQueuedPacket")
TelemetryPulsePacket = _typed("telemetry_pulse", TelemetryPulseData, "TelemetryPulsePacket")
ReconGeoscanPacket = _typed("recon_geoscan", ReconGeoscanData, "ReconGeoscanPacket")
AssayDiscoveryPacket = _typed("assay_discovery", AssayDiscoveryData, "AssayDiscoveryPacket")
FlightPlaybackPacket = _typed("flight_playback", FlightPlaybackData, "FlightPlaybackPacket")
OrderFillPacket = _typed("order_fill", OrderFillData, "OrderFillPacket")
EventPacket = _typed("event", EventData, "EventPacket")
DmReceivedPacket = _typed("dm_received", DmReceivedData, "DmReceivedPacket")

TypedStreamPacket = Annotated[
    Union[
        ActionReceiptPacket, CommandQueuedPacket, TelemetryPulsePacket, ReconGeoscanPacket,  # type: ignore[valid-type]
        AssayDiscoveryPacket, FlightPlaybackPacket, OrderFillPacket, EventPacket, DmReceivedPacket,  # type: ignore[valid-type]
    ],
    Field(discriminator="kind"),
]

PACKET_DATA_MODELS: dict[str, type[BaseModel]] = {
    "action_receipt": ActionReceiptData,
    "command_queued": CommandQueuedData,
    "telemetry_pulse": TelemetryPulseData,
    "recon_geoscan": ReconGeoscanData,
    "assay_discovery": AssayDiscoveryData,
    "flight_playback": FlightPlaybackData,
    "order_fill": OrderFillData,
    "event": EventData,
    "dm_received": DmReceivedData,
}


class HelloFrame(BaseModel):
    """First frame on every company WebSocket (no ``seq``). Compare stream_epoch / latest_seq
    with your stored cursor to detect resets and eviction gaps."""

    model_config = ConfigDict(extra="allow", json_schema_extra={"examples": [{
        "kind": "hello", "company_id": "co-a1b2c3", "current_tick": 812, "home_spaceport_id": "earth_kourou",
        "stream_epoch": 0, "latest_seq": 4410, "min_available_seq": 4195, "retention_window_ticks": 16,
        "buffer_evicted_before_seq": None, "buffer_evicted_before_tick": None,
    }]})
    kind: Literal["hello"] = "hello"
    company_id: str
    current_tick: int
    home_spaceport_id: str
    stream_epoch: int
    latest_seq: int
    min_available_seq: int
    retention_window_ticks: int = 16
    buffer_evicted_before_seq: Optional[int] = None
    buffer_evicted_before_tick: Optional[int] = None


class StreamLaggedFrame(BaseModel):
    """Sent when the socket reader fell behind; backfill via GET /v1/company/stream?after_seq=N."""

    model_config = ConfigDict(extra="allow", json_schema_extra={"examples": [{
        "kind": "stream_lagged", "skipped": 42, "latest_seq": 4490, "min_available_seq": 4210,
        "hint": "Consumer lagged; poll GET /v1/company/stream?after_seq=N within 16 ticks to recover.",
    }]})
    kind: Literal["stream_lagged"] = "stream_lagged"
    skipped: int
    latest_seq: int
    min_available_seq: int
    hint: str = "Consumer lagged; poll GET /v1/company/stream?after_seq=N within 16 ticks to recover."


__all__ = [
    "PACKET_KINDS",
    "PACKET_DATA_MODELS",
    "StreamPacket",
    "TypedStreamPacket",
    "HelloFrame",
    "StreamLaggedFrame",
    "ActionReceiptData",
    "CommandQueuedData",
    "TelemetryPulseData",
    "HomeWeather",
    "AssemblyTelemetry",
    "AssemblyTelemetryHighGain",
    "AssemblyTelemetryBeacon",
    "AssemblyTelemetryBlackout",
    "ReconGeoscanData",
    "GeoScanCell",
    "AssayDiscoveryData",
    "FlightPlaybackData",
    "OrderFillData",
    "EventData",
    "DmReceivedData",
    "ActionReceiptPacket",
    "CommandQueuedPacket",
    "TelemetryPulsePacket",
    "ReconGeoscanPacket",
    "AssayDiscoveryPacket",
    "FlightPlaybackPacket",
    "OrderFillPacket",
    "EventPacket",
    "DmReceivedPacket",
]
