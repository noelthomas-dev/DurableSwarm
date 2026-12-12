"""Controller state machine against an in-process fake server (no network).

The fake follows the documented contract: POST /actions returns {ok, queued, deduplicated}; each action later
produces an action_receipt packet (FIFO), a launch produces flight_playback + events; the packets land in the
same SQLite table the WS thread would fill.
"""
import json
from pathlib import Path

import pytest

from controller.api import ApiError
from controller.config import Config
from controller.daemon import Daemon, FIRST
from controller.missions import LaunchMission, fuel_order, plane_change_budget
from controller.plans import PlanError, PlanExecutor, parse_expr, validate
from controller.qualify import hitl_once

ROOT = Path(__file__).resolve().parent.parent
CATALOG = {
    "earth_spaceports": [{"id": "earth_cape_canaveral", "lat_deg": 28.57, "lon_deg": -80.65, "elevation_m": 3.0,
                          "min_azimuth_deg": 35.0, "max_azimuth_deg": 120.0}],
    "earth_orbital_shells": [{"id": "leo_return", "altitude_km": 400.0, "semi_major_axis_km": 6778.0,
                              "inclination_deg": 51.64, "market_hub": True}],
    "blueprints": [{"id": "bp_starter_lifter_mk1", "bus_mass_t": 1.4, "stages": [
        {"lox_capacity_t": 319.8, "fuel_commodity": "lch4", "fuel_capacity_t": 90.2, "dry_mass_t": 31.6272},
        {"lox_capacity_t": 94.27, "fuel_commodity": "lh2", "fuel_capacity_t": 15.73, "dry_mass_t": 9.9887,
         "isp_vac_s": 463.791}]}],
    "spot_prices_by_hub": {"earth_cape_canaveral": {"lox": {"mid": 220.0}}},
    "commodities": [],
}


class FakeApi:
    def __init__(self):
        self.store = None
        self.tick = 100
        self.seq = 0
        self.cash = 4_000_000.0
        self.keys = {}
        self.executed = []
        self.fail_kinds = {}          # kind -> number of times to fail
        self.weather = ["scrub", "scrub", "clear"]
        self.stand_calls = 0
        self.flight_outcome = "success"

    # documented endpoints used by the daemon
    def health(self):
        return {"tick": self.tick, "tick_ms": 1000}

    def whoami(self):
        return {"company_id": "co_t", "tick": self.tick, "cash_usd": self.cash, "home_spaceport_id": "earth_cape_canaveral",
                "home_spaceport": {"live_weather": {"clearance": "scrub", "wind_shear_ms": 10.0}}}

    def catalog(self):
        return CATALOG

    def flight_stand(self, body):
        self.stand_calls += 1
        return {"outcome": "orbit_achieved", "fee_charged_usd": 2000.0, "booster_recovered": True}

    def actions(self, key, actions):
        if key in self.keys:
            return {"ok": True, "queued": 0, "deduplicated": True}
        self.keys[key] = actions
        self.tick += 1
        for a in actions:
            k = a["kind"]
            ok = True
            if self.fail_kinds.get(k, 0) > 0:
                self.fail_kinds[k] -= 1
                ok = False
            self.executed.append((key, k, ok))
            created = {"build_assembly": "asm-9", "launch_transit": "tr-1", "upload_flight_software": "gnc-1",
                       "post_market_order": "ord-1"}.get(k)
            if k == "spot_trade" and ok:
                self.cash -= 500.0 * a["delta_tonnes"]
            self._emit("action_receipt", {"ok": ok, "summary": f"{k} {'ok' if ok else 'failed'}", "created_id": created,
                                          "kind": k})
            if k == "launch_transit" and ok:
                self._emit("flight_playback", {"assembly_id": a["assembly_id"], "phase": "ascent",
                                               "outcome": self.flight_outcome, "diagnostic": "test",
                                               "booster_recovered": True, "booster_touchdown_ms": 0.7,
                                               "tick": self.tick})
                self._emit("event", {"category": "booster_recovered", "severity": "info", "message": "ok"})
        return {"ok": True, "queued": len(actions), "deduplicated": False}

    def pulse(self):
        self.tick += 1
        w = self.weather.pop(0) if len(self.weather) > 1 else self.weather[0]
        self._emit("telemetry_pulse", {"tick": self.tick, "cash": self.cash, "credit_debt": 0.0,
                                       "home_weather": {"clearance": w, "wind_shear_ms": 12.0}, "assemblies": []})

    def _emit(self, kind, data):
        self.seq += 1
        self.store.add_packet(0, {"seq": self.seq, "tick": self.tick, "kind": kind, "data": data})


