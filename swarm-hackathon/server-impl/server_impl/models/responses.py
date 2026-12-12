"""REST response models with the docs' sample responses as examples.

Where two documents show different shapes for the same endpoint (e.g.
/v1/health in docs_protocol vs docs.txt, /v1/leaderboard ``leaderboard`` vs
``rankings``), the model carries the union of both field sets. All response
models are ``extra='allow'`` so the server can add fields without breaking
clients generated from the OpenAPI spec.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from .packets import HomeWeather


def _allow(*examples: dict[str, Any]) -> ConfigDict:
    return ConfigDict(extra="allow", json_schema_extra={"examples": list(examples)} if examples else None)


# --- Discovery ---------------------------------------------------------------


class HealthResponse(BaseModel):
    """GET /v1/health (public, wait-free)."""

    model_config = _allow({"ok": True, "status": "ok", "world_id": "mv-2026-12-12", "tick": 142,
                           "default_match_ticks": 10080, "tick_ms": 1000, "paused": False,
                           "registration_locked": False, "companies": 48})
    ok: bool = True
    status: str = "ok"
    world_id: str
    tick: int
    default_match_ticks: int
    tick_ms: int
    paused: bool
    registration_locked: bool
    companies: int


class EventResponse(BaseModel):
    """GET /v1/event (public): match metadata."""

    model_config = _allow({"starting_cash": 4000000.0, "sim_hours_per_tick": 8.64, "retention_window_ticks": 16,
                           "registration_mode": "open", "site_password_enabled": False})
    starting_cash: float
    sim_hours_per_tick: float
    retention_window_ticks: int
    registration_mode: str
    site_password_enabled: bool


class RegisterResponse(BaseModel):
    """POST /v1/register: save the sr-... token."""

    model_config = _allow({"company_id": "co_49", "name": "Orbital Foundry", "members": ["Alice", "Bob", "Carol"],
                           "token": "sr-a84f91c2...", "home_spaceport_id": "earth_cape_canaveral",
                           "starting_cash": 4000000.0})
    company_id: str
    name: str
    members: list[str]
    token: str
    home_spaceport_id: str
    starting_cash: float


# --- Company plane -----------------------------------------------------------


class HomeSpaceport(BaseModel):
    """Home spaceport summary inside whoami (weather is the clearance string)."""

    model_config = _allow({"id": "earth_cape_canaveral", "lat_deg": 28.57, "min_azimuth_deg": 35.0,
                           "max_azimuth_deg": 120.0, "weather": "clear"})
    id: str
    lat_deg: float
    min_azimuth_deg: float
    max_azimuth_deg: float
    weather: str


class WhoamiResponse(BaseModel):
    """GET /v1/company/whoami ($0, wait-free handshake)."""

    model_config = _allow({"company_id": "co_01", "name": "Orbital Foundry", "tick": 142, "cash_usd": 4000000.0,
                           "net_economic_value": 4000000.0, "physical_off_earth_assets_value": 0.0,
                           "beamed_power_revenue_usd": 0.0, "orbital_compute_revenue_usd": 0.0, "connected": False,
                           "retention_window_ticks": 16, "home_spaceport_id": "earth_cape_canaveral",
                           "home_spaceport": {"id": "earth_cape_canaveral", "lat_deg": 28.57, "min_azimuth_deg": 35.0,
                                              "max_azimuth_deg": 120.0, "weather": "clear"},
                           "stream_latest_seq": 318})
    company_id: str
    name: str
    tick: int
    cash_usd: float
    net_economic_value: float
    physical_off_earth_assets_value: float = 0.0
    beamed_power_revenue_usd: float = 0.0
    orbital_compute_revenue_usd: float = 0.0
    connected: bool = False
    retention_window_ticks: int = 16
    home_spaceport_id: str
    home_spaceport: HomeSpaceport
    stream_latest_seq: int


class WsTicketResponse(BaseModel):
    """POST /v1/company/ws-ticket: 60 s single-use ticket."""

    model_config = _allow({"ok": True, "ticket": "wst-9f2a81c4...", "expires_in_seconds": 60, "scope": "team:co_01"})
    ok: bool = True
    ticket: str
    expires_in_seconds: int = 60
    scope: str


class StreamPage(BaseModel):
    """GET /v1/company/stream?after_seq=N&limit=200: HTTP cursor gap recovery over the 16-tick ring."""

    model_config = _allow({"company_id": "co_01", "current_tick": 142, "stream_epoch": 1, "retention_window_ticks": 16,
                           "min_available_seq": 287, "latest_seq": 318, "buffer_evicted_before_seq": None,
                           "buffer_evicted_before_tick": None, "has_more": False,
                           "packets": [{"seq": 318, "tick": 142, "kind": "telemetry_pulse", "data": {}}]})
    company_id: str
    current_tick: int
    stream_epoch: int
    retention_window_ticks: int = 16
    min_available_seq: int
    latest_seq: int
    buffer_evicted_before_seq: Optional[int] = None
    buffer_evicted_before_tick: Optional[int] = None
    has_more: bool
    packets: list[dict[str, Any]]


class EventsResponse(BaseModel):
    """GET /v1/company/events?since_tick=N: 16-tick clamped catch-up feed."""

    model_config = _allow({"tick": 142, "events": [], "action_results": [], "flight_playbacks": [], "geo_scans": []})
    tick: int
    events: list[dict[str, Any]] = Field(default_factory=list)
    action_results: list[dict[str, Any]] = Field(default_factory=list)
    flight_playbacks: list[dict[str, Any]] = Field(default_factory=list)
    geo_scans: list[dict[str, Any]] = Field(default_factory=list)


class TelemetrySnapshot(BaseModel):
    """GET /v1/company/telemetry (?compact=1 default): metered cold-recovery snapshot."""

    model_config = _allow({"tick": 142, "company_id": "co_01", "compact": True, "cash_usd": 4000000.0,
                           "assemblies": [{"id": "asm_starter_lifter_1", "node_id": "earth_cape_canaveral", "status": "idle"}]})
    tick: int
    company_id: str
    compact: bool
    cash_usd: float
    assemblies: list[dict[str, Any]] = Field(default_factory=list)
    dsn_fee_charged_usd: float = 0.0


class StateSnapshot(BaseModel):
    """GET /v1/company/state: full cold-recovery snapshot (alias of telemetry?compact=0)."""

    model_config = _allow({"tick": 142, "company_id": "co_01", "cash_usd": 4000000.0, "credit_debt": 0.0,
                           "assemblies": [], "blueprints": [], "earth_pads": [], "flight_programs": [],
                           "inventories": {}, "site_programs": []})
    assemblies: list[dict[str, Any]] = Field(default_factory=list)
    blueprints: list[dict[str, Any]] = Field(default_factory=list)
    cash_usd: float
    company_id: str
    credit_debt: float = 0.0
    earth_pads: list[dict[str, Any]] = Field(default_factory=list)
    flight_programs: list[dict[str, Any]] = Field(default_factory=list)
    inventories: dict[str, Any] = Field(default_factory=dict)
    site_programs: list[dict[str, Any]] = Field(default_factory=list)
    tick: int


class ActionsQueuedResponse(BaseModel):
    """POST /v1/company/actions: enqueue confirmation only (await action_receipt)."""

    model_config = _allow({"ok": True, "company_id": "co_01", "queued": 3, "deduplicated": False},
                          {"ok": True, "company_id": "co_01", "queued": 0, "deduplicated": True})
    ok: bool = True
    company_id: str
    queued: int
    deduplicated: bool


class FlightStandResponse(BaseModel):
    """POST /v1/company/test-stand/flight result (any completed outcome is charged $2,000)."""

    model_config = _allow({"outcome": "orbit_achieved", "achieved_apoapsis_m": 412800.0,
                           "achieved_periapsis_m": 161200.0, "peak_q_pa": 39420.0, "fee_charged_usd": 2000.0})
    outcome: str
    achieved_apoapsis_m: Optional[float] = None
    achieved_periapsis_m: Optional[float] = None
    peak_q_pa: Optional[float] = None
    fee_charged_usd: float


class AutonomyStandResponse(BaseModel):
    """POST /v1/company/test-stand/autonomy result ($750 per completed run)."""

    model_config = _allow({"scenario": "lunar_night", "outcome": "survived", "ticks_run": 72, "min_health": 0.98,
                           "fee_charged_usd": 750.0})
    scenario: str
    outcome: str
    ticks_run: int
    min_health: float
    fee_charged_usd: float


# --- Markets / public --------------------------------------------------------


class MacroResponse(BaseModel):
    """GET /v1/market/macro: Earth export demand curves + batch clearing parameters."""

    model_config = _allow({"tick": 142, "beamed_energy_usd_per_mwh": 480.0, "orbital_compute_usd_per_pflop_tick": 620.0,
                           "batch_clearing_interval_ticks": 1, "clearing_fee_bps": 50})
    tick: int
    beamed_energy_usd_per_mwh: float
    orbital_compute_usd_per_pflop_tick: float
    batch_clearing_interval_ticks: int = 1
    clearing_fee_bps: int = 50


class OrderbookResponse(BaseModel):
    """GET /v1/market/orderbook (alias /v1/p2p/orderbook)."""

    model_config = _allow({"tick": 142, "orders": [], "recent_trades": []})
    tick: int
    orders: list[dict[str, Any]] = Field(default_factory=list)
    recent_trades: list[dict[str, Any]] = Field(default_factory=list)
    macro_economy: Optional[dict[str, Any]] = None


class RfpsResponse(BaseModel):
    """GET /v1/rfps: sealed-bid RFPs (rival bids redacted while open), consortiums, public utilities."""

    model_config = _allow({"tick": 142, "rfps": [], "consortiums": [], "public_utilities": []})
    tick: int
    rfps: list[dict[str, Any]] = Field(default_factory=list)
    consortiums: list[dict[str, Any]] = Field(default_factory=list)
    public_utilities: list[dict[str, Any]] = Field(default_factory=list)


class ListingsResponse(BaseModel):
    """GET /v1/p2p/listings."""

    model_config = _allow({"tick": 142, "listings": []})
    tick: int
    listings: list[dict[str, Any]] = Field(default_factory=list)


class ContractsResponse(BaseModel):
    """GET /v1/p2p/contracts (caller's contracts)."""

    model_config = _allow({"tick": 142, "contracts": []})
    tick: int
    contracts: list[dict[str, Any]] = Field(default_factory=list)


class CommsResponse(BaseModel):
    """GET /v1/comms?since_tick=N: 16-tick public broadcast feed."""

    model_config = _allow({"tick": 142, "messages": []})
    tick: int
    messages: list[dict[str, Any]] = Field(default_factory=list)


class LeaderboardResponse(BaseModel):
    """GET /v1/leaderboard: NEV rankings. Carries both documented shapes:
    ``leaderboard: [{rank, score: {...}}]`` (protocol ICD) and
    ``rankings: [{rank, company_id, net_economic_value}]`` (docs page)."""

    model_config = _allow({"tick": 142,
                           "leaderboard": [{"rank": 1, "company_id": "co_01", "name": "Orbital Foundry",
                                            "score": {"net_economic_value": 4210000.0}}],
                           "rankings": [{"rank": 1, "company_id": "co_01", "net_economic_value": 4210000.0}]})
    tick: int
    leaderboard: list[dict[str, Any]] = Field(default_factory=list)
    rankings: list[dict[str, Any]] = Field(default_factory=list)


# --- Errors ------------------------------------------------------------------


class ErrorResponse(BaseModel):
    """JSON error body used for every non-2xx response."""

    model_config = _allow({"error": "not_found", "path": "/v1/nope", "hint": "See /v1/openapi.json"},
                          {"error": "rate_limited", "retry_after_seconds": 1},
                          {"error": "compile_error", "message": "unsupported VM syntax Lambda", "field": "script", "line": 3})
    error: str
    message: Optional[str] = None
    path: Optional[str] = None
    hint: Optional[str] = None
    retry_after_seconds: Optional[float] = None
    retry_after_ticks: Optional[int] = None
    field: Optional[str] = None
    line: Optional[int] = None


__all__ = [
    "HealthResponse",
    "EventResponse",
    "RegisterResponse",
    "HomeSpaceport",
    "HomeWeather",
    "WhoamiResponse",
    "WsTicketResponse",
    "StreamPage",
    "EventsResponse",
    "TelemetrySnapshot",
    "StateSnapshot",
    "ActionsQueuedResponse",
    "FlightStandResponse",
    "AutonomyStandResponse",
    "MacroResponse",
    "OrderbookResponse",
    "RfpsResponse",
    "ListingsResponse",
    "ContractsResponse",
    "CommsResponse",
    "LeaderboardResponse",
    "ErrorResponse",
]
