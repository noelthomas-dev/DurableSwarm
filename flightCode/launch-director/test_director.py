import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

import director as ld

ld.MC_URL = "http://127.0.0.1:9"        # tests never reach the real mission-control
GREEN = {"finance": {"tick": 4900, "launch": {"go": True, "payload": "bus", "destination": "leo_return", "until_tick": 9000, "reason": "ok"}},
         "book": [{"node_id": "leo_return", "commodity": "avionics", "best_ask": 12000.0, "ask_qty": 2.0}],
         "live_payload_nodes": [], "config_payload": "bus", "cargo_avionics": False, "controller_ok": True}
MODS = [{"kind": "solar_power_transmitter", "count": 2}, {"kind": "radiator", "count": 2}]


def mission(mid, state, script="abc", payload=True, **extra):
    return {"id": mid, "state": state, "data": dict({"kind": "launch", "payload_modules": MODS, "payload": payload,
            "script_hash": script, "programs": {"ascent": "a-1", "booster_landing": "b-1"}}, **extra)}


def world(**kw):
    missions = kw.pop("missions", [mission("r1", "DONE"), mission("r2", "AWAITING_CONFIRM")])
    cond = {"tick": 5000, "require_confirm": True, "can_confirm": True, "go": None, "checks": [],
            "ready": {"tick": 4999, "mission": "r2", "est_cost_usd": 480000.0, "modules": MODS}}
    status = {"tick": 5000, "cash_usd": 2e6, "launch_freeze": None, "missions": missions}
    pf = {"run_id": "pf-1", "verdict": "GO", "failing": [], "money": {"pays_back_before_end": True}}
    order = {"id": "o1", "kind": "confirm_relaunch", "min_proven": 1, "max_auto_launches": 3, "min_gap_ticks": 40,
             "max_auto_spend_usd": 1500000, "stop_after_tick": 9400, "approved_by": "alice"}
    hist = {"confirms": [], "site_sha": {"r1": "s1", "r2": "s1"}, "stop_file": False}
    w = dict(cond=cond, status=status, missions=missions, pf=pf, order=order, hist=hist)
    for k, v in kw.items():
        a, b = k.split("__")
        w[a][b] = v
    return w


def run(w):
    return ld.decide(w["cond"], w["status"], w["missions"], w["pf"], w["order"], w["hist"])


class Decide(unittest.TestCase):
    def test_proven_and_go_within_limits_confirms(self):
        d = run(world())
        self.assertEqual((d["action"], d["proven"]), ("confirm", ["r1"]))
        self.assertEqual(d["by"], "launch-director (standing order o1, approved by alice; preflight pf-1 GO; 1 proven flights)")

    def test_no_proven_flight_holds(self):
        d = run(world(missions=[mission("r1", "DONE", payload=False, payload_dropped="kit refused"), mission("r2", "AWAITING_CONFIRM")]))
        self.assertEqual(d["action"], "hold")
        self.assertTrue(any("proven recipe: 0" in r for r in d["reasons"]))

    def test_proven_before_a_failure_does_not_count(self):
        d = run(world(missions=[mission("r1", "DONE"), mission("rf", "FAILED"), mission("r2", "AWAITING_CONFIRM")]))
        self.assertEqual(d["action"], "hold")
        self.assertTrue(any("FAILED" in r for r in d["reasons"]) and any("proven recipe: 0" in r for r in d["reasons"]))

    def test_freeze_holds(self):
        d = run(world(status__launch_freeze={"tick": 4182, "why": "rud"}))
        self.assertEqual(d["action"], "hold")
        self.assertTrue(any("freeze" in r for r in d["reasons"]))

    def test_different_program_hash_holds(self):
        self.assertEqual(run(world(missions=[mission("r1", "DONE", script="old"), mission("r2", "AWAITING_CONFIRM")]))["action"], "hold")
        self.assertEqual(run(world(hist__site_sha={"r1": "s1", "r2": "s2"}))["action"], "hold")      # new site program
        self.assertEqual(run(world(hist__site_sha={"r2": "s1"}))["action"], "hold")                  # unknown = not proven
        other = [mission("r1", "DONE"), dict(mission("r2", "AWAITING_CONFIRM"))]
        other[1]["data"]["payload_modules"] = [{"kind": "shipyard_core", "count": 1}]
        self.assertEqual(run(world(missions=other))["action"], "hold")                               # new hardware

    def test_preflight_no_go_or_unknown_payback_holds(self):
        self.assertEqual(run(world(pf__verdict="NO-GO"))["action"], "hold")
        d = run(world(pf__money={"pays_back_before_end": None, "payback_note": "payback needs the return leg; not verifiable here"}))
        self.assertEqual(d["action"], "hold")
        self.assertTrue(any("return leg" in r for r in d["reasons"]))
        w = world()
        w["pf"] = None
        d = run(w)
        self.assertEqual((d["action"], d["needs_preflight"]), ("hold", True))

    def test_limits_hold(self):
        past = [{"order": "o1", "tick": 4000, "est_cost_usd": 1100000.0}]
        self.assertTrue(any("auto spend" in r for r in run(world(hist__confirms=past))["reasons"]))
        self.assertEqual(run(world(order__max_auto_launches=0))["action"], "hold")
        self.assertEqual(run(world(order__stop_after_tick=4999))["action"], "hold")
        self.assertTrue(any("min gap" in r for r in run(world(hist__confirms=[{"order": "o1", "tick": 4990, "est_cost_usd": 1.0}]))["reasons"]))

    def test_kill_switch_and_unapproved_order_hold_but_report(self):
        for w in (world(hist__stop_file=True), world(order__approved_by=None)):
            d = run(w)
            self.assertEqual((d["action"], d["would_confirm"], d["armed"]), ("hold", True, False))

    def test_controller_checks_hold(self):
        self.assertEqual(run(world(cond__can_confirm=False))["action"], "hold")

    def test_resubmit_plan(self):
        order = {"id": "rp", "kind": "resubmit_plan", "min_cash_usd": 1000, "min_gap_ticks": 10, "max_instances": 2,
                 "approved_by": "bob", "template": {"mission_id": "ops", "steps": []}}
        st = {"tick": 100, "cash_usd": 5000, "launch_freeze": None}
        d = ld.decide_resubmit(st, [{"plan_id": "rp-1-1", "status": "done", "received_at": 1}], order, {"plans_sent": []})
        self.assertEqual(d["action"], "submit")
        self.assertIn("approved by bob", d["plan"]["approval"]["approved_by"])
        self.assertEqual(ld.decide_resubmit(st, [{"plan_id": "rp-1-1", "status": "failed", "received_at": 1}], order, {})["action"], "hold")
        self.assertEqual(ld.decide_resubmit(dict(st, cash_usd=10), [], order, {})["action"], "hold")
        self.assertEqual(ld.decide_resubmit(st, [], dict(order, approved_by=None), {})["action"], "hold")


