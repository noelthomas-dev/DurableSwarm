"""Every one of the 48 action kinds executes through the engine without an internal error
(a semantic rejection such as 'unknown assembly' is fine; a handler crash is not)."""

from __future__ import annotations

from conftest import receipts, step

from server_impl.models.actions import ACTION_KINDS, example_for


def test_every_action_kind_executes_cleanly(team):
    c, _, h = team
    for i in range(0, 48, 16):
        batch = [example_for(k) for k in ACTION_KINDS[i:i + 16]]
        r = c.post("/v1/company/actions", headers=h, json={"actions": batch})
        assert r.status_code == 200, r.text
        step(c)
    rs = receipts(c, h)
    assert len(rs) == 48
    crashed = [r["summary"] for r in rs if "internal error" in r["summary"]]
    assert crashed == []
    assert {r["kind"] for r in rs} == set(ACTION_KINDS)
