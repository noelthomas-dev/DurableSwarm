"""SQLite (WAL) store. One writer connection guarded by a lock; readers open their own connections."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

SCHEMA = (Path(__file__).with_name("schema.sql")).read_text()


def dumps(v: Any) -> str:
    return json.dumps(v, separators=(",", ":"), default=str)


def connect(path: Path | str, readonly: bool = False) -> sqlite3.Connection:
    p = str(path)
    if readonly and p != ":memory:":
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, check_same_thread=False, timeout=10)
    else:
        conn = sqlite3.connect(p, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = connect(path)
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    # ---------- generic ----------
    def reader(self) -> sqlite3.Connection:
        return connect(self.path)

    def execute(self, sql: str, params: Iterable = ()) -> sqlite3.Cursor:
        with self.lock:
            cur = self.conn.execute(sql, tuple(params))
            self.conn.commit()
            return cur

    def query(self, sql: str, params: Iterable = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    def one(self, sql: str, params: Iterable = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    # ---------- cursor / epochs ----------
    def get_cursor(self) -> tuple[int, int] | None:
        r = self.one("SELECT stream_epoch, last_seq FROM stream_cursor WHERE id = 1")
        return (r["stream_epoch"], r["last_seq"]) if r else None

    def set_cursor(self, epoch: int, last_seq: int, conn: sqlite3.Connection | None = None) -> None:
        c = conn or self.conn
        c.execute("INSERT INTO stream_cursor (id, stream_epoch, last_seq, updated_at) VALUES (1, ?, ?, ?) "
                  "ON CONFLICT(id) DO UPDATE SET stream_epoch=excluded.stream_epoch, last_seq=excluded.last_seq, "
                  "updated_at=excluded.updated_at", (epoch, last_seq, time.time()))
        if conn is None:
            self.conn.commit()

    def record_epoch(self, epoch: int, hello: dict, prev_epoch: int | None, prev_seq: int | None) -> bool:
        with self.lock:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO stream_epochs (stream_epoch, first_seen_at, previous_epoch, previous_last_seq, hello_json) "
                "VALUES (?, ?, ?, ?, ?)", (epoch, time.time(), prev_epoch, prev_seq, dumps(hello)))
            self.conn.commit()
            return cur.rowcount > 0

    def record_gap(self, epoch: int, from_seq: int, to_seq: int, reason: str, tick: int | None) -> int:
        with self.lock:
            cur = self.conn.execute(
                "INSERT INTO stream_gaps (stream_epoch, from_seq, to_seq, reason, detected_at, detected_tick) VALUES (?,?,?,?,?,?)",
                (epoch, from_seq, to_seq, reason, time.time(), tick))
            self.conn.commit()
            return int(cur.lastrowid)

    def resolve_gap(self, gap_id: int) -> dict:
        """Count how many seqs of the gap are now in stream_packets; mark the rest unrecoverable."""
        with self.lock:
            g = self.conn.execute("SELECT * FROM stream_gaps WHERE id = ?", (gap_id,)).fetchone()
            if not g:
                return {}
            have = self.conn.execute("SELECT COUNT(*) FROM stream_packets WHERE stream_epoch=? AND seq BETWEEN ? AND ?",
                                     (g["stream_epoch"], g["from_seq"], g["to_seq"])).fetchone()[0]
            want = g["to_seq"] - g["from_seq"] + 1
            self.conn.execute("UPDATE stream_gaps SET recovered_count=?, unrecoverable=? WHERE id=?",
                              (have, 1 if have < want else 0, gap_id))
            self.conn.commit()
            return {"id": gap_id, "missing": want, "recovered": have}

    STREAM_TABLES = ("stream_packets", "telemetry_pulses", "assembly_vitals", "action_receipts", "commands_queued", "flights",
                     "flight_trace", "order_fills", "events", "dms", "geoscans", "geoscan_cells", "assay_discoveries",
                     "stream_gaps", "stream_epochs")

    def archive_epoch(self, epoch: int) -> int:
        """The server restarted seq numbering WITHOUT a new stream_epoch: move the old rows to a negative archive
        epoch id so (stream_epoch, seq) stays unique. Returns the archive id."""
        with self.lock:
            lo = self.conn.execute("SELECT MIN(stream_epoch) FROM stream_epochs").fetchone()[0]
            aid = min(-1, (lo or 0) - 1)
            for t in self.STREAM_TABLES:
                self.conn.execute(f"UPDATE {t} SET stream_epoch=? WHERE stream_epoch=?", (aid, epoch))
            self.conn.commit()
            return aid

    def seq_present(self, epoch: int, seq: int) -> bool:
        return self.one("SELECT 1 AS x FROM stream_packets WHERE stream_epoch=? AND seq=?", (epoch, seq)) is not None

    def contiguous_from(self, epoch: int, last_seq: int) -> int:
        """Advance last_seq over packets already persisted (e.g. by an overlapping backfill)."""
        with self.lock:
            rows = self.conn.execute("SELECT seq FROM stream_packets WHERE stream_epoch=? AND seq > ? ORDER BY seq LIMIT 5000",
                                     (epoch, last_seq)).fetchall()
        for (s,) in rows:
            if s == last_seq + 1:
                last_seq = s
            else:
                break
        return last_seq

    # ---------- triggers / kv ----------
    def trigger(self, kind: str, ref: str | None, tick: int | None, summary: str, severity: str = "info",
                payload: Any = None, conn: sqlite3.Connection | None = None) -> None:
        c = conn or self.conn
        c.execute("INSERT INTO triggers (tick, created_at, kind, ref, severity, summary, payload_json) VALUES (?,?,?,?,?,?,?)",
                  (tick, time.time(), kind, ref, severity, summary, dumps(payload) if payload is not None else None))
        if conn is None:
            self.conn.commit()

    def kv_set(self, key: str, value: Any) -> None:
        with self.lock:
            self.conn.execute("INSERT INTO kv (key, value_json, updated_at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET "
                              "value_json=excluded.value_json, updated_at=excluded.updated_at", (key, dumps(value), time.time()))
            self.conn.commit()

    def kv_get(self, key: str, default: Any = None) -> Any:
        r = self.one("SELECT value_json FROM kv WHERE key = ?", (key,))
        return json.loads(r["value_json"]) if r else default
