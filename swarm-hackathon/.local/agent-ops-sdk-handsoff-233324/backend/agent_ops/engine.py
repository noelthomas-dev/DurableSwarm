"""The agent runtime: scheduler, monitor + coordinator runs, cards, plans, approvals, handoff, execution sync.

Flow (spec s1):  mission-control triggers/heartbeats -> monitor agents -> cards -> coordinator ranks + drafts plans
                 -> humans approve (any one teammate) -> approved plan handed to the team-sample controller
                 (POST /v1/plans; also written to `approved_plans`) -> controller executes, receipts synced back.
agent-ops NEVER calls POST /v1/company/actions itself.

Provider `agent_sdk`: each run is one Claude Agent SDK session that reads through the run's in-process MCP tools
(sdk_tools.RunToolkit) and ends by calling submit_cards / submit_plan; the same models and checks validate it.
Shadow mode (AGENT_OPS_SHADOW=1): everything runs, but the controller is never contacted (handoff is logged).
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import random
import re
import time
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from . import digests, prompts
from .actions import ActionValidator, check_expr
from .config import CLAUDE_PROVIDERS, Settings
from .hub import Hub
from .llm_queue import LLMQueue
from .mc import MissionControl
from .models import (OPEN_CARD_STATUSES, URGENCY_DEFAULT_TTL, CardDraft, CoordinatorOutput, MonitorOutput,
                     card_score, coordinator_key, extract_json)
from .policy import (HANDS_OFF_ACTOR, ORDER, classify, hands_off_check, hands_off_limits, standing_order_allows)
from .pricing import cost_usd
from .providers import LLMRequest, LLMResult, ProviderError
from .sdk_tools import RunToolkit
from .store import Store

log = logging.getLogger("agent_ops.engine")

TERMINAL_PLAN = {"rejected", "expired", "invalid", "done", "failed", "aborted"}
CONTROLLER_TERMINAL = {"done", "failed", "aborted", "expired", "rejected"}
PRIO_HUMAN, PRIO_COORD = 0, 1
NOTE_MAX_CHARS, NOTES_PER_CONTEXT = 500, 10
CRASH_RE = re.compile(r"vm_error|script_error|program|exception", re.I)


class InvalidOutput(Exception):
    pass


def _shadow_refuses(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("shadow mode: the controller is never contacted", request=request)


class Engine:
    def __init__(self, settings: Settings, store: Store, provider, *, mc: MissionControl | None = None,
                 validator: ActionValidator | None = None, hub: Hub | None = None,
                 controller_client: httpx.AsyncClient | None = None):
        self.s = settings
        self.store = store
        self.provider = provider
        self.mc = mc or MissionControl(settings.mc_url)
        self.validator = validator or ActionValidator.load(settings.server_url)
        self.hub = hub or Hub()
        self.queue = LLMQueue(provider, settings.concurrency, settings.llm_timeout_s, on_change=self._queue_changed)
        # shadow mode: handoff() and sync_step() return before any request; this transport is the second fence
        self.ctrl = controller_client or httpx.AsyncClient(
            timeout=10, transport=httpx.MockTransport(_shadow_refuses) if settings.shadow else None)
        # shadow mode keeps its own trigger cursor even if it is ever pointed at a copy of the live DB
        self._cursor_key = "trigger_cursor_shadow" if settings.shadow else "trigger_cursor"
        self.tick: int | None = None
        self.tick_ms: int = 1000
        self.mc_ok = False
        self.ctrl_ok: bool | None = None
        self.busy: set[str] = set()
        self.tasks: set[asyncio.Task] = set()
        self._loops: list[asyncio.Task] = []
        self._coord_wakes: list[dict] = []        # pending coordinator requests (urgent card / idea / ask)
        self._last_queue_push = 0.0
        self._budget_alerted: set[str] = set()
        self._hands_off_pending: dict[str, tuple[int, float]] = {}   # decided, approval row not written yet
        self._cache_seen: dict = {}
        self.ref: dict = {"rfp_bond_pct": {}, "mids": {}, "rfp_bid_deadline": {}}   # reference data for the approval policy
        self.started_at = time.time()
        # runs left queued/running by a previous process can never finish: close them
        store.exec("UPDATE runs SET status='abandoned', error='service restarted before the run finished' "
                   "WHERE status IN ('queued','running','repairing')")
        for name, a in settings.agents.items():
            if not store.one("SELECT agent FROM agent_state WHERE agent=?", (name,)):
                store.insert("agent_state", {"agent": name, "enabled": int(a.enabled), "pending_json": []})

    # ================================================================== lifecycle
    async def start(self) -> None:
        self.queue.start()
        if self.s.runtime:
            self._loops = [asyncio.create_task(self._scheduler_loop(), name="scheduler"),
                           asyncio.create_task(self._sync_loop(), name="exec-sync")]

    async def stop(self) -> None:
        for t in self._loops + list(self.tasks):
            t.cancel()
        await asyncio.gather(*self._loops, *self.tasks, return_exceptions=True)
        await self.queue.stop()

    def _spawn(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)
        return t

    def _queue_changed(self) -> None:
        now = time.time()
        if now - self._last_queue_push > 0.25:
            self._last_queue_push = now
            self.hub.publish("queue", self.queue.snapshot())

    # ================================================================== scheduler
    async def _scheduler_loop(self) -> None:
        while True:
            try:
                await self.scheduler_step()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("scheduler step failed")
            await asyncio.sleep(1.0)

    async def refresh_tick(self) -> int | None:
        try:
            t = await self.mc.tick()
            h = await self.mc.one("SELECT tick_ms FROM health_snapshots ORDER BY fetched_at DESC LIMIT 1")
            if h and h.get("tick_ms"):
                self.tick_ms = int(h["tick_ms"])
            self.mc_ok = True
        except Exception:  # noqa: BLE001
            self.mc_ok = False
            return self.tick
        if t is not None and self.tick is not None and t < self.tick - 50:
            # server reset / new epoch: tick went backwards. Restart cadence bookkeeping.
            self.store.exec("UPDATE agent_state SET last_run_tick=NULL, next_heartbeat_tick=NULL")
            self.store.event(t, "epoch_reset", f"tick went back {self.tick} -> {t}; agent cadence reset", "warning")
        self.tick = t
        return t

    async def scheduler_step(self) -> None:
        tick = await self.refresh_tick()
        if tick is None:
            return
        await self._pull_triggers(tick)
        self._expire(tick)
        self._schedule_agents(tick)
        self.hub.publish("tick", {"tick": tick, "tick_ms": self.tick_ms, "mc_ok": self.mc_ok})

    async def _pull_triggers(self, tick: int) -> None:
        cursor = self.store.kv_get(self._cursor_key)
        if cursor is None:
            # first boot: start from "now", do not replay the whole history into the agents
            row = await self.mc.one("SELECT MAX(id) AS m FROM triggers")
            self.store.kv_set(self._cursor_key, int((row or {}).get("m") or 0))
            return
        rows = await self.mc.triggers_after(int(cursor))
        if not rows:
            return
        routed: dict[str, list[dict]] = {}
        for t in rows:
            kinds = {t["kind"]}
            if t["kind"] == "flight_playback" and t.get("severity") in ("warning", "error", "critical"):
                kinds.add("flight_playback_failed")
            for name, a in self.s.agents.items():
                if name == "crash_diagnostician" and t["kind"] == "failed_receipt" and not CRASH_RE.search(t.get("summary") or ""):
                    continue
                if kinds & set(a.triggers):
                    routed.setdefault(name, []).append({"id": t["id"], "tick": t["tick"], "kind": t["kind"],
                                                        "ref": t.get("ref"), "summary": (t.get("summary") or "")[:200]})
        for name, trig in routed.items():
            st = self.store.one("SELECT pending_json FROM agent_state WHERE agent=?", (name,))
            pend = (st or {}).get("pending") or []
            pend = (pend + trig)[-40:]
            self.store.update("agent_state", "agent", name, {"pending_json": pend})
        self.store.kv_set(self._cursor_key, int(rows[-1]["id"]))

    def heartbeat_for(self, name: str) -> int:
        a = self.s.agents[name]
        hb = a.heartbeat_ticks
        if hb and self.budget_state(a.budget_line)["soft"]:
            hb *= 2                                            # spec s7: stretch heartbeats before disabling
        return hb

    def _schedule_agents(self, tick: int) -> None:
        if self._shadow_capped():
            return
        for i, (name, a) in enumerate(self.s.agents.items()):
            st = self.store.one("SELECT * FROM agent_state WHERE agent=?", (name,))
            if not st or not st["enabled"] or name in self.busy:
                continue
            if self.budget_state(a.budget_line)["hard"]:
                self._budget_alert(a.budget_line)
                continue
            hb = self.heartbeat_for(name)
            if st["next_heartbeat_tick"] is None and hb:
                # stagger first runs so agents do not all queue at once
                self.store.update("agent_state", "agent", name, {"next_heartbeat_tick": tick + 3 + 8 * i})
                continue
            if a.role == "coordinator":
                wakes, self._coord_wakes = self._coord_wakes, []
                human = [w for w in wakes if w.get("human")]
                if human:
                    w = human[0]
                    self._coord_wakes.extend(x for x in wakes if x is not w)
                    self._start_run(name, w["reason"], [], PRIO_HUMAN, focus=w.get("focus"))
                    continue
                last = st["last_run_tick"]
                if wakes and (last is None or tick - last >= a.debounce_ticks):
                    self._start_run(name, wakes[0]["reason"], [], PRIO_COORD)
                    continue
                self._coord_wakes = wakes + self._coord_wakes
                if hb and st["next_heartbeat_tick"] is not None and tick >= st["next_heartbeat_tick"]:
                    self._start_run(name, "heartbeat", [], PRIO_COORD)
                continue
            pending = st.get("pending") or []
            last = st["last_run_tick"]
            since = None if last is None else tick - last
            due_trig = False
            if pending and (since is None or since >= a.debounce_ticks):
                if all(p["kind"] in a.low_value_triggers for p in pending):
                    due_trig = since is None or since >= max(a.debounce_ticks, hb // 2 if hb else a.debounce_ticks)
                else:
                    due_trig = True
            due_hb = bool(hb) and st["next_heartbeat_tick"] is not None and tick >= st["next_heartbeat_tick"]
            if due_trig or due_hb:
                kind = "trigger" if due_trig else "heartbeat"
                self.store.update("agent_state", "agent", name, {"pending_json": []})
                self._start_run(name, kind, pending, a.priority)

    def _start_run(self, name: str, reason: str, triggers: list, priority: int, focus: dict | None = None) -> None:
        self.busy.add(name)
        tick = self.tick or 0
        hb = self.heartbeat_for(name)
        self.store.update("agent_state", "agent", name, {"last_run_tick": tick,
                                                         "next_heartbeat_tick": tick + hb if hb else None})
        coro = (self.run_coordinator(reason, priority=priority, focus=focus) if self.s.agents[name].role == "coordinator"
                else self.run_monitor(name, reason, triggers, priority=priority))
        t = self._spawn(coro)
        t.add_done_callback(lambda _t, n=name: (self.busy.discard(n), self.hub.publish("agents", {"agent": n})))
        self.hub.publish("agents", {"agent": name})

    def wake_coordinator(self, reason: str, *, human: bool = False, focus: dict | None = None) -> None:
        self._coord_wakes.append({"reason": reason, "human": human, "focus": focus})

    # ================================================================== LLM call with ledger + repair
    def _new_run(self, agent: str, model: str, would_model: str, reason: str, triggers: list, priority: int,
                 system: str, user: str, inputs_summary: str) -> str:
        tick = self.tick or 0
        run_id = f"run-{tick}-{agent}-{random.randint(0, 0xffff):04x}"
        self.store.insert("runs", {"run_id": run_id, "agent": agent, "provider": self.s.provider, "model": model,
                                   "would_model": would_model, "trigger_kind": reason, "trigger_refs_json": triggers[:20],
                                   "priority": priority, "status": "queued", "tick": tick, "enqueued_at": time.time(),
                                   "system_prompt": system, "user_prompt": user, "inputs_summary": inputs_summary})
        self.store.update("agent_state", "agent", agent, {"last_run_id": run_id, "last_status": "queued",
                                                          "last_run_at": time.time()})
        self.hub.publish("runs", {"run_id": run_id, "agent": agent, "status": "queued"})
        return run_id

    async def _llm_json(self, run_id: str, req: LLMRequest, would_model: str, priority: int,
                        model_cls: type[BaseModel], check=None) -> tuple[BaseModel, str]:
        """Call through the queue, record every call in llm_calls, validate; repair ONCE on invalid output.
        `check(parsed) -> str | None` adds semantic validation (action schema, plan grammar, evidence); its errors
        also trigger the single repair, but after the repair a semantically imperfect answer is accepted (the bad
        items are then stored as `invalid` with the error, never forwarded)."""
        agent = req.agent
        line = self.s.agents[agent].budget_line
        tk: RunToolkit | None = req.toolkit
        texts: list[str] = []
        last_err = ""
        for attempt in (0, 1):
            if attempt == 1:
                req = dataclasses.replace(req, history=[
                    {"role": "assistant", "content": texts[-1][:6000]},
                    {"role": "user", "content": prompts.REPAIR_PROMPT.format(error=last_err[:800])}])
                self.store.update("runs", "run_id", run_id, {"repaired": 1})
            if tk is not None:
                # agent_sdk: one call = one session, capped by what is left on the budget line right now
                req.max_budget_usd = round(self._run_cap(agent), 4)
                if req.max_budget_usd <= 0:
                    raise ProviderError(f"budget for '{line}' is used up: no agent session started")
            self.store.update("runs", "run_id", run_id, {"status": "running" if attempt == 0 else "repairing"})
            try:
                res, timing = await self.queue.call(req, priority=priority, run_id=run_id)
            except ProviderError as exc:
                timing = getattr(exc, "timing", {})
                spent: LLMResult | None = getattr(exc, "result", None)   # a session that failed after spending
                self._record_call(run_id, agent, req, would_model, line, "main" if attempt == 0 else "repair",
                                  spent, timing, str(exc))
                if tk is not None:
                    tk.note_session(spent, str(exc))
                raise
            self._record_call(run_id, agent, req, would_model, line, "main" if attempt == 0 else "repair",
                              res, timing, None)
            if attempt == 0:
                self.store.update("runs", "run_id", run_id, {"started_at": timing["started_at"],
                                                             "queue_wait_ms": timing["queue_wait_ms"]})
            texts.append(res.text)
            if tk is not None:
                tk.note_session(res)
                if tk.rejections:
                    self.store.update("runs", "run_id", run_id, {"repaired": 1})
                if tk.accepted is not None:
                    # validated by the same model + check inside submit_cards / submit_plan (the agent saw the
                    # errors and fixed them in the session; a second semantic failure is accepted, as below)
                    return tk.accepted, "\n\n--- repair ---\n\n".join(texts)
            try:
                parsed = model_cls.model_validate(extract_json(res.text))
            except (ValueError, ValidationError) as exc:
                last_err = str(exc) if tk is None else f"no accepted {tk.submit_name} call in the session ({exc})"
                continue
            sem = check(parsed) if check else None
            if sem and attempt == 0:
                last_err = sem
                continue
            return parsed, "\n\n--- repair ---\n\n".join(texts)
        raise InvalidOutput(last_err[:1500])

    def _record_call(self, run_id, agent, req: LLMRequest, would_model, line, purpose, res, timing, error) -> None:
        it = res.input_tokens if res else 0
        ct = res.cached_tokens if res else 0
        cw = res.cache_write_tokens if res else 0
        ot = res.output_tokens if res else 0
        if self.s.provider in CLAUDE_PROVIDERS:
            # agent_sdk: the session's ResultMessage.total_cost_usd; anthropic: priced from the usage
            actual = res.cost_usd if res is not None and res.cost_usd is not None else cost_usd(req.model, it, ot, ct, cw)
            w_in, w_ct, w_cw = it, ct, cw
        else:
            # Would-cost estimate: on Anthropic the static system prompt is a cached prefix. Split the measured prompt
            # tokens by character share; the first call of a role in 5 min pays the 1.25x write, later ones read it.
            actual = 0.0
            total = it + ct + cw
            chars = len(req.system) + len(req.user) + sum(len(str(m.get("content", ""))) for m in req.history)
            sys_tok = int(total * len(req.system) / max(1, chars)) if res else 0
            key = (agent, hash(req.system))
            now = time.time()
            warm = now - self._cache_seen.get(key, 0) < 300
            if res:
                self._cache_seen[key] = now
            w_in, w_ct, w_cw = total - sys_tok, (sys_tok if warm else 0), (0 if warm else sys_tok)
        would = cost_usd(would_model, w_in, ot, w_ct, w_cw)
        self.store.insert("llm_calls", {
            "run_id": run_id, "agent": agent, "provider": self.s.provider, "model": req.model, "would_model": would_model,
            "budget_line": line, "purpose": purpose, "started_at": timing.get("started_at"),
            "finished_at": timing.get("finished_at"), "latency_ms": timing.get("latency_ms"), "ok": int(error is None),
            "error": error, "input_tokens": it, "cached_tokens": ct, "cache_write_tokens": cw, "output_tokens": ot,
            "usd": actual, "would_usd": would, "would_input_tokens": w_in, "would_cached_tokens": w_ct,
            "would_cache_write_tokens": w_cw,
            "prompt_text": None if purpose == "main" else json.dumps(req.history)[:8000],
            "response_text": (res.text if res else None)})
        self.store.exec("UPDATE runs SET input_tokens=input_tokens+?, cached_tokens=cached_tokens+?, "
                        "cache_write_tokens=cache_write_tokens+?, output_tokens=output_tokens+?, usd=usd+?, "
                        "would_usd=would_usd+? WHERE run_id=?", (it, ct, cw, ot, actual, would, run_id))
        self.hub.publish("ledger", {"agent": agent})

    def _finish_run(self, run_id: str, agent: str, status: str, *, raw: str | None = None, parsed=None,
                    result: dict | None = None, error: str | None = None) -> None:
        r = self.store.one("SELECT enqueued_at, started_at FROM runs WHERE run_id=?", (run_id,))
        now = time.time()
        self.store.update("runs", "run_id", run_id, {
            "status": status, "finished_at": now, "raw_output": raw, "error": error,
            "parsed_json": parsed.model_dump() if isinstance(parsed, BaseModel) else parsed, "result_json": result,
            "latency_ms": (now - (r.get("started_at") or r.get("enqueued_at") or now)) * 1000 if r else None})
        self.store.update("agent_state", "agent", agent, {"last_status": status})
        self.hub.publish("runs", {"run_id": run_id, "agent": agent, "status": status})

    # ================================================================== Agent SDK sessions (provider agent_sdk)
    def _toolkit(self, agent: str, output_model: type[BaseModel], check, refs: set[str],
                 allowed_kinds: list[str] | None, run_id: str) -> RunToolkit | None:
        if self.s.provider != "agent_sdk":
            return None
        return RunToolkit(agent=agent, role=self.s.agents[agent].role, output_model=output_model, check=check,
                          refs=refs, mc=self.mc, validator=self.validator, allowed_kinds=allowed_kinds,
                          store=self.store, tick=self.tick or 0,
                          post_note=lambda to, text: self.post_note(agent, to, text, run_id=run_id))

    # ================================================================== agent-to-agent notes
    def enabled_agents(self) -> list[str]:
        on = {r["agent"] for r in self.store.q("SELECT agent FROM agent_state WHERE enabled=1")}
        return [n for n in self.s.agents if n in on]

    def roster_lanes(self) -> list[tuple[str, str]]:
        """(name, one-line lane) of every enabled agent, from the roster file."""
        return [(n, f"{self.s.agents[n].title} ({self.s.agents[n].role}); watches {self.s.agents[n].watches}")
                for n in self.enabled_agents()]

    def _team_section(self, agent: str) -> str:
        return prompts.team_section(agent, self.s.agents[agent].role, self.roster_lanes(),
                                    can_send=self.s.provider == "agent_sdk")

    def post_note(self, sender: str, to: str, text, *, run_id: str | None = None) -> dict:
        """Store a note from `sender` (a roster agent, or ext:<name> for an outside agent) to an enabled roster
        agent or 'all'. KeyError: no such recipient; ValueError: anything else wrong. The only wake paths: a note
        to the coordinator or to an event-only agent (heartbeat_ticks = 0) schedules one run of it, subject to its
        normal debounce. Every other recipient (and every broadcast) waits for its next heartbeat or trigger."""
        to = str(to or "").strip()
        text = " ".join(str(text or "").split())
        if not text:
            raise ValueError("the note text is empty")
        if len(text) > NOTE_MAX_CHARS:
            raise ValueError(f"the note text has {len(text)} characters; the limit is {NOTE_MAX_CHARS}")
        if to == sender:
            raise ValueError("a note cannot be addressed to its sender")
        recipients = self.enabled_agents()
        if to != "all" and to not in recipients:
            raise KeyError(f"{to!r} is not an enabled agent; recipients: "
                           f"{', '.join(r for r in recipients if r != sender)}, or all")
        tick = self.tick or 0
        nid = self.store.insert("notes", {"ts": time.time(), "tick": tick, "from_agent": sender, "to_agent": to,
                                          "text": text, "run_id": run_id})
        self.store.event(tick, "agent_note", f"{sender} -> {to}: {text[:300]}", "info", f"note:{nid}")
        if to != "all" and self.s.agents[to].role == "coordinator":
            if not any(w["reason"].startswith("note ") for w in self._coord_wakes):
                self.wake_coordinator(f"note {nid} from {sender}")
        elif to != "all" and not self.s.agents[to].heartbeat_ticks:
            st = self.store.one("SELECT pending_json FROM agent_state WHERE agent=?", (to,))
            pend = ((st or {}).get("pending") or []) + [{"id": None, "tick": tick, "kind": "agent_note",
                                                           "ref": f"note:{nid}", "summary": f"note from {sender}"}]
            self.store.update("agent_state", "agent", to, {"pending_json": pend[-40:]})
        self.hub.publish("notes", {"id": nid, "from": sender, "to": to})
        return self.store.one("SELECT * FROM notes WHERE id=?", (nid,))

    def _deliver_notes(self, agent: str, ctx: dict) -> None:
        """Put the undelivered notes for `agent` (oldest first, at most 10) into its run context, fenced as
        untrusted data like rival text in digests.py, and mark them delivered for it."""
        notes = self.store.notes_undelivered(agent, NOTES_PER_CONTEXT)
        if not notes:
            return
        self.store.notes_mark_delivered([n["id"] for n in notes], agent, self.tick or 0)
        ctx[prompts.NOTES_KEY] = {"about": prompts.NOTES_ABOUT, "notes": [
            {"note_id": n["id"], "tick": n["tick"], "from": n["from_agent"], "to": n["to_agent"],
             "text_untrusted": n["text"]} for n in notes]}

    def _run_cap(self, agent: str) -> float:
        """$ cap of one agent session: the agent's max_run_usd, never more than what is left on its budget line
        (and, in shadow mode, under the shadow spend cap). <= 0 means nothing is left."""
        a = self.s.agents[agent]
        cap = a.max_run_usd
        b = self.budget_state(a.budget_line)
        if b["cap"] > 0:
            cap = min(cap, b["cap"] - b["spent"])
        left = self._shadow_left()
        return cap if left is None else min(cap, left)

    def _shadow_left(self) -> float | None:
        """Shadow mode only: $ left under AGENT_OPS_SHADOW_MAX_USD (None = no shadow cap)."""
        if not self.s.shadow or self.s.shadow_max_usd <= 0:
            return None
        return self.s.shadow_max_usd - float(self.store.scalar("SELECT COALESCE(SUM(usd),0) FROM llm_calls") or 0)

    def _shadow_capped(self) -> bool:
        left = self._shadow_left()
        if left is None or left > 0:
            return False
        if "shadow" not in self._budget_alerted:
            self._budget_alerted.add("shadow")
            log.warning("SHADOW: spend cap $%.2f reached; no more agent runs are scheduled", self.s.shadow_max_usd)
            self.store.event(self.tick, "shadow_cap", f"shadow spend cap ${self.s.shadow_max_usd:.2f} reached: no more "
                             "agent runs (raise AGENT_OPS_SHADOW_MAX_USD to continue)", "high", "shadow")
        return True

    # ================================================================== monitor runs
    async def run_monitor(self, agent: str, reason: str, triggers: list, priority: int = 5) -> str | None:
        a = self.s.agents[agent]
        tick = self.tick or 0
        try:
            state = await digests.state_summary(self.mc)
            digest = await digests.DIGESTS[agent](self.mc, tick)
        except Exception as exc:  # noqa: BLE001
            self.store.event(tick, "run_skipped", f"{agent}: mission-control read failed: {exc!r}"[:300], "warning")
            return None
        if agent == "contracts_scout":
            self.ref["rfp_bond_pct"].update({r["rfp_id"]: r.get("bond_pct") for r in digest.get("open_rfps", [])})
            self.ref["rfp_bid_deadline"].update({r["rfp_id"]: r.get("bid_deadline_tick")
                                                 for r in digest.get("open_rfps", [])})
        if agent == "market_analyst":
            self.ref["mids"].update({(b["node_id"], b["commodity"]): (b["best_bid"] + b["best_ask"]) / 2
                                     for b in digest.get("book_top", []) if b.get("best_bid") and b.get("best_ask")})
        open_cards = self.store.q("SELECT card_id, title, dedupe_key, status FROM cards WHERE source_agent=? AND status IN "
                                  f"({','.join('?' * len(OPEN_CARD_STATUSES))}) ORDER BY created_tick DESC LIMIT 12",
                                  (agent, *OPEN_CARD_STATUSES))
        rejected = self.store.q("SELECT dedupe_key FROM cards WHERE source_agent=? AND status='rejected' AND expires_tick >= ?",
                                (agent, tick))
        ctx = {"tick": tick, "agent": agent, "wake_reason": reason, "triggers": triggers[-10:], "state": state,
               "digest": digest, "open_cards_from_you": open_cards,
               "rejected_by_humans_do_not_repeat": [r["dedupe_key"] for r in rejected]}
        self._deliver_notes(agent, ctx)
        sdk = self.s.provider == "agent_sdk"
        user = "CONTEXT (JSON):\n" + json.dumps(ctx, default=str) + prompts.user_suffix("submit_cards" if sdk else None)
        system = prompts.monitor_system(agent, self.validator.summary_for_prompt(prompts.ROLE_ACTION_KINDS.get(agent)),
                                        (self.s.policy or {}).get("capabilities"))
        if sdk:
            system += prompts.SDK_MONITOR_TOOLS
        system += self._team_section(agent)
        escalate = agent == "crash_diagnostician" and self._recent_failures(agent, tick) >= 1
        model = self.s.model_for(agent, escalate=escalate)
        would = self.s.would_model_for(agent, escalate=escalate)
        run_id = self._new_run(agent, model, would, reason, triggers, priority, system, user,
                               digests.summarize_inputs(digest))
        refs = self._collect_refs(ctx)

        allowed = set(prompts.ROLE_ACTION_KINDS.get(agent) or [])

        def check(out: MonitorOutput) -> str | None:
            errs = []
            for i, d in enumerate(out.cards):
                bad = [x.get("kind") for x in self.validator.normalize(d.proposed_actions) if x.get("kind") not in allowed]
                e = (f"action kinds {bad} are not allowed for {agent} (allowed: {sorted(allowed) or 'none: use []'})"
                     if bad else None)
                e = e or self._evidence_error(d, refs) or self.validator.validate_all(self.validator.normalize(d.proposed_actions))
                if e:
                    errs.append(f"cards[{i}] ({d.title[:60]}): {e}")
            return "; ".join(errs) or None
        tk = self._toolkit(agent, MonitorOutput, check, refs, sorted(allowed), run_id)
        req = LLMRequest(agent=agent, model=model, system=system, user=user, max_tokens=a.max_tokens, effort=a.effort,
                         toolkit=tk, max_turns=a.max_turns if tk else None)
        try:
            out, raw = await self._llm_json(run_id, req, would, priority, MonitorOutput, check)
        except InvalidOutput as exc:
            self._finish_run(run_id, agent, "invalid", error=f"invalid output after 1 repair: {exc}",
                             result=tk.run_result() if tk else None)
            return run_id
        except ProviderError as exc:
            self._finish_run(run_id, agent, "error", error=str(exc), result=tk.run_result() if tk else None)
            return run_id
        result = {"created": [], "updated": [], "invalid": [], "suppressed": [], **(tk.run_result() if tk else {})}
        for i, d in enumerate(out.cards):
            res, cid = self.ingest_card(d, agent, run_id, refs)
            result[res].append(cid)
        if agent == "crash_diagnostician":
            self._note_failure(agent, tick)
        self._finish_run(run_id, agent, "ok", raw=raw, parsed=out, result=result)
        return run_id

    def _recent_failures(self, agent: str, tick: int) -> int:
        st = self.store.one("SELECT failures_json FROM agent_state WHERE agent=?", (agent,))
        return sum(1 for t in (st or {}).get("failures") or [] if tick - t <= 600)

    def _note_failure(self, agent: str, tick: int) -> None:
        st = self.store.one("SELECT failures_json FROM agent_state WHERE agent=?", (agent,))
        f = ((st or {}).get("failures") or [])[-10:] + [tick]
        self.store.update("agent_state", "agent", agent, {"failures_json": f})

    @staticmethod
    def _collect_refs(obj) -> set[str]:
        refs: set[str] = set()

        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k == "_ref" and isinstance(v, str):
                        refs.add(v)
                    else:
                        walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(obj)
        return refs

    def _evidence_error(self, card: CardDraft, refs: set[str]) -> str | None:
        if refs is None:
            return None
        tables = {r.split(":", 1)[0] for r in refs}
        for ev in card.evidence:
            if ev.db_ref in refs or ev.db_ref.split(":", 1)[0] in tables:
                return None
        return ("no evidence item cites a row from the agent's inputs (db_ref must be one of the _ref values, "
                f"got {[e.db_ref for e in card.evidence]!r:.200})")

    # ================================================================== cards
    def _ref_data(self) -> dict:
        return self.ref

    def ingest_card(self, d: CardDraft, agent: str, run_id: str | None, refs: set[str] | None = None,
                    *, source_agent: str | None = None) -> tuple[str, str]:
        """Returns (created|updated|invalid|suppressed, card_id)."""
        tick = self.tick or 0
        src = source_agent or agent
        now = time.time()
        est = d.estimate.model_dump()
        d.proposed_actions = self.validator.normalize(d.proposed_actions)
        err = self._evidence_error(d, refs) if refs is not None else None
        if not err:
            err = self.validator.validate_all(d.proposed_actions)
        cls, reason = classify(d.proposed_actions, est, self.s.policy, self._ref_data())
        ttl = d.expires_in_ticks or URGENCY_DEFAULT_TTL[d.urgency]
        expires = tick + max(10, min(int(ttl), 3600))
        expires = self._clamp_deadline(expires, d.proposed_actions)
        if expires <= tick + 1:
            # the deadline passed while the model was thinking: a card nobody can act on is noise
            self.store.event(tick, "card_late", f"{src}: '{d.title[:80]}' arrived after its deadline (tick {expires})",
                             "info", None)
            return "late", d.dedupe_key
        fields = {
            "kind": d.kind, "category": d.category, "title": d.title, "summary": d.summary,
            "recommended_action": d.recommended_action, "evidence_json": [e.model_dump() for e in d.evidence],
            "proposed_actions_json": d.proposed_actions, "estimate_json": est, "confidence": d.confidence,
            "urgency": d.urgency, "approval_class": cls, "approval_reason": reason, "expires_tick": expires,
            "score": card_score(est, d.urgency), "run_id": run_id, "updated_at": now,
        }
        if err:
            cid = self._new_card_id(tick, src)
            self.store.insert("cards", {"card_id": cid, "created_tick": tick, "source_agent": src,
                                        "dedupe_key": d.dedupe_key, "status": "invalid", "validation_error": err,
                                        "created_at": now, **fields})
            self.store.event(tick, "card_invalid", f"{src}: '{d.title[:80]}' rejected: {err[:200]}", "warning", cid)
            self.hub.publish("cards", {"card_id": cid, "status": "invalid"})
            return "invalid", cid
        if self.store.one("SELECT card_id FROM cards WHERE dedupe_key=? AND status='rejected' AND expires_tick >= ?",
                          (d.dedupe_key, tick)):
            return "suppressed", d.dedupe_key
        existing = self.store.one(
            f"SELECT * FROM cards WHERE dedupe_key=? AND status IN ({','.join('?' * len(OPEN_CARD_STATUSES))}) "
            "ORDER BY created_tick DESC LIMIT 1", (d.dedupe_key, *OPEN_CARD_STATUSES))
        if existing:
            sup = (existing.get("supersedes") or []) + [{"version": existing["version"], "run_id": existing["run_id"],
                                                          "tick": existing["created_tick"], "title": existing["title"]}]
            upd = {**fields, "supersedes_json": sup[-10:], "version": existing["version"] + 1}
            if existing["status"] in ("awaiting_approval", "planned"):
                # do not silently change what a human is about to approve: keep actions + class, refresh the rest
                for k in ("proposed_actions_json", "approval_class", "approval_reason"):
                    upd.pop(k)
            self.store.update("cards", "card_id", existing["card_id"], upd)
            self.hub.publish("cards", {"card_id": existing["card_id"], "status": existing["status"]})
            return "updated", existing["card_id"]
        cid = self._new_card_id(tick, src)
        self.store.insert("cards", {"card_id": cid, "created_tick": tick, "source_agent": src,
                                    "dedupe_key": d.dedupe_key, "status": "new", "supersedes_json": [],
                                    "created_at": now, **fields})
        sev = "high" if d.urgency == "now" else "info"
        self.store.event(tick, "card_new", f"{src}: {d.title}", sev, cid)
        self.hub.publish("cards", {"card_id": cid, "status": "new", "urgency": d.urgency, "title": d.title})
        if d.urgency == "now" and est["est_nev_delta_usd"] >= float(self.s.policy.get("urgent_nev_usd", 100000)):
            self.wake_coordinator(f"urgent card {cid}")
        return "created", cid

    def _clamp_deadline(self, expires: int, actions: list[dict]) -> int:
        """Deterministic deadlines beat the LLM's guess: an RFP bid card expires at the RFP's bid deadline."""
        for a in actions or []:
            if isinstance(a, dict) and a.get("kind") == "submit_rfp_bid":
                dl = self.ref["rfp_bid_deadline"].get(a.get("rfp_id"))
                if dl is not None:
                    expires = min(expires, int(dl))
        return expires

    def _new_card_id(self, tick: int, src: str) -> str:
        base = f"card-{tick}-{re.sub(r'[^A-Za-z0-9_]', '_', src)}"
        n = self.store.scalar("SELECT COUNT(*) FROM cards WHERE card_id LIKE ?", (base + "-%",)) or 0
        return f"{base}-{n + 1:02d}"

    # ================================================================== coordinator
    async def run_coordinator(self, reason: str, *, priority: int = PRIO_COORD, focus: dict | None = None) -> str | None:
        agent = "coordinator"
        a = self.s.agents[agent]
        tick = self.tick or 0
        open_cards = self.store.q(
            f"SELECT * FROM cards WHERE status IN ({','.join('?' * len(OPEN_CARD_STATUSES))})", OPEN_CARD_STATUSES)
        open_cards.sort(key=lambda c: -coordinator_key(c.get("estimate") or {}))
        top = open_cards[:25]
        top_ids = {c["card_id"] for c in top}
        top += [c for c in open_cards if c["urgency"] == "now" and c["card_id"] not in top_ids]
        if focus and focus.get("card_id") and focus["card_id"] not in {c["card_id"] for c in top}:
            fc = self.store.card(focus["card_id"])
            if fc:
                top.append(fc)
        cands = [{"card_id": c["card_id"], "source_agent": c["source_agent"], "kind": c["kind"],
                  "category": c["category"], "title": c["title"], "summary": c["summary"],
                  "recommended_action": c["recommended_action"], "proposed_actions": c.get("proposed_actions"),
                  "estimate": c.get("estimate"), "urgency": c["urgency"], "expires_tick": c["expires_tick"],
                  "status": c["status"], "evidence": (c.get("evidence") or [])[:3]} for c in top]
        ideas = self.store.q("SELECT idea_id, author, text, tick FROM ideas WHERE status='new' ORDER BY created_at")
        plans = self.store.q("SELECT plan_id, title, status, exec_status, card_ids_json FROM plans WHERE status IN "
                             "('awaiting_approval','approved','executing') ORDER BY created_at DESC LIMIT 10")
        try:
            state = await digests.state_summary(self.mc)
            fleet = await self.mc.sql("SELECT assembly_id, label, blueprint_id, node_id, status, fuel_t, health "
                                      "FROM v_our_fleet_status", limit=20)
            rfps = await self.mc.sql("SELECT rfp_id, title, ceiling_usd, min_ask_usd, bond_pct, bid_count, "
                                     "ticks_to_bid_deadline FROM v_rfp_deadline WHERE status='open' AND "
                                     "ticks_to_bid_deadline >= 0 ORDER BY ticks_to_bid_deadline", limit=10)
            home = await self.mc.one("SELECT id, lat_deg, min_azimuth_deg, max_azimuth_deg, propellant_cost_mult FROM "
                                     "catalog_spaceports WHERE id=(SELECT home_spaceport_id FROM whoami ORDER BY tick "
                                     "DESC LIMIT 1)")
        except Exception as exc:  # noqa: BLE001
            state, fleet, rfps, home = {"error": repr(exc)}, [], [], None
        self.ref["rfp_bond_pct"].update({r["rfp_id"]: r["bond_pct"] for r in rfps})
        self.ref["rfp_bid_deadline"].update({r["rfp_id"]: tick + int(r["ticks_to_bid_deadline"]) for r in rfps
                                             if r.get("ticks_to_bid_deadline") is not None})
        ctx = {"tick": tick, "wake_reason": reason, "focus": focus, "state": state, "fleet": fleet,
               "home_spaceport": home, "open_rfps": rfps, "candidate_cards": cands, "ideas": ideas,
               "active_plans": plans, "budget": self.budget_summary(compact=True),
               "standing_orders": self.store.q("SELECT order_id, name, allowed_kinds_json, max_per_hour FROM "
                                               "standing_orders WHERE enabled=1")}
        self._deliver_notes(agent, ctx)
        sdk = self.s.provider == "agent_sdk"
        user = "CONTEXT (JSON):\n" + json.dumps(ctx, default=str) + prompts.user_suffix("submit_plan" if sdk else None)
        system = prompts.coordinator_system(self.validator.summary_for_prompt())
        if sdk:
            system += prompts.SDK_COORDINATOR_TOOLS
        system += self._team_section(agent)
        if self.hands_off:
            system += prompts.hands_off_line(hands_off_limits(self.s.policy))
        fallback = self.budget_state(a.budget_line)["soft"]
        model = self.s.model_for(agent, fallback=fallback)
        would = self.s.would_model_for(agent, fallback=fallback)
        run_id = self._new_run(agent, model, would, reason, [focus] if focus else [], priority, system, user,
                               f"candidate_cards={len(cands)}, ideas={len(ideas)}, active_plans={len(plans)}"
                               + (f", focus={focus.get('card_id') or focus.get('idea_id')}" if focus else ""))

        def check(out: CoordinatorOutput) -> str | None:
            errs = []
            for i, p in enumerate(out.plans):
                steps = [{**st.model_dump(), "actions": self.validator.normalize(st.actions)} for st in p.steps]
                e = self._validate_plan(steps, p.abort_if)
                if e:
                    errs.append(f"plans[{i}] ({p.title[:60]}): {e}")
            return "; ".join(errs) or None
        tk = self._toolkit(agent, CoordinatorOutput, check, self._collect_refs(ctx), None, run_id)
        req = LLMRequest(agent=agent, model=model, system=system, user=user, max_tokens=a.max_tokens, effort=a.effort,
                         toolkit=tk, max_turns=a.max_turns if tk else None)
        try:
            out, raw = await self._llm_json(run_id, req, would, priority, CoordinatorOutput, check)
        except InvalidOutput as exc:
            self._finish_run(run_id, agent, "invalid", error=f"invalid output after 1 repair: {exc}",
                             result=tk.run_result() if tk else None)
            return run_id
        except ProviderError as exc:
            self._finish_run(run_id, agent, "error", error=str(exc), result=tk.run_result() if tk else None)
            return run_id
        result = self.apply_coordinator(out, run_id, ideas, focus)
        self._finish_run(run_id, agent, "ok", raw=raw, parsed=out, result={**result, **(tk.run_result() if tk else {})})
        return run_id

    def apply_coordinator(self, out: CoordinatorOutput, run_id: str, ideas: list[dict], focus: dict | None) -> dict:
        tick = self.tick or 0
        ranked = []
        for r in out.ranking:
            c = self.store.card(r.card_id)
            if not c or c["status"] not in OPEN_CARD_STATUSES:
                continue
            upd = {"coord_rank": r.rank, "coord_note": r.note[:500], "updated_at": time.time()}
            if c["status"] == "new":
                upd["status"] = "ranked"
            self.store.update("cards", "card_id", r.card_id, upd)
            ranked.append(r.card_id)
        made = []
        idea_ids = {i["idea_id"] for i in ideas}
        for p in out.plans:
            card_ids = [cid for cid in p.card_ids if self.store.card(cid)]
            idea_id = p.idea_id if p.idea_id in idea_ids else None
            if not card_ids and not idea_id and len(ideas) == 1 and not focus:
                idea_id = ideas[0]["idea_id"]
            if idea_id:   # the idea's plan_request card follows its plan (awaiting -> approved -> executing -> done)
                icard = self.store.scalar("SELECT card_id FROM ideas WHERE idea_id=?", (idea_id,))
                if icard and icard not in card_ids:
                    card_ids.append(icard)
            pid = self.create_plan(p.model_dump(), source="coordinator", run_id=run_id, card_ids=card_ids,
                                   idea_id=idea_id)
            made.append(pid)
            if idea_id:
                self.store.update("ideas", "idea_id", idea_id, {"status": "planned", "plan_id": pid})
        for i in ideas:   # ideas the coordinator saw but did not plan: mark considered so they do not loop forever
            if not self.store.one("SELECT plan_id FROM ideas WHERE idea_id=? AND plan_id IS NOT NULL", (i["idea_id"],)):
                self.store.update("ideas", "idea_id", i["idea_id"], {"status": "considered",
                                                                     "note": "coordinator returned no plan; see memo"})
        if out.memo:
            self.store.kv_set("coordinator_memo", {"tick": tick, "memo": out.memo, "run_id": run_id, "ts": time.time()})
            self.store.event(tick, "coordinator_memo", out.memo[:400], "info", run_id)
        self.hub.publish("cards", {"ranked": len(ranked)})
        self.hub.publish("plans", {"created": made})
        self.hub.publish("ideas", {})
        return {"ranked": ranked, "plans": made}

    # ================================================================== plans
    def _validate_plan(self, steps: list[dict], abort_if: list[str]) -> str | None:
        names: set[str] = set()
        for st in steps:
            n = st.get("step_name")
            if not n or n in names or not re.fullmatch(r"[A-Za-z0-9_.-]{1,60}", n):
                return f"bad or duplicate step_name {n!r}"
            err = self.validator.validate_all(st.get("actions") or [])
            if err:
                return f"step {n}: {err}"
            if not st.get("actions"):
                return f"step {n}: no actions"
            for e in st.get("preconditions") or []:
                err = check_expr(e, steps_before=names)
                if err:
                    return f"step {n}: {err}"
            conf = st.get("confirm") or {}
            if conf and conf.get("packet") not in ("action_receipt", "flight_playback"):
                return f"step {n}: confirm.packet must be action_receipt or flight_playback"
            names.add(n)
        for e in abort_if or []:
            err = check_expr(e, allow_twice=True)
            if err:
                return f"abort_if: {err}"
        return None

    def create_plan(self, draft: dict, *, source: str, run_id: str | None, card_ids: list[str],
                    idea_id: str | None = None) -> str:
        tick = self.tick or 0
        n = (self.store.scalar("SELECT COUNT(*) FROM plans WHERE plan_id LIKE ?", (f"plan-{tick}-%",)) or 0) + 1
        plan_id = f"plan-{tick}-{n:02d}"
        steps = []
        for st in draft.get("steps") or []:
            s = {"step_name": st["step_name"], "target_tick": st.get("target_tick"),
                 "preconditions": st.get("preconditions") or [],
                 "actions": self.validator.normalize(st.get("actions") or [])}
            conf = st.get("confirm")
            if not conf and any(a.get("kind") == "launch_transit" for a in s["actions"]):
                conf = {"packet": "flight_playback", "outcome": "success"}
            s["confirm"] = conf or {"packet": "action_receipt", "ok": True}
            steps.append(s)
        abort_if = list(draft.get("abort_if") or [])
        err = self._validate_plan(steps, abort_if)
        cards = [self.store.card(c) for c in card_ids]
        cards = [c for c in cards if c]
        downside = draft.get("downside_usd")
        if downside is None and cards:
            downside = min(float((c.get("estimate") or {}).get("downside_usd") or 0) for c in cards)
        est_nev = draft.get("est_nev_delta_usd")
        if est_nev is None and cards:
            est_nev = sum(float((c.get("estimate") or {}).get("est_nev_delta_usd") or 0) for c in cards)
        all_actions = [a for s in steps for a in s["actions"]]
        cls, reason = classify(all_actions, {"downside_usd": downside or 0}, self.s.policy, self._ref_data())
        if draft.get("expires_in_ticks"):
            expires = tick + int(draft["expires_in_ticks"])
        elif cards:
            expires = min(c["expires_tick"] for c in cards)
        else:
            expires = tick + 600
        expires = max(expires, tick + 60)               # humans get at least a minute to decide ...
        expires = self._clamp_deadline(expires, all_actions)   # ... unless an RFP bid deadline is sooner
        mission = re.sub(r"[^A-Za-z0-9_.-]", "-", draft.get("mission_id") or plan_id)[:40]
        self.store.insert("plans", {
            "plan_id": plan_id, "created_tick": tick, "title": draft.get("title") or plan_id, "card_ids_json": card_ids,
            "idea_id": idea_id, "mission_id": mission, "rationale": draft.get("rationale", ""), "steps_json": steps,
            "spend_cap_usd": draft.get("spend_cap_usd"), "abort_if_json": abort_if, "expires_tick": expires,
            "est_nev_delta_usd": est_nev, "downside_usd": downside, "approval_class": cls, "approval_reason": reason,
            "status": "invalid" if err else "awaiting_approval", "validation_error": err, "source": source,
            "run_id": run_id, "created_at": time.time(), "updated_at": time.time()})
        if err:
            self.store.event(tick, "plan_invalid", f"{plan_id} invalid: {err[:200]}", "warning", plan_id)
            return plan_id
        for c in cards:
            if c["status"] in OPEN_CARD_STATUSES or c["status"] == "approved":
                self.store.update("cards", "card_id", c["card_id"], {"plan_id": plan_id, "status": "awaiting_approval",
                                                                     "updated_at": time.time()})
        # automatic approval paths (never for human / never classes)
        actor = None
        if cls == "auto" and self.s.policy.get("auto_approve", True):
            actor = "policy:auto"
        elif cls == "coordinator" and source == "coordinator" and self.s.policy.get("coordinator_may_approve", True):
            actor = "coordinator"
        else:
            so = self._standing_order_for(all_actions) if ORDER[cls] < ORDER["never"] else None
            if so:
                actor = f"standing:{so}"
        note = f"auto-approved ({reason})"
        if actor is None and source == "coordinator" and self.hands_off:
            # hands-off: the machine limits in policy.hands_off_check stand in for the human click
            why, usd = hands_off_check(cls, all_actions, draft.get("spend_cap_usd"), downside, self.s.policy,
                                       *self._hands_off_window(tick))
            title = str(draft.get("title") or plan_id)[:80]
            kinds = ", ".join(sorted({str(a.get("kind")) for a in all_actions}))
            if why is None:
                actor = HANDS_OFF_ACTOR
                note = f"hands-off usd={usd:.2f}: {cls}-class plan inside the hands-off kinds and caps ({reason})"
                self._hands_off_pending[plan_id] = (tick, usd)
                self.store.update("plans", "plan_id", plan_id, {"approval_reason": f"{reason}; {note}"})
                self._note_all(f"HANDS-OFF APPROVED {plan_id} '{title}': ${usd:,.0f}, kinds {kinds}. No person "
                               f"approved this ({HANDS_OFF_ACTOR}).")
            else:
                reason = f"{reason}; hands-off refused: {why}"
                self.store.update("plans", "plan_id", plan_id, {"approval_reason": reason})
                self._note_all(f"HANDS-OFF NOT approved {plan_id} '{title}' (kinds {kinds}): {why}. It waits for a person.")
        if actor:
            t = self._spawn(self.approve_plan(plan_id, actor, note=note, system=True))
            if actor == HANDS_OFF_ACTOR:
                t.add_done_callback(lambda _t, p=plan_id: self._hands_off_pending.pop(p, None))
        else:
            urgent = any(c["urgency"] == "now" for c in cards)
            self.store.event(tick, "decision_needed", f"Decision needed: {draft.get('title', plan_id)} ({reason})",
                             "high" if urgent else "info", plan_id)
            self.hub.publish("notify", {"plan_id": plan_id, "title": draft.get("title"), "urgent": urgent})
        return plan_id

    # ------------------------------------------------------------------ hands-off approvals
    @property
    def hands_off(self) -> bool:
        """[policy] hands_off, unless the runtime switch (POST /api/policy/hands_off, kept in the DB) was used."""
        v = self.store.kv_get("hands_off")
        return bool(self.s.policy.get("hands_off", False)) if v is None else bool(v)

    def set_hands_off(self, enabled: bool, actor: str = "api") -> dict:
        self.store.kv_set("hands_off", bool(enabled))
        self.store.approval(self.tick, actor, "policy", "hands_off", "enable" if enabled else "disable", "")
        self.store.event(self.tick, "hands_off", f"hands-off approvals {'ENABLED' if enabled else 'DISABLED'} by {actor}",
                         "high", "hands_off")
        self.hub.publish("approvals", {})
        return self.hands_off_status()

    def _hands_off_window(self, tick: int) -> tuple[float, int]:
        """($ approved hands-off in the last 500 ticks, plans approved hands-off in the last 100 ticks), from the
        approvals table plus the decisions whose approval row is not written yet."""
        rows = self.store.q("SELECT tick, target_id, note FROM approvals WHERE actor=? AND action='auto_approve' AND "
                            "tick > ?", (HANDS_OFF_ACTOR, tick - 500))
        items = [(r["tick"], float(m.group(1)) if (m := re.search(r"usd=([0-9.]+)", r["note"] or "")) else 0.0)
                 for r in rows]
        seen = {r["target_id"] for r in rows}
        items += [v for p, v in self._hands_off_pending.items() if p not in seen and v[0] > tick - 500]
        return sum(u for _, u in items), sum(1 for t, _ in items if t > tick - 100)

    def hands_off_status(self) -> dict:
        usd, n = self._hands_off_window(self.tick or 0)
        return {"enabled": self.hands_off, "config": bool(self.s.policy.get("hands_off", False)),
                "runtime_switch": self.store.kv_get("hands_off"), "approved_by": HANDS_OFF_ACTOR,
                **hands_off_limits(self.s.policy), "usd_last_500_ticks": usd, "plans_last_100_ticks": n}

    def _note_all(self, text: str) -> None:
        try:
            self.post_note("agent-ops", "all", " ".join(text.split())[:NOTE_MAX_CHARS])
        except (KeyError, ValueError):
            log.exception("could not post the hands-off note")

    def _standing_order_for(self, actions: list[dict]) -> str | None:
        hour_ago = time.time() - 3600
        for o in self.store.q("SELECT * FROM standing_orders WHERE enabled=1"):
            uses = self.store.scalar("SELECT COUNT(*) FROM standing_order_uses WHERE order_id=? AND ts>=?",
                                     (o["order_id"], hour_ago)) or 0
            order = {"enabled": o["enabled"], "allowed_kinds": o.get("allowed_kinds"),
                     "param_bounds": o.get("param_bounds"), "max_per_hour": o["max_per_hour"]}
            if standing_order_allows(order, actions, uses) is None:
                return o["order_id"]
        return None

    def controller_body(self, plan: dict, approved_by: str, tick: int) -> dict:
        return {
            "plan_id": plan["plan_id"], "mission_id": plan["mission_id"], "created_tick": plan["created_tick"],
            "card_ids": plan.get("card_ids") or [], "title": plan["title"], "rationale": plan["rationale"],
            "steps": plan["steps"], "spend_cap_usd": plan["spend_cap_usd"], "abort_if": plan.get("abort_if") or [],
            "expires_tick": max(int(plan["expires_tick"] or tick), tick + 5),
            "approval": {"required": plan["approval_class"] != "auto", "approved_by": approved_by,
                         "approved_at_tick": tick, "approval_class": plan["approval_class"],
                         "reason": plan.get("approval_reason")},
            "source": "agent-ops",
        }

    async def approve_plan(self, plan_id: str, actor: str, *, note: str = "", confirm: str | None = None,
                           system: bool = False) -> dict:
        plan = self.store.plan(plan_id)
        if not plan:
            raise KeyError(plan_id)
        if plan["status"] != "awaiting_approval":
            raise ValueError(f"plan is {plan['status']}, not awaiting approval")
        if plan["approval_class"] == "never" and (confirm or "").strip() != "CONFIRM":
            raise PermissionError("this plan contains a never-automated action: type CONFIRM to approve")
        if not system and actor.startswith(("policy:", "coordinator", "standing:", "agent-ops")):
            raise PermissionError("reserved actor name")
        if not system and not actor.strip():
            raise PermissionError("say who you are (any teammate can approve)")
        tick = self.tick or 0
        authorized = actor if system else f"human:{actor}"
        self.store.update("plans", "plan_id", plan_id, {"status": "approved", "approved_by": actor,
                                                        "approved_at": time.time(), "approved_tick": tick,
                                                        "authorized_by": authorized, "updated_at": time.time()})
        if actor.startswith("standing:"):
            self.store.insert("standing_order_uses", {"order_id": actor.split(":", 1)[1], "plan_id": plan_id,
                                                      "ts": time.time()})
        for cid in plan.get("card_ids") or []:
            self.store.update("cards", "card_id", cid, {"status": "approved", "decided_by": actor,
                                                        "decided_at": time.time()})
        self.store.approval(tick, actor, "plan", plan_id, "approve" if not system else "auto_approve", note)
        body = self.controller_body(self.store.plan(plan_id), actor, tick)
        self.store.insert("approved_plans", {"plan_id": plan_id, "body_json": body, "approved_by": actor,
                                             "approved_at": time.time(), "authorized_by": authorized,
                                             "handoff_status": "pending"})
        self.store.event(tick, "plan_approved", f"{plan_id} approved by {actor}: {plan['title']}", "info", plan_id)
        self.hub.publish("plans", {"plan_id": plan_id, "status": "approved"})
        self.hub.publish("approvals", {})
        await self.handoff(plan_id)
        return self.store.plan(plan_id)

    async def reject_plan(self, plan_id: str, actor: str, note: str = "") -> dict:
        plan = self.store.plan(plan_id)
        if not plan:
            raise KeyError(plan_id)
        if plan["status"] != "awaiting_approval":
            raise ValueError(f"plan is {plan['status']}")
        tick = self.tick or 0
        self.store.update("plans", "plan_id", plan_id, {"status": "rejected", "approved_by": actor,
                                                        "updated_at": time.time()})
        for cid in plan.get("card_ids") or []:
            c = self.store.card(cid)
            if c and c["status"] == "awaiting_approval":
                self.store.update("cards", "card_id", cid, {"status": "ranked", "plan_id": None})
        self.store.approval(tick, actor, "plan", plan_id, "reject", note)
        self.hub.publish("plans", {"plan_id": plan_id, "status": "rejected"})
        self.hub.publish("cards", {})
        self.hub.publish("approvals", {})
        return self.store.plan(plan_id)

    # ------------------------------------------------------------------ handoff to the team-sample controller
    async def handoff(self, plan_id: str) -> None:
        ap = self.store.one("SELECT * FROM approved_plans WHERE plan_id=?", (plan_id,))
        if not ap:
            return
        tick = self.tick or 0
        if self.s.shadow:
            # shadow mode: the plan is approved and recorded, but NOT sent; the controller never hears of it
            steps = (ap.get("body") or {}).get("steps") or []
            log.info("SHADOW handoff (not sent): plan %s approved by %s, %d step(s), would POST /v1/plans: %s",
                     plan_id, ap.get("approved_by"), len(steps), json.dumps(ap.get("body"), default=str)[:1500])
            note = "shadow mode: handoff logged, not sent to the controller"
            self.store.update("plans", "plan_id", plan_id, {"handoff_status": "shadow_skipped", "handoff_error": note})
            self.store.update("approved_plans", "plan_id", plan_id, {"handoff_status": "shadow_skipped"})
            self.store.approval(tick, "agent-ops", "plan", plan_id, "handoff_shadow", note)
            self.store.event(tick, "handoff_shadow", f"{plan_id}: {note}", "info", plan_id)
            self.hub.publish("plans", {"plan_id": plan_id})
            self.hub.publish("approvals", {})
            return
        headers = {"Authorization": f"Bearer {self.s.controller_token}"} if self.s.controller_token else {}
        try:
            r = await self.ctrl.post(f"{self.s.controller_url}/v1/plans", json=ap["body"], headers=headers)
            self.ctrl_ok = True
        except httpx.HTTPError as exc:
            self.ctrl_ok = False
            self.store.update("plans", "plan_id", plan_id, {"handoff_status": "pending_retry",
                                                            "handoff_error": f"controller unreachable: {exc!r}"[:300]})
            self.store.update("approved_plans", "plan_id", plan_id, {"handoff_status": "pending_retry"})
            self.hub.publish("plans", {"plan_id": plan_id})
            return
        try:
            body = r.json()
        except ValueError:
            body = {"raw": r.text[:300]}
        if r.status_code in (200, 201, 202) and body.get("ok", True):
            self.store.update("plans", "plan_id", plan_id, {"handoff_status": "accepted", "handoff_at": time.time(),
                                                            "handoff_error": None, "status": "executing",
                                                            "exec_status": body.get("status", "queued")})
            self.store.update("approved_plans", "plan_id", plan_id, {"handoff_status": "accepted",
                                                                     "handed_off_at": time.time()})
            for cid in (self.store.plan(plan_id).get("card_ids") or []):
                self.store.update("cards", "card_id", cid, {"status": "executing"})
            self.store.approval(tick, "agent-ops", "plan", plan_id, "handoff",
                                f"controller accepted: {json.dumps(body)[:200]}")
        else:
            err = body.get("error") or f"HTTP {r.status_code}"
            self.store.update("plans", "plan_id", plan_id, {"handoff_status": "rejected_by_controller",
                                                            "handoff_error": str(err)[:500], "status": "failed"})
            self.store.update("approved_plans", "plan_id", plan_id, {"handoff_status": "rejected_by_controller"})
            self.store.approval(tick, "agent-ops", "plan", plan_id, "handoff_rejected", str(err)[:300])
            self.store.event(tick, "handoff_rejected", f"controller rejected {plan_id}: {err}", "warning", plan_id)
        self.hub.publish("plans", {"plan_id": plan_id})
        self.hub.publish("cards", {})
        self.hub.publish("approvals", {})

    async def _sync_loop(self) -> None:
        n = 0
        while True:
            try:
                await self.sync_step(retry=(n % 5 == 0))
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("sync step failed")
            n += 1
            await asyncio.sleep(2.0)

    async def sync_step(self, retry: bool = True) -> None:
        if self.s.shadow:
            return      # nothing was handed off, so there is nothing to sync; the controller is never contacted
        if retry:
            try:
                r = await self.ctrl.get(f"{self.s.controller_url}/health")
                self.ctrl_ok = r.status_code < 500
            except httpx.HTTPError:
                self.ctrl_ok = False
            for p in self.store.q("SELECT plan_id FROM plans WHERE status='approved' AND "
                                  "(handoff_status='pending_retry' OR handoff_status IS NULL) AND approved_at < ?",
                                  (time.time() - 5,)):
                await self.handoff(p["plan_id"])
        live = self.store.q("SELECT plan_id, exec_status, card_ids_json FROM plans WHERE handoff_status='accepted' "
                            "AND status='executing'")
        for p in live:
            try:
                r = await self.ctrl.get(f"{self.s.controller_url}/v1/plans/{p['plan_id']}")
                self.ctrl_ok = True
            except httpx.HTTPError:
                self.ctrl_ok = False
                return
            if r.status_code != 200:
                continue
            d = r.json()
            st = d.get("status")
            steps = [{k: s.get(k) for k in ("step_name", "status", "idempotency_key", "attempts", "started_tick",
                                            "done_tick", "detail", "receipts")} for s in d.get("steps", [])]
            exec_json = {"status": st, "error": d.get("error"), "started_tick": d.get("started_tick"),
                         "finished_tick": d.get("finished_tick"), "steps": steps}
            upd: dict[str, Any] = {"exec_status": st, "exec_json": exec_json, "updated_at": time.time()}
            if st in CONTROLLER_TERMINAL:
                final = {"done": "done", "failed": "failed", "aborted": "aborted", "expired": "failed",
                         "rejected": "failed"}[st]
                upd["status"] = final
                for cid in p.get("card_ids") or []:
                    self.store.update("cards", "card_id", cid, {"status": "done" if final == "done" else "failed"})
                self.store.approval(self.tick, "controller", "plan", p["plan_id"], f"exec_{st}",
                                    (d.get("error") or "")[:300])
                self.store.event(self.tick, "plan_" + final, f"{p['plan_id']} {st}" +
                                 (f": {d.get('error')}" if d.get("error") else ""),
                                 "info" if final == "done" else "warning", p["plan_id"])
            prev = self.store.plan(p["plan_id"])
            if prev.get("exec") != exec_json or "status" in upd:
                self.store.update("plans", "plan_id", p["plan_id"], upd)
                self.hub.publish("plans", {"plan_id": p["plan_id"], "exec_status": st})
                self.hub.publish("cards", {})

    # ================================================================== human actions on cards / ideas
    async def approve_card(self, card_id: str, actor: str, note: str = "", confirm: str | None = None) -> dict:
        c = self.store.card(card_id)
        if not c:
            raise KeyError(card_id)
        if c["status"] not in OPEN_CARD_STATUSES:
            raise ValueError(f"card is {c['status']}")
        if not actor.strip():
            raise PermissionError("say who you are (any teammate can approve)")
        tick = self.tick or 0
        if c["expires_tick"] is not None and c["expires_tick"] < tick:
            raise ValueError(f"card deadline (tick {c['expires_tick']}) has passed")
        if c.get("plan_id"):
            plan = self.store.plan(c["plan_id"])
            if plan and plan["status"] == "awaiting_approval":
                self.store.approval(tick, actor, "card", card_id, "approve", note or f"via plan {plan['plan_id']}")
                await self.approve_plan(plan["plan_id"], actor, note=note, confirm=confirm)
                return {"card": self.store.card(card_id), "plan_id": plan["plan_id"], "path": "approved linked plan"}
        acts = c.get("proposed_actions") or []
        if not acts and c["kind"] in ("finding", "prediction"):
            self.store.update("cards", "card_id", card_id, {"status": "done", "decided_by": actor,
                                                            "decided_at": time.time(), "decision_note": note or "acknowledged"})
            self.store.approval(tick, actor, "card", card_id, "acknowledge", note)
            self.hub.publish("cards", {"card_id": card_id})
            self.hub.publish("approvals", {})
            return {"card": self.store.card(card_id), "plan_id": None, "path": "acknowledged (information only)"}
        if acts and not self.validator.validate_all(acts):
            draft = {"title": c["title"], "mission_id": card_id.replace("card-", "m-"),
                     "rationale": f"Direct execution of the actions on {card_id}, approved by {actor}. {c['summary']}",
                     "steps": [{"step_name": "execute", "preconditions": [], "actions": acts}],
                     "abort_if": [], "downside_usd": (c.get("estimate") or {}).get("downside_usd"),
                     "est_nev_delta_usd": (c.get("estimate") or {}).get("est_nev_delta_usd")}
            if any(a.get("kind") == "launch_transit" for a in acts):
                draft["steps"][0]["preconditions"] = ["home_weather.clearance == 'clear'"]
            pid = self.create_plan(draft, source="card", run_id=c.get("run_id"), card_ids=[card_id])
            p = self.store.plan(pid)
            if p["status"] == "awaiting_approval":
                self.store.approval(tick, actor, "card", card_id, "approve", note or f"executes as {pid}")
                await self.approve_plan(pid, actor, note=note, confirm=confirm)
            return {"card": self.store.card(card_id), "plan_id": pid, "path": "direct plan from card actions"}
        # no concrete actions: approve in principle, ask the coordinator for a plan (humans approve that plan too)
        self.store.update("cards", "card_id", card_id, {"status": "planned", "decided_by": actor,
                                                        "decided_at": time.time(), "decision_note": note})
        self.store.approval(tick, actor, "card", card_id, "approve_in_principle", note or "coordinator asked for a plan")
        self.wake_coordinator(f"{actor} approved {card_id} in principle: draft a plan", human=True,
                              focus={"card_id": card_id, "question": note or "Draft a concrete plan for this card.",
                                     "asked_by": actor})
        self.hub.publish("cards", {"card_id": card_id})
        self.hub.publish("approvals", {})
        return {"card": self.store.card(card_id), "plan_id": None, "path": "coordinator drafting a plan"}

    def reject_card(self, card_id: str, actor: str, note: str = "") -> dict:
        c = self.store.card(card_id)
        if not c:
            raise KeyError(card_id)
        if c["status"] not in OPEN_CARD_STATUSES:
            raise ValueError(f"card is {c['status']}")
        tick = self.tick or 0
        self.store.update("cards", "card_id", card_id, {"status": "rejected", "decided_by": actor,
                                                        "decided_at": time.time(), "decision_note": note})
        if c.get("plan_id"):
            p = self.store.plan(c["plan_id"])
            if p and p["status"] == "awaiting_approval":
                self.store.update("plans", "plan_id", p["plan_id"], {"status": "rejected", "approved_by": actor})
        self.store.approval(tick, actor, "card", card_id, "reject", note)
        self.hub.publish("cards", {"card_id": card_id})
        self.hub.publish("plans", {})
        self.hub.publish("approvals", {})
        return self.store.card(card_id)

    def ask_coordinator(self, card_id: str, actor: str, question: str) -> None:
        c = self.store.card(card_id)
        if not c:
            raise KeyError(card_id)
        self.store.approval(self.tick, actor, "card", card_id, "ask_coordinator", question)
        self.wake_coordinator(f"{actor} asked about {card_id}", human=True,
                              focus={"card_id": card_id, "question": question, "asked_by": actor})
        self.hub.publish("approvals", {})

    def submit_idea(self, author: str, text: str, category: str = "infra") -> dict:
        tick = self.tick or 0
        n = (self.store.scalar("SELECT COUNT(*) FROM ideas") or 0) + 1
        idea_id = f"idea-{n:03d}"
        self.store.insert("ideas", {"idea_id": idea_id, "author": author, "text": text, "created_at": time.time(),
                                    "tick": tick, "status": "new"})
        draft = CardDraft(kind="plan_request", category=category if category else "infra",
                          title=f"Idea from {author}: {text[:120]}", summary=text[:1200],
                          recommended_action="Coordinator: flesh this out into a full plan.",
                          evidence=[{"source": "human idea", "db_ref": f"ideas:idea_id={idea_id}", "value": text[:200],
                                     "observed_tick": tick}],
                          urgency="lt_600_ticks", dedupe_key=f"idea:{idea_id}")
        _, cid = self.ingest_card(draft, "human", None, None, source_agent=f"human:{author}")
        self.store.update("ideas", "idea_id", idea_id, {"card_id": cid})
        self.store.approval(tick, author, "idea", idea_id, "submit", text[:300])
        self.wake_coordinator(f"idea {idea_id} from {author}", human=True, focus={"idea_id": idea_id})
        self.hub.publish("ideas", {"idea_id": idea_id})
        return self.store.one("SELECT * FROM ideas WHERE idea_id=?", (idea_id,))

    def run_agent_now(self, agent: str, actor: str) -> None:
        if agent not in self.s.agents:
            raise KeyError(agent)
        if agent == "coordinator":
            self.wake_coordinator(f"manual run by {actor}", human=True)
            return
        if agent in self.busy:
            raise ValueError("agent is already queued or running")
        if self._shadow_capped():
            raise ValueError("shadow spend cap reached")
        self.store.approval(self.tick, actor, "agent", agent, "run_now", "")
        self._start_run(agent, f"manual:{actor}", [], PRIO_HUMAN + 2)

    # ================================================================== expiry
    def _expire(self, tick: int) -> None:
        stale = self.store.q(f"SELECT card_id FROM cards WHERE expires_tick < ? AND status IN "
                             f"({','.join('?' * len(OPEN_CARD_STATUSES))})", (tick, *OPEN_CARD_STATUSES))
        for c in stale:
            self.store.update("cards", "card_id", c["card_id"], {"status": "expired", "updated_at": time.time()})
            self.store.approval(tick, "system", "card", c["card_id"], "expire", "deadline passed, nothing executed")
        plans = self.store.q("SELECT plan_id FROM plans WHERE status='awaiting_approval' AND expires_tick < ?", (tick,))
        for p in plans:
            self.store.update("plans", "plan_id", p["plan_id"], {"status": "expired", "updated_at": time.time()})
            self.store.approval(tick, "system", "plan", p["plan_id"], "expire", "not approved before its deadline")
        if stale or plans:
            self.hub.publish("cards", {"expired": len(stale)})
            self.hub.publish("plans", {"expired": len(plans)})
            self.hub.publish("approvals", {})

    # ================================================================== budget
    def spend_by_line(self) -> dict[str, float]:
        col = "usd" if self.s.budget_basis == "actual" else "would_usd"
        out = {line: 0.0 for line in self.s.budget.get("lines", {})}
        for r in self.store.q(f"SELECT budget_line, SUM({col}) AS s FROM llm_calls GROUP BY budget_line"):
            out[r["budget_line"]] = out.get(r["budget_line"], 0.0) + float(r["s"] or 0)
        for r in self.store.q("SELECT line, SUM(usd) AS s FROM manual_spend GROUP BY line"):
            out[r["line"]] = out.get(r["line"], 0.0) + float(r["s"] or 0)
        return out

    def budget_state(self, line: str) -> dict:
        cap = float(self.s.budget.get("lines", {}).get(line, 0) or 0)
        spent = self.spend_by_line().get(line, 0.0)
        soft = cap > 0 and spent >= cap * float(self.s.budget.get("soft_frac", 0.8))
        hard = cap > 0 and spent >= cap * float(self.s.budget.get("hard_frac", 1.0))
        return {"line": line, "cap": cap, "spent": spent, "soft": soft, "hard": hard}

    def _budget_alert(self, line: str) -> None:
        if line not in self._budget_alerted:
            self._budget_alerted.add(line)
            self.store.event(self.tick, "budget_hard_limit", f"budget line '{line}' hit its cap: its agents are "
                             "disabled until a human raises the cap", "high", line)
            self.hub.publish("notify", {"budget_line": line})

    def budget_summary(self, compact: bool = False) -> dict:
        lines = [self.budget_state(line) for line in self.s.budget.get("lines", {})]
        total = sum(x["spent"] for x in lines)
        actual = float(self.store.scalar("SELECT COALESCE(SUM(usd),0) FROM llm_calls") or 0)
        would = float(self.store.scalar("SELECT COALESCE(SUM(would_usd),0) FROM llm_calls") or 0)
        manual = float(self.store.scalar("SELECT COALESCE(SUM(usd),0) FROM manual_spend") or 0)
        d = {"basis": self.s.budget_basis, "total_cap": float(self.s.budget.get("total_usd", 500)),
             "spent_total": total, "llm_actual_usd": actual, "llm_would_usd": would, "manual_usd": manual,
             "lines": lines}
        if compact:
            return {"basis": d["basis"], "spent_total": round(total, 4), "total_cap": d["total_cap"],
                    "lines": {x["line"]: [round(x["spent"], 4), x["cap"]] for x in lines}}
        return d

    def ledger(self) -> dict:
        per_agent = self.store.q(
            "SELECT agent, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, SUM(cached_tokens) AS cached_tokens, "
            "SUM(cache_write_tokens) AS cache_write_tokens, SUM(output_tokens) AS output_tokens, SUM(usd) AS usd, "
            "SUM(would_usd) AS would_usd, MIN(started_at) AS first_at, MAX(finished_at) AS last_at, "
            "AVG(latency_ms) AS avg_latency_ms, SUM(1-ok) AS errors FROM llm_calls GROUP BY agent ORDER BY agent")
        now = time.time()
        for r in per_agent:
            hour = self.store.one("SELECT COALESCE(SUM(usd),0) AS u, COALESCE(SUM(would_usd),0) AS w FROM llm_calls "
                                  "WHERE agent=? AND finished_at >= ?", (r["agent"], now - 3600))
            span_h = max(1 / 60, ((r["last_at"] or now) - (r["first_at"] or now)) / 3600)
            r["usd_last_hour"], r["would_usd_last_hour"] = hour["u"], hour["w"]
            r["usd_per_hour_avg"], r["would_usd_per_hour_avg"] = (r["usd"] or 0) / span_h, (r["would_usd"] or 0) / span_h
            r["match_day_model"] = self.s.agents.get(r["agent"]).model_anthropic if r["agent"] in self.s.agents else None
        per_model = self.store.q("SELECT model, would_model, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, "
                                 "SUM(cached_tokens) AS cached_tokens, SUM(output_tokens) AS output_tokens, "
                                 "SUM(usd) AS usd, SUM(would_usd) AS would_usd FROM llm_calls GROUP BY model, would_model")
        per_hour = self.store.q("SELECT CAST(started_at/3600 AS INTEGER)*3600 AS hour, agent, SUM(usd) AS usd, "
                                "SUM(would_usd) AS would_usd, COUNT(*) AS calls FROM llm_calls "
                                "WHERE started_at IS NOT NULL GROUP BY hour, agent ORDER BY hour")
        totals = self.store.one("SELECT COUNT(*) AS calls, COALESCE(SUM(input_tokens),0) AS input_tokens, "
                                "COALESCE(SUM(cached_tokens),0) AS cached_tokens, COALESCE(SUM(output_tokens),0) AS "
                                "output_tokens, COALESCE(SUM(usd),0) AS usd, COALESCE(SUM(would_usd),0) AS would_usd "
                                "FROM llm_calls")
        return {"per_agent": per_agent, "per_model": per_model, "per_hour": per_hour, "totals": totals,
                "manual": self.store.q("SELECT * FROM manual_spend ORDER BY ts DESC"),
                "budget": self.budget_summary(), "provider": self.s.provider}

    # ================================================================== status
    def agents_status(self) -> list[dict]:
        snap = self.queue.snapshot()
        running = {r["agent"] for r in snap["running"]}
        queued = {q["agent"] for q in snap["queued"]}
        spend = {r["agent"]: r for r in self.store.q("SELECT agent, SUM(usd) AS usd, SUM(would_usd) AS would_usd, "
                                                       "COUNT(*) AS calls FROM llm_calls GROUP BY agent")}
        out = []
        for name, a in self.s.agents.items():
            st = self.store.one("SELECT * FROM agent_state WHERE agent=?", (name,)) or {}
            b = self.budget_state(a.budget_line)
            if not st.get("enabled"):
                status = "disabled"
            elif b["hard"]:
                status = "budget_stop"
            elif name in running:
                status = "running"
            elif name in queued:
                status = "queued"
            elif name in self.busy:
                status = "preparing"
            else:
                status = "idle"
            last = self.store.one("SELECT run_id, status, tick, finished_at, latency_ms, trigger_kind, result_json, "
                                  "error FROM runs WHERE agent=? ORDER BY enqueued_at DESC LIMIT 1", (name,))
            hb = self.heartbeat_for(name)
            nxt = st.get("next_heartbeat_tick")
            pend = st.get("pending") or []
            out.append({
                "agent": name, "title": a.title, "role": a.role, "status": status, "enabled": bool(st.get("enabled")),
                "model": self.s.model_for(name), "match_day_model": a.model_anthropic,
                "heartbeat_ticks": hb, "next_heartbeat_tick": nxt,
                "ticks_to_heartbeat": (nxt - self.tick) if (nxt is not None and self.tick is not None) else None,
                "triggers": a.triggers, "pending_triggers": len(pend),
                "pending_kinds": sorted({p["kind"] for p in pend}), "watches": a.watches,
                "last_run": last, "budget_line": a.budget_line, "budget_soft": b["soft"],
                "spend_usd": (spend.get(name) or {}).get("usd") or 0.0,
                "would_usd": (spend.get(name) or {}).get("would_usd") or 0.0,
                "calls": (spend.get(name) or {}).get("calls") or 0,
                "coordinator_pending": len(self._coord_wakes) if a.role == "coordinator" else None,
            })
        return out

    def status(self) -> dict:
        memo = self.store.kv_get("coordinator_memo")
        return {
            "tick": self.tick, "tick_ms": self.tick_ms, "provider": self.s.provider, "shadow": self.s.shadow,
            "shadow_usd_left": self._shadow_left(), "hands_off": self.hands_off_status(),
            "local_model": self.s.local_model if self.s.provider == "local" else None,
            "mc_ok": self.mc_ok, "mc_url": self.s.mc_url, "mc_ui_url": self.s.mc_ui_url, "mc_error": self.mc.last_error,
            "controller_ok": self.ctrl_ok, "controller_url": self.s.controller_url,
            "schema_source": self.validator.source, "runtime": self.s.runtime,
            "queue": self.queue.snapshot(), "agents": self.agents_status(), "budget": self.budget_summary(),
            "coordinator_memo": memo, "uptime_s": time.time() - self.started_at,
        }