class FakeController(unittest.TestCase):
    def test_exactly_one_confirm_post_with_by_and_bearer(self):
        w, posts = world(), []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, obj):
                b = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("content-length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                cat = {"nodes": [{"id": "leo_return", "collision_risk_pct": 10.0, "orbital_debris_t": 1.0}], "recent_impacts": [],
                       "macro_economy": {"sectors": {"beamed_energy": {"clearing_price_usd": 220.0}}}}
                self._send(cat if "catalog" in self.path else w["cond"] if "conditions" in self.path else w["status"])

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
                posts.append((self.path, self.headers.get("Authorization"), body))
                self._send({"ok": True})

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}"
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "standing_orders").mkdir()
            (tmp / "standing_orders/o1.json").write_text(json.dumps(w["order"]))
            (tmp / "state.json").write_text(json.dumps({"site_sha": {"r1": "s1"}}))
            old = (ld.HERE, ld.CONTROLLER, ld.AGENT_OPS, ld.site_sha_now, ld.CATALOG_URL, ld.config_destination)
            ld.HERE, ld.CONTROLLER, ld.AGENT_OPS, ld.site_sha_now = tmp, url, url, lambda: "s1"
            ld.CATALOG_URL, ld.config_destination = url + "/v1/catalog", lambda: "leo_return"
            ld._CAT.update(at=0.0, body=None)
            ld.os.environ["CONTROLLER_HTTP_TOKEN"] = "test-token"
            try:
                out = ld.run_once(preflight_runner=lambda tick: w["pf"])
                ld.run_once(preflight_runner=lambda tick: w["pf"])       # second pass: min gap, no second confirm
            finally:
                ld.HERE, ld.CONTROLLER, ld.AGENT_OPS, ld.site_sha_now, ld.CATALOG_URL, ld.config_destination = old
                ld._CAT.update(at=0.0, body=None)
                del ld.os.environ["CONTROLLER_HTTP_TOKEN"]
                srv.shutdown()
        confirms = [p for p in posts if p[0] == "/v1/launch/confirm"]
        self.assertEqual(out[0]["action"], "confirm")
        self.assertEqual(len(confirms), 1)
        self.assertEqual(confirms[0][1], "Bearer test-token")
        self.assertEqual(confirms[0][2], {"by": "launch-director (standing order o1, approved by alice; preflight pf-1 GO; 1 proven flights)"})
        notes = [p for p in posts if p[0] == "/api/notes"]
        self.assertEqual(sorted(n[2]["to"] for n in notes if "CONFIRMED" in n[2]["text"]), ["all", "coordinator"])


if __name__ == "__main__":
    unittest.main()


CMODS = [{"kind": "compute_cluster", "count": 2}, {"kind": "solar_array", "count": 3}, {"kind": "radiator", "count": 2}]


def safe_world(**kw):
    w = world(missions=[mission("r8", "FAILED"), dict(mission("r9", "AWAITING_CONFIRM"))])
    w["missions"][1]["data"].update(destination="leo_return", payload_modules=CMODS)
    w["cond"]["ready"] = {"tick": 4999, "mission": "r9", "est_cost_usd": 480000.0, "modules": CMODS}
    w["order"] = {"id": "lws", "kind": "confirm_when_safe", "max_risk_pct": 40, "max_debris_t": 15, "quiet_ticks": 80,
                  "min_price_usd": 90, "latest_tick": 8600, "max_auto_launches": 1, "max_auto_spend_usd": 560000,
                  "approved_by": "alice"}
    w["hist"].update(assembly_count=0, assembly_tick=4990, **json.loads(json.dumps(GREEN)))
    w["order"]["require_controller_marker"] = "QUEUED_DEPLOY_FIX"
    w["pf"]["money"] = {"pays_back_before_end": None}       # unresolved payback does not block this order
    w["cat"] = {"tick": 5000, "nodes": [{"id": "leo_return", "collision_risk_pct": 18.0, "orbital_debris_t": 3.0},
                                        {"id": "leo_freeflyer", "collision_risk_pct": 90.0, "orbital_debris_t": 80.0}],
                "recent_impacts": [{"id": "imp-04990-aa", "kind": "orbital_collision", "node_id": "leo_freeflyer", "tick": 4990},
                                   {"id": "imp-04800-bb", "kind": "orbital_collision", "node_id": "leo_return"}],
                "macro_economy": {"sectors": {"orbital_compute": {"clearing_price_usd": 182.1}}}}
    for k, v in kw.items():
        a, b = k.split("__")
        w[a][b] = v
    return w


