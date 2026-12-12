"""Revenue payload on the first flight, payload-failure fallback, and the deterministic RFP bidder."""
import copy

from controller.daemon import FIRST
from controller.missions import module_list
from controller.policy import Policy
from tests.test_controller import CATALOG, FakeApi, make_daemon, spin

CAT = copy.deepcopy(CATALOG)
CAT["modules"] = [
    {"kind": "frame_orbital", "dry_mass_t": 2.5, "build_cost_usd": 220000},
    {"kind": "compute_cluster", "dry_mass_t": 6.0, "build_cost_usd": 3500000},
    {"kind": "solar_array", "dry_mass_t": 1.0, "build_cost_usd": 300000},
    {"kind": "radiator", "dry_mass_t": 1.5, "build_cost_usd": 160000},
]
CAT["economy"] = {"credit": {"base_ceiling_usd": 1_000_000, "post_orbit_ceiling_usd": 2_500_000}}
CAT["blueprints"][0]["build_cost_usd"] = 1_588_000
MODS = [{"kind": "compute_cluster", "count": 1}, {"kind": "solar_array", "count": 2}, {"kind": "radiator", "count": 1}]


class PayloadApi(FakeApi):
    def __init__(self):
        super().__init__()
        self.weather = ["clear"]
        self.rfp_list = []

    def catalog(self):
        return CAT

    def rfps(self):
        return {"tick": self.tick, "rfps": self.rfp_list}

    def actions(self, key, actions):
        res = super().actions(key, actions)
        # give created ids the kinds the payload path needs (FakeApi only knows a few)
        return res


def _ids(api):
    orig = api._emit

    def emit(kind, data):
        if kind == "action_receipt" and data.get("created_id") is None:
            data["created_id"] = {"register_blueprint": "bp-77", "deploy_kit": "asm-p1",
                                  "upload_site_autonomy": "edge-1"}.get(data.get("kind"))
        orig(kind, data)
    api._emit = emit


def _payload_daemon(tmp_path, api):
    _ids(api)
    d, api = make_daemon(tmp_path, api)
    d.cfg.payload.enabled = True
    d.cfg.payload.modules = MODS
    d.cfg.payload.draw_credit_usd = -1
    # the first-orbit mission was started at bootstrap without payload config: restart it with the payload
    d.wf.set_data(FIRST, {"payload": True, "payload_modules": MODS})
    return d, api


def test_module_list_flattens_counts():
    assert module_list(MODS) == ["compute_cluster", "solar_array", "solar_array", "radiator"]


def test_first_flight_carries_and_deploys_the_kit(tmp_path):
    api = PayloadApi()
    api.cash = 10_000_000.0
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 60, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE", d.wf.history(FIRST)
    states = [h["to"] for h in d.wf.history(FIRST) if h["type"] == "advanced"]
    assert "DEPLOYING" in states and states[-1] == "DONE"
    kinds = [k for _, k, _ in api.executed]
    for k in ("register_blueprint", "build_assembly", "deploy_kit", "upload_site_autonomy", "bind_site_autonomy",
              "set_policy"):
        assert k in kinds, kinds
    launch = next(a for key, acts in api.keys.items() for a in acts if a["kind"] == "launch_transit")
    assert launch["kits"], launch
    reg = next(a for acts in api.keys.values() for a in acts if a["kind"] == "register_blueprint")
    assert reg["modules"] == ["compute_cluster", "solar_array", "solar_array", "radiator"]
    # fuel is bought before the kit is built
    assert kinds.index("spot_trade") < kinds.index("register_blueprint")


def test_payload_failure_drops_kit_and_still_flies(tmp_path):
    api = PayloadApi()
    api.cash = 10_000_000.0
    api.fail_kinds = {"register_blueprint": 10}
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 80, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE", d.wf.history(FIRST)
    assert snap.data.get("payload") is False and "payload_dropped" in snap.data
    launch = next(a for acts in api.keys.values() for a in acts if a["kind"] == "launch_transit")
    assert "kits" not in launch


def _rfp(**kw):
    r = {"rfp_id": "rfp-1", "kind": "orbital_delivery", "title": "Deliver 3 t to leo_return", "node_id": "leo_return",
         "quantity": 3.0, "ceiling_usd": 2_400_000.0, "min_ask_usd": 840_000.0, "bond_pct": 10.0,
         "bid_deadline_tick": 0, "delivery_deadline_tick": 0, "status": "open", "bid_count": 0, "my_bid": None,
         "winner_company_id": None}
    r.update(kw)
    return r


