"""Canonical enums from /docs/actions §2 (and /docs/flight-vm, /docs/protocol).

All enums subclass ``str`` so they serialize as plain JSON strings and show
their allowed values in the OpenAPI / JSON schema.
"""

from __future__ import annotations

from enum import Enum


class Commodity(str, Enum):
    """The 18 tradeable / storable commodities (docs_actions §2)."""

    regolith = "regolith"
    water_ice = "water_ice"
    lox = "lox"
    lh2 = "lh2"
    rp1 = "rp1"
    lch4 = "lch4"
    xenon = "xenon"
    metals = "metals"
    silicon = "silicon"
    rare_earths = "rare_earths"
    refined_rare = "refined_rare"
    structural_parts = "structural_parts"
    avionics = "avionics"
    thorium_isotopes = "thorium_isotopes"
    pgms = "pgms"
    zero_g_semiconductors = "zero_g_semiconductors"
    zblan_fiber = "zblan_fiber"
    zero_g_biopharma = "zero_g_biopharma"


class ModuleKind(str, Enum):
    """The 27 module kinds (docs_actions §2), grouped as in the docs."""

    # Frames (5)
    frame_static = "frame_static"
    frame_mobile = "frame_mobile"
    frame_orbital = "frame_orbital"
    frame_launcher = "frame_launcher"
    frame_shipyard = "frame_shipyard"  # vacuum_only
    # Power & Thermal (5)
    solar_array = "solar_array"
    nuclear_core = "nuclear_core"  # vacuum_only
    battery_bank = "battery_bank"
    radiator = "radiator"
    power_beamer = "power_beamer"
    # Industry & Manufacturing (4)
    extractor = "extractor"
    processor = "processor"
    fabricator = "fabricator"
    shipyard_core = "shipyard_core"
    # Propulsion & Storage (7)
    thruster = "thruster"
    heavy_booster = "heavy_booster"
    ntp_thruster = "ntp_thruster"  # vacuum_only
    ion_thruster = "ion_thruster"  # vacuum_only
    cargo_bay = "cargo_bay"
    propellant_tank = "propellant_tank"
    heatshield = "heatshield"
    # Sensors, Comms & Macro Infrastructure (6)
    sensor_suite = "sensor_suite"
    comms_relay = "comms_relay"
    landing_pad = "landing_pad"
    mass_driver = "mass_driver"
    compute_cluster = "compute_cluster"
    solar_power_transmitter = "solar_power_transmitter"


class FlightPhase(str, Enum):
    """The 5 RK4 flight phases a step() program can be bound to."""

    ascent = "ascent"
    booster_landing = "booster_landing"
    atmospheric_reentry = "atmospheric_reentry"
    powered_descent = "powered_descent"
    orbital_docking = "orbital_docking"


class PropellantType(str, Enum):
    """The 5 propellant types (lh2_ntp and xenon_hall are vacuum_only)."""

    kerolox = "kerolox"
    methalox = "methalox"
    hydrolox = "hydrolox"
    lh2_ntp = "lh2_ntp"
    xenon_hall = "xenon_hall"


class TransferMode(str, Enum):
    """Transfer modes for launch_transit (``lambert`` is an alias of ``hohmann``)."""

    hohmann = "hohmann"
    lambert = "lambert"
    fast_burn = "fast_burn"
    low_energy = "low_energy"


class ServiceKind(str, Enum):
    """The 8 commercial service kinds listed on /v1/p2p/listings."""

    haulage = "haulage"
    power_supply = "power_supply"
    refining = "refining"
    survey_intel = "survey_intel"
    commodity_supply = "commodity_supply"
    launch_rideshare = "launch_rideshare"
    depot_fuel = "depot_fuel"
    software_license = "software_license"


class OrderSide(str, Enum):
    """Side of a P2P limit order."""

    buy = "buy"
    sell = "sell"


class LinkTier(str, Enum):
    """3-tier ground-station link state (docs_physics §5)."""

    high_gain_pass = "high_gain_pass"
    low_rate_beacon = "low_rate_beacon"
    occluded_blackout = "occluded_blackout"


class Clearance(str, Enum):
    """Spaceport launch weather clearance."""

    clear = "clear"
    caution = "caution"
    scrub = "scrub"


class AutonomyScenario(str, Enum):
    """The 7 site-autonomy HITL stand hazard scenarios (docs_flight-vm §4.2)."""

    lunar_night = "lunar_night"
    cme_storm = "cme_storm"
    cryo_boiloff = "cryo_boiloff"
    silica_glaze = "silica_glaze"
    high_heat = "high_heat"
    kessler_debris = "kessler_debris"
    orbital_conjunction = "orbital_conjunction"


class ConsortiumLegKind(str, Enum):
    """Leg kinds of a consortium (docs_actions §3 ConsortiumLegSpec)."""

    commodity_delivery = "commodity_delivery"
    sustained_power = "sustained_power"
    relay_coverage = "relay_coverage"
    body_survey = "body_survey"


__all__ = [
    "Commodity",
    "ModuleKind",
    "FlightPhase",
    "PropellantType",
    "TransferMode",
    "ServiceKind",
    "OrderSide",
    "LinkTier",
    "Clearance",
    "AutonomyScenario",
    "ConsortiumLegKind",
]