def safe(w):
    return ld.decide_when_safe(w["cond"], w["status"], w["missions"], w["pf"], w["order"], w["hist"], w["cat"])


class WhenSafe(unittest.TestCase):
    def test_all_gates_green_confirms_without_a_proven_flight(self):
        d = safe(safe_world())      # impact at another node and an old impact at ours do not block
        self.assertEqual(d["action"], "confirm", d["reasons"])
        self.assertEqual(d["by"], "launch-director (order lws, approved by alice; node leo_return risk 18.0% debris 3.0 t; "
                                  "price $182.1; preflight pf-1 GO)")

    def test_confirms_when_the_controller_names_the_launch_but_has_no_mission_yet(self):
        # the live controller creates the mission only AFTER the confirm: before it, only conditions.ready names it
        w = safe_world()
        w["missions"] = [m for m in w["missions"] if m.get("id") != "r9"]
        w["status"]["missions"] = w["missions"]
        w["hist"]["config_destination"] = "leo_return"
        d = safe(w)
        self.assertEqual(d["action"], "confirm", d["reasons"])
        self.assertEqual(d["mission"], "r9")
        self.assertEqual(d["gates"]["node"], "leo_return")

    def test_nothing_ready_holds(self):
        w = safe_world()
        w["cond"]["ready"] = None
        self.assertIn("no launch is waiting for confirmation", safe(w)["reasons"])

    def test_node_gate_holds_with_numbers(self):
        w = safe_world()
        w["cat"]["nodes"][0].update(collision_risk_pct=100.0, orbital_debris_t=107.0)
        w["cat"]["recent_impacts"] += [{"id": f"imp-049{n}0-x", "kind": "orbital_collision", "node_id": "leo_return"} for n in range(3, 9)]
        d = safe(w)
        self.assertEqual(d["action"], "hold")
        self.assertIn("node gate: leo_return risk 100% > 40, debris 107 t > 15, 6 impacts in 80 ticks", d["reasons"])

    def test_each_node_limit_alone_holds(self):
        for patch in ({"orbital_debris_t": 15.5}, {"collision_risk_pct": 41.0}):
            w = safe_world()
            w["cat"]["nodes"][0].update(patch)
            self.assertEqual(safe(w)["action"], "hold", patch)
        w = safe_world()
        w["cat"]["recent_impacts"].append({"id": "imp-04950-cc", "kind": "debris_strike", "node_id": "leo_return"})
        self.assertTrue(any("1 impacts in 80 ticks" in r for r in safe(w)["reasons"]))

    def test_catalog_unreachable_or_unparsable_holds(self):
        for cat in (None, {}, {"nodes": "x"}):
            w = safe_world()
            w["cat"] = cat
            d = safe(w)
            self.assertEqual((d["action"], d["needs_preflight"]), ("hold", False))

    def test_price_clock_freeze_unapproved_limits_hold(self):
        w = safe_world()
        w["cat"]["macro_economy"]["sectors"]["orbital_compute"]["clearing_price_usd"] = 89.0
        self.assertTrue(any("price gate" in r for r in safe(w)["reasons"]))
        self.assertTrue(any("clock gate" in r for r in safe(safe_world(cond__tick=8601))["reasons"]))
        d = safe(safe_world(status__launch_freeze={"tick": 1, "why": "rud: RUD lifter DESTROYED"}))
        self.assertEqual((d["action"], d["unfreeze"]), ("hold", False))
        self.assertTrue(any("a person must diagnose it" in r for r in d["reasons"]))
        self.assertEqual(safe(safe_world(status__in_transit_count=1))["action"], "hold")
        d = safe(safe_world(order__approved_by=None))
        self.assertEqual((d["action"], d["would_confirm"]), ("hold", True))
        self.assertEqual(safe(safe_world(hist__confirms=[{"order": "lws", "tick": 4000, "est_cost_usd": 1.0}]))["action"], "hold")
        self.assertEqual(safe(safe_world(pf__verdict="NO-GO"))["action"], "hold")

    def test_non_rud_freeze_confirms_with_unfreeze(self):
        d = safe(safe_world(status__launch_freeze={"tick": 5400, "why": "subsystem_fault: bus coolant loop"}))
        self.assertEqual((d["action"], d["unfreeze"], d["would_confirm"]), ("confirm", True, True), d["reasons"])
        self.assertIn("will clear the launch freeze (subsystem_fault) before confirming", d["reasons"])
        self.assertFalse(safe(safe_world())["unfreeze"])

    def test_live_asset_gate(self):
        d = safe(safe_world(hist__assembly_count=1))
        self.assertEqual(d["action"], "hold")
        self.assertIn("we still have 1 live asset(s) in orbit: a second bus does not pay back (measured on our flights)", d["reasons"])
        self.assertEqual(safe(safe_world(hist__assembly_count=0))["action"], "confirm")
        self.assertTrue(any("unknown" in r for r in safe(safe_world(hist__assembly_count=None))["reasons"]))
        d = safe(safe_world(hist__assembly_tick=4949))
        self.assertEqual(d["action"], "hold")
        self.assertTrue(any("stale" in r for r in d["reasons"]))

    def test_relaunch_order_gets_the_same_gates(self):
        w = world()
        w["missions"][1]["data"]["destination"] = "leo_return"
        cat = safe_world()["cat"]
        cat["macro_economy"]["sectors"]["beamed_energy"] = {"clearing_price_usd": 220.0}
        ok = ld.decide(w["cond"], w["status"], w["missions"], w["pf"], w["order"], w["hist"], cat, gated=True)
        self.assertEqual(ok["action"], "confirm", ok["reasons"])
        cat["nodes"][0]["orbital_debris_t"] = 99.0
        self.assertEqual(ld.decide(w["cond"], w["status"], w["missions"], w["pf"], w["order"], w["hist"], cat, gated=True)["action"], "hold")
        self.assertEqual(ld.decide(w["cond"], w["status"], w["missions"], w["pf"], w["order"], w["hist"], None, gated=True)["action"], "hold")

    def test_unfreeze_runs_once_and_before_the_confirm_post(self):
        self.test_confirms_exactly_once_through_run_once(freeze={"tick": 5400, "why": "impact: debris strike on bus"})
        self.test_confirms_exactly_once_through_run_once(freeze={"tick": 5400, "why": "impact: x"}, unfreeze_ok=False)

    def test_confirms_exactly_once_through_run_once(self, freeze=None, unfreeze_ok=True):
        w, posts = safe_world(), []
        w["status"]["launch_freeze"] = freeze

        def unfreeze():
            posts.append(("UNFREEZE", None, None))
            if unfreeze_ok:
                w["status"]["launch_freeze"] = None
            return unfreeze_ok, "ok" if unfreeze_ok else "docker exec failed"

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, obj):
                b = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("content-length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if "catalog" in self.path:
                    posts.append(("GET catalog", self.headers.get("Authorization"), None))
                self._send(w["cat"] if "catalog" in self.path else w["cond"] if "conditions" in self.path else w["status"])

            def do_POST(self):
                posts.append((self.path, self.headers.get("Authorization"),
                              json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")))
                self._send({"columns": ["tick", "assembly_count"], "rows": [[w["cond"]["tick"], 0]]}
                           if self.path == "/api/sql" else {"ok": True})

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}"
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "standing_orders").mkdir()
            (tmp / "standing_orders/lws.json").write_text(json.dumps(w["order"]))
            old = (ld.HERE, ld.CONTROLLER, ld.AGENT_OPS, ld.CATALOG_URL, ld.site_sha_now, ld.config_destination)
            ld.HERE, ld.CONTROLLER, ld.AGENT_OPS, ld.CATALOG_URL = tmp, url, url, url + "/v1/catalog"
            ld.site_sha_now, ld.config_destination = (lambda: "s1"), (lambda: "leo_return")
            old_mc, ld.MC_URL = ld.MC_URL, url
            old_gg, ld.gather_gates = ld.gather_gates, lambda order, tick: json.loads(json.dumps(GREEN))
            ld._CAT.update(at=0.0, body=None)
            ld.os.environ["CONTROLLER_HTTP_TOKEN"] = "test-token"
            try:
                first = ld.run_once(preflight_runner=lambda tick: w["pf"], unfreeze_runner=unfreeze)
                if not unfreeze_ok:
                    self.assertEqual(first[0]["action"], "hold")
                    self.assertTrue(any("could not clear the launch freeze" in r for r in first[0]["reasons"]))
                    self.assertFalse([p for p in posts if p[0] == "/v1/launch/confirm"])
                    return
                second = ld.run_once(preflight_runner=lambda tick: w["pf"], unfreeze_runner=unfreeze)
            finally:
                ld.HERE, ld.CONTROLLER, ld.AGENT_OPS, ld.CATALOG_URL, ld.site_sha_now, ld.config_destination = old
                ld.MC_URL = old_mc
                ld.gather_gates = old_gg
                ld._CAT.update(at=0.0, body=None)
                del ld.os.environ["CONTROLLER_HTTP_TOKEN"]
                srv.shutdown()
        confirms = [p for p in posts if p[0] == "/v1/launch/confirm"]
        order = [p[0] for p in posts if p[0] in ("UNFREEZE", "/v1/launch/confirm")]
        self.assertEqual(order, ["UNFREEZE", "/v1/launch/confirm"] if freeze else ["/v1/launch/confirm"])
        self.assertEqual((first[0]["action"], second[0]["action"], len(confirms)), ("confirm", "hold", 1))
        self.assertEqual(confirms[0][1], "Bearer test-token")
        self.assertIn("node leo_return risk 18.0% debris 3.0 t; price $182.1; preflight pf-1 GO", confirms[0][2]["by"])
        self.assertTrue(all(p[1] is None for p in posts if p[0] == "GET catalog"))       # the token never goes to the catalog



def rank(ret, free, cfg_tick=5000):
    cat = {"nodes": [{"id": "leo_return", "collision_risk_pct": ret[0], "orbital_debris_t": ret[1]},
                     {"id": "leo_freeflyer", "collision_risk_pct": free[0], "orbital_debris_t": free[1]},
                     {"id": "geo_ring", "collision_risk_pct": 14.0, "orbital_debris_t": 0.7}],
           "recent_impacts": [{"id": "imp-04990-a", "kind": "orbital_collision", "node_id": "leo_return"}] if ret[0] > 40 else [],
           "macro_economy": {"sectors": {"orbital_compute": {"clearing_price_usd": 182.1}}}}
    return cat, ld.rank_nodes(cat, SCOUT_ORDER, cfg_tick)


SCOUT_ORDER = {"id": "lws", "kind": "confirm_when_safe", "max_risk_pct": 40, "max_debris_t": 3, "quiet_ticks": 80,
               "candidate_nodes": ["leo_return", "leo_freeflyer"], "info_nodes": ["geo_ring", "meo_ring"], "stable_passes": 3,
               "min_switch_gap_ticks": 150, "max_switches": 4, "approved_by": "alice"}
BAD, GOOD = (100.0, 36.0), (12.0, 1.0)


def switch(ranking, streak=3, cond=None, status=None, missions=(), order=None, **hist):
    h = dict({"scout_streaks": {"leo_freeflyer": streak}, "scout_switches": [], "stop_file": False}, **hist)
    return ld.decide_switch(ranking, "leo_return", cond or {"tick": 5000, "go": None}, status or {"in_transit_count": 0},
                            list(missions), order or SCOUT_ORDER, h)


class Scout(unittest.TestCase):
    def test_three_stable_passes_switch_exactly_once_two_do_not(self):
        streaks, picks = {}, []
        for _ in range(3):
            _, r = rank(BAD, GOOD)
            streaks = ld.update_streaks(streaks, r)
            picks.append(switch(r, streak=streaks["leo_freeflyer"])["switch_to"])
        self.assertEqual(picks, [None, None, "leo_freeflyer"])
        after = switch(rank(BAD, GOOD)[1], scout_switches=[{"tick": 4990, "from": "leo_return", "to": "leo_freeflyer"}])
        self.assertIsNone(after["switch_to"])          # min gap: no second switch right away

    def test_no_switch_cases(self):
        _, both_bad = rank(BAD, BAD)
        self.assertIsNone(switch(both_bad)["switch_to"])
        _, cfg_ok = rank(GOOD, (1.0, 0.1))
        d = switch(cfg_ok)
        self.assertIsNone(d["switch_to"])
        self.assertIn("configured destination leo_return passes the node gate: no switch", d["reasons"])
        _, r = rank(BAD, GOOD)
        self.assertIsNone(switch(r, cond={"tick": 5000, "go": {"by": "x"}})["switch_to"])
        self.assertIsNone(switch(r, status={"in_transit_count": 1})["switch_to"])
        self.assertIsNone(switch(r, missions=[mission("r9", "IN_FLIGHT")])["switch_to"])
        self.assertEqual(switch(r, missions=[mission("r9", "DONE"), mission("r8", "FAILED")])["switch_to"], "leo_freeflyer")
        self.assertIsNone(switch(r, scout_switches=[{"tick": 100}] * 4)["switch_to"])
        self.assertIsNone(switch(r, order=dict(SCOUT_ORDER, approved_by=None))["switch_to"])
        self.assertIsNone(switch(r, stop_file=True)["switch_to"])
        self.assertIsNone(ld.decide_switch(r, "geo_ring", {"tick": 5000}, {}, [], SCOUT_ORDER, {"scout_streaks": {"leo_freeflyer": 9}})["switch_to"])

    def test_note_text(self):
        _, r = rank(BAD, (100.0, 28.0))
        self.assertEqual(ld.scout_note(r, "leo_return", 5000),
                         "launch-site-scout tick 5000: leo_return risk 100% debris 36 t, 1 impacts: FAIL | leo_freeflyer risk 100% "
                         "debris 28 t, 0 impacts: FAIL | clean but out of reach for this rocket: geo_ring risk 14% debris 0.7 t | "
                         "pad earth_tanegashima (fixed) | destination leo_return")

    TOML = ('api_url = "x"\n[launch]\nblueprint_id = "bp"\ndestination_node = "leo_return"   # note\n'
            'ascent_script = "flight_sw/ascent_v2.py"\nrequire_confirm = true\n\n[payload]\ndestination_node = "keep"\n')

    def _switch(self, toml, restart):
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "config").mkdir()
            (tmp / "config/match.toml").write_text(toml)
            old = (ld.TEAM, ld.HERE)
            ld.TEAM, ld.HERE = tmp, tmp
            try:
                ok, msg = ld.apply_switch("leo_freeflyer", 5000, SCOUT_ORDER, restart=restart)
            finally:
                ld.TEAM, ld.HERE = old
            return ok, msg, (tmp / "config/match.toml").read_text(), (tmp / "backups/match.toml.5000").exists()

    def test_apply_switch_edits_only_the_launch_destination(self):
        calls = []
        ok, msg, text, backup = self._switch(self.TOML, lambda: (calls.append(1) or True, "healthy"))
        self.assertTrue(ok and backup, msg)
        self.assertEqual(text, self.TOML.replace('destination_node = "leo_return"', 'destination_node = "leo_freeflyer"'))
        self.assertEqual(len(calls), 1)

    def test_apply_switch_restores_on_bad_config_or_failed_restart(self):
        calls = []
        for toml in (self.TOML.replace("require_confirm = true", "require_confirm = false"),
                     self.TOML.replace("ascent_v2", "ascent_v1")):
            ok, msg, text, _ = self._switch(toml, lambda: (calls.append(1) or True, "x"))
            self.assertFalse(ok)
            self.assertEqual((text, calls), (toml, []))                 # restored, controller never restarted
        ups = []
        old_up = ld.apply_switch.__defaults__
        ld.apply_switch.__defaults__ = (old_up[0], lambda: (ups.append(1) or True, "healthy"))
        try:
            ok, msg, text, _ = self._switch(self.TOML, lambda: (False, "compose exit 1"))
        finally:
            ld.apply_switch.__defaults__ = old_up
        self.assertEqual(len(ups), 1)                       # exactly one bring-up after the restore
        self.assertIn("bring-up on the old config ok", msg)
        self.assertFalse(ok)
        self.assertEqual(text, self.TOML)
        self.assertIn("restored from backup", msg)
        self.assertFalse(ld.apply_switch("geo_ring", 1, SCOUT_ORDER, restart=lambda: (True, ""))[0])       # never outside the list

    def test_failed_switch_holds_and_does_not_confirm(self):
        w = safe_world()
        w["order"].update(candidate_nodes=["leo_return", "leo_freeflyer"], stable_passes=1)
        cat, _ = rank(BAD, GOOD)
        state, notes = {}, []
        old_note, ld.note = ld.note, lambda to, text, sender="launch-director": notes.append((sender, to, text))
        try:
            d = ld.run_scout(w["order"], state, dict(w["hist"], config_destination="leo_return"), w["cond"], w["status"], [],
                             cat, lambda node, tick, order: (False, "controller restart failed: x (match.toml restored from backup)"))
        finally:
            ld.note = old_note
        self.assertEqual((d["action"], d["switched_to"]), ("hold", None))
        self.assertIn("failed", d["reasons"][0])
        self.assertEqual(state["scout"]["switches"], [])
        self.assertEqual([n[:2] for n in notes], [("launch-site-scout", "all")])


