"""Shared runtime context for the control loop: API client, stores, latest world view, action submission."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

from controller.api import Api, ApiError
from controller.config import Config
from controller.store import Store
from controller.workflow import SqliteWorkflow

log = logging.getLogger("controller")


@dataclass
class View:
    """What the loop knows right now (from telemetry_pulse packets + periodic whoami)."""
    tick: int = -1
    cash: float | None = None
    credit_debt: float = 0.0
    home_spaceport_id: str = ""
    home: dict = field(default_factory=dict)          # spaceport record from the catalog
    weather: dict = field(default_factory=dict)       # telemetry_pulse.home_weather
    in_transit_count: int = 0
    revenue_total: float = 0.0                        # cumulative compute + beamed-power revenue (telemetry_pulse)
    assemblies: list = field(default_factory=list)
    last_pulse_at: float = 0.0


class Context:
    def __init__(self, cfg: Config, api: Api, store: Store, wf: SqliteWorkflow):
        self.cfg = cfg
        self.api = api
        self.store = store
        self.wf = wf
        self.view = View()
        self.catalog: dict = {}
        self.company_id: str = ""
        self.listeners: list = []     # callables(packet) for flight_playback / event packets

    # -- actions
    FREEZE_KINDS = {"build_assembly", "refuel_assembly", "launch_transit", "commission_shipyard_build",
                    "build_earth_pad"}

    def frozen_for(self, actions: list[dict]) -> str | None:
        """Launch freeze (set by the first fault/impact event): hold new builds, fuel and launches until a human runs
        `python -m controller unfreeze`. Repairs, scraps and software uploads/binds still go through."""
        f = self.store.get("launch_freeze")
        if f and any(a.get("kind") in self.FREEZE_KINDS for a in actions):
            return f"launch freeze since tick {f.get('tick')}: {str(f.get('why', ''))[:120]}"
        return None

    def submit(self, owner: str, key: str, actions: list[dict]) -> dict:
        """Record every action as pending (FIFO receipt matching), then POST with the deterministic key.

        Safe to call again with the same key after a crash: the server answers deduplicated and the receipts
        that were already streamed get matched from the packet log.
        """
        why = self.frozen_for(actions)
        if why:
            return {"ok": False, "frozen": why}       # not recorded: missions see 'none' and wait
        existing = self.store.batch(key)
        if existing and all(r["status"] in ("done", "rejected") for r in existing):
            return {"ok": True, "already_done": True}
        self.store.add_pending(key, actions, owner)
        try:
            res = self.api.actions(key, actions)
        except ApiError as exc:
            # 400 = schema / unknown field: the batch never entered the queue, no receipts will come
            if exc.status in (400, 404, 422):
                self.store.mark_rejected(key, str(exc.body))
                self.store.log(self.view.tick, self.view.cash, "reject", f"{owner}: batch {key} rejected: {exc.body}")
                return {"ok": False, "rejected": True, "error": exc.body}
            raise
        if res.get("deduplicated"):
            # receipts already in (or coming through) the stream from the first submission
            self.store.mark_sent(key, self.view.tick)
        else:
            self.store.mark_sent(key, self.view.tick)
        self.store.log(self.view.tick, self.view.cash, "submit", f"{owner}: {key} ({len(actions)} actions"
                       f"{', dedup' if res.get('deduplicated') else ''})", {"kinds": [a['kind'] for a in actions]})
        return res

    def batch_result(self, key: str) -> str:
        """'none' | 'waiting' | 'ok' | 'failed' for a submitted batch."""
        rows = self.store.batch(key)
        if not rows:
            return "none"
        if any(r["status"] == "rejected" for r in rows):
            return "failed"
        if any(r["status"] == "new" for r in rows):
            return "none"            # the POST never went through (timeout/5xx): re-send the same key (server dedupes)
        if any(r["status"] != "done" for r in rows):
            return "waiting"
        return "ok" if all(r["ok"] for r in rows) else "failed"

    def match_receipt(self, pkt: dict) -> dict | None:
        """FIFO match of an action_receipt to the oldest sent action (checked against data.kind when present)."""
        kind = pkt["data"].get("kind")
        row = self.store.oldest_sent(kind) if kind else self.store.oldest_sent(None)
        if row is None:
            return None
        self.store.resolve(row["id"], pkt)
        return row

    # -- catalog helpers
    def spaceport(self, sid: str) -> dict:
        for sp in self.catalog.get("earth_spaceports", []):
            if sp["id"] == sid:
                return sp
        return {}

    def blueprint(self, bid: str) -> dict:
        for bp in self.catalog.get("blueprints", []):
            if bp["id"] == bid or bp.get("name") == bid:
                return bp
        return {}

    def shell(self, node_id: str) -> dict:
        for n in self.catalog.get("earth_orbital_shells", []) + self.catalog.get("nodes", []):
            if n["id"] == node_id:
                return n
        return {}

    def now(self) -> float:
        return time.time()
