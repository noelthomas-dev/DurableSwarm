"""Off a comms pass the real server answers deploy_kit / bind_site_autonomy / set_policy with
"QUEUED FOR PASS (qcmd-N)" and sends the real result as a second receipt a few ticks later (relaunch-13 on
2026-12-12: the controller took 'qcmd-64712' for the bus, bound the site program to it six times, the bus ran
unprogrammed to 374 K and the spent stage was never scrapped).
"""
from controller.daemon import FIRST
from tests.test_controller import FakeApi, spin
from tests.test_payload_rfp import PayloadApi, _payload_daemon

BUS = "asm-77"


class PassApi(PayloadApi):
    """Answers like the live server: queued acks plus delayed execution receipts, realistic summaries."""
    queue_deploy = True
    queue_site = False

    def __init__(self):
        super().__init__()
        self.cash = 10_000_000.0
        self.later = []            # (due_tick, receipt data)
        self.cur = []
        self.n = 0

    def actions(self, key, actions):
        fresh = key not in self.keys
        self.cur = list(actions) if fresh else []
        return super().actions(key, actions)

    def _emit(self, kind, data):
        if kind == "action_receipt" and self.cur and data.get("kind") == self.cur[0]["kind"]:
            a = self.cur.pop(0)
            k = a["kind"]
            if k == "deploy_kit" and self.queue_deploy:
                self.n += 1
                data.update(ok=True, created_id=f"qcmd-{self.n}", summary=f"QUEUED FOR PASS (qcmd-{self.n}): execute_tick=x")
                self.later.append((self.tick + 3, {"ok": True, "created_id": BUS, "summary":
                                                   f"deployed kit {a['kit_id']} as '{a['label']}' ({BUS}) at leo_freeflyer"}))
            elif k == "deploy_kit":
                data.update(created_id=BUS, summary=f"deployed kit {a['kit_id']} as '{a['label']}' ({BUS}) at leo_return")
            elif k in ("bind_site_autonomy", "set_policy") and data.get("ok"):
                done = (f"bound Edge Site Autonomy '{a.get('program_id')}' (edge-1) to {a['assembly_id']} (0-lag local "
                        f"control active)") if k == "bind_site_autonomy" else f"updated policy on {a['assembly_id']}"
                if a["assembly_id"] != BUS:
                    data.update(ok=False, created_id=None, summary=f"unknown assembly '{a['assembly_id']}'")
                elif self.queue_site:
                    self.n += 1
                    data.update(created_id=f"qcmd-{self.n}", summary=f"QUEUED FOR PASS (qcmd-{self.n}): execute_tick=x")
                    self.later.append((self.tick + 4, {"ok": True, "created_id": None, "summary": done}))
                else:
                    data.update(summary=done)
        FakeApi._emit(self, kind, data)

    def pulse(self):
        due = [x for x in self.later if x[0] <= self.tick]
        self.later = [x for x in self.later if x[0] > self.tick]
        for _, data in due:
            FakeApi._emit(self, "action_receipt", dict(data))   # no "kind": exactly what the live server sends
        super().pulse()


def _site_batches(api):
    return [acts for k, acts in api.keys.items() if f"{FIRST}:site:" in k]


def _kinds(api):
    return [a["kind"] for acts in api.keys.values() for a in acts]


def _done(d):
    return d.wf.get(FIRST).state in ("DONE", "FAILED")


def test_queued_deploy_binds_the_real_assembly_not_the_queue_id(tmp_path):
    d, api = _payload_daemon(tmp_path, PassApi())
    spin(d, api, 120, until=lambda: _done(d))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE" and "deploy_failed" not in snap.data, d.wf.history(FIRST)[-3:]
    assert snap.data["payload_asm"] == BUS and snap.data["deploy_ack_id"].startswith("qcmd-")
    batches = _site_batches(api)
    assert len(batches) == 1 and all(a["assembly_id"] == BUS for a in batches[0][1:]), batches


def test_immediate_deploy_and_bind_still_complete_in_one_site_batch(tmp_path):
    api = PassApi()
    api.queue_deploy = False
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 120, until=lambda: _done(d))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE" and snap.data["payload_asm"] == BUS and len(_site_batches(api)) == 1
    assert snap.data.get("stage_disposed") == "scrapped"


def test_queued_bind_is_not_bound_until_the_bound_receipt_arrives(tmp_path):
    api = PassApi()
    api.queue_site = True
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 120, until=lambda: bool(_site_batches(api)) and d.wf.get(FIRST).data.get("site_answer_tick"))
    snap = d.wf.get(FIRST)
    assert snap.state == "DEPLOYING" and not snap.data.get("site_bound"), "a queued answer is neither success nor failure"
    spin(d, api, 60, until=lambda: _done(d))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE" and snap.data.get("site_bound") and "deploy_failed" not in snap.data
    assert len(_site_batches(api)) == 1, "the queued batch was confirmed inside the wait: no second batch"


def test_unknown_assembly_re_resolves_the_bus_instead_of_repeating_the_target(tmp_path):
    d, api = _payload_daemon(tmp_path, PassApi())
    spin(d, api, 120, until=lambda: d.wf.get(FIRST).data.get("payload_asm"))
    d.wf.set_data(FIRST, {"payload_asm": "qcmd-1"})          # the state fix3 was in on relaunch-13
    spin(d, api, 120, until=lambda: _done(d))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE" and "deploy_failed" not in snap.data and snap.data["payload_asm"] == BUS
    targets = [acts[1]["assembly_id"] for acts in _site_batches(api)]
    assert targets == ["qcmd-1", BUS], targets


def test_spent_stage_is_scrapped_even_when_the_site_step_never_succeeds(tmp_path):
    api = PassApi()
    api.fail_kinds = {"bind_site_autonomy": 99}
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 200, until=lambda: _done(d))
    snap = d.wf.get(FIRST)
    assert snap.data.get("deploy_failed") and len(_site_batches(api)) == 6
    assert snap.data.get("stage_disposed") == "scrapped" and _kinds(api).count("scrap_assembly") == 1
    keys = list(api.keys)
    scrap_at = next(i for i, k in enumerate(keys) if ":scrap:" in k)
    assert scrap_at < next(i for i, k in enumerate(keys) if f"{FIRST}:site:3" in k), "scrap goes out early, not after the retries"


def test_unresolved_queued_deploy_fails_loudly_after_the_wait(tmp_path):
    api = PassApi()
    d, api = _payload_daemon(tmp_path, api)
    spin(d, api, 120, until=lambda: d.wf.get(FIRST).data.get("deploy_ack_tick"))
    api.later = []                                           # the execution receipt never arrives
    spin(d, api, 120, until=lambda: _done(d))
    snap = d.wf.get(FIRST)
    assert snap.state == "DONE" and "deploy" in snap.data.get("deploy_failed", "") and not _site_batches(api)
    assert any(r["kind"] == "warn" and "HUMAN" in r["msg"] for r in d.store.timeline(300))