class Watchdog(unittest.TestCase):
    def _run(self, approved, stop=False):
        ups, notes, clock = [], [], [1000.0]
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "standing_orders").mkdir()
            (tmp / "standing_orders/lws.json").write_text(json.dumps({"id": "launch-when-safe-1", "kind": "confirm_when_safe",
                                                                      "approved_by": approved}))
            if stop:
                (tmp / "STOP").write_text("")
            old = (ld.HERE, ld.note)
            ld.HERE, ld.note = tmp, lambda to, text, sender="x": notes.append((sender, text))
            try:
                for _ in range(4):                       # four failed passes, 20 s apart
                    ld.watchdog_pass(health=lambda: False, bring_up=lambda: (ups.append(1) or True, "healthy"), now=lambda: clock[0])
                    clock[0] += 20
                four = len(ups)
                clock[0] += 600
                ld.watchdog_pass(health=lambda: False, bring_up=lambda: (ups.append(1) or True, "healthy"), now=lambda: clock[0])
                ld.watchdog_pass(health=lambda: True, bring_up=lambda: (ups.append(1) or True, "healthy"), now=lambda: clock[0])
            finally:
                ld.HERE, ld.note = old
        return four, len(ups), notes

    def test_three_failures_bring_up_once_then_rate_limited(self):
        four, total, notes = self._run("alice")
        self.assertEqual((four, total), (1, 2))          # one within the first 10 minutes, one more after them
        self.assertTrue(notes[0][1].startswith("launch-site-scout: controller was down, bring-up attempted (result ok"))

    def test_unarmed_or_stop_never_brings_up(self):
        self.assertEqual(self._run(None)[1], 0)
        self.assertEqual(self._run("alice", stop=True)[1], 0)