def make_daemon(tmp_path, api=None, **launch):
    cfg = Config(token="sr-test", db_path=str(tmp_path / "c.db"), http_port=0, plans_inbox=str(tmp_path / "inbox"))
    cfg.qualify.sweep_seeds = 2
    cfg.qualify.sweep_payloads = [0.0]
    cfg.qualify.sweep_shears = [0.0]
    for k, v in launch.items():
        setattr(cfg.launch, k, v)
    d = Daemon(cfg)
    api = api or FakeApi()
    api.store = d.store
    d.api = d.ctx.api = api
    d.bootstrap()
    return d, api


def spin(d, api, n=40, until=None):
    for _ in range(n):
        api.pulse()
        d.drain()
        for s in d.wf.active():
            LaunchMission(d.ctx, s.workflow_id).step()
        d.drain()
        d.plans.step()
        if until and until():
            return


def test_fuel_order_is_exact():
    assert fuel_order(CATALOG["blueprints"][0]) == {"lox": 414.07, "lch4": 90.2, "lh2": 15.73}


def test_first_orbit_happy_path_with_weather_hold(tmp_path):
    d, api = make_daemon(tmp_path)
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE", d.wf.history(FIRST)
    states = [h["to"] for h in d.wf.history(FIRST) if h["type"] == "advanced"]
    assert states == ["QUALIFIED", "FUELED", "SOFTWARE_READY", "AWAITING_WEATHER", "LAUNCHED", "ARRIVED",
                      "RECOVERED", "DONE"]
    kinds = [k for _, k, _ in api.executed]
    assert kinds.count("spot_trade") == 3 and kinds.count("launch_transit") == 1
    # every key is deterministic "<mission>:<step>:<attempt>"
    assert set(api.keys) == {"first-orbit:fuel:1", "first-orbit:software:1", "first-orbit:launch:1"}
    # the launch waited for a clear pulse
    launch_rows = d.store.batch("first-orbit:launch:1")
    assert launch_rows[0]["ok"] == 1
    assert snap.data["azimuth_deg"] == pytest.approx(44.96, abs=0.05)
    assert all(r["status"] == "done" for k in api.keys for r in d.store.batch(k))


def test_failed_receipt_retries_with_new_key(tmp_path):
    api = FakeApi()
    api.fail_kinds = {"refuel_assembly": 1}
    d, api = make_daemon(tmp_path, api)
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d.wf.get(FIRST).state == "DONE"
    assert "first-orbit:fuel:1" in api.keys and "first-orbit:fuel:2" in api.keys


def test_repeated_failures_end_in_failed(tmp_path):
    api = FakeApi()
    api.fail_kinds = {"bind_flight_software": 99}
    d, api = make_daemon(tmp_path, api)
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    snap = d.wf.get(FIRST)
    assert snap.state == "FAILED"
    assert sum(1 for k in api.keys if k.startswith("first-orbit:software")) == 3   # 1 + max_step_retries(2)


