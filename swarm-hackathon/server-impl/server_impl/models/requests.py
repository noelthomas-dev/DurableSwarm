"""REST request bodies other than the action batch.

FlightStandRequest / AutonomyStandRequest follow /docs/flight-vm §4 exactly,
including the documented field aliases (validation_alias=AliasChoices).
Both are ``extra='forbid'`` (unknown field -> 400 bad_request, $0).
"""

from __future__ import annotations

from typing import Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from .enums import FlightPhase


class RegisterRequest(BaseModel):
    """POST /v1/register body (event passcode from Discord)."""

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{
        "name": "Orbital Foundry", "email": "lead@team.dev", "members": ["Alice", "Bob", "Carol"],
        "passcode": "<EVENT_PASSCODE_FROM_DISCORD>",
    }]})
    name: str = Field(..., min_length=1, max_length=64)
    email: Optional[str] = Field(None, max_length=254)
    members: list[str] = Field(default_factory=list, max_length=5, description="Up to 5 team members.")
    passcode: Optional[str] = Field(None, description="Event enrollment passcode (required when registration_mode is passcode).")


class FlightStandRequest(BaseModel):
    """POST /v1/company/test-stand/flight ($2,000 per completed run).

    Aliases: body_node_id|body_id|node_id|target_node, script|program_source,
    booster_script|booster_source, dispersion_seed|seed.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True, json_schema_extra={"examples": [{
        "blueprint_id": "bp_starter_lifter_mk1", "phase": "ascent", "launch_azimuth_deg": 45.0,
        "script": "def step(telem, mem):\n    return {\"throttle\": 1.0, \"pitch_deg\": 90.0}",
    }]})

    blueprint_id: str = Field(..., description="bp-* id or blueprint name.")
    phase: FlightPhase
    body_node_id: str = Field(
        "earth",
        validation_alias=AliasChoices("body_node_id", "body_id", "node_id", "target_node"),
        description="'earth' resolves to home_spaceport_id; named surface sites populate terrain.",
    )
    spaceport_id: Optional[str] = Field(None, description="Overrides body_node_id for Earth launch-site elevation, latitude & weather.")
    wind_shear_ms: Optional[float] = Field(None, description="Defaults to the spaceport's live synoptic wind shear.")
    launch_azimuth_deg: Optional[float] = Field(None, description="Validated against the spaceport corridor (400, $0 if outside).")
    payload_mass_t: float = Field(0.0, ge=0.0, le=10000.0, description="0..=10000, clamped to 5,000 t.")
    script: Optional[str] = Field(None, validation_alias=AliasChoices("script", "program_source"),
                                  description="def step(telem, mem): source.")
    program_id: Optional[str] = Field(None, description="Uploaded gnc-* id or name (alternative to script).")
    booster_script: Optional[str] = Field(None, validation_alias=AliasChoices("booster_script", "booster_source"),
                                          description="Stage-1 recovery program (booster_landing) source.")
    booster_program_id: Optional[str] = None
    entry_speed_ms: Optional[float] = Field(None, ge=100.0, le=30000.0)
    entry_fpa_deg: Optional[float] = Field(None, ge=-89.0, le=-0.1)
    fuel_fraction: Optional[float] = Field(None, ge=0.0, le=1.0, description="Scales propellant mass, preserving dry mass.")
    dispersion_seed: Optional[int] = Field(None, ge=0, validation_alias=AliasChoices("dispersion_seed", "seed"),
                                           description="Omitted => nominal deterministic run.")

    @property
    def effective_payload_t(self) -> float:
        return min(self.payload_mass_t, 5000.0)


AUTONOMY_SCENARIOS = ["lunar_night", "cme_storm", "cryo_boiloff", "silica_glaze", "high_heat",
                      "kessler_debris", "orbital_conjunction"]


class AutonomyStandRequest(BaseModel):
    """POST /v1/company/test-stand/autonomy ($750 per completed run).

    ``code`` aliases: script, source, program_source. ticks 1..=72 (values > 72 are
    clamped to 72). ``scenario`` is a free string so an unknown scenario returns the
    documented 400 bad_request (quota refunded) instead of a schema error.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True, json_schema_extra={"examples": [{
        "scenario": "lunar_night", "ticks": 72, "code": "def step_site(telem, mem):\n    return {\"duty_cycle\": 0.25}",
    }]})

    code: Optional[str] = Field(None, validation_alias=AliasChoices("code", "script", "source", "program_source"),
                                description="def step_site(telem, mem): source.")
    program_id: Optional[str] = Field(None, description="Uploaded edge-* id or name.")
    scenario: str = Field("lunar_night", description="One of: " + ", ".join(AUTONOMY_SCENARIOS))
    ticks: int = Field(72, ge=1, description="1..=72; values > 72 are clamped.")
    seed: int = Field(42, ge=0, description="Deterministic scenario noise seed.")

    @field_validator("ticks")
    @classmethod
    def _clamp_ticks(cls, v: int) -> int:
        return min(v, 72)


class AdminSpeedRequest(BaseModel):
    """POST /v1/admin/speed: set tick_ms directly or as a multiple of real time (tick_ms = 1000 / sim_speed)."""

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"sim_speed": 4.0}, {"tick_ms": 250}]})
    tick_ms: Optional[int] = Field(None, ge=10, le=60000)
    sim_speed: Optional[float] = Field(None, ge=0.01, le=100.0)


class AdminStepRequest(BaseModel):
    """POST /v1/admin/step: advance N ticks immediately (useful while paused)."""

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"ticks": 1}]})
    ticks: int = Field(1, ge=1, le=1000)


class GateUnlockRequest(BaseModel):
    """POST /v1/gate/unlock: exchange the site password for an sr_gate cookie."""

    model_config = ConfigDict(extra="forbid", json_schema_extra={"examples": [{"password": "preview-2026"}]})
    password: str


__all__ = [
    "RegisterRequest",
    "FlightStandRequest",
    "AutonomyStandRequest",
    "AUTONOMY_SCENARIOS",
    "AdminSpeedRequest",
    "AdminStepRequest",
    "GateUnlockRequest",
]
