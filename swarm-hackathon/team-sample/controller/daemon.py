"""The deterministic fast loop (1 s cadence). No LLM anywhere in here.

Each iteration:
  1. drain new stream packets from SQLite (written by the WS thread): telemetry_pulse -> view,
     action_receipt -> FIFO match to pending actions, flight_playback / event -> missions
  2. fall back to GET /v1/company/whoami ($0) if no telemetry_pulse arrived for 5 s
  3. step every active launch mission (controller/missions.py)
  4. pick up approved plans (HTTP POST /v1/plans or plans/inbox/*.json) and step them (controller/plans.py)
  5. run the ongoing policy once per new tick, after first orbit (controller/policy.py)
"""
from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from pathlib import Path

from controller.api import Api
from controller.config import Config
from controller.core import Context
from controller.http_api import make_server
from controller.missions import TRANSITIONS, LaunchMission, fuel_order, start_launch_mission
from controller.plans import PlanExecutor
from controller.policy import Policy
from controller.store import Store
from controller.stream import StreamIngestor
from controller.workflow import SqliteWorkflow

log = logging.getLogger("controller")
FIRST = "first-orbit"


FREEZE_CATEGORIES = {"subsystem_fault", "impact", "maintenance", "thermal_runaway"}


def is_freeze_event(d: dict) -> bool:
    """Every real asset loss on 2026-12-12 was preceded by one of these (info = conjunction avoided: ignored)."""
    sev = d.get("severity")
    return sev in ("alert", "error", "critical") or (sev == "warning" and d.get("category") in FREEZE_CATEGORIES)


def _who_weather(who: dict) -> dict:
    """whoami.home_spaceport.weather is the clearance STRING ("clear"); live_weather (dict) is only a guess."""
    hs = who.get("home_spaceport") or {}
    lw = hs.get("live_weather")
    if isinstance(lw, dict) and lw:
        return lw
    w = hs.get("weather")
    if isinstance(w, dict):
        return w
    return {"clearance": w} if isinstance(w, str) and w else {}