def vit(tick, health, temp=294.0, fault=0):
    return {"tick": tick, "health": health, "bus_temp_k": temp, "has_fault": fault}


def pul(tick, rev, count=1):
    return {"tick": tick, "rev": rev, "assembly_count": count}


EARNING = [pul(6000, 5000.0), pul(5960, 1000.0)]


class Guardian(unittest.TestCase):
    def g(self, vitals, pulses=EARNING, tick=6000, state=None, stop=False, asm="asm-1"):
        return ld.guardian_decide(asm, vitals, pulses, tick, state, stop)

    def test_backstop_repair_needs_two_low_passes(self):
        d1 = self.g([vit(6000, 0.75)])
        self.assertEqual(d1["action"], "watch")
        d2 = self.g([vit(6001, 0.74)], tick=6001, state=d1["state"])
        self.assertEqual(d2["action"], "repair")
        self.assertEqual(self.g([vit(6001, 0.95)], state=d1["state"])["state"]["low_passes"], 0)     # recovered: counter resets

    def test_repair_rate_limit_30_ticks(self):
        st = {"low_passes": 5, "last_repair_tick": 5990}
        self.assertEqual(self.g([vit(6000, 0.7)], state=st)["action"], "watch")
        self.assertEqual(self.g([vit(6020, 0.7)], [pul(6020, 9000.0), pul(5980, 1.0)], tick=6020, state=st)["action"], "repair")

    def test_stop_reports_but_sends_nothing(self):
        d = self.g([vit(6000, 0.7)], state={"low_passes": 1}, stop=True)
        self.assertEqual(d["action"], "watch")
        self.assertTrue(any("STOP is set" in r for r in d["reasons"]))

    def test_alarms_and_their_rate_limit(self):
        d = self.g([vit(6000, 0.55, temp=330.0, fault=1), vit(5995, 0.6, fault=1), vit(5988, 0.7, fault=1), vit(5980, 0.9)],
                   [pul(6000, 5000.0), pul(5985, 5000.0), pul(5970, 5000.0)])
        text = " | ".join(d["alarms"])
        for word in ("temperature 330 K > 325", "health 0.55 < 0.60", "fault flag held for 12 ticks", "revenue flat for 30 ticks"):
            self.assertIn(word, text)
        again = self.g([vit(6050, 0.55, temp=330.0)], tick=6050, state=d["state"])
        self.assertEqual(again["alarms"], [])                                    # same conditions within 100 ticks: silent
        self.assertTrue(self.g([vit(6100, 0.55, temp=330.0)], [pul(6100, 9.0)], tick=6100, state=d["state"])["alarms"])
        self.assertEqual(self.g([vit(6000, 0.98, fault=1), vit(5995, 0.98, fault=1)])["alarms"], [])     # short fault, earning

    def test_bus_gone(self):
        for vitals, pulses in (([], EARNING), ([vit(5900, 0.9)], EARNING), ([vit(6000, 0.9)], [pul(6000, 1.0, count=0)])):
            d = self.g(vitals, pulses)
            self.assertEqual(d["action"], "watch")
            self.assertTrue(d["alarms"] and "gone or silent" in d["alarms"][0])
        self.assertEqual(self.g([], asm=None)["alarms"], [])


