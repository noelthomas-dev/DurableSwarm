"""SQLite store (WAL). One connection guarded by a lock; every operation is short.

Tables
  cards            opportunity cards (spec s4) + board fields (score, coordinator rank, decision)
  plans            coordinator / deterministic plans (spec s5) + approval, handoff and execution status
  approved_plans   the executor queue table named in spec s9 (what was handed to the controller, verbatim)
  ideas            plan nuggets typed by teammates
  runs             one row per agent run = a "thread" (prompt, inputs summary, output, tokens, latency, cost)
  llm_calls        one row per HTTP call to a provider (a run may have 2: the original and one repair)
  approvals        decision history (approve / reject / expire / ask / auto / handoff / exec)
  standing_orders  pre-approved envelopes (spec s6)
  manual_spend     budget entries typed by humans (e.g. Claude Code build-phase spend)
  agent_state      scheduler state per agent
  notes            agent-to-agent notes (to_agent 'all' = broadcast; delivered_json = {recipient: tick delivered})
  events           activity feed
  kv               cursors
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS cards (
  card_id TEXT PRIMARY KEY, created_tick INTEGER, expires_tick INTEGER, source_agent TEXT, kind TEXT, category TEXT,
  title TEXT, summary TEXT, recommended_action TEXT, evidence_json TEXT, proposed_actions_json TEXT,
  estimate_json TEXT, confidence REAL, urgency TEXT, approval_class TEXT, approval_reason TEXT, dedupe_key TEXT,
  status TEXT, supersedes_json TEXT DEFAULT '[]', plan_id TEXT, run_id TEXT, validation_error TEXT,
  score REAL DEFAULT 0, coord_rank INTEGER, coord_note TEXT, decided_by TEXT, decided_at REAL, decision_note TEXT,
  version INTEGER DEFAULT 1, created_at REAL, updated_at REAL);
CREATE INDEX IF NOT EXISTS cards_status ON cards(status);
CREATE INDEX IF NOT EXISTS cards_dedupe ON cards(dedupe_key, status);
CREATE TABLE IF NOT EXISTS plans (
  plan_id TEXT PRIMARY KEY, created_tick INTEGER, title TEXT, card_ids_json TEXT, idea_id TEXT, mission_id TEXT,
  rationale TEXT, steps_json TEXT, spend_cap_usd REAL, abort_if_json TEXT, expires_tick INTEGER,
  est_nev_delta_usd REAL, downside_usd REAL, approval_class TEXT, approval_reason TEXT, status TEXT,
  validation_error TEXT, source TEXT, run_id TEXT, approved_by TEXT, approved_at REAL, approved_tick INTEGER,
  authorized_by TEXT, handoff_status TEXT, handoff_at REAL, handoff_error TEXT, exec_status TEXT, exec_json TEXT,
  created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS approved_plans (
  plan_id TEXT PRIMARY KEY, body_json TEXT, approved_by TEXT, approved_at REAL, authorized_by TEXT,
  handed_off_at REAL, handoff_status TEXT);
CREATE TABLE IF NOT EXISTS ideas (
  idea_id TEXT PRIMARY KEY, author TEXT, text TEXT, created_at REAL, tick INTEGER, status TEXT, card_id TEXT,
  plan_id TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, agent TEXT, provider TEXT, model TEXT, would_model TEXT, trigger_kind TEXT,
  trigger_refs_json TEXT, priority INTEGER, status TEXT, tick INTEGER, enqueued_at REAL, started_at REAL,
  finished_at REAL, queue_wait_ms REAL, latency_ms REAL, system_prompt TEXT, user_prompt TEXT,
  inputs_summary TEXT, raw_output TEXT, parsed_json TEXT, error TEXT, repaired INTEGER DEFAULT 0,
  input_tokens INTEGER DEFAULT 0, cached_tokens INTEGER DEFAULT 0, cache_write_tokens INTEGER DEFAULT 0,
  output_tokens INTEGER DEFAULT 0, usd REAL DEFAULT 0, would_usd REAL DEFAULT 0, result_json TEXT);
CREATE INDEX IF NOT EXISTS runs_agent ON runs(agent, enqueued_at);
CREATE TABLE IF NOT EXISTS llm_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, agent TEXT, provider TEXT, model TEXT, would_model TEXT,
  budget_line TEXT, purpose TEXT, started_at REAL, finished_at REAL, latency_ms REAL, ok INTEGER, error TEXT,
  input_tokens INTEGER, cached_tokens INTEGER, cache_write_tokens INTEGER, output_tokens INTEGER,
  usd REAL, would_usd REAL, prompt_text TEXT, response_text TEXT,
  would_input_tokens INTEGER, would_cached_tokens INTEGER, would_cache_write_tokens INTEGER);
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, tick INTEGER, actor TEXT, target_type TEXT, target_id TEXT,
  action TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS standing_orders (
  order_id TEXT PRIMARY KEY, name TEXT, enabled INTEGER, allowed_kinds_json TEXT, param_bounds_json TEXT,
  max_per_hour INTEGER, note TEXT, created_by TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS standing_order_uses (id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT, plan_id TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS manual_spend (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, line TEXT, usd REAL, note TEXT, actor TEXT);
CREATE TABLE IF NOT EXISTS agent_state (
  agent TEXT PRIMARY KEY, enabled INTEGER, disabled_reason TEXT, last_run_tick INTEGER, last_run_at REAL,
  last_status TEXT, last_run_id TEXT, next_heartbeat_tick INTEGER, pending_json TEXT DEFAULT '[]',
  failures_json TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, tick INTEGER, kind TEXT, severity TEXT, message TEXT, ref TEXT);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, tick INTEGER, from_agent TEXT, to_agent TEXT, text TEXT,
  run_id TEXT, delivered_json TEXT DEFAULT '{}');
CREATE INDEX IF NOT EXISTS notes_to ON notes(to_agent, id);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
"""

