"""Test doubles: an in-memory 16-tick ring that mimics server-impl/engine/stream.py, a stub GameClient over it,
and a real FastAPI fake server (WS + HTTP) for reconnect tests."""

from __future__ import annotations

import asyncio
import socket
import threading
import time

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect


def pulse(seq: int, tick: int, cash: float = 4e6, clearance: str = "clear") -> dict:
    return {"seq": seq, "tick": tick, "kind": "telemetry_pulse", "data": {
        "tick": tick, "cash": cash, "credit_debt": 0.0, "beamed_power_revenue_usd": 0.0, "orbital_compute_revenue_usd": 0.0,
        "home_spaceport_id": "earth_kourou",
        "home_weather": {"spaceport_id": "earth_kourou", "wind_shear_ms": 5.0, "cloud_cover": 0.1, "lightning_risk": 0.01,
                         "clearance": clearance, "next_clear_eta_ticks": 0},
        "in_transit_count": 0, "command_queue_len": 0,
        "assemblies": [{"assembly_id": "asm-001", "label": "LEO-1", "node_id": "leo_return", "in_transit": False,
                        "link_tier": "high_gain_pass", "health": 0.99, "battery_kwh": 420.5, "fuel_t": 18.25,
                        "power_ratio": 1.0, "bus_temp_k": 294.3, "has_fault": False},
                       {"assembly_id": "asm-002", "label": "Luna-Rig-1", "node_id": "shackleton_rim", "in_transit": False,
                        "link_tier": "low_rate_beacon", "alive": True, "health_bucket": "nominal", "power_ok": True,
                        "fault_flag": False, "next_pass_tick": 815}]}}


class Ring:
    """seq/epoch/eviction semantics of server-impl's CompanyStream."""

    def __init__(self, epoch: int = 0, window: int = 16):
        self.epoch, self.window = epoch, window
        self.packets: list[dict] = []
        self.latest_seq = 0
        self.tick = 0
        self.evicted_before_seq: int | None = None

    def emit(self, kind: str = "telemetry_pulse", data: dict | None = None) -> dict:
        self.latest_seq += 1
        if kind == "telemetry_pulse" and data is None:
            p = pulse(self.latest_seq, self.tick)
        else:
            p = {"seq": self.latest_seq, "tick": self.tick, "kind": kind, "data": data or {}}
        self.packets.append(p)
        return p

    def advance(self, n: int = 1) -> list[dict]:
        out = []
        for _ in range(n):
            self.tick += 1
            out.append(self.emit())
            while self.packets and self.packets[0]["tick"] <= self.tick - self.window:
                self.evicted_before_seq = self.packets.pop(0)["seq"]
        return out

    def reset(self) -> None:
        self.epoch += 1
        self.packets, self.latest_seq, self.evicted_before_seq = [], 0, None

    @property
    def min_available_seq(self) -> int:
        return self.packets[0]["seq"] if self.packets else self.latest_seq + 1

    def gap_for(self, after_seq):
        if after_seq is None or self.evicted_before_seq is None or after_seq >= self.evicted_before_seq:
            return None
        return self.evicted_before_seq

    def page(self, after_seq: int, limit: int) -> dict:
        pk = [p for p in self.packets if p["seq"] > after_seq]
        return {"company_id": "co_t", "current_tick": self.tick, "stream_epoch": self.epoch, "retention_window_ticks": self.window,
                "min_available_seq": self.min_available_seq, "latest_seq": self.latest_seq,
                "buffer_evicted_before_seq": self.gap_for(after_seq), "buffer_evicted_before_tick": None,
                "has_more": len(pk) > limit, "packets": pk[:limit]}

    def hello(self, after_seq) -> dict:
        return {"kind": "hello", "company_id": "co_t", "current_tick": self.tick, "home_spaceport_id": "earth_kourou",
                "stream_epoch": self.epoch, "latest_seq": self.latest_seq, "min_available_seq": self.min_available_seq,
                "retention_window_ticks": self.window, "buffer_evicted_before_seq": self.gap_for(after_seq),
                "buffer_evicted_before_tick": None}