def _flown(tmp_path, api):
    """A daemon whose first-orbit mission is done (no launch busy), reached_orbit flag cleared again."""
    d, api = make_daemon(tmp_path, api)
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d.wf.get(FIRST).state == "DONE"
    d.ctx.store.put("reached_orbit", False)
    return d, api


def test_rfp_bidder_waits_for_orbit_then_bids_late(tmp_path):
    api = PayloadApi()
    d, api = _flown(tmp_path, api)
    d.cfg.rfp.enabled = True
    pol = Policy(d.ctx)
    api.rfp_list = [_rfp(bid_deadline_tick=d.ctx.view.tick + 4, delivery_deadline_tick=d.ctx.view.tick + 300)]
    pol.step()
    assert not [k for k in api.keys if "rfp" in k], "must not bid before our own first orbit"
    d.ctx.store.put("reached_orbit", True)
    d.ctx.view.tick += 2
    pol.step()
    bids = [a for acts in api.keys.values() for a in acts if a["kind"] == "submit_rfp_bid"]
    assert len(bids) == 1 and bids[0]["ask_payout"] == round(2_400_000 * d.cfg.rfp.ask_frac_no_bids, -3) - d.cfg.rfp.ask_tie_undercut_usd


def test_rfp_bid_draws_credit_for_the_cash_bond(tmp_path):
    api = PayloadApi()
    d, api = _flown(tmp_path, api)
    d.cfg.rfp.enabled = True
    d.ctx.store.put("reached_orbit", True)
    d.ctx.view.cash = 100_000.0
    d.ctx.view.credit_debt = 0.0
    t = d.ctx.view.tick
    api.rfp_list = [_rfp(bid_deadline_tick=t + 3, delivery_deadline_tick=t + 300)]
    Policy(d.ctx)._rfps()
    batch = next(acts for k, acts in api.keys.items() if "rfp_bid" in k)
    assert [a["kind"] for a in batch] == ["draw_credit", "submit_rfp_bid"]
    bond = batch[1]["ask_payout"] * 0.10
    assert 100_000.0 + batch[0]["amount"] >= bond + d.cfg.payload.cash_reserve_usd


def test_rfp_bidder_skips_crowded_far_and_unreachable(tmp_path):
    api = PayloadApi()
    d, api = make_daemon(tmp_path, api)
    d.cfg.rfp.enabled = True
    d.ctx.store.put("reached_orbit", True)
    t = d.ctx.view.tick
    api.rfp_list = [
        _rfp(rfp_id="crowded", bid_count=3, bid_deadline_tick=t + 2, delivery_deadline_tick=t + 300),
        _rfp(rfp_id="early", bid_deadline_tick=t + 40, delivery_deadline_tick=t + 300),
        _rfp(rfp_id="heavy", quantity=30.0, bid_deadline_tick=t + 2, delivery_deadline_tick=t + 300),
        _rfp(rfp_id="rushed", bid_deadline_tick=t + 2, delivery_deadline_tick=t + 20),
        _rfp(rfp_id="moon", node_id="llo_depot", bid_deadline_tick=t + 2, delivery_deadline_tick=t + 300),
        _rfp(rfp_id="meo", node_id="meo_ring", bid_deadline_tick=t + 2, delivery_deadline_tick=t + 300),
    ]
    d.ctx.catalog["earth_orbital_shells"].append({"id": "meo_ring", "altitude_km": 20200.0, "semi_major_axis_km": 26578.0,
                                                   "inclination_deg": 55.0, "market_hub": True})
    Policy(d.ctx).step()
    assert not [a for acts in api.keys.values() for a in acts if a["kind"] == "submit_rfp_bid"]


