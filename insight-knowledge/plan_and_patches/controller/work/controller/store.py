"""SQLite (WAL) store shared by the stream thread, the control loop and the HTTP plan endpoint.

Tables
  packets(epoch, seq, tick, kind, data)   every CompanyStreamPacket, unique on (stream_epoch, seq)
  control(kind, data)                      hello / stream_lagged / gap records
  kv(k, v)                                 cursors and small state (JSON values)
  pending(...)                             every action we sent, matched FIFO to action_receipt packets
  plans(...), plan_steps(...)              approved plans handed to us by humans / agent-ops
  timeline(...)                            human-readable mission log (tick, cash, message)
Each thread opens its own Store (sqlite connections are not shared across threads).
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS packets(id INTEGER PRIMARY KEY AUTOINCREMENT, epoch INTEGER NOT NULL, seq INTEGER NOT NULL,
    tick INTEGER, kind TEXT NOT NULL, data TEXT NOT NULL, received_at REAL NOT NULL, UNIQUE(epoch, seq));
CREATE INDEX IF NOT EXISTS packets_kind ON packets(kind, id);
CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, kind TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pending(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, idx INTEGER NOT NULL,
    kind TEXT NOT NULL, action TEXT NOT NULL, owner TEXT NOT NULL, submitted_at REAL, submit_tick INTEGER,
    status TEXT NOT NULL DEFAULT 'new', receipt_epoch INTEGER, receipt_seq INTEGER, receipt_tick INTEGER,
    ok INTEGER, summary TEXT, created_id TEXT, UNIQUE(key, idx));
CREATE INDEX IF NOT EXISTS pending_status ON pending(status, id);
CREATE TABLE IF NOT EXISTS plans(plan_id TEXT PRIMARY KEY, received_at REAL, source TEXT, status TEXT NOT NULL,
    body TEXT NOT NULL, error TEXT, started_tick INTEGER, start_cash REAL, finished_tick INTEGER);
CREATE TABLE IF NOT EXISTS plan_steps(plan_id TEXT, step_name TEXT, ord INTEGER, status TEXT NOT NULL,
    key TEXT, attempts INTEGER DEFAULT 0, started_tick INTEGER, done_tick INTEGER, detail TEXT,
    PRIMARY KEY(plan_id, step_name));
CREATE TABLE IF NOT EXISTS timeline(id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, tick INTEGER, cash REAL,
    kind TEXT, msg TEXT, data TEXT);
"""


class Store:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path, isolation_level=None, timeout=10.0, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)

    # -- kv
    def get(self, k: str, default=None):
        row = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, k: str, v) -> None:
        self.db.execute("INSERT INTO kv(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                        (k, json.dumps(v)))

    # -- stream
    def add_packet(self, epoch: int, pkt: dict) -> bool:
        cur = self.db.execute(
            "INSERT OR IGNORE INTO packets(epoch, seq, tick, kind, data, received_at) VALUES(?,?,?,?,?,?)",
            (epoch, pkt["seq"], pkt.get("tick"), pkt["kind"], json.dumps(pkt.get("data", {})), time.time()))
        return cur.rowcount == 1

    def add_control(self, kind: str, data: dict) -> None:
        self.db.execute("INSERT INTO control(at, kind, data) VALUES(?,?,?)", (time.time(), kind, json.dumps(data)))

    def packets_after(self, rowid: int, limit: int = 2000) -> list[dict]:
        rows = self.db.execute("SELECT id, epoch, seq, tick, kind, data FROM packets WHERE id>? ORDER BY id LIMIT ?",
                               (rowid, limit)).fetchall()
        return [{"id": r[0], "epoch": r[1], "seq": r[2], "tick": r[3], "kind": r[4], "data": json.loads(r[5])}
                for r in rows]

    def max_seq(self, epoch: int) -> int:
        row = self.db.execute("SELECT MAX(seq) FROM packets WHERE epoch=?", (epoch,)).fetchone()
        return row[0] or 0

    # -- pending actions
    def add_pending(self, key: str, actions: list[dict], owner: str) -> None:
        for i, a in enumerate(actions):
            self.db.execute("INSERT OR IGNORE INTO pending(key, idx, kind, action, owner) VALUES(?,?,?,?,?)",
                            (key, i, a["kind"], json.dumps(a), owner))

    def mark_sent(self, key: str, tick: int | None, status: str = "sent") -> None:
        self.db.execute("UPDATE pending SET status=?, submitted_at=?, submit_tick=? WHERE key=? AND status IN ('new','sent')",
                        (status, time.time(), tick, key))

    def mark_rejected(self, key: str, error: str) -> None:
        self.db.execute("UPDATE pending SET status='rejected', ok=0, summary=? WHERE key=?", (error[:500], key))

    def oldest_sent(self, kind: str | None) -> dict | None:
        if kind:
            row = self.db.execute("SELECT id, key, idx, kind, owner FROM pending WHERE status='sent' AND kind=? "
                                  "ORDER BY id LIMIT 1", (kind,)).fetchone()
        else:
            row = self.db.execute("SELECT id, key, idx, kind, owner FROM pending WHERE status='sent' ORDER BY id LIMIT 1"
                                  ).fetchone()
        return dict(zip(("id", "key", "idx", "kind", "owner"), row)) if row else None

    def resolve(self, pid: int, pkt: dict) -> None:
        d = pkt["data"]
        self.db.execute("UPDATE pending SET status='done', receipt_epoch=?, receipt_seq=?, receipt_tick=?, ok=?, "
                        "summary=?, created_id=? WHERE id=?",
                        (pkt["epoch"], pkt["seq"], pkt["tick"], 1 if d.get("ok") else 0, d.get("summary"),
                         d.get("created_id"), pid))

    def batch(self, key: str) -> list[dict]:
        rows = self.db.execute("SELECT idx, kind, status, ok, summary, created_id, receipt_tick, receipt_epoch, "
                               "receipt_seq FROM pending WHERE key=? ORDER BY idx", (key,)).fetchall()
        cols = ("idx", "kind", "status", "ok", "summary", "created_id", "receipt_tick", "receipt_epoch", "receipt_seq")
        return [dict(zip(cols, r)) for r in rows]

    # -- timeline
    def log(self, tick: int | None, cash: float | None, kind: str, msg: str, data: dict | None = None) -> None:
        self.db.execute("INSERT INTO timeline(at, tick, cash, kind, msg, data) VALUES(?,?,?,?,?,?)",
                        (time.time(), tick, cash, kind, msg, json.dumps(data or {})))

    def timeline(self, limit: int = 500) -> list[dict]:
        rows = self.db.execute("SELECT at, tick, cash, kind, msg, data FROM timeline ORDER BY id DESC LIMIT ?",
                               (limit,)).fetchall()
        return [{"at": a, "tick": t, "cash": c, "kind": k, "msg": m, "data": json.loads(d)}
                for a, t, c, k, m, d in reversed(rows)]
