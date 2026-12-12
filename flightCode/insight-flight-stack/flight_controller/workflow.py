"""Durable mission workflows: the interface the team codes against, plus a SQLite fallback.

Vendored from research/durable/durable_workflow.py (workstream B) with one change: SqliteWorkflow takes a
`transitions` table so the controller can use its own launch-mission states (controller/missions.py).

Nothing here calls Durable Intelligence. Their match-day API is undocumented as of 2026-12-11,
so remote integration goes in one of two places once the starter repo is available:

  1. Mirror (recommended): pass `on_event=` to SqliteWorkflow and forward each event to Durable.
     SQLite stays the source of truth, so a Durable outage never blocks a mission.
  2. Replace: write `durable_adapter.DurableApiWorkflow` with the methods of `DurableWorkflow`
     and set DURABLE_BACKEND=durable.

Stdlib only. One instance per process; not shared across threads.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass
from typing import Callable, Protocol

# state -> states it may move to. Based on the hybrid-swarm cookbook's states, plus pad building.
MISSION_TRANSITIONS: dict[str, set[str]] = {
    "PLANNED": {"PAD_BUILDING", "PAD_READY", "FAILED"},
    "PAD_BUILDING": {"PAD_READY", "FAILED"},
    "PAD_READY": {"FUELED", "FAILED"},
    "FUELED": {"AWAITING_WEATHER", "LAUNCHED", "FAILED"},
    "AWAITING_WEATHER": {"LAUNCHED", "FAILED"},
    "LAUNCHED": {"IN_TRANSIT", "ARRIVED", "FAILED"},
    "IN_TRANSIT": {"ARRIVED", "FAILED"},
    "ARRIVED": {"DEPLOYED", "FAILED"},
    "DEPLOYED": set(),
    "FAILED": set(),
}
TERMINAL = {state for state, nexts in MISSION_TRANSITIONS.items() if not nexts}


@dataclass(frozen=True)
class Snapshot:
    workflow_id: str
    state: str
    data: dict


@dataclass(frozen=True)
class Intent:
    """An action batch that was saved BEFORE being sent. Re-send it verbatim after a crash."""

    idempotency_key: str
    actions: list[dict]


class DurableWorkflow(Protocol):
    def start(self, workflow_id: str, data: dict | None = None) -> Snapshot:
        """Create a mission in PLANNED. Calling again returns the existing one."""
        ...

    def get(self, workflow_id: str) -> Snapshot | None: ...

    def active(self) -> list[Snapshot]:
        """Missions not yet DEPLOYED or FAILED. Call on boot to resume."""
        ...

    def intent(self, workflow_id: str, step: str, actions: list[dict]) -> Intent:
        """Save the batch for this step, or return the one already saved."""
        ...

    def advance(self, workflow_id: str, to_state: str, event_id: str, evidence: dict) -> bool:
        """Move state because of a verified stream packet; event_id = "<stream_epoch>:<seq>".
        Returns False (and changes nothing) for a replayed packet or an illegal transition."""
        ...

    def retry(self, workflow_id: str, step: str, reason: str) -> None:
        """Allow a new idempotency key for this step. Only after a receipt with ok=false."""
        ...

    def history(self, workflow_id: str) -> list[dict]:
        """Ordered trace of everything that happened. Show this to the judges."""
        ...


class SqliteWorkflow:
    def __init__(self, path: str = "workflows.db", on_event: Callable[[dict], None] | None = None,
                 transitions: dict[str, set[str]] | None = None):
        self.on_event = on_event
        self.transitions = transitions or MISSION_TRANSITIONS
        self.terminal = {s for s, nxt in self.transitions.items() if not nxt}
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS wf(id TEXT PRIMARY KEY, state TEXT NOT NULL, data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS intent(wf TEXT, step TEXT, attempt INTEGER, actions TEXT,
                                              PRIMARY KEY(wf, step, attempt));
            CREATE TABLE IF NOT EXISTS applied(wf TEXT, event_id TEXT, PRIMARY KEY(wf, event_id));
            CREATE TABLE IF NOT EXISTS log(n INTEGER PRIMARY KEY AUTOINCREMENT, wf TEXT, at REAL,
                                           type TEXT, body TEXT);
            """
        )

    def start(self, workflow_id: str, data: dict | None = None) -> Snapshot:
        cur = self.db.execute(
            "INSERT OR IGNORE INTO wf VALUES(?,?,?)", (workflow_id, "PLANNED", json.dumps(data or {}))
        )
        if cur.rowcount:
            self._log(workflow_id, "started", {"data": data or {}})
        return self._require(workflow_id)

    def get(self, workflow_id: str) -> Snapshot | None:
        row = self.db.execute("SELECT id, state, data FROM wf WHERE id=?", (workflow_id,)).fetchone()
        return Snapshot(row[0], row[1], json.loads(row[2])) if row else None

    def active(self) -> list[Snapshot]:
        rows = self.db.execute("SELECT id, state, data FROM wf ORDER BY id").fetchall()
        return [Snapshot(i, s, json.loads(d)) for i, s, d in rows if s not in self.terminal]

    def intent(self, workflow_id: str, step: str, actions: list[dict]) -> Intent:
        self._require(workflow_id)
        attempt = self._attempt(workflow_id, step)
        cur = self.db.execute(
            "INSERT OR IGNORE INTO intent VALUES(?,?,?,?)", (workflow_id, step, attempt, json.dumps(actions))
        )
        saved = self.db.execute(
            "SELECT actions FROM intent WHERE wf=? AND step=? AND attempt=?", (workflow_id, step, attempt)
        ).fetchone()[0]
        key = f"{workflow_id}:{step}:{attempt}"
        if cur.rowcount:
            self._log(workflow_id, "intent", {"key": key, "actions": actions})
        return Intent(key, json.loads(saved))

    def advance(self, workflow_id: str, to_state: str, event_id: str, evidence: dict) -> bool:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            current = self._require(workflow_id).state
            seen = self.db.execute(
                "SELECT 1 FROM applied WHERE wf=? AND event_id=?", (workflow_id, event_id)
            ).fetchone()
            if seen or to_state not in self.transitions[current]:
                self.db.execute("ROLLBACK")
                return False
            self.db.execute("INSERT INTO applied VALUES(?,?)", (workflow_id, event_id))
            self.db.execute("UPDATE wf SET state=? WHERE id=?", (to_state, workflow_id))
            event = self._insert_log(
                workflow_id, "advanced",
                {"from": current, "to": to_state, "event_id": event_id, "evidence": evidence},
            )
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self._emit(event)
        return True

    def retry(self, workflow_id: str, step: str, reason: str) -> None:
        attempt = self._attempt(workflow_id, step)
        # an empty row for attempt+1 would freeze its actions, so record the bump in the log only
        self._log(workflow_id, "retry", {"step": step, "next_attempt": attempt + 1, "reason": reason})

    def set_data(self, workflow_id: str, data: dict) -> None:
        """Merge keys into the mission's data blob (assembly ids, program ids, results)."""
        snap = self._require(workflow_id)
        merged = {**snap.data, **data}
        self.db.execute("UPDATE wf SET data=? WHERE id=?", (json.dumps(merged), workflow_id))

    def all(self) -> list[Snapshot]:
        rows = self.db.execute("SELECT id, state, data FROM wf ORDER BY rowid").fetchall()
        return [Snapshot(i, s, json.loads(d)) for i, s, d in rows]

    def attempt(self, workflow_id: str, step: str) -> int:
        return self._attempt(workflow_id, step)

    def history(self, workflow_id: str) -> list[dict]:
        rows = self.db.execute("SELECT at, type, body FROM log WHERE wf=? ORDER BY n", (workflow_id,))
        return [{"at": at, "type": t, **json.loads(b)} for at, t, b in rows]

    # -- internals --
    def _require(self, workflow_id: str) -> Snapshot:
        snap = self.get(workflow_id)
        if snap is None:
            raise KeyError(f"unknown workflow {workflow_id!r}")
        return snap

    def _attempt(self, workflow_id: str, step: str) -> int:
        rows = self.db.execute("SELECT body FROM log WHERE wf=? AND type='retry'", (workflow_id,))
        return 1 + sum(json.loads(b)["step"] == step for (b,) in rows)

    def _insert_log(self, workflow_id: str, type_: str, body: dict) -> dict:
        at = time.time()
        self.db.execute(
            "INSERT INTO log(wf, at, type, body) VALUES(?,?,?,?)", (workflow_id, at, type_, json.dumps(body))
        )
        return {"workflow_id": workflow_id, "at": at, "type": type_, **body}

    def _log(self, workflow_id: str, type_: str, body: dict) -> None:
        self._emit(self._insert_log(workflow_id, type_, body))

    def _emit(self, event: dict) -> None:
        if self.on_event:
            try:
                self.on_event(event)
            except Exception as exc:  # the mirror is best-effort; never break the mission
                print(f"workflow mirror failed: {exc!r}")


def open_workflow(path: str = "workflows.db") -> DurableWorkflow:
    if os.environ.get("DURABLE_BACKEND", "sqlite") == "durable":
        from durable_adapter import DurableApiWorkflow  # written on match day

        return DurableApiWorkflow()
    return SqliteWorkflow(path)