def test_stand_error_still_flies_but_stand_failure_grounds(tmp_path):
    from controller.api import ApiError

    class Err(PayloadApi):
        def flight_stand(self, body):
            self.stand_calls += 1
            raise ApiError(400, {"error": "bad_request", "message": "unknown field"})

    api = Err()
    d, api = make_daemon(tmp_path / "err", api)
    d.cfg.qualify.hitl_enabled = True
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d.wf.get(FIRST).state == "DONE" and api.stand_calls == 1

    class Miss(PayloadApi):
        def flight_stand(self, body):
            self.stand_calls += 1
            return {"outcome": "rud_max_q", "fee_charged_usd": 2000.0}

    api2 = Miss()
    d2, api2 = make_daemon(tmp_path / "miss", api2)
    d2.cfg.qualify.hitl_enabled = True
    spin(d2, api2, 10, until=lambda: d2.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d2.wf.get(FIRST).state == "FAILED"


def test_rfp_bidder_yields_to_an_affordable_bus(tmp_path):
    api = PayloadApi()
    api.cash = 50_000_000.0
    d, api = _flown(tmp_path, api)
    d.cfg.rfp.enabled = True
    d.cfg.relaunch.enabled = True
    d.cfg.relaunch.mode = "afford"
    d.cfg.payload.enabled = True
    d.cfg.payload.modules = MODS
    d.ctx.store.put("reached_orbit", True)
    d.ctx.view.cash = 50_000_000.0
    pol = Policy(d.ctx)
    t = d.ctx.view.tick
    api.rfp_list = [_rfp(bid_deadline_tick=t + 3, delivery_deadline_tick=t + 300)]
    pol._rfps()
    assert not [a for acts in api.keys.values() for a in acts if a["kind"] == "submit_rfp_bid"], "bus first"
    d.cfg.rfp.bus_first_gate_ticks = 0          # gate off -> it bids
    pol._rfps()
    assert [a for acts in api.keys.values() for a in acts if a["kind"] == "submit_rfp_bid"]


def test_rfp_bidder_waits_while_a_launch_is_spending(tmp_path):
    api = PayloadApi()
    d, api = make_daemon(tmp_path, api)           # first-orbit is PLANNED: a launch is in progress
    d.cfg.rfp.enabled = True
    d.ctx.store.put("reached_orbit", True)
    t = d.ctx.view.tick
    api.rfp_list = [_rfp(bid_deadline_tick=t + 2, delivery_deadline_tick=t + 300)]
    Policy(d.ctx)._rfps()
    assert not [a for acts in api.keys.values() for a in acts if a["kind"] == "submit_rfp_bid"]


def test_catalog_without_blueprints_falls_back_to_quickstart_starter(tmp_path):
    class NoBp(PayloadApi):
        def catalog(self):
            c = copy.deepcopy(CAT)
            c.pop("blueprints")
            return c
    api = NoBp()
    d, api = make_daemon(tmp_path, api)
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d.wf.get(FIRST).state == "DONE", d.wf.history(FIRST)
    buys = {a["commodity"]: a["delta_tonnes"] for acts in api.keys.values() for a in acts if a["kind"] == "spot_trade"}
    assert buys == {"lox": 414.07, "lch4": 90.2, "lh2": 15.73}


def test_unsent_batch_is_resent_after_a_transport_error(tmp_path):
    class Flaky(PayloadApi):
        fails = 1
        def actions(self, key, actions):
            if self.fails and any(a["kind"] == "spot_trade" for a in actions):
                self.fails -= 1
                raise TimeoutError("read timeout")
            return super().actions(key, actions)
    api = Flaky()
    d, api = make_daemon(tmp_path, api)
    for _ in range(40):
        try:
            spin(d, api, 1)
        except TimeoutError:
            pass
        if d.wf.get(FIRST).state in ("DONE", "FAILED"):
            break
    assert d.wf.get(FIRST).state == "DONE"
    assert sum(1 for acts in api.keys.values() for a in acts if a["kind"] == "spot_trade") == 3


def test_idle_repay_only_when_no_bus_is_coming(tmp_path):
    api = PayloadApi()
    d, api = _flown(tmp_path, api)
    d.ctx.store.put("reached_orbit", True)
    d.ctx.view.cash = 3_000_000.0
    d.ctx.view.credit_debt = 900_000.0
    d.cfg.payload.cash_reserve_usd = 75_000.0
    pol = Policy(d.ctx)
    repays = lambda: [a for acts in api.keys.values() for a in acts if a["kind"] == "repay_credit"]  # noqa: E731
    # relaunch on and the next bus affordable now -> keep the credit
    d.cfg.relaunch.enabled, d.cfg.relaunch.mode, d.cfg.relaunch.max_missions = True, "afford", 6
    d.cfg.payload.enabled, d.cfg.payload.modules = True, MODS
    d.ctx.view.cash = 50_000_000.0
    pol._idle_repay()
    assert not repays(), "a bus is affordable now: do not repay"
    # relaunch cap reached -> no bus coming -> repay min(debt, cash - reserve)
    d.ctx.view.cash = 3_000_000.0
    d.ctx.store.put("policy:relaunch_count", 6)
    pol._idle_repay_tick = -10**9
    pol._idle_repay()
    assert repays() and repays()[0]["amount"] == 900_000.0


def test_payback_rule_credits_measured_appraisal_uplift(tmp_path):
    api = PayloadApi()
    d, api = _flown(tmp_path, api)
    d.ctx.store.put("match_end_tick", d.ctx.view.tick + 400)
    d.cfg.payload.enabled, d.cfg.payload.modules = True, MODS
    pol = Policy(d.ctx)
    t = d.ctx.view.tick
    pol._rev_hist = [(t - 100, 0.0), (t, 1500.0 * 100)]      # 1,500 $/tick from the one flight-1 bus
    d.wf.set_data(FIRST, {"payload_asm": "asm-p1"})
    bp = d.cfg.launch.blueprint_id
    assert not pol._bus_pays_back(bp), "1,500 $/tick x ~340 ticks < 1.1 x (fuel + 0.4 lifter)"
    d.cfg.relaunch.appraisal_uplift = 0.10                  # 10% of a ~$4.3M bus covers the launch
    assert pol._bus_pays_back(bp)


def test_commodity_delivery_carries_the_rfp_commodity_when_enabled(tmp_path):
    api = PayloadApi()
    d, api = make_daemon(tmp_path, api)
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    d.cfg.rfp.enabled = True
    d.cfg.rfp.kinds = ["orbital_delivery", "commodity_delivery"]
    d.ctx.store.put("reached_orbit", True)
    t = d.ctx.view.tick
    hubs = d.ctx.catalog.setdefault("spot_prices_by_hub", {})
    hubs[d.ctx.view.home_spaceport_id] = hubs["earth"] = {"lh2": {"ask": 5600.0}, "lox": {"ask": 240.0}}
    api.rfp_list = [_rfp(rfp_id="unbuyable", kind="commodity_delivery", commodity="zblan_fiber", quantity=2.0,
                         bid_deadline_tick=t + 2, delivery_deadline_tick=t + 300),
                    _rfp(rfp_id="lh2", kind="commodity_delivery", commodity="lh2", quantity=5.0,
                         bid_deadline_tick=t + 2, delivery_deadline_tick=t + 300)]
    Policy(d.ctx)._rfps()
    bids = [a for acts in api.keys.values() for a in acts if a["kind"] == "submit_rfp_bid"]
    assert [b["rfp_id"] for b in bids] == ["lh2"], bids
    # once won, the delivery flight carries 5 t of lh2 (not the default lox)
    api.rfp_list = [dict(api.rfp_list[1], status="awarded", winner_company_id=d.ctx.company_id, award_usd=2e6)]
    Policy(d.ctx)._rfps()
    mid = d.ctx.store.get("policy:rfp_mission:lh2")
    assert mid and d.wf.get(mid).data.get("cargo") == {"lh2": 5.0}, (mid, d.wf.get(mid).data if mid else None)


def test_failed_first_flight_is_retried_after_a_human_clear(tmp_path):
    class Flaky(PayloadApi):
        miss = True

        def flight_stand(self, body):
            self.stand_calls += 1
            if self.miss:
                return {"outcome": "rud_max_q", "fee_charged_usd": 2000.0}
            return {"status": "done", "outcome": "orbit_achieved", "ok": True, "booster_recovered": True,
                    "fee": 2000.0, "periapsis_m": 180000.0, "apoapsis_m": 240000.0}

    api = Flaky()
    d, api = make_daemon(tmp_path, api)
    d.cfg.qualify.hitl_enabled = True
    spin(d, api, 10, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d.wf.get(FIRST).state == "FAILED"
    pol = Policy(d.ctx)
    pol.step()
    assert d.wf.get("first-orbit-r1") is None, "no retry before a human clears the failure"
    d.ctx.store.put(f"cleared:{FIRST}", True)
    api.miss = False                                   # the fix is deployed: a new script version -> a new stand run
    fixed = tmp_path / "ascent_fixed.py"
    fixed.write_text(d.cfg.path(d.cfg.launch.ascent_script).read_text() + "\n# fix\n")
    d.cfg.launch.ascent_script = str(fixed)
    pol.step()
    r1 = d.wf.get("first-orbit-r1")
    assert r1 is not None and r1.data["build"] is False and r1.data["assembly_id"] == d.cfg.launch.assembly_id
    spin(d, api, 60, until=lambda: d.wf.get("first-orbit-r1").state in ("DONE", "FAILED"))
    assert d.wf.get("first-orbit-r1").state == "DONE", d.wf.history("first-orbit-r1")[-3:]


def test_rejected_bid_and_skipped_rfp_are_logged(tmp_path):
    api = PayloadApi()
    d, api = _flown(tmp_path, api)
    d.cfg.rfp.enabled = True
    d.ctx.store.put("reached_orbit", True)
    t = d.ctx.view.tick
    api.fail_kinds = {"submit_rfp_bid": 5}
    api.rfp_list = [_rfp(bid_deadline_tick=t + 3, delivery_deadline_tick=t + 300),
                    _rfp(rfp_id="thin", ceiling_usd=400_000.0, min_ask_usd=140_000.0, bid_deadline_tick=t + 3, delivery_deadline_tick=t + 300)]
    pol = Policy(d.ctx)
    pol._rfps()
    spin(d, api, 3)                                   # receipts arrive: the bid was rejected
    pol._rfps()
    msgs = [e["msg"] for e in d.ctx.store.timeline()]
    assert any("rfp bid rfp-1 REJECTED" in m for m in msgs), msgs[-6:]
    assert any(m.startswith("skip thin") and "margin" in m for m in msgs), msgs[-6:]


def test_lifter_cost_uses_the_recovered_booster_price(tmp_path):
    from controller.missions import lifter_cost, note_build_price
    api = PayloadApi()
    d, api = _flown(tmp_path, api)                    # flight 1 recovered its booster (starter blueprint)
    bp = d.cfg.launch.blueprint_id
    full = 1_588_000.0
    assert lifter_cost(d.ctx, bp) == full * 0.69       # in stock, price not seen yet -> conservative guess
    note_build_price(d.ctx, bp, "Built asm-0005 (Starter Lifter Mk-I) at earth_x for $889,706 (recovered booster -62% S1)")
    assert lifter_cost(d.ctx, bp) == 889_706.0
    note_build_price(d.ctx, bp, "Built asm-0009 (Starter Lifter Mk-I) at earth_x for $1,588,000")   # U7: no discount
    assert lifter_cost(d.ctx, bp) == full


def test_payback_scales_a_weak_flight1_bus_up_to_the_full_power_relaunch_bus(tmp_path):
    api = PayloadApi()
    d, api = _flown(tmp_path, api)
    mods = {m["kind"]: m for m in d.ctx.catalog["modules"]}
    mods["compute_cluster"]["power_draw_kw"] = 180.0
    mods["solar_array"]["power_gen_kw"] = 60.0
    d.ctx.store.put("match_end_tick", d.ctx.view.tick + 600)
    d.cfg.payload.enabled = True
    d.cfg.payload.modules = [{"kind": "compute_cluster", "count": 1}, {"kind": "solar_array", "count": 1}]
    d.cfg.payload.relaunch_modules = [{"kind": "compute_cluster", "count": 1}, {"kind": "solar_array", "count": 5}]
    d.wf.set_data(FIRST, {"payload_asm": "asm-p1", "payload_modules": d.cfg.payload.modules})
    pol = Policy(d.ctx)
    t = d.ctx.view.tick
    pol._rev_hist = [(t - 100, 0.0), (t, 450.0 * 100)]        # the 1-array bus earns 450 $/tick (22% duty)
    assert pol._bus_pays_back(d.cfg.launch.blueprint_id), "a 5-array bus earns ~2,000 $/tick, not 450"
    d.cfg.payload.relaunch_modules = d.cfg.payload.modules     # same weak bus again -> does not pay back
    assert not pol._bus_pays_back(d.cfg.launch.blueprint_id)
