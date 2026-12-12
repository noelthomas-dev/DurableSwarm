"""Action execution: one module per action domain (mirrors docs_actions §4).

`HANDLERS[kind]` maps each of the 48 action kinds to a handler
`fn(world, company, action) -> dict | Awaitable[dict]`. A handler returns a
dict with at least `summary` (and optionally `created_id` plus extra keys) or
raises `ActionError`. `execute()` turns that into an `action_receipt` packet.

Off-Earth store-and-forward: if the action targets an assembly at an
off-Earth node whose link tier is not `high_gain_pass`, `execute()` parks
it in the company's command_queue, emits `action_receipt` (with command_id,
target_node, queued_for_pass_tick, execute_tick) and `command_queued`, and the
tick pipeline runs it at `execute_tick`.
"""

from __future__ import annotations

import inspect
import logging

from ..state import Company, QueuedCommand
from ..world import ActionError, World
from . import astrogation, manufacturing, markets, p2p, software, spaceports, vehicle

log = logging.getLogger("server_impl.actions")

HANDLERS: dict = {}
for _mod in (vehicle, software, spaceports, manufacturing, astrogation, markets, p2p):
    HANDLERS.update(_mod.HANDLERS)

_ASSEMBLY_FIELDS = ("assembly_id", "primary_assembly_id", "spacecraft_id", "shipyard_assembly_id", "from_assembly_id")


def target_node_of(world: World, co: Company, action) -> str | None:
    for f in _ASSEMBLY_FIELDS:
        ref = getattr(action, f, None)
        if ref:
            try:
                return world.find_assembly(co, ref).node_id
            except ActionError:
                return None
    return None


def _receipt(world: World, co: Company, ok: bool, summary: str, created_id=None, **extra) -> dict:
    data = {"company_id": co.company_id, "ok": ok, "summary": summary, "created_id": created_id, "tick": world.tick}
    data.update(extra)
    world.emit(co.company_id, "action_receipt", data)
    return data


async def execute(world: World, co: Company, action, *, from_queue: bool = False) -> dict:
    kind = action.kind
    handler = HANDLERS.get(kind)
    if handler is None:
        return _receipt(world, co, False, f"{kind}: not implemented", kind=kind)

    if not from_queue and kind != "cancel_queued_command":
        node_id = target_node_of(world, co, action)
        if node_id and world.is_off_earth(node_id):
            from .common import link_for_node
            link = link_for_node(world, co, node_id)
            if link["link_tier"] != "high_gain_pass":
                cmd_id = world.new_id("cmd")
                pass_tick = int(link.get("next_pass_tick") or (world.tick + 1))
                exec_tick = pass_tick + int(link.get("light_lag_ticks") or 0)
                co.command_queue[cmd_id] = QueuedCommand(command_id=cmd_id, company_id=co.company_id, action=action,
                                                         target_node=node_id, queued_tick=world.tick,
                                                         queued_for_pass_tick=pass_tick, execute_tick=exec_tick)
                rec = _receipt(world, co, True, f"{kind} queued for {node_id} ({link['link_tier']}); uplink at tick {pass_tick}",
                               cmd_id, kind=kind, command_id=cmd_id, target_node=node_id,
                               queued_for_pass_tick=pass_tick, execute_tick=exec_tick)
                world.emit(co.company_id, "command_queued", {"command_id": cmd_id, "target_node": node_id,
                                                             "queued_tick": world.tick, "queued_for_pass_tick": pass_tick,
                                                             "execute_tick": exec_tick})
                return rec
    try:
        res = handler(world, co, action)
        if inspect.isawaitable(res):
            res = await res
        res = dict(res or {})
        summary = res.pop("summary", f"{kind} ok")
        created = res.pop("created_id", None)
        return _receipt(world, co, True, summary, created, kind=kind, **res)
    except ActionError as e:
        return _receipt(world, co, False, f"{kind} rejected: {e}", kind=kind)
    except Exception as e:  # defensive: a handler bug must not kill the tick loop
        log.exception("handler %s crashed", kind)
        return _receipt(world, co, False, f"{kind} failed: internal error {type(e).__name__}: {e}", kind=kind)
