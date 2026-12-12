"""Shared sub-schemas used inside actions (docs_actions §3).

StageSpec, FairingSpec, HeatshieldSpec, UtilityTariff, the 6 P2pTerms variants
(discriminated on ``kind``) and ConsortiumLegSpec. All are ``extra='forbid'``
to mirror the server's ``deny_unknown_fields``. Ranges that depend on context
(e.g. Stage 1 vs Stage 2+ propellant caps, Stage 1 total thrust) are enforced
by the engine when the vehicle is designed; static ranges are enforced here.
"""

from __future__ import annotations

from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import Commodity, ConsortiumLegKind, PropellantType


class StageSpec(BaseModel):
    """One rocket stage inside ``design_parametric_vehicle.stages``.

    propellant_mass_t: (0.1, 650] t on Stage 1, (0.1, 320] t on Stage 2+,
    (0.05, 240] t for xenon_hall. engine_count 1..=33 (chemical / lh2_ntp) or
    1..=12 (xenon_hall). thrust_per_engine_kn (0.05, 5000] kN chemical /
    lh2_ntp, (0, 0.05] kN for xenon_hall; Stage 1 total <= 26,000 kN, Stage 2+
    total <= 12,000 kN. ``dry_mass_t`` 0.0 (or omitted) = compute the physical
    dry-mass floor automatically (see /docs/physics).
    """

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "name": "Booster-S1",
                    "propellant": "methalox",
                    "propellant_mass_t": 410.0,
                    "engine_count": 9,
                    "thrust_per_engine_kn": 1100.0,
                    "nozzle_expansion_ratio": 22.0,
                    "reusable": True,
                    "dry_mass_t": 0.0,
                }
            ]
        },
    )

    name: str = Field(..., max_length=64, description="Stage label, e.g. 'Booster-S1'.")
    propellant: PropellantType = Field(..., description="Propellant combination burned by this stage.")
    propellant_mass_t: float = Field(..., gt=0.05, le=650.0, description="Loaded propellant mass in tonnes.")
    engine_count: int = Field(..., ge=1, le=33, description="Number of engines (1..=33; 1..=12 for xenon_hall).")
    thrust_per_engine_kn: float = Field(..., gt=0.0, le=5000.0, description="Vacuum thrust per engine, kN.")
    nozzle_expansion_ratio: float = Field(..., ge=8.0, le=120.0, description="Nozzle area ratio eps (8..=120).")
    reusable: bool = Field(False, description="Stage 1 recovery hardware (adds m_reusable dry mass).")
    dry_mass_t: float = Field(0.0, ge=0.0, description="0.0 = auto-compute the physical dry-mass floor.")

    @model_validator(mode="after")
    def _propellant_specific_ranges(self) -> "StageSpec":
        if self.propellant == PropellantType.xenon_hall:
            if self.engine_count > 12:
                raise ValueError("xenon_hall stages allow engine_count 1..=12")
            if self.thrust_per_engine_kn > 0.05:
                raise ValueError("xenon_hall thrust_per_engine_kn must be in (0.0, 0.05] kN")
            if self.propellant_mass_t > 240.0:
                raise ValueError("xenon_hall propellant_mass_t must be in (0.05, 240.0] t")
        else:
            if self.thrust_per_engine_kn <= 0.05:
                raise ValueError("chemical / lh2_ntp thrust_per_engine_kn must be in (0.05, 5000.0] kN")
            if self.propellant_mass_t <= 0.1:
                raise ValueError("propellant_mass_t must be > 0.1 t")
        return self


class FairingSpec(BaseModel):
    """Payload fairing. diameter_m <= 9.5 on Earth; max_q_pa default 52,000 Pa."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"diameter_m": 4.8, "length_m": 12.5, "max_q_pa": 54000.0}]},
    )

    diameter_m: float = Field(..., gt=0.0, le=9.5, description="Fairing diameter (<= 9.5 m on Earth).")
    length_m: float = Field(..., gt=0.0, description="Fairing length, m.")
    mass_t: Optional[float] = Field(None, ge=0.0, description="Fairing mass; omitted = derived from size.")
    max_q_pa: Optional[float] = Field(52000.0, gt=0.0, description="Structural max dynamic pressure (default 52,000 Pa).")


class HeatshieldSpec(BaseModel):
    """Entry heatshield. diameter_m 0.0 = unshielded; lift_to_drag 0.0..=0.65."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"diameter_m": 4.0, "ablator_mass_t": 1.2, "lift_to_drag": 0.3, "has_chutes": True}]},
    )

    diameter_m: float = Field(..., ge=0.0, description="Shield diameter, m (0.0 = unshielded).")
    ablator_mass_t: float = Field(..., ge=0.0, description="Ablator mass, t.")
    lift_to_drag: float = Field(..., ge=0.0, le=0.65, description="Hypersonic (L/D)_max, 0.0..=0.65.")
    has_chutes: bool = Field(..., description="Parachutes fitted (land <= 14 t on Earth/Venus).")