def test_crash_restart_resends_same_key_and_is_deduplicated(tmp_path):
    d, api = make_daemon(tmp_path)
    spin(d, api, 3)          # gets to fuel/software
    sent_before = len(api.executed)
    # "crash": new daemon on the same DB; the fake server keeps its idempotency keys
    d2, _ = make_daemon(tmp_path, api)
    spin(d2, api, 40, until=lambda: d2.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d2.wf.get(FIRST).state == "DONE"
    spot = [k for k, kind, _ in api.executed if kind == "spot_trade"]
    assert len(spot) == 3, "propellant must be bought exactly once across the restart"
    assert len(api.executed) >= sent_before


def test_flight_failure_marks_failed(tmp_path):
    api = FakeApi()
    api.flight_outcome = "rud_max_q"
    d, api = make_daemon(tmp_path, api)
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    snap = d.wf.get(FIRST)
    assert snap.state == "FAILED" and "rud_max_q" in d.wf.history(FIRST)[-1]["evidence"]["reason"]


def test_hitl_called_at_most_once(tmp_path):
    d, api = make_daemon(tmp_path)
    asc, boo = ROOT / "flight_sw/ascent_v1.py", ROOT / "flight_sw/booster_asds_v1.py"
    a = hitl_once(d.ctx, asc, boo, "earth_cape_canaveral", 45.0, 0.0)
    b = hitl_once(d.ctx, asc, boo, "earth_cape_canaveral", 45.0, 0.0)
    assert a["ok"] and b.get("reused") and api.stand_calls == 1

    class Boom(FakeApi):
        def flight_stand(self, body):
            self.stand_calls += 1
            raise ApiError(503, "worker timeout")
    d2, api2 = make_daemon(tmp_path / "x", Boom())
    hitl_once(d2.ctx, asc, boo, "earth_cape_canaveral", 45.0, 0.0)
    again = hitl_once(d2.ctx, asc, boo, "earth_cape_canaveral", 45.0, 0.0)
    assert api2.stand_calls == 1 and again["reused"] and not again["ok"]


def test_plane_change_budget():
    bp = CATALOG["blueprints"][0]
    dv = plane_change_budget(bp, {"min": 5.0}, 0.0)
    assert 1500 < dv < 2500
    assert plane_change_budget(bp, None, 0.0) is None


PLAN = {"plan_id": "p1", "mission_id": "m1", "approval": {"required": True, "approved_by": "alice"},
        "steps": [{"step_name": "a", "target_tick": None, "preconditions": ["cash_usd >= 1000"],
                   "actions": [{"kind": "set_peering_policy", "max_auto_relay_fee": 1, "max_auto_pad_fee": 1}]},
                  {"step_name": "b", "preconditions": ["receipt(a).ok", "home_weather.clearance == 'clear'"],
                   "actions": [{"kind": "send_comms", "topic": "t", "body": "b"}]}],
        "abort_if": ["cash_usd < 10"]}


def test_plan_validation():
    validate(json.loads(json.dumps(PLAN)))
    bad = json.loads(json.dumps(PLAN)); bad["approval"]["approved_by"] = None
    with pytest.raises(PlanError, match="not approved"):
        validate(bad)
    bad = json.loads(json.dumps(PLAN)); bad["steps"][0]["actions"][0]["kind"] = "nuke"
    with pytest.raises(PlanError, match="unknown action kind"):
        validate(bad)
    bad = json.loads(json.dumps(PLAN)); bad["steps"][0]["actions"] = [{"kind": "launch_transit", "weather_override": True}]
    with pytest.raises(PlanError, match="weather_override"):
        validate(bad)
    with pytest.raises(PlanError):
        parse_expr("__import__('os').system('x')")
    assert parse_expr("tick >= 5") == ("cmp", "tick", ">=", 5.0)


def test_plan_executes_in_order_with_preconditions(tmp_path):
    d, api = make_daemon(tmp_path)
    api.weather = ["scrub"] * 6 + ["clear"]
    assert PlanExecutor.accept(d.store, json.loads(json.dumps(PLAN)), "test")["ok"]
    assert PlanExecutor.accept(d.store, json.loads(json.dumps(PLAN)), "test")["duplicate"]
    for _ in range(20):
        api.pulse()
        d.drain()
        d.plans.step()
    desc = PlanExecutor.describe(d.store, "p1")
    assert desc["status"] == "done", desc
    assert [s["status"] for s in desc["steps"]] == ["ok", "ok"]
    assert desc["steps"][0]["idempotency_key"] == "m1:a:p1"
    # step b waited for the clear pulse
    assert desc["steps"][1]["started_tick"] > desc["steps"][0]["done_tick"]


def test_plan_inbox_and_abort(tmp_path):
    d, api = make_daemon(tmp_path)
    inbox = Path(d.cfg.plans_inbox); inbox.mkdir(parents=True)
    p = json.loads(json.dumps(PLAN)); p["plan_id"] = "p2"; p["abort_if"] = ["cash_usd < 999999999"]
    (inbox / "p2.json").write_text(json.dumps(p))
    d.plans.scan_inbox(str(inbox))
    assert (inbox / "accepted" / "p2.json").exists()
    api.pulse(); d.drain(); d.plans.step()
    assert PlanExecutor.describe(d.store, "p2")["status"] == "aborted"


def test_idempotency_keys_are_namespaced_per_controller_db(tmp_path):
    """A fresh controller DB must not reuse keys an earlier controller sent for the same company."""
    import httpx

    from controller.api import Api
    from controller.store import Store

    sent = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(json.loads(req.content)["idempotency_key"])
        return httpx.Response(200, json={"ok": True, "accepted": 1})

    def ns_for(db):
        store = Store(str(db))
        ns = store.get("key_ns")
        if not ns:
            ns = "n" + str(len(sent))   # stands in for the daemon's random nonce
            store.put("key_ns", ns)
        return ns

    api = Api("http://x", "sr-t", client=httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)))
    api.key_ns = ns_for(tmp_path / "a.db")
    api.actions("first-orbit:fuel:1", [{"kind": "refuel"}])
    api.key_ns = ns_for(tmp_path / "a.db")          # restart, same DB -> same key (server deduplicates)
    api.actions("first-orbit:fuel:1", [{"kind": "refuel"}])
    api.key_ns = ns_for(tmp_path / "b.db")          # new DB -> new key
    api.actions("first-orbit:fuel:1", [{"kind": "refuel"}])
    assert sent[0] == sent[1] and sent[0].endswith(":first-orbit:fuel:1")
    assert sent[2] != sent[0] and sent[2].endswith(":first-orbit:fuel:1")