DEPLOY = {"tick": 6886, "ok": 1, "summary": "deployed kit kit-1 as 'repair-bus-relaunch-13' (asm-64713) at leo_freeflyer"}
BOUND = {"tick": 6887, "ok": 1, "summary": "bound Edge Site Autonomy edge-9 (site_fdir_v4) to asm-64713"}
FAIL = {"tick": 6990, "ok": 0, "summary": "off-Earth robotic repair at 'leo_freeflyer' requires 1.30t structural_parts (have 40.10t) + 0.28t avionics (have 0.07t)"}
BUS = {"assembly_id": "asm-64713", "label": "repair-bus-relaunch-13", "node_id": "leo_freeflyer", "tick": 7000, "health": 0.96,
       "bus_temp_k": 300.0, "has_fault": 0}
STAGE = {"assembly_id": "asm-64700", "label": "relaunch-13-lifter", "node_id": "leo_freeflyer", "tick": 7000, "health": 0.9,
         "bus_temp_k": 280.0, "has_fault": 0}
CFG = {"site_source": "def step_site(telem, mem):\n    return {}\n", "site_name": "site_fdir_v4", "duty": 1.0}
ASK = [{"node_id": "leo_freeflyer", "commodity": "avionics", "best_ask": 12000.0, "ask_qty": 5.0}]


