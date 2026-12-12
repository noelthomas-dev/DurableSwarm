"""Fleet-health gate: a relaunch may never outrun bus survival (plan2)."""
from controller.daemon import FIRST
from controller.policy import Policy
from tests.test_controller import make_daemon


def _fleet(tmp_path, temp=300.0, health=1.0):
    d, api = make_daemon(tmp_path)
    d.wf.set_data(FIRST, {"kind": "launch", "payload_asm": "asm-p1", "kit_label": "compute-bus-first-orbit"})
    v = d.ctx.view
    v.tick, v.cash, v.revenue_total = 1000, 5e6, 0.0
    v.assemblies = [{"assembly_id": "asm-p1", "health": health, "bus_temp_k": temp, "has_fault": False}]
    return d, Policy(d.ctx)


def test_gate_holds_until_bus_is_proven_then_opens(tmp_path):
    d, pol = _fleet(tmp_path)
    pol.fleet_watch()                                  # first sight: clock starts
    assert pol.fleet_gate()[0] is False                # 0/300 ticks
    d.ctx.view.tick += 299
    d.ctx.view.revenue_total = 299 * 3000.0
    assert pol.fleet_gate()[0] is False
    d.ctx.view.tick += 1
    d.ctx.view.revenue_total = 300 * 3000.0
    ok, why = pol.fleet_gate()
    assert ok, why
    assert d.store.get("policy:gate_passes") == 1 and d.store.get("policy:batch_launched") == 0


def test_gate_holds_on_low_revenue_and_warm_bus(tmp_path):
    d, pol = _fleet(tmp_path)
    pol.fleet_watch()
    d.ctx.view.tick += 400                             # survived, but earned nothing
    ok, why = pol.fleet_gate()
    assert not ok and "revenue" in why
    d.ctx.view.revenue_total = 400 * 3000.0
    d.ctx.view.assemblies[0]["bus_temp_k"] = 338.0     # under the halt line, over the gate line
    ok, why = pol.fleet_gate()
    assert not ok and "bus_temp_k" in why


def test_thermal_alarm_halts_and_sends_safe_mode(tmp_path):
    d, pol = _fleet(tmp_path)
    pol.fleet_watch()
    d.ctx.view.tick += 400
    d.ctx.view.revenue_total = 400 * 3000.0
    d.ctx.view.assemblies[0]["bus_temp_k"] = 351.0
    pol.fleet_watch()
    halt = d.store.get("policy:relaunch_halt")
    assert halt and halt["asm"] == "asm-p1"
    assert pol.fleet_gate()[0] is False
    d.ctx.view.assemblies[0]["bus_temp_k"] = 300.0     # cooling down does not un-halt: a human clears it
    assert pol.fleet_gate()[0] is False
    d.store.put(f"cleared:fleet-halt-{halt['tick']}", True)
    assert pol.fleet_gate()[0] is True


def test_lost_bus_and_health_slide_halt(tmp_path):
    d, pol = _fleet(tmp_path)
    pol.fleet_watch()
    d.ctx.view.tick += 2
    d.ctx.view.assemblies[0]["health"] = 0.90          # -0.05/tick
    pol.fleet_watch()
    assert "health falling" in d.store.get("policy:relaunch_halt")["why"]
    d2, pol2 = _fleet(tmp_path / "b")
    pol2.fleet_watch()
    d2.ctx.view.tick += 1
    d2.ctx.view.assemblies = [{"assembly_id": "other"}]
    pol2.fleet_watch()
    assert "missing" in d2.store.get("policy:relaunch_halt")["why"]