class UtilityTariff(BaseModel):
    """Machine-payable public utility tariff published with set_utility_tariff."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "public_access": True,
                    "depot_price_per_t": {"lox": 1400.0, "lh2": 4800.0},
                    "power_price_per_kwh": 0.85,
                    "relay_price_per_cmd": 120.0,
                    "pad_fee_per_landing": 4500.0,
                    "shipyard_fee_per_t": 18000.0,
                }
            ]
        },
    )

    public_access: bool = Field(..., description="Open to every company (true) or trusted peers only.")
    depot_price_per_t: Optional[dict[Commodity, float]] = Field(None, description="Depot propellant prices, $/t.")
    power_price_per_kwh: Optional[float] = Field(None, ge=0.0, description="Beamed power price, $/kWh.")
    relay_price_per_cmd: Optional[float] = Field(None, ge=0.0, description="Relay peering price per command.")
    pad_fee_per_landing: Optional[float] = Field(None, ge=0.0, description="Landing pad fee per landing.")
    shipyard_fee_per_t: Optional[float] = Field(None, ge=0.0, description="Shipyard berth fee, $/t built.")


# --- 6 P2pTerms variants -----------------------------------------------------


class _Terms(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CommodityDeliveryTerms(_Terms):
    """Deliver ``quantity`` t of ``commodity`` at ``node_id``."""

    kind: Literal["commodity_delivery"] = "commodity_delivery"
    node_id: str
    commodity: Commodity
    quantity: float = Field(..., gt=0.0)


class HaulageTerms(_Terms):
    """Haul ``quantity`` t of ``commodity`` from ``from_node`` to ``to_node``."""

    kind: Literal["haulage"] = "haulage"
    from_node: str
    to_node: str
    commodity: Commodity
    quantity: float = Field(..., gt=0.0)


class PowerSlaTerms(_Terms):
    """Sustain at least ``min_kw`` at ``node_id`` for ``sustain_ticks`` ticks."""

    kind: Literal["power_sla"] = "power_sla"
    node_id: str
    min_kw: float = Field(..., gt=0.0)
    sustain_ticks: int = Field(..., ge=0)


class SurveyDataTransferTerms(_Terms):
    """Transfer survey intel for ``node_id``."""

    kind: Literal["survey_data_transfer"] = "survey_data_transfer"
    node_id: str


class SoftwareLicenseTerms(_Terms):
    """License a flight/site program."""

    kind: Literal["software_license"] = "software_license"
    program_id: str


class BlueprintLicenseTerms(_Terms):
    """License a blueprint."""

    kind: Literal["blueprint_license"] = "blueprint_license"
    blueprint_id: str


P2pTerms = Annotated[
    Union[
        CommodityDeliveryTerms,
        HaulageTerms,
        PowerSlaTerms,
        SurveyDataTransferTerms,
        SoftwareLicenseTerms,
        BlueprintLicenseTerms,
    ],
    Field(discriminator="kind"),
]


class ConsortiumLegSpec(BaseModel):
    """One leg of a consortium. share_bps across all legs must sum to 10000."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "description": "Deliver 12t refined_rare to earth",
                    "kind": "commodity_delivery",
                    "node_id": "earth",
                    "commodity": "refined_rare",
                    "quantity": 12.0,
                    "min_kw": None,
                    "min_bandwidth": None,
                    "sustain_ticks": None,
                    "share_bps": 5000,
                    "assigned_company_id": None,
                }
            ]
        },
    )

    description: str = Field(..., max_length=256)
    kind: ConsortiumLegKind
    node_id: Optional[str] = None
    commodity: Optional[Commodity] = None
    quantity: Optional[float] = Field(None, ge=0.0)
    min_kw: Optional[float] = Field(None, ge=0.0)
    min_bandwidth: Optional[float] = Field(None, ge=0.0)
    sustain_ticks: Optional[int] = Field(None, ge=0)
    share_bps: int = Field(..., ge=0, le=10000, description="Payout share in basis points.")
    assigned_company_id: Optional[str] = None


__all__ = [
    "StageSpec",
    "FairingSpec",
    "HeatshieldSpec",
    "UtilityTariff",
    "CommodityDeliveryTerms",
    "HaulageTerms",
    "PowerSlaTerms",
    "SurveyDataTransferTerms",
    "SoftwareLicenseTerms",
    "BlueprintLicenseTerms",
    "P2pTerms",
    "ConsortiumLegSpec",
]