def test_controller_refuses_a_db_from_another_company(tmp_path):
    import pytest
    from controller.config import Config
    from controller.daemon import Daemon
    d, api = make_daemon(tmp_path)                       # first company writes its identity
    d.store.close() if hasattr(d.store, "close") else None
    # same DB, same token -> warm restart is fine
    d2, _ = make_daemon(tmp_path)
    assert d2.store.get("bootstrap")["token_fp"]
    # same DB, a different team token (new registration) -> refuse to fly old missions
    cfg = Config(token="sr-other", db_path=str(tmp_path / "c.db"), http_port=0, plans_inbox=str(tmp_path / "inbox"))
    d3 = Daemon(cfg)
    d3.api = d3.ctx.api = FakeApi()
    d3.ctx.api.store = d3.store
    with pytest.raises(SystemExit, match="STALE STATE"):
        d3.bootstrap()


def test_fault_event_freezes_launches_until_unfreeze(tmp_path, monkeypatch):
    from controller.__main__ import main
    d, api = make_daemon(tmp_path)
    api._emit("event", {"category": "impact", "severity": "info", "message": "Conjunction avoided"})
    d.drain()
    assert d.store.get("launch_freeze") is None
    api._emit("event", {"category": "subsystem_fault", "severity": "warning", "message": "Coolant Loop-A decaying"})
    d.drain()
    assert d.store.get("launch_freeze")["why"].startswith("subsystem_fault")
    assert d.status()["launch_freeze"]
    sent = len(api.keys)
    assert d.ctx.submit("t", "k1", [{"kind": "launch_transit", "assembly_id": "a"}])["frozen"]
    assert d.ctx.batch_result("k1") == "none" and len(api.keys) == sent     # held, never sent
    assert d.ctx.submit("t", "k2", [{"kind": "repair_assembly", "assembly_id": "a"}])["ok"]   # fixes still flow
    monkeypatch.setenv("CONTROLLER_DB", d.cfg.db_path)
    assert main(["unfreeze"]) == 0
    assert d.store.get("launch_freeze") is None
    assert not d.ctx.submit("t", "k3", [{"kind": "launch_transit", "assembly_id": "a"}]).get("frozen")