class Daemon:
    def __init__(self, cfg: Config):
        if not cfg.token:
            raise SystemExit("no team token: set SPACERACE_API_TOKEN or `token` in the config")
        self.cfg = cfg
        self.stop = threading.Event()
        self.api = Api(cfg.api_url, cfg.token)
        self.store = Store(cfg.db_path)
        # Idempotency keys are deterministic per mission step. Prefix them with a nonce kept in THIS database, so a
        # restart (same DB) still deduplicates, but a new DB for a company that ran the controller before does not
        # collide with the old keys (the server would answer "deduplicated" and the receipts would never arrive).
        ns = self.store.get("key_ns")
        if not ns:
            ns = secrets.token_hex(3)
            self.store.put("key_ns", ns)
        self.api.key_ns = ns
        self.wf = SqliteWorkflow(cfg.db_path, transitions=TRANSITIONS)
        self.ctx = Context(cfg, self.api, self.store, self.wf)
        self.plans = PlanExecutor(self.ctx)
        self.policy = Policy(self.ctx)
        self.stream = StreamIngestor(self.api, cfg.db_path, self.stop)
        self.http = None
        self.last_policy_tick = -1

    # ------------------------------------------------------------------ bootstrap
    def bootstrap(self) -> None:
        ctx, v = self.ctx, self.ctx.view
        health = self.api.health()
        who = self.api.whoami()
        ctx.company_id = who["company_id"]
        if self.cfg.relaunch.match_end_tick:
            ctx.store.put("match_end_tick", int(self.cfg.relaunch.match_end_tick))
        elif health.get("default_match_ticks"):
            ctx.store.put("match_end_tick", int(health["default_match_ticks"]))
        cat_path = Path(self.cfg.db_path).parent / "catalog.json"
        ctx.catalog = self.api.catalog()
        if not ctx.blueprint(self.cfg.launch.blueprint_id):
            # the docs never promise catalog.blueprints: try company telemetry (1 free compact pull), then the
            # quickstart's documented starter numbers
            src = "quickstart fallback"
            try:
                tel = self.api.telemetry_compact()
                for bp in tel.get("blueprints") or []:
                    if bp.get("id") == self.cfg.launch.blueprint_id or bp.get("blueprint_id") == self.cfg.launch.blueprint_id:
                        bp.setdefault("id", self.cfg.launch.blueprint_id)
                        ctx.catalog.setdefault("blueprints", []).append(bp)
                        src = "company telemetry"
            except Exception as exc:   # noqa: BLE001
                log.warning("telemetry for blueprints failed: %s", exc)
            if not ctx.blueprint(self.cfg.launch.blueprint_id) or not fuel_order(ctx.blueprint(self.cfg.launch.blueprint_id)):
                from controller.missions import STARTER_FALLBACK
                ctx.catalog["blueprints"] = [b for b in ctx.catalog.get("blueprints", [])
                                             if b.get("id") != self.cfg.launch.blueprint_id] + [dict(STARTER_FALLBACK)]
                src = "quickstart fallback"
            self.store.log(-1, None, "warn", f"catalog has no {self.cfg.launch.blueprint_id}: using {src} "
                           "(build cost unknown until the first build receipt)")
        cat_path.write_text(json.dumps(ctx.catalog))
        v.tick = who.get("tick", health.get("tick", -1))
        v.cash = who.get("cash_usd")
        v.credit_debt = who.get("credit_debt", 0.0)
        v.home_spaceport_id = who["home_spaceport_id"]
        v.home = ctx.spaceport(v.home_spaceport_id)
        v.weather = _who_weather(who) or {}
        import hashlib
        ident = {"company_id": ctx.company_id, "api_url": self.cfg.api_url.rstrip("/"),
                 "token_fp": hashlib.sha256((self.cfg.token or "").encode()).hexdigest()[:12],
                 "world_id": health.get("world_id")}
        prev = self.store.get("bootstrap")
        if prev is not None and any(prev.get(k) != ident[k] for k in ("company_id", "api_url", "token_fp")):
            # this DB belongs to another company/server (e.g. a practice run): flying from it would replay old missions
            msg = (f"STALE STATE: controller DB belongs to {prev.get('company_id')} @ {prev.get('api_url')} "
                   f"(token {prev.get('token_fp')}), not {ident['company_id']} @ {ident['api_url']} (token "
                   f"{ident['token_fp']}). Wipe the team-controller volume (playbook/t0.sh does this on registration).")
            log.error(msg)
            raise SystemExit(msg)
        if prev is None:
            self.store.put("bootstrap", {"tick": v.tick, "cash": v.cash, "home": v.home_spaceport_id, "at": time.time(),
                                         **ident})
            self.store.log(v.tick, v.cash, "boot", f"cold start: {ctx.company_id} home={v.home_spaceport_id} "
                           f"cash=${v.cash:,.0f} tick_ms={health.get('tick_ms')}")
        else:
            self.store.log(v.tick, v.cash, "boot", "warm restart: resuming persisted missions/plans")
        if self.wf.get(FIRST) is None:
            start_launch_mission(ctx, FIRST, build=False, no_payload=not ctx.cfg.payload.first_flight)

    # ------------------------------------------------------------------ packets
    def drain(self) -> int:
        ctx, v = self.ctx, self.ctx.view
        cursor = self.store.get("loop_cursor", 0)
        n = 0
        while True:
            pkts = self.store.packets_after(cursor, 2000)
            if not pkts:
                break
            active = [LaunchMission(ctx, s.workflow_id) for s in self.wf.active() if s.data.get("kind") == "launch"]
            for p in pkts:
                cursor = p["id"]
                n += 1
                k, d = p["kind"], p["data"]
                if k == "telemetry_pulse":
                    if d.get("tick", p["tick"]) >= v.tick:
                        v.tick = d.get("tick", p["tick"])
                        v.cash = d.get("cash", v.cash)
                        v.credit_debt = d.get("credit_debt", 0.0)
                        v.weather = d.get("home_weather") or v.weather
                        v.in_transit_count = d.get("in_transit_count", 0)
                        v.revenue_total = float(d.get("orbital_compute_revenue_usd") or 0.0) + \
                            float(d.get("beamed_power_revenue_usd") or 0.0)
                        v.assemblies = d.get("assemblies") or []
                        v.last_pulse_at = time.time()
                elif k == "action_receipt":
                    if ctx.match_receipt(p) is None:
                        self.store.add_control("unmatched_receipt", p)
                elif k in ("flight_playback", "event"):
                    for m in active:
                        m.on_packet(p)
                    if k == "event" and d.get("severity") in ("warning", "alert", "error", "critical"):
                        self.store.log(p["tick"], v.cash, "event", f"{d.get('category')}: {d.get('message')}")
                    if k == "event" and is_freeze_event(d) and not self.store.get("launch_freeze"):
                        why = f"{d.get('category')}: {d.get('message')}"[:300]
                        self.store.put("launch_freeze", {"tick": p["tick"], "why": why})
                        self.store.log(p["tick"], v.cash, "freeze", f"LAUNCH FREEZE: {why}. HUMAN: diagnose, then "
                                       f"`docker exec team-controller python -m controller unfreeze`")
                    if k == "flight_playback":
                        self.store.log(p["tick"], v.cash, "flight", f"{d.get('assembly_id')} {d.get('phase')} "
                                       f"{d.get('outcome')}: {d.get('diagnostic')}",
                                       {k2: d.get(k2) for k2 in ("booster_recovered", "booster_touchdown_ms",
                                                                 "achieved_apoapsis_m", "achieved_periapsis_m")})
            self.store.put("loop_cursor", cursor)
        return n

    def refresh_whoami(self) -> None:
        v = self.ctx.view
        if time.time() - v.last_pulse_at < 5.0:
            return
        try:
            who = self.api.whoami()
        except Exception as exc:
            log.warning("whoami failed: %s", exc)
            return
        v.tick = max(v.tick, who.get("tick", v.tick))
        v.cash = who.get("cash_usd", v.cash)
        v.weather = _who_weather(who) or v.weather
        v.last_pulse_at = time.time() - 4.0   # poll at most ~1/s while the stream is quiet

    # ------------------------------------------------------------------ status for HTTP
    def status(self, brief: bool = False) -> dict:
        v = self.ctx.view
        base = {"launch_freeze": self.store.get("launch_freeze"), "tick": v.tick, "cash_usd": v.cash, "stream_connected": self.stream.connected.is_set(),
                "company_id": self.ctx.company_id, "home_spaceport_id": v.home_spaceport_id}
        if brief:
            return base
        return {**base, "weather": v.weather, "credit_debt": v.credit_debt, "in_transit_count": v.in_transit_count,
                "missions": [{"id": s.workflow_id, "state": s.state, "data": s.data} for s in self.wf.all()],
                "bootstrap": self.store.get("bootstrap"), "timeline": self.store.timeline(50)}

    def mission(self, mid: str) -> dict | None:
        s = self.wf.get(mid)
        if s is None:
            return None
        return {"id": mid, "state": s.state, "data": s.data, "history": self.wf.history(mid)}

    # ------------------------------------------------------------------ main loop
    def run(self, exit_when: str | None = None, max_seconds: float | None = None) -> int:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
        self.bootstrap()
        self.stream.start()
        self.stream.connected.wait(10)
        if self.cfg.http_port:
            self.http = make_server(self.cfg.http_host, self.cfg.http_port, self.cfg.db_path, self.status, self.mission,
                                    launch_cfg=self.cfg.launch)
            threading.Thread(target=self.http.serve_forever, daemon=True, name="http").start()
            log.info("plans endpoint on http://%s:%s", self.cfg.http_host, self.cfg.http_port)
        t0 = time.time()
        rc = 0
        try:
            while not self.stop.is_set():
                started = time.time()
                self.drain()
                self.refresh_whoami()
                for s in self.wf.active():
                    if s.data.get("kind") == "launch":
                        try:
                            LaunchMission(self.ctx, s.workflow_id).step()
                        except Exception:
                            log.exception("mission %s step failed (will retry next loop)", s.workflow_id)
                self.drain()
                self.plans.scan_inbox(self.cfg.plans_inbox)
                self.plans.step()
                first = self.wf.get(FIRST)
                if first and first.state in ("DONE", "FAILED") and self.ctx.view.tick != self.last_policy_tick:
                    self.last_policy_tick = self.ctx.view.tick
                    self.policy.step()
                self.policy.after_receipts()
                if exit_when:
                    done = self.wf.get(exit_when)
                    if done and done.state in ("DONE", "FAILED"):
                        rc = 0 if done.state == "DONE" else 1
                        log.info("mission %s finished: %s", exit_when, done.state)
                        break
                if max_seconds and time.time() - t0 > max_seconds:
                    rc = 2
                    break
                self.stop.wait(max(0.0, self.cfg.loop_seconds - (time.time() - started)))
        except KeyboardInterrupt:
            pass
        finally:
            self.stop.set()
            if self.http:
                self.http.shutdown()
        return rc
