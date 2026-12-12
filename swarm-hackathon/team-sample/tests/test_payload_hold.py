"""A launch whose payload cannot be built must not fly empty (relaunch-8 on 2026-12-12: the server rejected the kit
three times, the controller dropped the payload, launched the $249k lifter empty, and lost it).

After max_step_retries on a payload step the mission HOLDS where it is: the fuelled lifter stays on the pad and no
further action is sent. A human retries the held step (POST /v1/clear/payload-<mission>) or ends the mission
(POST /v1/clear/abort-<mission>); both write a cleared:<id> key, which is what these tests set.
"""
from controller.daemon import FIRST
from tests.test_controller import FakeApi, make_daemon, spin
from tests.test_payload_rfp import PayloadApi, _payload_daemon


def _sent(api, kind):
    return [a for acts in api.keys.values() for a in acts if a["kind"] == kind]


def _held(d):
    return bool(d.wf.get(FIRST).data.get("payload_hold"))


def test_kit_build_rejected_three_times_holds_and_sends_no_launch(tmp_path):
    api = PayloadApi()
    api.cash = 10_000_000.0
    api.fail_kinds = {"build_assembly": 99}            # the first-orbit rocket exists: the only build is the kit
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 60, until=lambda: _held(d))
    snap = d.wf.get(FIRST)
    assert snap.state == "FUELED" and snap.data["payload_hold_step"] == "payload_kit", d.wf.history(FIRST)[-3:]
    assert len(_sent(api, "build_assembly")) == 3
    assert snap.data.get("payload") is True and "payload_dropped" not in snap.data
    batches = len(api.keys)
    spin(d, api, 40)                                   # the hold is stable: nothing more is ever sent
    assert len(api.keys) == batches and d.wf.get(FIRST).state == "FUELED"
    assert not _sent(api, "launch_transit") and not _sent(api, "bind_flight_software")
    assert any(r["kind"] == "hold" and "PAYLOAD HOLD" in r["msg"] and "HUMAN" in r["msg"] for r in d.store.timeline(200))


def test_released_hold_retries_once_and_then_flies_with_the_kit(tmp_path):
    api = PayloadApi()
    api.cash = 10_000_000.0
    api.fail_kinds = {"build_assembly": 3}             # the fourth attempt will succeed
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 60, until=lambda: _held(d))
    assert _held(d) and not _sent(api, "launch_transit")
    d.store.put(f"cleared:payload-{FIRST}", True)      # POST /v1/clear/payload-first-orbit
    spin(d, api, 80, until=lambda: d.wf.get(FIRST).state in ("DONE", "FAILED"))
    assert d.wf.get(FIRST).state == "DONE", d.wf.history(FIRST)[-3:]
    assert len(_sent(api, "build_assembly")) == 4
    launches = _sent(api, "launch_transit")
    assert len(launches) == 1 and launches[0].get("kits"), launches


def test_held_mission_can_be_ended_by_a_human_without_flying(tmp_path):
    api = PayloadApi()
    api.cash = 10_000_000.0
    api.fail_kinds = {"build_assembly": 99}
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 60, until=lambda: _held(d))
    d.store.put(f"cleared:abort-{FIRST}", True)        # POST /v1/clear/abort-first-orbit
    spin(d, api, 5)
    assert d.wf.get(FIRST).state == "FAILED" and not _sent(api, "launch_transit")


def test_abort_ends_a_mission_waiting_for_weather_without_sending_the_launch(tmp_path):
    api = FakeApi()
    api.weather = ["scrub"]                            # never clears: the mission parks in AWAITING_WEATHER
    d, api = make_daemon(tmp_path, api)
    spin(d, api, 40, until=lambda: d.wf.get(FIRST).state == "AWAITING_WEATHER")
    assert d.wf.get(FIRST).state == "AWAITING_WEATHER"
    d.store.put(f"cleared:abort-{FIRST}", True)
    api.weather = ["clear"]                            # even with clear weather the aborted mission sends nothing
    spin(d, api, 5)
    assert d.wf.get(FIRST).state == "FAILED" and not _sent(api, "launch_transit")
