"""The World: one shared match state plus helpers every subsystem uses.

The World owns companies, markets, RFPs, P2P state, transits, tickets and
per-company stream rings. It is mutated only from the event-loop thread
(the tick loop and request handlers), so no locks are needed. CPU-heavy
flight simulations run in worker threads but only *return* results; the
tick pipeline applies them on the loop thread.
"""

from __future__ import annotations

import itertools
import os
import secrets
import time
from collections import deque
from typing import Any

from ..config import Settings
from ..physics.constants import COMPANY_HISTORY_WINDOW_TICKS, SIM_HOURS_PER_TICK
from .state import Assembly, Company, StageTank
from .stream import CompanyStream

STARTING_CASH = 4_000_000.0


class ActionError(Exception):
    """Raised by an action handler; becomes an action_receipt with ok=false."""


def _load_epoch(data_dir: str) -> int:
    """Persisted stream_epoch counter: every server boot starts a new epoch."""
    try:
        os.makedirs(data_dir, exist_ok=True)
        path = os.path.join(data_dir, "stream_epoch")
        prev = 0
        if os.path.exists(path):
            with open(path) as f:
                prev = int(f.read().strip() or 0)
        epoch = prev + 1
        with open(path, "w") as f:
            f.write(str(epoch))
        return epoch
    except Exception:
        return 1


