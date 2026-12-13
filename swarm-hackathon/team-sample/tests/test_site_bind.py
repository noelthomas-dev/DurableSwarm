"""The site program must reach every bus (relaunch-11 on 2026-12-12: the controller skipped upload_site_autonomy because
an earlier flight had uploaded the same source, the server answered "unknown site autonomy program 'site-4fce2860'"
three times 20 ticks apart, and the bus died with no program at 560 K).

Every site step uploads the program under a name unique to the mission and attempt, binds that name, and a failed
site step is retried after 2 ticks, up to 6 attempts.
"""
from controller.daemon import FIRST
from controller.missions import start_launch_mission
from tests.test_controller import spin
from tests.test_payload_rfp import MODS, PayloadApi, _payload_daemon


class TickApi(PayloadApi):
    """Records the tick at which each batch key was first sent."""

    def __init__(self):
        super().__init__()
        self.cash = 10_000_000.0
        self.sent_tick = {}

    def actions(self, key, actions):
        self.sent_tick.setdefault(key, self.tick)
        return super().actions(key, actions)


def _site_batches(api, mission):
    return [(k, acts) for k, acts in api.keys.items() if f"{mission}:site:" in k]


def _done(d, mid):
    return d.wf.get(mid).state in ("DONE", "FAILED")


def test_second_payload_flight_uploads_again_and_binds_the_name_it_uploaded(tmp_path):
    d, api = _payload_daemon(tmp_path, TickApi())
    spin(d, api, 80, until=lambda: _done(d, FIRST))
    assert d.wf.get(FIRST).state == "DONE", d.wf.history(FIRST)[-3:]
    start_launch_mission(d.ctx, "relaunch-1", build=True, payload_modules=MODS)
    spin(d, api, 120, until=lambda: _done(d, "relaunch-1"))
    assert d.wf.get("relaunch-1").state == "DONE", d.wf.history("relaunch-1")[-3:]
    names = []
    for mid in (FIRST, "relaunch-1"):
        batches = _site_batches(api, mid)
        assert len(batches) == 1, batches
        acts = batches[0][1]
        assert [a["kind"] for a in acts] == ["upload_site_autonomy", "bind_site_autonomy", "set_policy"]
        assert acts[1]["program_id"] == acts[0]["name"] and acts[0]["source"]
        names.append(acts[0]["name"])
    assert names[0] != names[1] and mid in names[1] and FIRST in names[0], names


def test_rejected_bind_is_retried_within_two_ticks_with_a_fresh_upload(tmp_path):
    api = TickApi()
    api.fail_kinds = {"bind_site_autonomy": 3}         # "unknown site autonomy program" three times, then accepted
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 120, until=lambda: _done(d, FIRST))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE" and "deploy_failed" not in snap.data, d.wf.history(FIRST)[-3:]
    batches = _site_batches(api, FIRST)
    assert len(batches) == 4, [k for k, _ in batches]
    ticks = [api.sent_tick[k] for k, _ in batches]
    assert all(b - a <= 5 for a, b in zip(ticks, ticks[1:])), ticks      # 2 controller ticks + fake-server ticks; was 20
    uploaded = [acts[0]["name"] for _, acts in batches]
    assert len(set(uploaded)) == 4, uploaded            # a retry never depends on an earlier upload
    assert all(acts[1]["program_id"] == acts[0]["name"] for _, acts in batches)


def test_site_step_gives_up_only_after_six_attempts(tmp_path):
    api = TickApi()
    api.fail_kinds = {"bind_site_autonomy": 99}
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 200, until=lambda: _done(d, FIRST))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE" and snap.data.get("deploy_failed"), d.wf.history(FIRST)[-3:]
    assert len(_site_batches(api, FIRST)) == 6