def acts(crafts, receipts, book=(), tick=6895, g=None):
    return ld.guardian_actions(list(crafts), list(receipts), list(book), tick, g, CFG)


class GuardianV2(unittest.TestCase):
    def test_bind_watchdog_once_retry_once_never_for_bound(self):
        a = acts([BUS], [DEPLOY])
        self.assertEqual([p["key"] for p in a["plans"]], [("bind", "asm-64713")])
        kinds = [x["kind"] for x in a["plans"][0]["plan"]["steps"][0]["actions"]]
        self.assertEqual(kinds, ["upload_site_autonomy", "bind_site_autonomy", "set_policy"])
        self.assertEqual(a["plans"][0]["plan"]["approval"]["approved_by"], ld.GUARDIAN_BY)
        g = a["state"]
        ld.guardian_commit(g, a["plans"][0], 6895)
        self.assertEqual(acts([BUS], [DEPLOY], tick=6898, g=g)["plans"], [])                 # fired once
        retry = acts([BUS], [DEPLOY], tick=6901, g=g)
        self.assertEqual(len(retry["plans"]), 1)                                             # one retry after 6 ticks
        ld.guardian_commit(g, retry["plans"][0], 6901)
        self.assertEqual(acts([BUS], [DEPLOY], tick=6950, g=g)["plans"], [])
        self.assertEqual(acts([BUS], [BOUND, DEPLOY])["plans"], [])                          # bound: never
        self.assertEqual(acts([BUS], [DEPLOY], tick=6889)["plans"], [])                      # within 4 ticks: wait

    def test_spent_stage_is_scrapped_once(self):
        a = acts([BUS, STAGE], [BOUND, DEPLOY])
        self.assertEqual([p["key"] for p in a["plans"]], [("scrap", "asm-64700")])
        self.assertEqual(a["plans"][0]["plan"]["steps"][0]["actions"], [{"kind": "scrap_assembly", "assembly_id": "asm-64700"}])
        g = a["state"]
        ld.guardian_commit(g, a["plans"][0], 6895)
        self.assertEqual(acts([BUS, STAGE], [BOUND, DEPLOY], g=g)["plans"], [])
        self.assertEqual(acts([BUS, STAGE], [BOUND, DEPLOY], tick=6890)["plans"], [])        # under 6 ticks: wait

    def test_dying_craft_with_failed_repair_is_scrapped(self):
        dying = dict(BUS, health=0.07)
        a = acts([dying], [FAIL, BOUND, DEPLOY], book=[], tick=7000)
        self.assertIn(("scrap", "asm-64713"), [p["key"] for p in a["plans"]])
        ok_repair = {"tick": 6995, "ok": 1, "summary": "robotic repair restored asm-64713 to 100%"}
        self.assertEqual(acts([dying], [ok_repair, BOUND, DEPLOY], tick=7000)["plans"], [])
        self.assertEqual(acts([dict(BUS, health=0.5)], [FAIL, BOUND, DEPLOY], book=ASK, tick=7000)["plans"][0]["key"][0], "buy")

    def test_repair_stock_buy_limits_and_no_seller_note(self):
        a = acts([BUS], [FAIL, BOUND, DEPLOY], book=ASK, tick=7000)
        order = a["plans"][0]["plan"]["steps"][0]["actions"][0]
        self.assertEqual((order["commodity"], order["side"], order["limit_price"], order["quantity"]), ("avionics", "buy", 12600.0, 0.83))
        self.assertLessEqual(a["plans"][0]["usd"], 40000)
        none = acts([BUS], [FAIL, BOUND, DEPLOY], book=[], tick=7000)
        self.assertEqual(none["plans"], [])
        self.assertIn("cannot be repaired: needs 0.28 t avionics, has 0.07 t, none for sale there", none["notes"][0])
        spent = acts([BUS], [FAIL, BOUND, DEPLOY], book=ASK, tick=7000, g={"buys": [{"tick": 6800, "usd": 99000.0}]})
        self.assertLessEqual(sum(p["usd"] for p in spent["plans"]), 1000.0)
        again = acts([BUS], [FAIL, BOUND, DEPLOY], book=ASK, tick=7001, g={"handled_fails": [[6990, "leo_freeflyer"]]})
        self.assertEqual(again["plans"], [])

    def test_nothing_is_sent_under_stop_and_live_craft_come_from_vitals(self):
        posts, notes = [], []
        world = {"crafts": [BUS, STAGE], "receipts": [FAIL, DEPLOY], "book": ASK}
        old_note, ld.note = ld.note, lambda to, text, sender="x": notes.append(text)
        try:
            status = {"tick": 7000, "missions": [{"id": "r13", "state": "DONE", "data": {"payload_asm": "qcmd-64712"}}]}
            post = lambda plan: (posts.append(plan) or (202, {"ok": True}))                  # noqa: E731
            rows = lambda sql, limit: []                                                      # noqa: E731
            d = ld.run_guardian({}, status, True, rows=rows, post=post, world=world, cfg=CFG)
            self.assertEqual(posts, [])
            self.assertEqual(sum("WOULD (STOP is set, nothing sent)" in r for r in d["reasons"]), 3)     # bind, scrap stage, buy
            self.assertIn("asm-64713 repair-bus-relaunch-13 at leo_freeflyer", d["reasons"][0])
            self.assertEqual(d["live_payload_nodes"], ["leo_freeflyer"])
            state = {}
            d = ld.run_guardian(state, status, False, rows=rows, post=post, world=world, cfg=CFG)
            ld.run_guardian(state, status, False, rows=rows, post=post, world=world, cfg=CFG)             # second pass: nothing new
        finally:
            ld.note = old_note
        self.assertEqual(sorted(p["steps"][0]["actions"][0]["kind"] for p in posts),
                         ["post_market_order", "scrap_assembly", "upload_site_autonomy"])