class World:
    def __init__(self, settings: Settings):
        from ..data.catalog import build_catalog
        from ..physics.weather import WeatherModel

        self.settings = settings
        self.started_at = time.time()
        self.tick = 0
        self.paused = settings.start_paused
        self.registration_locked = False
        self.epoch = _load_epoch(settings.data_dir)
        self.catalog = build_catalog(0)
        self.spaceports: dict[str, dict] = {s["id"]: s for s in self.catalog["earth_spaceports"]}
        from ..data.nodes import NODES
        self.nodes: dict[str, dict] = {n["id"]: n for n in NODES}  # includes hidden deposits/quirks
        self.commodities: dict[str, dict] = {c["id"]: c for c in self.catalog["commodities"]}
        self.modules: dict[str, dict] = {m["kind"]: m for m in self.catalog["modules"]}
        self.weather_model = WeatherModel(settings.world_seed)
        self.weather: dict[str, dict] = {}
        self.companies: dict[str, Company] = {}
        self.tokens: dict[str, str] = {}
        self.streams: dict[str, CompanyStream] = {}
        self.tickets: dict[str, tuple[str, float]] = {}
        self.transits: dict[str, Any] = {}
        self.orders: dict[str, Any] = {}
        self.recent_trades: deque = deque()
        self.rfps: dict[str, dict] = {}
        self.consortiums: dict[str, dict] = {}
        self.listings: dict[str, dict] = {}
        self.contracts: dict[str, dict] = {}
        self.comms: deque = deque()
        self.public_events: deque = deque()
        self.flights: deque = deque(maxlen=64)   # spectator plane
        self.amm_flow: dict[str, float] = {}      # net tonnes bought per commodity (decays each tick)
        self.pending_downlinks: list[dict] = []   # recon_geoscan / assay_discovery awaiting a pass
        self.macro_q: dict[str, float] = {}       # world quantity delivered this tick per curve
        self.macro_q_last: dict[str, float] = {}
        self.metrics: dict[str, Any] = {"tick_durations_ms": deque(maxlen=512), "hitl_durations_ms": deque(maxlen=512)}
        self._ids = {k: itertools.count(1) for k in (
            "co", "asm", "kit", "bp", "gnc", "edge", "tr", "ord", "trd", "rfp", "bid", "lst", "ctr",
            "cons", "msg", "cmd", "flt", "pad", "evt")}
        self.refresh_weather()

    def seed_for(self, *parts) -> int:
        """Deterministic 32-bit seed (independent of PYTHONHASHSEED)."""
        import zlib
        return zlib.crc32(repr((self.settings.world_seed, self.tick) + parts).encode())

    # ------------------------------------------------------------------ ids
    def new_id(self, prefix: str) -> str:
        n = next(self._ids[prefix])
        if prefix == "co":
            return f"co_{n:02d}"
        return f"{prefix}-{n:04d}"

    # ------------------------------------------------------------- weather
    def refresh_weather(self) -> None:
        self.weather = {sid: self.weather_model.sample(sp, self.tick) for sid, sp in self.spaceports.items()}

    # ----------------------------------------------------------- companies
    def register_company(self, name: str, email: str = "", members: list[str] | None = None,
                         token: str | None = None, is_bot: bool = False, home: str | None = None) -> Company:
        from ..data.blueprints import STARTER_BLUEPRINTS
        from ..data.spaceports import HOME_SPACEPORT_ROTATION

        cid = self.new_id("co")
        if home is None:
            human_count = sum(1 for c in self.companies.values() if not c.is_bot)
            idx = (human_count if not is_bot else len(self.companies) + 7) % len(HOME_SPACEPORT_ROTATION)
            home = HOME_SPACEPORT_ROTATION[idx]
        tok = token or ("sr-" + secrets.token_hex(16))
        co = Company(company_id=cid, name=name, email=email, members=list(members or []), token=tok,
                     home_spaceport_id=home, cash=STARTING_CASH, registered_tick=self.tick, is_bot=is_bot)
        co.rl_tokens = self.settings.rate_limit_burst
        co.rl_last = time.monotonic()
        starters = list(STARTER_BLUEPRINTS.values()) if isinstance(STARTER_BLUEPRINTS, dict) else list(STARTER_BLUEPRINTS)
        starters = [dict(bp, blueprint_id=bp.get("blueprint_id") or bp.get("id"), id=bp.get("blueprint_id") or bp.get("id"))
                    for bp in starters]
        for bp in starters:
            co.blueprints[bp["blueprint_id"]] = dict(bp)
        pad_id = self.new_id("pad")
        from .state import EarthPad
        co.pads[pad_id] = EarthPad(pad_id=pad_id, company_id=cid, spaceport_id=home, operational_tick=0, has_dish=True)
        starter = self.make_assembly(co, starters[0], home, label="Starter Lifter Mk-I",
                                     assembly_id="asm_starter_lifter_1")
        # INVENTED: the free starter lifter is appraised at $0 so a fresh company's NEV equals its cash
        # (matches the documented whoami sample: net_economic_value 4,000,000 at start).
        starter.build_cost_usd = 0.0
        co.assemblies[starter.assembly_id] = starter
        self.companies[cid] = co
        self.tokens[tok] = cid
        self.streams[cid] = CompanyStream(company_id=cid, epoch=self.epoch)
        return co

    def make_assembly(self, co: Company, bp: dict, node_id: str, label: str | None = None,
                      assembly_id: str | None = None) -> Assembly:
        from ..physics.constants import PROPELLANTS

        aid = assembly_id or self.new_id("asm")
        tanks = []
        for st in bp.get("stages") or []:
            tanks.append(StageTank(propellant=st["propellant"], capacity_t=float(st["propellant_mass_t"])))
        aux_cap = 0.0
        battery = 0.0
        for m in bp.get("modules") or []:
            kind = m if isinstance(m, str) else m.get("kind")
            count = 1 if isinstance(m, str) else int(m.get("count", 1))
            spec = self.modules.get(kind, {})
            aux_cap += float(spec.get("tank_t", 0.0) or 0.0) * count
            battery += float(spec.get("battery_kwh", 0.0) or 0.0) * count
        if battery <= 0.0:
            battery = 50.0  # INVENTED: avionics bus battery for vehicles without battery_bank
        return Assembly(assembly_id=aid, company_id=co.company_id, label=(label or bp.get("name") or aid)[:64],
                        blueprint_id=bp["blueprint_id"], node_id=node_id, created_tick=self.tick, tanks=tanks,
                        aux_capacity_t=aux_cap, battery_kwh=battery, battery_cap_kwh=battery,
                        build_cost_usd=float(bp.get("build_cost_usd", 0.0)))

    def company_by_token(self, token: str | None) -> Company | None:
        if not token:
            return None
        cid = self.tokens.get(token)
        return self.companies.get(cid) if cid else None

    def resolve_spaceport(self, co: Company, node_id: str) -> str:
        return co.home_spaceport_id if node_id == "earth" else node_id

    def find_assembly(self, co: Company, ref: str) -> Assembly:
        if ref in co.assemblies:
            return co.assemblies[ref]
        for a in co.assemblies.values():
            if a.label == ref:
                return a
        raise ActionError(f"unknown assembly '{ref}'")

    def find_any_assembly(self, ref: str) -> tuple[Company, Assembly] | None:
        for co in self.companies.values():
            if ref in co.assemblies:
                return co, co.assemblies[ref]
        return None

    def blueprint(self, co: Company, ref: str) -> dict:
        if ref in co.blueprints:
            return co.blueprints[ref]
        for bp in co.blueprints.values():
            if bp.get("name") == ref:
                return bp
        raise ActionError(f"unknown blueprint '{ref}'")

    def is_earth_surface(self, node_id: str) -> bool:
        return node_id in self.spaceports

    def node(self, node_id: str) -> dict | None:
        if node_id in self.nodes:
            return self.nodes[node_id]
        if node_id in self.spaceports:
            sp = self.spaceports[node_id]
            return {"id": node_id, "kind": "earth_surface", "body_id": "earth", "lat_deg": sp["lat_deg"],
                    "lon_deg": sp["lon_deg"], "market_hub": True}
        if node_id.startswith("site:"):
            try:
                _, body, lat, lon = node_id.split(":")
                return {"id": node_id, "kind": "surface", "body_id": body, "lat_deg": float(lat),
                        "lon_deg": float(lon), "market_hub": False, "dynamic": True}
            except ValueError:
                return None
        return None

    def is_off_earth(self, node_id: str) -> bool:
        n = self.node(node_id)
        if n is None:
            return False
        return not (n["kind"] in ("earth_surface", "earth_orbit"))

    # ------------------------------------------------------------ streaming
    def emit(self, company_id: str, kind: str, data: dict) -> dict | None:
        st = self.streams.get(company_id)
        if st is None:
            return None
        pkt = st.emit(self.tick, kind, data)
        if kind in ("event", "action_receipt", "flight_playback", "recon_geoscan", "dm_received", "assay_discovery",
                    "command_queued", "order_fill"):
            co = self.companies.get(company_id)
            if co is not None:
                co.private_events.append(pkt)
        return pkt

    def event(self, company_id: str, severity: str, category: str, message: str, **extra) -> None:
        data = {"tick": self.tick, "company_id": company_id, "severity": severity, "category": category,
                "message": message, **extra}
        self.emit(company_id, "event", data)
        self.public_events.append({"tick": self.tick, "company_id": company_id, "category": category,
                                   "severity": severity, "message": message})

    def evict(self) -> None:
        cutoff = self.tick - COMPANY_HISTORY_WINDOW_TICKS
        for st in self.streams.values():
            st.evict(self.tick)
        for co in self.companies.values():
            while co.private_events and co.private_events[0]["tick"] <= cutoff:
                co.private_events.popleft()
            while co.compact_pulls and co.compact_pulls[0] <= self.tick - 16:
                co.compact_pulls.popleft()
            while co.full_pulls and co.full_pulls[0] <= self.tick - 32:
                co.full_pulls.popleft()
            while co.hitl_runs and co.hitl_runs[0] <= self.tick - 10:
                co.hitl_runs.popleft()
        for dq in (self.comms, self.recent_trades, self.public_events):
            while dq and dq[0]["tick"] <= cutoff:
                dq.popleft()

    # ---------------------------------------------------------------- money
    def charge(self, co: Company, amount: float, what: str) -> None:
        if amount > co.cash + 1e-6:
            raise ActionError(f"insufficient cash for {what}: need ${amount:,.2f}, have ${co.cash:,.2f}")
        co.cash -= amount

    def credit_limit(self, co: Company) -> float:
        from ..data.economy import CREDIT
        return CREDIT["post_orbit_ceiling_usd"] if co.reached_orbit else CREDIT["base_ceiling_usd"]

    @property
    def sim_hours(self) -> float:
        return self.tick * SIM_HOURS_PER_TICK