class StubClient:
    def __init__(self, ring: Ring):
        self.ring = ring
        self.calls: list[tuple[str, dict | None]] = []

    async def get(self, path: str, params: dict | None = None, auth: bool = True, retries: bool = True) -> dict:
        self.calls.append((path, params))
        if path == "/v1/company/stream":
            return self.ring.page(int(params["after_seq"]), int(params["limit"]))
        if path in ("/v1/company/telemetry", "/v1/company/state"):
            return {"tick": self.ring.tick, "assemblies": [], "transits": []}
        raise AssertionError(f"unexpected GET {path}")

    async def ws_ticket(self) -> str:
        return "wst-test"

    def dsn_calls(self) -> list[str]:
        return [p for p, _ in self.calls if p in ("/v1/company/telemetry", "/v1/company/state")]


# ---------------------------------------------------------------- real fake server
class FakeServer:
    """Minimal match server: ws-ticket, WS stream (hello + replay + live), HTTP stream backfill, health, metered snapshots.
    Test code drives it with advance()/drop_socket()/reset()."""

    def __init__(self):
        self.ring = Ring(epoch=7)
        self.subs: set[asyncio.Queue] = set()
        self.dsn_calls: list[str] = []
        self.connects: list[int | None] = []
        self.skip_live: set[int] = set()  # seqs not pushed live over WS (forces seq_jump backfill)
        self.loop: asyncio.AbstractEventLoop | None = None
        app = FastAPI()

        @app.post("/v1/company/ws-ticket")
        def ticket():
            return {"ok": True, "ticket": "wst-fake", "expires_in_seconds": 60}

        @app.get("/v1/company/stream")
        def stream(after_seq: int = 0, limit: int = 200):
            return self.ring.page(after_seq, limit)

        @app.get("/v1/health")
        def health():
            return {"tick": self.ring.tick, "paused": False, "stream_epoch": self.ring.epoch, "tick_ms": 1000}

        @app.get("/v1/company/telemetry")
        def tel():
            self.dsn_calls.append("telemetry")
            return {"tick": self.ring.tick}

        @app.get("/v1/company/state")
        def state():
            self.dsn_calls.append("state")
            return {"tick": self.ring.tick}

        @app.websocket("/ws/company/stream")
        async def ws(sock: WebSocket, ticket: str = "", after_seq: int | None = None):
            await sock.accept()
            self.connects.append(after_seq)
            q: asyncio.Queue = asyncio.Queue()
            self.subs.add(q)
            try:
                await sock.send_json(self.ring.hello(after_seq))
                for p in self.ring.packets:
                    if after_seq is not None and p["seq"] > after_seq:
                        await sock.send_json(p)
                while True:
                    item = await q.get()
                    if item == "close":
                        await sock.close()
                        return
                    await sock.send_json(item)
            except WebSocketDisconnect:
                pass
            finally:
                self.subs.discard(q)

        self.app = app
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning", lifespan="off"))
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        self.loop = asyncio.new_event_loop()
        self.loop.run_until_complete(self.server.serve())

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("fake server did not start")

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=5)

    def _broadcast(self, item):
        for q in list(self.subs):
            self.loop.call_soon_threadsafe(q.put_nowait, item)

    def advance(self, n: int = 1, extra: list[tuple[str, dict]] | None = None):
        for _ in range(n):
            for p in self.ring.advance(1):
                if p["seq"] not in self.skip_live:
                    self._broadcast(p)
        for kind, data in extra or []:
            p = self.ring.emit(kind, data)
            if p["seq"] not in self.skip_live:
                self._broadcast(p)

    def drop_sockets(self):
        self._broadcast("close")

    def lagged(self):
        self._broadcast({"kind": "stream_lagged", "skipped": 3, "latest_seq": self.ring.latest_seq,
                         "min_available_seq": self.ring.min_available_seq, "hint": "x"})
