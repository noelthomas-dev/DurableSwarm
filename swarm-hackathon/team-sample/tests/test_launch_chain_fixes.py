"""Launch-chain regressions found on the real server on 2026-12-12 (wayfinder research 14 and 18).

1. The real flight stand reports a good ascent as outcome "success"; the mock said "orbit_achieved".
2. The real stand answers a script it cannot compile with HTTP 400 compile_error ($0). That is a failed
   qualification: the same source would be rejected at upload_flight_software, after the lifter, fuel and kit
   were bought.
3. Every program the configured launch uploads must pass the strict (real-server) linter.
"""
from pathlib import Path

import pytest

from controller.api import ApiError
from controller.config import load
from controller.daemon import FIRST
from controller.qualify import hitl_once
from tests.test_controller import FakeApi, make_daemon, spin
from tools.lint_vm import lint_source, lint_vm_source

ROOT = Path(__file__).resolve().parent.parent
PURCHASES = {"build_assembly", "spot_trade", "refuel_assembly", "register_blueprint", "draw_credit",
             "upload_flight_software", "bind_flight_software", "launch_transit"}


class ClearApi(FakeApi):
    def __init__(self):
        super().__init__()
        self.weather = ["clear"]


def _sent_kinds(api) -> set:
    return {a["kind"] for acts in api.keys.values() for a in acts}


@pytest.mark.parametrize("outcome", ["success", "orbit_achieved"])
def test_stand_success_outcomes_qualify_and_the_mission_flies(tmp_path, outcome):
    class Good(ClearApi):
        def flight_stand(self, body):
            self.stand_calls += 1
            return {"outcome": outcome, "fee_charged_usd": 2000.0, "booster_recovered": True}

    d, api = make_daemon(tmp_path, Good())
    d.cfg.qualify.hitl_enabled = True
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d.wf.get(FIRST).state == "DONE", d.wf.history(FIRST)[-1]
    assert api.stand_calls == 1 and "launch_transit" in _sent_kinds(api)


def test_stand_flight_failure_still_grounds_the_mission(tmp_path):
    class Miss(ClearApi):
        def flight_stand(self, body):
            self.stand_calls += 1
            return {"outcome": "rud_max_q", "fee_charged_usd": 2000.0}

    d, api = make_daemon(tmp_path, Miss())
    d.cfg.qualify.hitl_enabled = True
    spin(d, api, 10, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d.wf.get(FIRST).state == "FAILED" and not (_sent_kinds(api) & PURCHASES)


@pytest.mark.parametrize("body", [
    {"error": "compile_error", "fee_charged_usd": 0.0, "field": "script", "line": 1,
     "message": "script compile error: line 1: unterminated string literal"},
    '{"error":"compile_error","message":"script compile error: line 46: unexpected token Comma in expression"}',
])
def test_stand_compile_error_fails_the_mission_before_any_purchase(tmp_path, body):
    class Rejects(ClearApi):
        def flight_stand(self, b):
            self.stand_calls += 1
            raise ApiError(400, body)

    d, api = make_daemon(tmp_path, Rejects())
    d.cfg.qualify.hitl_enabled = True
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d.wf.get(FIRST).state == "FAILED"
    assert api.stand_calls == 1, "a compile error is recorded and never re-sent for the same source"
    assert not (_sent_kinds(api) & PURCHASES), _sent_kinds(api)


def test_hitl_once_marks_compile_error_apart_from_other_400s(tmp_path):
    class Rejects(ClearApi):
        reply = {"error": "compile_error"}

        def flight_stand(self, b):
            raise ApiError(400, self.reply)

    d, api = make_daemon(tmp_path, Rejects())
    asc, boo = d.cfg.path(d.cfg.launch.ascent_script), d.cfg.path(d.cfg.launch.booster_script)
    assert hitl_once(d.ctx, asc, boo, "earth_cape_canaveral", 45.0, 0.0)["status"] == "compile_error"
    api.reply = {"error": "bad_request", "message": "unknown field"}
    other = hitl_once(d.ctx, asc, boo, "earth_cape_canaveral", 46.0, 0.0)      # another azimuth = another key
    assert other["status"] == "error" and other["ok"] is False


def _configured_programs():
    out = []
    for cfg_path in sorted((ROOT / "config").glob("*.toml")):
        cfg = load(str(cfg_path))
        out.append((cfg_path.name, cfg.launch.ascent_script, "step"))
        out.append((cfg_path.name, cfg.launch.booster_script, "step"))
        if cfg.payload.enabled:
            out.append((cfg_path.name, cfg.payload.site_script, "step_site"))
    return out


def test_the_linter_under_test_is_the_strict_one():
    assert lint_source('"""doc"""\ndef step(telem, mem):\n    return {}\n', "step"), "docstrings must be rejected"
    assert lint_source("def step(telem, mem):\n    a, b = 1, 2\n    return {}\n", "step"), "tuples must be rejected"


@pytest.mark.parametrize("cfg_name,script,entry", _configured_programs())
def test_every_program_a_config_uploads_passes_the_strict_linter(cfg_name, script, entry):
    assert lint_vm_source(ROOT / script, entry) == [], f"{cfg_name} would upload {script}"
