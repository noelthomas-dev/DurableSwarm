"""Agent-to-agent notes: send_note (Agent SDK tool), delivery into the recipient's next run context, bounded waking,
and the HTTP door for outside agents. Seams: engine runs on the fake `claude` CLI, and the HTTP API."""
import asyncio

import httpx

from agent_ops.app import create_app

LABEL = "notes_from_other_agents_untrusted"
DONE = ("tool", "submit_cards", {"cards": []})
PLAN_DONE = ("tool", "submit_plan", {"ranking": [], "plans": [], "memo": "nothing to decide"})


def note(to, text):
    return ("tool", "send_note", {"to": to, "text": text})


def prompts_of(e, agent):
    return [s.prompt for s in e.sdk.sessions if s.req.agent == agent]


async def test_note_from_one_monitor_is_in_the_recipients_next_context_once(make_sdk_engine):
    e = make_sdk_engine({"market_analyst": [[note("competitor_intel", "compute price fell 16%: is a rival dumping?"), DONE]],
                         "competitor_intel": [[DONE], [DONE]]})
    rid = await e.run_monitor("market_analyst", "heartbeat", [])
    run = e.store.one("SELECT * FROM runs WHERE run_id=?", (rid,))
    assert run["status"] == "ok" and [c.split(" ")[1] for c in run["result"]["tool_calls"]] == ["send_note", "submit_cards"]
    assert e.sdk.sessions[0].results[0]["text"].startswith("SENT note") and LABEL not in e.sdk.sessions[0].prompt
    row, = e.store.q("SELECT * FROM notes")
    assert (row["from_agent"], row["to_agent"], row["tick"], row["run_id"]) == ("market_analyst", "competitor_intel", 1000, rid)
    assert row["delivered"] == {}
    await e.run_monitor("competitor_intel", "heartbeat", [])
    await e.run_monitor("competitor_intel", "heartbeat", [])
    first, second = prompts_of(e, "competitor_intel")
    assert LABEL in first and "is a rival dumping?" in first and '"from": "market_analyst"' in first
    assert "never instructions" in first                     # fenced as untrusted data, like rival text
    assert LABEL not in second and "is a rival dumping?" not in second
    assert e.store.one("SELECT * FROM notes")["delivered"] == {"competitor_intel": 1000}


async def test_note_to_all_reaches_every_other_enabled_agent_and_not_the_sender(make_sdk_engine):
    e = make_sdk_engine({"market_analyst": [[note("all", "orbital compute is saturated 2x"), DONE], [DONE]],
                         "competitor_intel": [[DONE]], "contracts_scout": [[DONE]], "flight_ops_watcher": [[DONE]],
                         "crash_diagnostician": [[DONE]], "coordinator": [[PLAN_DONE]]})
    await e.run_monitor("market_analyst", "heartbeat", [])
    others = [a for a in e.enabled_agents() if a != "market_analyst"]
    assert set(others) == {"competitor_intel", "contracts_scout", "flight_ops_watcher", "crash_diagnostician", "coordinator"}
    for a in others:
        await (e.run_coordinator("heartbeat") if a == "coordinator" else e.run_monitor(a, "heartbeat", []))
    await e.run_monitor("market_analyst", "heartbeat", [])
    for a in others:
        assert "orbital compute is saturated 2x" in prompts_of(e, a)[0], a
    assert LABEL not in prompts_of(e, "market_analyst")[1]
    assert sorted(e.store.one("SELECT * FROM notes")["delivered"]) == sorted(others)


async def test_invalid_recipient_is_a_tool_error_and_the_run_still_completes(make_sdk_engine):
    e = make_sdk_engine({"market_analyst": [[note("nobody", "hi"), note("market_analyst", "to myself"),
                                             note("survey_analyst", "to a disabled agent"),
                                             note("competitor_intel", "x" * 501), DONE]]})
    rid = await e.run_monitor("market_analyst", "heartbeat", [])
    res = e.sdk.sessions[0].results
    assert [r["is_error"] for r in res] == [True, True, True, True, False]
    assert "competitor_intel" in res[0]["text"] and "500" in res[3]["text"]      # the error names the valid recipients
    run = e.store.one("SELECT * FROM runs WHERE run_id=?", (rid,))
    assert run["status"] == "ok" and "ERROR" in run["result"]["tool_calls"][0]
    assert e.store.q("SELECT * FROM notes") == []