JSON_COLS = {"evidence_json", "proposed_actions_json", "estimate_json", "supersedes_json", "card_ids_json",
             "steps_json", "abort_if_json", "exec_json", "trigger_refs_json", "parsed_json", "result_json",
             "allowed_kinds_json", "param_bounds_json", "pending_json", "failures_json", "body_json",
             "delivered_json"}


def _decode(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    out = {}
    for k in row.keys():
        v = row[k]
        if k in JSON_COLS:
            nk = k[:-5]
            try:
                out[nk] = json.loads(v) if v else None
            except (TypeError, json.JSONDecodeError):
                out[nk] = v
        else:
            out[k] = v
    return out


def _enc(v: Any) -> Any:
    return json.dumps(v) if isinstance(v, (dict, list, tuple)) else v


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.executescript(SCHEMA)
            for col in ("would_input_tokens", "would_cached_tokens", "would_cache_write_tokens"):   # older DBs
                try:
                    self.db.execute(f"ALTER TABLE llm_calls ADD COLUMN {col} INTEGER")
                except sqlite3.OperationalError:
                    pass

    # ------------------------------------------------------------- generic helpers
    def q(self, sql: str, params=()) -> list[dict]:
        with self.lock:
            return [_decode(r) for r in self.db.execute(sql, params).fetchall()]

    def one(self, sql: str, params=()) -> dict | None:
        with self.lock:
            return _decode(self.db.execute(sql, params).fetchone())

    def scalar(self, sql: str, params=()):
        with self.lock:
            r = self.db.execute(sql, params).fetchone()
            return r[0] if r else None

    def exec(self, sql: str, params=()) -> int:
        with self.lock:
            return self.db.execute(sql, params).rowcount

    def insert(self, table: str, row: dict) -> int:
        cols = list(row)
        with self.lock:
            cur = self.db.execute(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                                  [_enc(row[c]) for c in cols])
            return cur.lastrowid

    def update(self, table: str, key: str, key_val: Any, fields: dict) -> int:
        if not fields:
            return 0
        sets = ",".join(f"{k}=?" for k in fields)
        with self.lock:
            return self.db.execute(f"UPDATE {table} SET {sets} WHERE {key}=?",
                                   [_enc(v) for v in fields.values()] + [key_val]).rowcount

    def kv_get(self, key: str, default=None):
        v = self.scalar("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(v) if v is not None else default

    def kv_set(self, key: str, value) -> None:
        self.exec("INSERT INTO kv(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, json.dumps(value)))

    # ------------------------------------------------------------- domain helpers
    def card(self, card_id: str) -> dict | None:
        return self.one("SELECT * FROM cards WHERE card_id=?", (card_id,))

    def plan(self, plan_id: str) -> dict | None:
        return self.one("SELECT * FROM plans WHERE plan_id=?", (plan_id,))

    def notes_undelivered(self, agent: str, limit: int) -> list[dict]:
        """Notes addressed to `agent` or to 'all' that it has not been shown yet (never its own), oldest first."""
        return self.q("SELECT id, tick, from_agent, to_agent, text FROM notes WHERE to_agent IN (?, 'all') AND "
                      "from_agent != ? AND json_extract(delivered_json, ?) IS NULL ORDER BY id LIMIT ?",
                      (agent, agent, f'$."{agent}"', limit))

    def notes_mark_delivered(self, note_ids: list[int], agent: str, tick: int) -> None:
        with self.lock:
            self.db.executemany("UPDATE notes SET delivered_json=json_set(delivered_json, ?, ?) WHERE id=?",
                                [(f'$."{agent}"', tick, i) for i in note_ids])

    def event(self, tick: int | None, kind: str, message: str, severity: str = "info", ref: str | None = None) -> None:
        self.insert("events", {"ts": time.time(), "tick": tick, "kind": kind, "severity": severity,
                               "message": message[:500], "ref": ref})

    def approval(self, tick: int | None, actor: str, target_type: str, target_id: str, action: str,
                 note: str = "") -> None:
        self.insert("approvals", {"ts": time.time(), "tick": tick, "actor": actor, "target_type": target_type,
                                  "target_id": target_id, "action": action, "note": (note or "")[:1000]})
