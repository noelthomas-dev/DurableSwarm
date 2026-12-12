"""Bot base class. Bots are ordinary companies (registered like teams, `is_bot=True`) that submit
actions through the same queue and validation as REST callers (`engine.queue.enqueue`). They act in
an `after_tick` callback, so their actions execute at the next tick boundary like everyone else's.
Bots read world state directly (they are organizer-side scripts, not ground segments)."""

from __future__ import annotations

import logging
from pathlib import Path

from ..engine.queue import QueueFull, enqueue
from ..engine.state import Company
from ..engine.world import World
from ..models.actions import ActionBatch

log = logging.getLogger("server_impl.bots")
SCRIPTS = Path(__file__).resolve().parents[1] / "data" / "example_scripts"


def script(name: str) -> str:
    return (SCRIPTS / name).read_text()


class Bot:
    name = "bot"
    home = "earth_cape_canaveral"
    period = 1

    def __init__(self, world: World):
        self.world = world
        self.co: Company = world.register_company(self.name, email="bot@spacerace.invalid", members=["bot"],
                                                  is_bot=True, home=self.home)
        self.state: dict = {}

    def submit(self, actions: list[dict], key: str | None = None) -> bool:
        try:
            batch = ActionBatch.model_validate({"actions": actions, "idempotency_key": key})
            enqueue(self.world, self.co, batch)
            return True
        except QueueFull:
            return False
        except Exception:
            log.exception("%s submitted an invalid batch", self.name)
            return False

    def receipts(self, since_tick: int) -> list[dict]:
        return [p["data"] for p in self.co.private_events if p["kind"] == "action_receipt" and p["tick"] >= since_tick]

    def on_tick(self, world: World) -> None:
        self.world = world
        if world.tick % self.period == 0:
            self.act()

    def act(self) -> None:  # pragma: no cover - overridden
        pass