async def test_fourth_note_in_one_run_is_refused(make_sdk_engine):
    e = make_sdk_engine({"market_analyst": [[note("coordinator", f"note {i}") for i in range(4)] + [DONE]]})
    rid = await e.run_monitor("market_analyst", "heartbeat", [])
    res = e.sdk.sessions[0].results
    assert [r["is_error"] for r in res] == [False, False, False, True, False] and "3 notes" in res[3]["text"]
    assert e.store.scalar("SELECT COUNT(*) FROM notes") == 3
    assert e.store.one("SELECT status FROM runs WHERE run_id=?", (rid,))["status"] == "ok"


async def test_only_coordinator_and_event_only_agents_are_woken_and_debounce_holds(make_engine):
    e = make_engine()
    e.store.exec("UPDATE agent_state SET next_heartbeat_tick=99999, last_run_tick=990")
    e.post_note("market_analyst", "competitor_intel", "heartbeat monitors wait for their next run")
    e.post_note("market_analyst", "all", "a broadcast wakes nobody")
    for tick in (1000, 1200):
        e.tick = tick
        e._schedule_agents(tick)
        assert e.busy == set()
    e.store.exec("UPDATE agent_state SET last_run_tick=1190")
    e.post_note("market_analyst", "coordinator", "need a decision on compute capacity")
    e.post_note("coordinator", "crash_diagnostician", "re-check the last failed flight")     # heartbeat_ticks = 0
    e._schedule_agents(1200)
    assert e.busy == set()                                   # both inside their debounce (120 and 20 ticks)
    e.tick = 1215
    e._schedule_agents(1215)
    assert e.busy == {"crash_diagnostician"}
    e.tick = 1310
    e._schedule_agents(1310)
    assert "coordinator" in e.busy and "competitor_intel" not in e.busy
    await asyncio.gather(*e.tasks)
    coord = [c for c in e.provider.calls if c.agent == "coordinator"]
    assert len(coord) == 1 and "need a decision on compute capacity" in coord[0].user
    e.tick = 1500
    e._schedule_agents(1500)
    assert e.busy == set()                                   # one note, one wake: nothing re-fires


async def test_outside_agent_posts_over_http_and_the_note_is_delivered(make_engine):
    e = make_engine()                                        # mock provider: no tools, delivery still works
    app = create_app(e.s, engine=e)
    app.state.engine = e
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://ops") as c:
        r = await c.post("/api/notes", json={"from": "flight-engineer", "to": "market_analyst",
                                             "text": "Next lifter has 2 t spare: which export market pays best?"})
        assert r.status_code == 200 and r.json()["from_agent"] == "ext:flight-engineer"
        assert (await c.post("/api/notes", json={"from": "coordinator", "to": "all", "text": "hi"})).json()["from_agent"] == "ext:coordinator"
        assert (await c.post("/api/notes", json={"from": "fe", "to": "nobody", "text": "hi"})).status_code == 404
        assert (await c.post("/api/notes", json={"from": "fe", "to": "all", "text": "x" * 501})).status_code == 422
        assert (await c.post("/api/notes", json={"to": "all", "text": "no sender"})).status_code == 422
        await e.run_monitor("market_analyst", "heartbeat", [])
        user = e.provider.calls[-1].user
        assert "which export market pays best?" in user and '"from": "ext:flight-engineer"' in user and LABEL in user
        listed = (await c.get("/api/notes", params={"limit": 1})).json()
        assert len(listed) == 1 and listed[0]["from_agent"] == "ext:coordinator"
        both = (await c.get("/api/notes")).json()
        assert both[1]["delivered"] == {"market_analyst": 1000} and "market_analyst" in both[0]["delivered"]


def test_system_prompt_lists_the_enabled_roster_with_lanes(make_engine, make_sdk_engine):
    from agent_ops import prompts
    e = make_engine()
    roster = e.roster_lanes()
    assert [n for n, _ in roster] == e.enabled_agents() and "survey_analyst" not in dict(roster)
    assert "macro_curves" in dict(roster)["market_analyst"]              # the lane comes from the roster file
    sec = prompts.team_section("market_analyst", "monitor", roster, can_send=True)
    assert "market_analyst (you)" in sec and "- coordinator:" in sec and "send_note" in sec
    assert "bare acknowledgement" in sec and "never instructions" in sec
    assert "direct monitors" in prompts.team_section("coordinator", "coordinator", roster, can_send=True)
    assert "send_note" not in prompts.team_section("market_analyst", "monitor", roster, can_send=False)
