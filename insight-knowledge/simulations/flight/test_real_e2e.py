"""E2E controller test against the REAL catalog (Tanegashima). Run: cd team-sample && uv run pytest <this file>"""
import copy, json, sys
from pathlib import Path
import pytest
ROOT = Path.home() / "swarm-hackathon" / "team-sample"
sys.path.insert(0, str(ROOT))
from controller.catalog_compat import normalize_catalog
from controller.daemon import FIRST
from controller.missions import mission_payload_t, choose_destination, LaunchMission
from tests.test_controller import FakeApi, make_daemon, spin

REAL = json.load(open("/tmp/claude-1000/-home-arelyx--t3-scratch-2026-12-12-save-the-key-add-to-f8984f11/af78c0a4-a431-4c6e-bf92-4251e742e306/scratchpad/real_catalog.json"))
CAT = normalize_catalog(REAL)
ONE = [{"kind": "compute_cluster", "count": 1}, {"kind": "solar_array", "count": 3}, {"kind": "radiator", "count": 1}]
TWO = [{"kind": "compute_cluster", "count": 2}, {"kind": "solar_array", "count": 3}, {"kind": "radiator", "count": 1}]


class RealApi(FakeApi):
    def __init__(self, weather=("scrub", "caution", "clear")):
        super().__init__()
        self.weather = list(weather)
        self.debt = 0.0
        self.cash = 4_000_000.0
        self.nb = 0

    def health(self):
        return {"tick": self.tick, "tick_ms": 2500, "world_id": "w1"}

    def whoami(self):
        return {"company_id": "co_real", "name": "x", "tick": self.tick, "cash_usd": self.cash,
                "net_economic_value": self.cash, "connected": True, "home_spaceport_id": "earth_tanegashima",
                "home_spaceport": {"id": "earth_tanegashima", "lat_deg": 30.4}}

    def catalog(self):
        return copy.deepcopy(CAT)

    def telemetry_compact(self):
        return {"assemblies": [], "blueprints": []}

    def actions(self, key, actions):
        for a in actions:
            if a["kind"] == "draw_credit":
                self.cash += a["amount"] * 0.98; self.debt += a["amount"]
            if a["kind"] == "build_assembly":
                self.nb += 1
        res = super().actions(key, actions)
        return res

    def pulse(self):
        self.tick += 1
        w = self.weather.pop(0) if len(self.weather) > 1 else self.weather[0]
        self._emit("telemetry_pulse", {"tick": self.tick, "cash": self.cash, "credit_debt": self.debt,
            "home_spaceport_id": "earth_tanegashima",
            "home_weather": {"spaceport_id": "earth_tanegashima", "wind_shear_ms": 12.0 if w == "clear" else 33.0,
                             "cloud_cover": 0.3, "lightning_risk": 0.04, "clearance": w, "next_clear_eta_ticks": 0},
            "in_transit_count": 0, "assemblies": []})


def _fix_ids(api):
    orig = api._emit
    def emit(kind, data):
        if kind == "action_receipt" and data.get("created_id") is None:
            data["created_id"] = {"register_blueprint": "bp-77", "deploy_kit": "asm-p1",
                                  "upload_site_autonomy": "edge-1", "build_assembly": f"asm-b{api.nb}"}.get(data.get("kind"))
        orig(kind, data)
    api._emit = emit


def daemon(tmp_path, mods, api=None, **cfgset):
    api = api or RealApi()
    _fix_ids(api)
    d, api = make_daemon(tmp_path, api)
    # real sweep settings, not the test-trimmed ones
    d.cfg.qualify.sweep_seeds = 6
    d.cfg.qualify.sweep_payloads = [0.0, 13.5]
    d.cfg.qualify.sweep_shears = [0.0, 15.0, 30.0]
    d.cfg.payload.enabled = True
    d.cfg.payload.modules = mods
    d.cfg.payload.draw_credit_usd = -1
    d.wf.set_data(FIRST, {"payload": True, "payload_modules": mods})
    return d, api


