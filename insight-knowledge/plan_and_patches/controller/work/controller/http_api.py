"""Tiny stdlib HTTP endpoint for humans and agent-ops (default 127.0.0.1:8410).

  GET  /health                  {"ok": true, "tick", "stream_connected"}
  GET  /v1/status               view (tick, cash, weather), missions with state + data, last 50 timeline rows
  GET  /v1/missions/<id>        one mission with its full workflow history (show this to the judges)
  GET  /v1/timeline             mission timeline (tick, cash, message)
  POST /v1/plans                submit an APPROVED plan (JSON, see controller/plans.py); 202 queued | 400 rejected
  GET  /v1/plans                recent plans with status
  GET  /v1/plans/<plan_id>      plan + per-step status, idempotency keys and matched receipts

Optional auth: set CONTROLLER_HTTP_TOKEN and send "Authorization: Bearer <token>" on POST.
"""
from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from controller.plans import PlanExecutor
from controller.store import Store


def make_server(host: str, port: int, db_path: str, status_fn, mission_fn) -> ThreadingHTTPServer:
    local = threading.local()
    token = os.environ.get("CONTROLLER_HTTP_TOKEN", "")

    def store() -> Store:
        if not hasattr(local, "s"):
            local.s = Store(db_path)
        return local.s

    class H(BaseHTTPRequestHandler):
        server_version = "team-sample-controller/1"

        def log_message(self, *a):
            pass

        def _send(self, code: int, obj) -> None:
            body = json.dumps(obj, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.end_headers()

        def do_GET(self):
            p = self.path.split("?")[0].rstrip("/")
            if p in ("/health", ""):
                return self._send(200, {"ok": True, **status_fn(brief=True)})
            if p == "/v1/status":
                return self._send(200, status_fn(brief=False))
            if p == "/v1/timeline":
                return self._send(200, {"timeline": store().timeline(2000)})
            if p == "/v1/plans":
                return self._send(200, {"plans": PlanExecutor.list(store())})
            if p.startswith("/v1/plans/"):
                d = PlanExecutor.describe(store(), p.split("/", 3)[3])
                return self._send(200 if d else 404, d or {"error": "not_found"})
            if p.startswith("/v1/missions/"):
                d = mission_fn(p.split("/", 3)[3])
                return self._send(200 if d else 404, d or {"error": "not_found"})
            return self._send(404, {"error": "not_found", "path": self.path})

        def do_POST(self):
            p = self.path.split("?")[0].rstrip("/")
            if token and self.headers.get("Authorization") != f"Bearer {token}":
                return self._send(401, {"error": "unauthorized"})
            if p.startswith("/v1/clear/"):
                # a human releases the relaunch hold after a FAILED launch mission (playbook tripwire R3)
                wid = p.split("/", 3)[3]
                store().put(f"cleared:{wid}", True)
                return self._send(200, {"ok": True, "cleared": wid})
            if p != "/v1/plans":
                return self._send(404, {"error": "not_found"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > 1_000_000:
                return self._send(413, {"error": "too_large"})
            try:
                plan = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._send(400, {"ok": False, "error": "invalid JSON"})
            res = PlanExecutor.accept(store(), plan, f"http:{self.client_address[0]}")
            return self._send(202 if res.get("ok") else 400, res)

    return ThreadingHTTPServer((host, port), H)
