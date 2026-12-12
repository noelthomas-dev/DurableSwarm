"""WS /ws/company/stream ingest thread (docs_protocol s4: reconnect state machine).

 * mint a fresh single-use ticket for every (re)connect; pass after_seq = last persisted seq
 * hello: epoch change or latest_seq < stored -> record the reset, start the new epoch from seq 0
 * hello.buffer_evicted_before_seq > stored seq -> log the gap (packets are gone from server RAM)
 * stream_lagged -> backfill over HTTP GET /v1/company/stream?after_seq=N (loop while has_more)
 * dedupe on (stream_epoch, seq); reconnect backoff 0.5 -> 1 -> 2 -> 5 s
"""
from __future__ import annotations

import json
import logging
import threading
import time
from urllib.parse import urlparse

from websockets.sync.client import connect

from controller.api import Api
from controller.store import Store

log = logging.getLogger("controller.stream")
BACKOFF = (0.5, 1.0, 2.0, 5.0)


class StreamIngestor(threading.Thread):
    def __init__(self, api: Api, db_path: str, stop: threading.Event):
        super().__init__(daemon=True, name="stream")
        self.api = api
        self.db_path = db_path
        self.stop = stop
        self.connected = threading.Event()
        self.packets_in = 0

    def _ws_url(self, ticket: str, after_seq: int) -> str:
        u = urlparse(self.api.base)
        scheme = "wss" if u.scheme == "https" else "ws"
        return f"{scheme}://{u.netloc}/ws/company/stream?ticket={ticket}&after_seq={after_seq}"

    def _backfill(self, store: Store, epoch: int) -> None:
        after = store.max_seq(epoch)
        while True:
            page = self.api.stream(after, 1000)
            if page.get("stream_epoch", epoch) != epoch:
                return
            for p in page.get("packets", []):
                if store.add_packet(epoch, p):
                    self.packets_in += 1
                after = max(after, p["seq"])
            if not page.get("has_more"):
                return

    def run(self) -> None:
        store = Store(self.db_path)
        failures = 0
        while not self.stop.is_set():
            epoch = store.get("stream_epoch")
            after = store.max_seq(epoch) if epoch is not None else 0
            try:
                ticket = self.api.ws_ticket()
                with connect(self._ws_url(ticket, after), open_timeout=10, close_timeout=2, max_size=2 ** 24) as ws:
                    hello = json.loads(ws.recv(timeout=10))
                    store.add_control("hello", hello)
                    new_epoch = hello.get("stream_epoch", 0)
                    if epoch is None or new_epoch != epoch or hello.get("latest_seq", 0) < after:
                        if epoch is not None:
                            store.add_control("epoch_reset", {"from": epoch, "to": new_epoch, "stored_seq": after})
                            log.warning("stream epoch reset %s -> %s", epoch, new_epoch)
                        store.put("stream_epoch", new_epoch)
                        epoch = new_epoch
                        if after > 0:
                            continue  # leaves the socket; reconnect with after_seq=0 in the new epoch
                    ev = hello.get("buffer_evicted_before_seq")
                    if ev is not None and after and ev > after:
                        store.add_control("gap", {"epoch": epoch, "from_seq": after, "evicted_before_seq": ev})
                    self.connected.set()
                    failures = 0
                    while not self.stop.is_set():
                        try:
                            raw = ws.recv(timeout=1.0)
                        except TimeoutError:
                            continue
                        msg = json.loads(raw)
                        if "seq" in msg:
                            if store.add_packet(epoch, msg):
                                self.packets_in += 1
                        elif msg.get("kind") == "stream_lagged":
                            store.add_control("stream_lagged", msg)
                            self._backfill(store, epoch)
                        else:
                            store.add_control(msg.get("kind", "unknown"), msg)
            except Exception as exc:  # network errors, 401 ticket, server restart
                self.connected.clear()
                delay = BACKOFF[min(failures, len(BACKOFF) - 1)]
                failures += 1
                log.warning("stream disconnected (%s); reconnect in %.1fs", exc, delay)
                self.stop.wait(delay)
        self.connected.clear()