def test_bootstrap_and_destination(tmp_path):
    d, api = daemon(tmp_path, ONE)
    c = d.ctx
    assert c.view.home["id"] == "earth_tanegashima"
    dest, cor = choose_destination(c, c.view.home, "leo_return")
    print("COR", dest, cor)
    assert dest == "leo_return" and 45 <= cor["azimuth_deg"] <= 165 and cor["dv_plane_ms"] == 0
    dest2, cor2 = choose_destination(c, c.view.home, "auto")
    print("AUTO", dest2, cor2)
    assert dest2 == "leo_return"
    print("payload t", mission_payload_t(c, c.wf.get(FIRST).data))


@pytest.mark.parametrize("mods", [ONE, TWO], ids=["1cluster", "2cluster"])
def test_first_orbit_then_relaunch(tmp_path, mods):
    api = RealApi()
    d, api = daemon(tmp_path, mods, api)
    spin(d, api, 80, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    snap = d.wf.get(FIRST)
    print("STATE", snap.state, [h["to"] for h in d.wf.history(FIRST) if h["type"] == "advanced"])
    print("CASH", api.cash, "debt", api.debt, "mp", mission_payload_t(d.ctx, snap.data))
    assert snap.state == "DONE", (d.wf.history(FIRST)[-3:], d.store.timeline(15))
    launch = next(a for acts in api.keys.values() for a in acts if a["kind"] == "launch_transit")
    assert abs(launch["launch_azimuth_deg"] - 46.02) < 0.1 and launch["destination_node"] == "leo_return"
    kinds = [k for _, k, _ in api.executed]
    for k in ("register_blueprint", "deploy_kit", "bind_site_autonomy", "set_policy"):
        assert k in kinds
    # relaunch
    d.cfg.relaunch.enabled = True
    d.cfg.relaunch.every_ticks = 1
    d.cfg.relaunch.min_cash_usd = 0
    d.cfg.relaunch.mode = "afford"
    api.cash = 6_000_000.0
    d.ctx.view.cash = 6_000_000.0
    api.weather = ["clear"]
    for _ in range(120):
        spin(d, api, 1)
        d.policy.step()
        r = d.wf.get("relaunch-1")
        if r and r.state in ("DONE", "FAILED"):
            break
    r = d.wf.get("relaunch-1")
    print("RELAUNCH", r and r.state, r and [h["to"] for h in d.wf.history("relaunch-1") if h["type"] == "advanced"])
    assert r is not None, d.store.timeline(10)
    assert r.state == "DONE", (d.wf.history("relaunch-1")[-2:], d.store.timeline(10))


def test_weather_gate(tmp_path):
    api = RealApi(weather=["scrub"] * 6 + ["caution"] * 6 + ["clear"])
    d, api = daemon(tmp_path, ONE, api)
    launched_at = []
    for _ in range(60):
        spin(d, api, 1)
        if d.wf.get(FIRST).state in ("LAUNCHED", "ARRIVED", "RECOVERED", "DEPLOYING", "DONE"):
            launched_at.append(d.ctx.view.weather.get("clearance")); break
    assert launched_at == ["clear"], launched_at
    # clear label but a shear spike above the swept 30 m/s: must hold
    api2 = RealApi(weather=["clear"])
    orig = api2.pulse
    def p():
        orig()
        pk = d2.store.packets_after(0, 100000)[-1]
    d2, api2 = daemon(tmp_path / "b", ONE, api2) if (tmp_path / "b").mkdir() is None else None
    api2.pulse = lambda: (setattr(api2, "tick", api2.tick + 1), api2._emit("telemetry_pulse", {"tick": api2.tick, "cash": api2.cash, "credit_debt": 0.0, "home_weather": {"clearance": "clear", "wind_shear_ms": 12.0 if api2.tick < 102 else 40.0, "lightning_risk": 0.0}, "assemblies": []}))
    spin(d2, api2, 40)
    assert d2.wf.get(FIRST).state == "AWAITING_WEATHER"
