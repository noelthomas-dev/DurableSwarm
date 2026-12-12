"""Synoptic weather: 18 deterministic advecting storm fronts (docs_physics §2).

Documented: 18 fronts; outputs wind_shear_ms, cloud_cover, lightning_risk,
next_clear_eta_ticks, clearance (clear | caution | scrub); scrub holds on the
pad unless weather_override: true, which launches through 1.65x wind shear
(>= 52 m/s) plus stochastic lightning RUD risk; each spaceport has
base_clear_weather_prob.

INVENTED: front geometry (Gaussian cells 6..18 deg wide drifting 2..9 deg/tick
eastward with sinusoidal latitude wander), intensities, the per-port
background calibrated so P(clear) tracks base_clear_weather_prob, and the
clearance thresholds: scrub when shear >= 31.5 m/s (= 52 / 1.65) or
lightning >= 0.35; caution when shear >= 22 m/s or lightning >= 0.15.
"""

from __future__ import annotations

import math
import random
import zlib

N_FRONTS = 18  # documented
SCRUB_SHEAR_MS = 31.5  # INVENTED (52 / 1.65)
SCRUB_LIGHTNING = 0.35  # INVENTED
CAUTION_SHEAR_MS = 22.0  # INVENTED
CAUTION_LIGHTNING = 0.15  # INVENTED
OVERRIDE_SHEAR_MULT = 1.65  # documented
OVERRIDE_MIN_SHEAR_MS = 52.0  # documented
ETA_SEARCH_TICKS = 48  # INVENTED horizon for next_clear_eta_ticks


def override_shear_ms(shear_ms: float) -> float:
    """Effective shear when launching through a scrub with weather_override: true."""
    return max(OVERRIDE_MIN_SHEAR_MS, OVERRIDE_SHEAR_MULT * shear_ms)


def _ang_diff(a: float, b: float) -> float:
    return (a - b + 180.0) % 360.0 - 180.0


class WeatherModel:
    """Deterministic weather. `sample(spaceport, tick)` is a pure function of (seed, port, tick)."""

    def __init__(self, seed: int = 20261212):
        rng = random.Random(seed)
        self.seed = seed
        self.fronts = []
        for i in range(N_FRONTS):
            self.fronts.append({
                "lon0": rng.uniform(-180, 180),
                "lat0": rng.uniform(-60, 60),
                "u": rng.uniform(2.0, 9.0) * (1 if rng.random() < 0.8 else -1),  # deg lon / tick
                "lat_amp": rng.uniform(3.0, 15.0),
                "lat_period": rng.uniform(40.0, 160.0),
                "phase": rng.uniform(0, math.tau),
                "width": rng.uniform(6.0, 18.0),
                "shear": rng.uniform(16.0, 34.0),
                "cloud": rng.uniform(0.35, 0.9),
                "lightning": rng.uniform(0.08, 0.40),
                "pulse": rng.uniform(25.0, 90.0),
            })

    def _raw(self, sp: dict, tick: int) -> tuple[float, float, float]:
        lat, lon = sp["lat_deg"], sp["lon_deg"]
        shear = 0.0
        cloud = 0.0
        light = 0.0
        for f in self.fronts:
            flon = f["lon0"] + f["u"] * tick
            flat = f["lat0"] + f["lat_amp"] * math.sin(math.tau * tick / f["lat_period"] + f["phase"])
            dlon = _ang_diff(lon, flon) * math.cos(math.radians(lat))
            dlat = lat - flat
            d2 = (dlon * dlon + dlat * dlat) / (f["width"] ** 2)
            w = math.exp(-0.5 * d2)
            strength = 0.75 + 0.25 * math.sin(math.tau * tick / f["pulse"] + f["phase"])
            shear = max(shear, f["shear"] * w * strength) + 0.15 * f["shear"] * w
            cloud = 1.0 - (1.0 - cloud) * (1.0 - f["cloud"] * w)
            light = 1.0 - (1.0 - light) * (1.0 - f["lightning"] * w * strength)
        # per-port background: worse climate (low base_clear prob) adds baseline shear & lightning
        clim = 1.0 - float(sp.get("base_clear_weather_prob", 0.75))
        h = random.Random((self.seed * 1_000_003) ^ zlib.crc32(sp["id"].encode()) ^ (tick * 7919)).random()
        jet = 9.0 + 14.0 * clim + 6.0 * h
        light = min(1.0, light + 0.25 * clim * h)
        cloud = min(1.0, cloud + 0.4 * clim * h)
        return shear + jet, cloud, light

    @staticmethod
    def clearance(shear: float, lightning: float) -> str:
        if shear >= SCRUB_SHEAR_MS or lightning >= SCRUB_LIGHTNING:
            return "scrub"
        if shear >= CAUTION_SHEAR_MS or lightning >= CAUTION_LIGHTNING:
            return "caution"
        return "clear"

    def sample(self, spaceport: dict, tick: int, with_eta: bool = True) -> dict:
        shear, cloud, light = self._raw(spaceport, tick)
        clr = self.clearance(shear, light)
        eta = 0
        if with_eta and clr != "clear":
            eta = ETA_SEARCH_TICKS
            for k in range(1, ETA_SEARCH_TICKS + 1):
                s2, _, l2 = self._raw(spaceport, tick + k)
                if self.clearance(s2, l2) == "clear":
                    eta = k
                    break
        return {
            "spaceport_id": spaceport["id"],
            "wind_shear_ms": round(shear, 2),
            "cloud_cover": round(cloud, 3),
            "lightning_risk": round(light, 3),
            "clearance": clr,
            "next_clear_eta_ticks": eta,
        }
