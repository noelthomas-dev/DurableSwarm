"""Pydantic models for the Space Race wire contract.

* ``enums``       canonical enums (docs_actions §2)
* ``subschemas``  StageSpec, FairingSpec, HeatshieldSpec, UtilityTariff, P2pTerms, ConsortiumLegSpec
* ``actions``     all 48 actions + ``Action`` union + ``ActionBatch``
* ``packets``     the 9 stream packet kinds + hello / stream_lagged control frames
* ``requests``    register, test stands, admin, gate bodies
* ``responses``   REST response bodies (extra fields allowed)
"""

from .actions import (
    ACTION_DOMAINS,
    ACTION_KINDS,
    ACTION_MODEL_BY_KIND,
    ACTION_MODELS,
    Action,
    ActionBatch,
    example_for,
)
from .enums import (
    AutonomyScenario,
    Clearance,
    Commodity,
    ConsortiumLegKind,
    FlightPhase,
    LinkTier,
    ModuleKind,
    OrderSide,
    PropellantType,
    ServiceKind,
    TransferMode,
)
from .packets import (
    PACKET_DATA_MODELS,
    PACKET_KINDS,
    HelloFrame,
    StreamLaggedFrame,
    StreamPacket,
    TypedStreamPacket,
)
from .requests import (
    AUTONOMY_SCENARIOS,
    AdminSpeedRequest,
    AdminStepRequest,
    AutonomyStandRequest,
    FlightStandRequest,
    GateUnlockRequest,
    RegisterRequest,
)
from .responses import (
    ActionsQueuedResponse,
    AutonomyStandResponse,
    CommsResponse,
    ContractsResponse,
    ErrorResponse,
    EventResponse,
    EventsResponse,
    FlightStandResponse,
    HealthResponse,
    HomeSpaceport,
    LeaderboardResponse,
    ListingsResponse,
    MacroResponse,
    OrderbookResponse,
    RegisterResponse,
    RfpsResponse,
    StateSnapshot,
    StreamPage,
    TelemetrySnapshot,
    WhoamiResponse,
    WsTicketResponse,
)
from .subschemas import ConsortiumLegSpec, FairingSpec, HeatshieldSpec, P2pTerms, StageSpec, UtilityTariff

__all__ = [
    "ACTION_DOMAINS", "ACTION_KINDS", "ACTION_MODEL_BY_KIND", "ACTION_MODELS", "Action", "ActionBatch", "example_for",
    "AutonomyScenario", "Clearance", "Commodity", "ConsortiumLegKind", "FlightPhase", "LinkTier", "ModuleKind",
    "OrderSide", "PropellantType", "ServiceKind", "TransferMode",
    "PACKET_DATA_MODELS", "PACKET_KINDS", "HelloFrame", "StreamLaggedFrame", "StreamPacket", "TypedStreamPacket",
    "AUTONOMY_SCENARIOS", "AdminSpeedRequest", "AdminStepRequest", "AutonomyStandRequest", "FlightStandRequest",
    "GateUnlockRequest", "RegisterRequest",
    "ActionsQueuedResponse", "AutonomyStandResponse", "CommsResponse", "ContractsResponse", "ErrorResponse",
    "EventResponse", "EventsResponse", "FlightStandResponse", "HealthResponse", "HomeSpaceport", "LeaderboardResponse",
    "ListingsResponse", "MacroResponse", "OrderbookResponse", "RegisterResponse", "RfpsResponse", "StateSnapshot",
    "StreamPage", "TelemetrySnapshot", "WhoamiResponse", "WsTicketResponse",
    "ConsortiumLegSpec", "FairingSpec", "HeatshieldSpec", "P2pTerms", "StageSpec", "UtilityTariff",
]