class LaunchGates(unittest.TestCase):
    def reasons(self, **hist):
        w = safe_world()
        w["hist"].update(hist)
        return w, safe(w)

    def test_finance_gate(self):
        self.assertEqual(self.reasons()[1]["action"], "confirm")
        fin = GREEN["finance"]
        for verdict, word in ((None, "no finance verdict"), (dict(fin, launch=dict(fin["launch"], go=False, reason="cash")), "no-go: cash"),
                              (dict(fin, tick=4500), "stale"), (dict(fin, launch=dict(fin["launch"], until_tick=4999)), "expired"),
                              (dict(fin, launch=dict(fin["launch"], destination="leo_freeflyer")), "the config would fly"),
                              (dict(fin, launch=dict(fin["launch"], payload="other")), "the config would fly")):
            _, d = self.reasons(finance=verdict)
            self.assertEqual(d["action"], "hold")
            self.assertTrue(any(r.startswith("finance gate") and word in r for r in d["reasons"]), (word, d["reasons"]))

    def test_supply_colocation_controller_gates(self):
        _, d = self.reasons(book=[])
        self.assertTrue(any(r.startswith("repair supply gate") for r in d["reasons"]))
        self.assertEqual(self.reasons(book=[], cargo_avionics=True)[1]["action"], "confirm")
        _, d = self.reasons(live_payload_nodes=["leo_return"])
        self.assertTrue(any(r.startswith("one craft per orbit") for r in d["reasons"]))
        w = safe_world()
        w["hist"]["live_payload_nodes"] = ["leo_return"]
        w["order"]["allow_colocation"] = True
        self.assertEqual(safe(w)["action"], "confirm")
        _, d = self.reasons(controller_ok=False)
        self.assertTrue(any(r.startswith("controller gate") for r in d["reasons"]))
        w = safe_world()
        del w["order"]["require_controller_marker"]
        self.assertTrue(any("require_controller_marker is not set" in r for r in safe(w)["reasons"]))

    def test_scout_never_picks_an_orbit_with_our_live_payload(self):
        _, r = rank(BAD, GOOD)
        self.assertIsNone(switch(r, live_payload_nodes=["leo_freeflyer"])["switch_to"])
        self.assertEqual(switch(r, live_payload_nodes=["leo_return"])["switch_to"], "leo_freeflyer")
