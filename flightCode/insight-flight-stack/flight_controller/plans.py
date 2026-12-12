"""Approved-plan executor: the hand-off point between the human/agent layer (agent-ops) and the fast loop.

Plans arrive as JSON (schema: reports/agent-orchestration-spec.md s5) through POST /v1/plans on the controller's
HTTP port or as files dropped into plans/inbox/*.json. The controller never runs an LLM and never evaluates
free text: preconditions use the tiny grammar below, and every action kind is checked against the 48 documented
kinds before anything is sent.

Accepted plan (fields we use; extra fields are kept and ignored):
{
  "plan_id": "plan-830-01",                     required, unique
  "mission_id": "compute-2",                    optional (defaults to plan_id); used in idempotency keys
  "approval": {"required": true, "approved_by": "alice", "approved_at_tick": 829},   approved_by required
  "steps": [
    {"step_name": "build_kit", "target_tick": 835 | null,
     "preconditions": ["cash_usd >= 600000", "home_weather.clearance == 'clear'", "receipt(build_kit).ok"],
     "actions": [ {...action...}, ... ],        1..64 actions, each with a documented "kind"
     "confirm": {"packet": "action_receipt", "ok": true}       (default)
              | {"packet": "flight_playback", "outcome": "success"}}
  ],
  "spend_cap_usd": 650000,                      abort when cash falls more than this below the start
  "abort_if": ["cash_usd < 300000", "any step receipt ok=false twice"],
  "expires_tick": 900                           optional: not started by then -> expired
}

Idempotency key per step: "<mission_id>:<step_name>:<target_tick>" (spec s1); "<mission_id>:<step_name>:<plan_id>"
when target_tick is null; a failed step is retried once with suffix ":r2".

Precondition / abort grammar (anything else is rejected at submit time):
  <field> <op> <literal>     field in FIELDS below, op in >= <= > < == !=, literal = number or 'string'
  receipt(<step_name>).ok    that earlier step of this plan finished ok
  any step receipt ok=false twice     (abort_if only)
Statuses: plan  queued -> running -> done | failed | aborted | expired | rejected
          step  waiting -> sent -> ok | failed
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

log = logging.getLogger("controller.plans")

ACTION_KINDS = {
    "register_blueprint", "design_parametric_vehicle", "delete_blueprint", "upload_flight_software",
    "bind_flight_software", "delete_flight_software", "upload_site_autonomy", "bind_site_autonomy",
    "delete_site_autonomy", "build_earth_pad", "set_earth_pad_tariff", "earth_surface_transfer",
    "cancel_queued_command", "build_assembly", "deploy_kit", "repack_assembly", "scrap_assembly", "repair_assembly",
    "refuel_assembly", "transfer_propellant", "dock_assemblies", "undock_assembly", "commission_shipyard_build",
    "launch_transit", "fire_mass_driver", "scan_surface_swathe", "set_policy", "spot_trade", "post_market_order",
    "cancel_market_order", "draw_credit", "repay_credit", "submit_rfp_bid", "set_utility_tariff", "buy_depot_fuel",
    "subscribe_power_grid", "set_peering_policy", "publish_service_listing", "cancel_listing",
    "propose_p2p_contract", "accept_p2p_contract", "cancel_p2p_proposal", "propose_consortium",
    "claim_consortium_leg", "set_trusted_peers", "transfer_cargo", "transfer_power", "send_comms",
}
assert len(ACTION_KINDS) == 48

FIELDS = {
    "cash_usd": lambda v: v.cash, "tick": lambda v: v.tick, "credit_debt": lambda v: v.credit_debt,
    "in_transit_count": lambda v: v.in_transit_count,
    "home_weather.clearance": lambda v: v.weather.get("clearance"),
    "home_weather.wind_shear_ms": lambda v: v.weather.get("wind_shear_ms"),
    "home_weather.lightning_risk": lambda v: v.weather.get("lightning_risk"),
}
_CMP = re.compile(r"^\s*([a-z_.]+)\s*(>=|<=|==|!=|>|<)\s*(-?\d+(?:\.\d+)?|'[^']*'|\"[^\"]*\")\s*$")
_RCPT = re.compile(r"^\s*receipt\(([A-Za-z0-9_.:-]+)\)\.ok\s*$")
_TWICE = re.compile(r"^\s*any step receipt ok\s*=\s*false twice\s*$")
OPS = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, "<": lambda a, b: a < b,
       "==": lambda a, b: a == b, "!=": lambda a, b: a != b}


class PlanError(ValueError):
    pass


def parse_expr(expr: str, allow_twice: bool = False):
    m = _CMP.match(expr)
    if m:
        field, op, lit = m.groups()
        if field not in FIELDS:
            raise PlanError(f"unknown field {field!r} in {expr!r}")
        val = lit[1:-1] if lit[0] in "'\"" else float(lit)
        return ("cmp", field, op, val)
    m = _RCPT.match(expr)
    if m:
        return ("receipt", m.group(1))
    if allow_twice and _TWICE.match(expr):
        return ("twice",)
    raise PlanError(f"unsupported expression {expr!r}")


def validate(plan: dict) -> dict:
    if not isinstance(plan, dict):
        raise PlanError("plan must be a JSON object")
    pid = plan.get("plan_id")
    if not pid or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,80}", str(pid)):
        raise PlanError("plan_id missing or invalid")
    appr = plan.get("approval") or {}
    if not appr.get("approved_by"):
        raise PlanError("plan is not approved (approval.approved_by is empty)")
    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        raise PlanError("steps must be a non-empty list")
    names = set()
    for st in steps:
        name = st.get("step_name")
        if not name or name in names or not re.fullmatch(r"[A-Za-z0-9_.-]{1,60}", name):
            raise PlanError(f"bad or duplicate step_name {name!r}")
        names.add(name)
        acts = st.get("actions")
        if not isinstance(acts, list) or not (1 <= len(acts) <= 64):
            raise PlanError(f"step {name}: actions must be a list of 1..64")
        for a in acts:
            if not isinstance(a, dict) or a.get("kind") not in ACTION_KINDS:
                raise PlanError(f"step {name}: unknown action kind {a.get('kind') if isinstance(a, dict) else a!r}")
            if a.get("weather_override"):
                raise PlanError(f"step {name}: weather_override is never automated (human typed confirmation)")
        for e in st.get("preconditions") or []:
            parse_expr(e)
        tt = st.get("target_tick")
        if tt is not None and not isinstance(tt, int):
            raise PlanError(f"step {name}: target_tick must be an int or null")
        conf = st.get("confirm") or {"packet": "action_receipt", "ok": True}
        if conf.get("packet") not in ("action_receipt", "flight_playback"):
            raise PlanError(f"step {name}: confirm.packet must be action_receipt or flight_playback")
    for e in plan.get("abort_if") or []:
        parse_expr(e, allow_twice=True)
    return plan


class PlanExecutor:
    def __init__(self, ctx):
        self.ctx = ctx
        self.db = ctx.store.db

    # ---------------------------------------------------------------- intake (HTTP thread or inbox)
    @staticmethod
    def accept(store, plan: dict, source: str) -> dict:
        try:
            validate(plan)
        except PlanError as exc:
            pid = str(plan.get("plan_id", "?")) if isinstance(plan, dict) else "?"
            store.db.execute("INSERT OR IGNORE INTO plans(plan_id, received_at, source, status, body, error) "
                             "VALUES(?,?,?,?,?,?)", (f"rejected:{pid}:{time.time():.0f}", time.time(), source,
                                                     "rejected", json.dumps(plan)[:20000], str(exc)))
            return {"ok": False, "error": str(exc)}
        cur = store.db.execute("INSERT OR IGNORE INTO plans(plan_id, received_at, source, status, body) VALUES(?,?,?,?,?)",
                               (plan["plan_id"], time.time(), source, "queued", json.dumps(plan)))
        if cur.rowcount == 0:
            return {"ok": True, "plan_id": plan["plan_id"], "duplicate": True}
        for i, st in enumerate(plan["steps"]):
            store.db.execute("INSERT OR IGNORE INTO plan_steps(plan_id, step_name, ord, status) VALUES(?,?,?,?)",
                             (plan["plan_id"], st["step_name"], i, "waiting"))
        return {"ok": True, "plan_id": plan["plan_id"], "status": "queued"}

    def scan_inbox(self, inbox: str) -> None:
        p = Path(inbox)
        if not p.is_dir():
            return
        for f in sorted(p.glob("*.json")):
            try:
                plan = json.loads(f.read_text())
                res = self.accept(self.ctx.store, plan, f"file:{f.name}")
            except (OSError, ValueError) as exc:
                res = {"ok": False, "error": f"unreadable: {exc}"}
            done = p / ("accepted" if res.get("ok") else "rejected")
            done.mkdir(exist_ok=True)
            f.rename(done / f.name)
            self.ctx.store.log(self.ctx.view.tick, self.ctx.view.cash, "plan", f"inbox {f.name}: {res}")

    # ---------------------------------------------------------------- read side
    @staticmethod
    def describe(store, plan_id: str) -> dict | None:
        row = store.db.execute("SELECT plan_id, received_at, source, status, body, error, started_tick, start_cash, "
                               "finished_tick FROM plans WHERE plan_id=?", (plan_id,)).fetchone()
        if not row:
            return None
        out = dict(zip(("plan_id", "received_at", "source", "status", "body", "error", "started_tick", "start_cash",
                        "finished_tick"), row))
        out["body"] = json.loads(out["body"])
        steps = store.db.execute("SELECT step_name, status, key, attempts, started_tick, done_tick, detail FROM "
                                 "plan_steps WHERE plan_id=? ORDER BY ord", (plan_id,)).fetchall()
        out["steps"] = []
        for name, status, key, att, st_t, dn_t, detail in steps:
            out["steps"].append({"step_name": name, "status": status, "idempotency_key": key, "attempts": att,
                                 "started_tick": st_t, "done_tick": dn_t,
                                 "detail": json.loads(detail) if detail else None,
                                 "receipts": store.batch(key) if key else []})
        return out

    @staticmethod
    def list(store, limit: int = 100) -> list[dict]:
        rows = store.db.execute("SELECT plan_id, status, source, error, started_tick, finished_tick FROM plans "
                                "ORDER BY received_at DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(("plan_id", "status", "source", "error", "started_tick", "finished_tick"), r)) for r in rows]

    # ---------------------------------------------------------------- execution (control loop, 1 s)
    def _check(self, expr, plan_id: str) -> bool:
        node = parse_expr(expr, allow_twice=True)
        v = self.ctx.view
        if node[0] == "cmp":
            _, field, op, val = node
            cur = FIELDS[field](v)
            if cur is None:
                return False
            try:
                return OPS[op](cur, val)
            except TypeError:
                return False
        if node[0] == "receipt":
            row = self.db.execute("SELECT status FROM plan_steps WHERE plan_id=? AND step_name=?",
                                  (plan_id, node[1])).fetchone()
            return bool(row) and row[0] == "ok"
        if node[0] == "twice":
            row = self.db.execute("SELECT COUNT(*) FROM plan_steps WHERE plan_id=? AND attempts>=2 AND status='failed'",
                                  (plan_id,)).fetchone()
            return row[0] > 0
        return False

    def _finish(self, plan_id: str, status: str, error: str | None = None) -> None:
        self.db.execute("UPDATE plans SET status=?, error=?, finished_tick=? WHERE plan_id=?",
                        (status, error, self.ctx.view.tick, plan_id))
        self.ctx.store.log(self.ctx.view.tick, self.ctx.view.cash, "plan", f"plan {plan_id}: {status}"
                           + (f" ({error})" if error else ""))

    def step(self) -> None:
        v = self.ctx.view
        rows = self.db.execute("SELECT plan_id, status, body, start_cash FROM plans WHERE status IN ('queued','running') "
                               "ORDER BY received_at").fetchall()
        for plan_id, status, body, start_cash in rows:
            plan = json.loads(body)
            if status == "queued":
                exp = plan.get("expires_tick")
                if exp is not None and v.tick > exp:
                    self._finish(plan_id, "expired")
                    continue
                self.db.execute("UPDATE plans SET status='running', started_tick=?, start_cash=? WHERE plan_id=?",
                                (v.tick, v.cash, plan_id))
                start_cash = v.cash
                self.ctx.store.log(v.tick, v.cash, "plan", f"plan {plan_id}: running "
                                   f"(approved by {plan['approval']['approved_by']})")
            # aborts
            cap = plan.get("spend_cap_usd")
            if cap is not None and start_cash is not None and v.cash is not None and start_cash - v.cash > cap:
                self._finish(plan_id, "aborted", f"spend cap {cap} exceeded ({start_cash - v.cash:.0f} spent)")
                continue
            hit = [e for e in plan.get("abort_if") or [] if self._check(e, plan_id)]
            if hit:
                self._finish(plan_id, "aborted", f"abort_if: {hit[0]}")
                continue
            self._step_plan(plan_id, plan)

    def _step_plan(self, plan_id: str, plan: dict) -> None:
        v = self.ctx.view
        mission = plan.get("mission_id") or plan_id
        for st in plan["steps"]:
            name = st["step_name"]
            status, key, attempts = self.db.execute(
                "SELECT status, key, attempts FROM plan_steps WHERE plan_id=? AND step_name=?", (plan_id, name)).fetchone()
            if status == "ok":
                continue
            if status == "failed":
                self._finish(plan_id, "failed", f"step {name} failed")
                return
            conf = st.get("confirm") or {"packet": "action_receipt", "ok": True}
            if status == "waiting":
                tt = st.get("target_tick")
                if tt is not None and v.tick < tt:
                    return
                if not all(self._check(e, plan_id) for e in st.get("preconditions") or []):
                    return
                if self.ctx.frozen_for(st["actions"]):
                    return                                # launch freeze: hold this step until unfreeze
                key = f"{mission}:{name}:{tt if tt is not None else plan_id}" + (f":r{attempts + 1}" if attempts else "")
                self.db.execute("UPDATE plan_steps SET status='sent', key=?, attempts=attempts+1, started_tick=? "
                                "WHERE plan_id=? AND step_name=?", (key, v.tick, plan_id, name))
                self.ctx.submit(f"plan:{plan_id}:{name}", key, st["actions"])
                return
            # sent: wait for confirmation
            res = self.ctx.batch_result(key)
            if res == "waiting" or res == "none":
                return
            if res == "failed":
                rows = self.ctx.store.batch(key)
                detail = {"receipts": [{k: r[k] for k in ("kind", "ok", "summary")} for r in rows]}
                if attempts < 2:
                    self.db.execute("UPDATE plan_steps SET status='waiting', detail=? WHERE plan_id=? AND step_name=?",
                                    (json.dumps(detail), plan_id, name))
                else:
                    self.db.execute("UPDATE plan_steps SET status='failed', done_tick=?, detail=? WHERE plan_id=? "
                                    "AND step_name=?", (v.tick, json.dumps(detail), plan_id, name))
                return
            if conf.get("packet") == "flight_playback":
                ok = self._flight_confirmed(st, conf, key)
                if ok is None:
                    return
                if not ok:
                    self.db.execute("UPDATE plan_steps SET status='failed', done_tick=? WHERE plan_id=? AND step_name=?",
                                    (v.tick, plan_id, name))
                    return
            self.db.execute("UPDATE plan_steps SET status='ok', done_tick=? WHERE plan_id=? AND step_name=?",
                            (v.tick, plan_id, name))
            self.ctx.store.log(v.tick, v.cash, "plan", f"plan {plan_id}: step {name} ok")
        self._finish(plan_id, "done")

    def _flight_confirmed(self, st: dict, conf: dict, key: str):
        """None = still waiting; True/False = flight_playback outcome for the launched assembly."""
        asm = next((a.get("assembly_id") for a in st["actions"] if a["kind"] == "launch_transit"), None)
        rows = self.ctx.store.batch(key)
        since = max((r["receipt_tick"] or 0) for r in rows) if rows else 0
        got = self.db.execute("SELECT data, tick FROM packets WHERE kind='flight_playback' AND tick>=? ORDER BY id",
                              (since,)).fetchall()
        for data, _ in got:
            p = json.loads(data)
            if asm is None or p.get("assembly_id") == asm:
                return p.get("outcome") == conf.get("outcome", "success")
        return None
