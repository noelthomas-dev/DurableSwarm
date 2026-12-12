"""Tiny stdlib HTTP endpoint for humans and agent-ops (default 127.0.0.1:8410).

  GET  /health                  {"ok": true, "tick", "stream_connected"}
  GET  /v1/status               view (tick, cash, weather), missions with state + data, last 50 timeline rows
  GET  /v1/missions/<id>        one mission with its full workflow history (show this to the judges)
  GET  /v1/timeline             mission timeline (tick, cash, message)
  POST /v1/plans                submit an APPROVED plan (JSON, see controller/plans.py); 202 queued | 400 rejected
  GET  /v1/plans                recent plans with status
  GET  /v1/plans/<plan_id>      plan + per-step status, idempotency keys and matched receipts
  GET  /launch/                 human launch-confirmation page (polls conditions, two-step CONFIRM LAUNCH button)
  GET  /v1/launch/conditions    live conditions + go/no-go checklist      (alias /launch/conditions)
  POST /v1/launch/confirm       re-checks server-side; 200 writes launch:go | 409 {failed: [...]}  (alias /launch/confirm)
  POST /v1/launch/cancel        clears a pending launch:go                (alias /launch/cancel)

Optional auth: set CONTROLLER_HTTP_TOKEN and send "Authorization: Bearer <token>" on POST.
"""
from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from controller.plans import PlanExecutor
from controller.store import Store

READY_FRESH_TICKS = 6       # launch:ready must have been written by policy within this many ticks


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _limit_check(name: str, value, limit: float, unit: str = "") -> dict:
    v = _num(value)
    if v is None:
        return {"name": name, "ok": False, "detail": "unknown (no reading)"}
    return {"name": name, "ok": v <= limit, "detail": f"{v:g}{unit} (max {limit:g}{unit})"}


def _launch_in_flight(missions: list) -> list:
    return [m for m in missions or [] if (m.get("data") or {}).get("kind") == "launch"
            and m.get("state") not in ("DONE", "FAILED")]


def launch_checks(status: dict, ready, cfg) -> list[dict]:
    """The go/no-go checklist. Used by GET conditions (display) and POST confirm (enforcement)."""
    w = status.get("weather") or {}
    tick = status.get("tick")
    clr = w.get("clearance")
    age = tick - int(ready.get("tick", -10**9)) if isinstance(ready, dict) and tick is not None else None
    flying = _launch_in_flight(status.get("missions"))
    return [
        {"name": "stream connected", "ok": bool(status.get("stream_connected")),
         "detail": "live" if status.get("stream_connected") else "telemetry stream is down"},
        {"name": "weather clearance", "ok": clr in cfg.allowed_clearance,
         "detail": f"{clr} (allowed: {', '.join(map(str, cfg.allowed_clearance))})"},
        _limit_check("wind shear", w.get("wind_shear_ms"), cfg.max_shear_ms, " m/s"),
        _limit_check("lightning risk", w.get("lightning_risk"), cfg.max_lightning_risk),
        {"name": "controller ready", "ok": age is not None and 0 <= age <= READY_FRESH_TICKS,
         "detail": "controller has not marked a launch ready" if age is None else
                   f"{ready.get('mission')} ready {age} tick(s) ago (max {READY_FRESH_TICKS})"},
        {"name": "no launch in flight", "ok": not flying,
         "detail": ", ".join(f"{m.get('id')} {m.get('state')}" for m in flying) or "pad is free"},
    ]


def launch_conditions(status: dict, st, cfg) -> dict:
    ready, blocked, go = st.get("launch:ready"), st.get("launch:blocked"), st.get("launch:go")
    checks = launch_checks(status, ready, cfg)
    if blocked and ready and int(blocked.get("tick", -1)) <= int(ready.get("tick", -1)):
        blocked = None
    return {
        "tick": status.get("tick"), "cash_usd": status.get("cash_usd"),
        "stream_connected": bool(status.get("stream_connected")), "weather": status.get("weather"),
        "checks": checks, "ready": ready or None, "blocked": blocked or None, "go": go or None,
        "require_confirm": bool(cfg.require_confirm), "confirm_ttl_ticks": cfg.confirm_ttl_ticks,
        "can_confirm": all(c["ok"] for c in checks) and not go,
        "missions": [{"id": m.get("id"), "state": m.get("state")} for m in status.get("missions") or []
                     if m.get("state") not in ("DONE", "FAILED")],
        "timeline": [{"tick": r.get("tick"), "kind": r.get("kind"), "msg": r.get("msg")}
                     for r in st.timeline(12)],
    }


LAUNCH_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Launch control</title>
<style>
  :root { --bg:#0d1117; --panel:#161b22; --line:#30363d; --fg:#e6edf3; --dim:#8b949e; --ok:#3fb950; --bad:#f85149; --warn:#d29922; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--fg); font:16px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif; }
  main { max-width:760px; margin:0 auto; padding:12px; }
  h2 { font-size:13px; text-transform:uppercase; letter-spacing:.08em; color:var(--dim); margin:18px 0 6px; }
  #banner { border-radius:10px; padding:18px 12px; text-align:center; font-size:44px; font-weight:800; letter-spacing:.04em;
            background:#3d1d1f; color:var(--bad); border:2px solid var(--bad); }
  #banner.go { background:#12331c; color:var(--ok); border-color:var(--ok); }
  #banner.lost { background:#3a2d0c; color:var(--warn); border-color:var(--warn); }
  #sub { text-align:center; color:var(--dim); margin:6px 0 0; min-height:1.4em; }
  .row { display:flex; gap:8px; flex-wrap:wrap; }
  .tile { flex:1 1 130px; background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:10px; }
  .tile .k { font-size:12px; color:var(--dim); text-transform:uppercase; letter-spacing:.06em; }
  .tile .v { font-size:22px; font-weight:700; overflow-wrap:anywhere; }
  .panel { background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:4px 10px; }
  ul { list-style:none; margin:0; padding:0; }
  li { padding:7px 0; border-bottom:1px solid var(--line); display:flex; gap:10px; align-items:baseline; }
  li:last-child { border-bottom:0; }
  .mark { font-weight:800; width:1.3em; flex:none; text-align:center; }
  .ok .mark { color:var(--ok); } .bad .mark { color:var(--bad); }
  .name { font-weight:600; flex:none; } .detail { color:var(--dim); font-size:14px; overflow-wrap:anywhere; }
  .tl { font:13px/1.35 ui-monospace, Menlo, Consolas, monospace; }
  .tl .t { color:var(--dim); flex:none; width:5.5em; } .tl .kd { color:var(--warn); flex:none; width:5em; }
  button { font:inherit; border:0; border-radius:10px; cursor:pointer; color:#fff; }
  #confirm { width:100%; margin-top:16px; padding:22px 10px; font-size:26px; font-weight:800; background:#238636; }
  #confirm.armed { background:#da3633; }
  #confirm:disabled { background:#30363d; color:#6e7681; cursor:not-allowed; }
  #pending { display:none; margin-top:16px; padding:14px; border:2px solid var(--ok); border-radius:10px; text-align:center; }
  #pending b { display:block; font-size:20px; color:var(--ok); margin-bottom:10px; }
  #cancel { padding:12px 28px; background:#6e7681; font-weight:700; }
  #answer { margin-top:10px; min-height:1.4em; text-align:center; overflow-wrap:anywhere; }
  #answer.ok { color:var(--ok); } #answer.bad { color:var(--bad); }
  .empty { color:var(--dim); padding:7px 0; }
</style>
</head>
<body>
<main>
  <div id="banner" class="lost">CONNECTING</div>
  <p id="sub"></p>

  <div class="row" style="margin-top:12px">
    <div class="tile"><div class="k">Tick</div><div class="v" id="tick">-</div></div>
    <div class="tile"><div class="k">Cash</div><div class="v" id="cash">-</div></div>
  </div>

  <h2>Weather</h2>
  <div class="row">
    <div class="tile"><div class="k">Clearance</div><div class="v" id="w-clearance">-</div></div>
    <div class="tile"><div class="k">Wind shear</div><div class="v" id="w-shear">-</div></div>
    <div class="tile"><div class="k">Cloud cover</div><div class="v" id="w-cloud">-</div></div>
    <div class="tile"><div class="k">Lightning risk</div><div class="v" id="w-lightning">-</div></div>
    <div class="tile"><div class="k">Next clear ETA</div><div class="v" id="w-eta">-</div></div>
  </div>

  <h2>Checklist</h2>
  <div class="panel"><ul id="checks"></ul></div>

  <h2>What will launch</h2>
  <div class="panel"><ul id="what"></ul></div>

  <button id="confirm" type="button" disabled>CONFIRM LAUNCH</button>
  <div id="pending"><b>Launch confirmed, controller starting mission</b><span id="pending-by"></span><br><br>
    <button id="cancel" type="button">Cancel</button></div>
  <div id="answer"></div>

  <h2>Missions</h2>
  <div class="panel"><ul id="missions"></ul></div>

  <h2>Recent timeline</h2>
  <div class="panel"><ul id="timeline" class="tl"></ul></div>
</main>
<script>
(function () {
  "use strict";
  // Relative to the page's own directory, so it works at /launch/, /launch and behind a proxy prefix.
  var path = location.pathname;
  var base = path.charAt(path.length - 1) === "/" ? "" : path.split("/").pop() + "/";
  var $ = function (id) { return document.getElementById(id); };
  var armedUntil = 0, armTimer = null, last = null, fails = 0, busy = false;

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function fill(id, items, emptyText) {
    var ul = $(id);
    ul.textContent = "";
    if (!items.length) ul.appendChild(el("div", "empty", emptyText));
    items.forEach(function (li) { ul.appendChild(li); });
  }
  function line(cls, parts) {
    var li = el("li", cls);
    parts.forEach(function (p) { li.appendChild(el("span", p[0], p[1])); });
    return li;
  }
  function num(x, digits) { return typeof x === "number" ? x.toFixed(digits) : (x === null || x === undefined ? "-" : String(x)); }
  function money(x) { return typeof x === "number" ? "$" + Math.round(x).toLocaleString("en-US") : "-"; }
  function pct(x) { return typeof x === "number" ? (x <= 1 ? Math.round(x * 100) + "%" : num(x, 0)) : "-"; }
  function modules(m) {
    if (!m || !m.length) return "none";
    return m.map(function (x) { return typeof x === "object" && x ? (x.count || 1) + " x " + (x.kind || JSON.stringify(x)) : String(x); }).join(", ");
  }

  function setButton() {
    var b = $("confirm"), armed = Date.now() < armedUntil;
    var can = !!(last && last.can_confirm) && fails === 0 && !busy;
    if (!can) { armedUntil = 0; armed = false; }
    b.disabled = !can;
    b.className = armed ? "armed" : "";
    b.textContent = armed ? "Press again within 5 s to launch" : "CONFIRM LAUNCH";
  }
  function disarm() { armedUntil = 0; if (armTimer) clearTimeout(armTimer); armTimer = null; setButton(); }
  function say(text, ok) { var a = $("answer"); a.textContent = text; a.className = ok ? "ok" : "bad"; }

  function render(c) {
    last = c;
    var failed = (c.checks || []).filter(function (x) { return !x.ok; });
    var banner = $("banner");
    banner.className = failed.length ? "" : "go";
    banner.textContent = failed.length ? "NO-GO" : "GO";
    var sub = "";
    if (failed.length) sub = failed.map(function (x) { return x.name; }).join(", ");
    else if (c.go) sub = "confirmed, waiting for the controller";
    else sub = "all checks green, waiting for your confirmation";
    if (c.blocked && c.blocked.why) sub += " | controller hold: " + c.blocked.why;
    if (!c.require_confirm) sub += " | note: require_confirm is OFF, the controller launches without this page";
    $("sub").textContent = sub;

    $("tick").textContent = num(c.tick, 0);
    $("cash").textContent = money(c.cash_usd);
    var w = c.weather || {};
    $("w-clearance").textContent = w.clearance === undefined || w.clearance === null ? "-" : w.clearance;
    $("w-shear").textContent = typeof w.wind_shear_ms === "number" ? num(w.wind_shear_ms, 1) + " m/s" : "-";
    $("w-cloud").textContent = pct(w.cloud_cover);
    $("w-lightning").textContent = typeof w.lightning_risk === "number" ? num(w.lightning_risk, 2) : "-";
    $("w-eta").textContent = typeof w.next_clear_eta_ticks === "number" ? num(w.next_clear_eta_ticks, 0) + " ticks" : "-";

    fill("checks", (c.checks || []).map(function (x) {
      return line(x.ok ? "ok" : "bad", [["mark", x.ok ? "✓" : "✗"], ["name", x.name], ["detail", x.detail]]);
    }), "no checks");

    var r = c.ready;
    fill("what", r ? [
      line("", [["name", "Mission"], ["detail", r.mission]]),
      line("", [["name", "Modules"], ["detail", modules(r.modules)]]),
      line("", [["name", "Estimated cost"], ["detail", money(r.est_cost_usd)]]),
      line("", [["name", "Marked ready"], ["detail", "tick " + r.tick]])
    ] : [], "Controller has not marked a launch ready.");

    fill("missions", (c.missions || []).map(function (m) {
      return line("", [["name", m.id], ["detail", m.state]]);
    }), "no active missions");

    fill("timeline", (c.timeline || []).slice().reverse().map(function (t) {
      return line("", [["t", t.tick === null || t.tick === undefined ? "-" : t.tick], ["kd", t.kind], ["detail", t.msg]]);
    }), "no timeline rows");

    $("pending").style.display = c.go ? "block" : "none";
    $("confirm").style.display = c.go ? "none" : "block";
    $("pending-by").textContent = c.go ? "by " + c.go.by + " at tick " + c.go.tick +
      " (expires after " + c.confirm_ttl_ticks + " ticks)" : "";
    setButton();
  }

  function lost(why) {
    fails += 1;
    var banner = $("banner");
    banner.className = "lost";
    banner.textContent = "CONNECTION LOST";
    $("sub").textContent = "cannot reach the controller (" + why + "), data below is stale, retrying every 2 s";
    setButton();
  }

  function poll() {
    fetch(base + "conditions", { cache: "no-store" }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (c) { fails = 0; render(c); }).catch(function (e) { lost(e.message || "network error"); });
  }

  function post(what) {
    busy = true; setButton();
    return fetch(base + what, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
      .then(function (r) {
        return r.text().then(function (t) {
          var j = {};
          try { j = JSON.parse(t); } catch (e) { j = { error: t.slice(0, 200) }; }
          return { status: r.status, body: j };
        });
      })
      .catch(function (e) { return { status: 0, body: { error: e.message || "network error" } }; })
      .then(function (res) { busy = false; poll(); return res; });
  }

  $("confirm").addEventListener("click", function () {
    if ($("confirm").disabled) return;
    if (Date.now() >= armedUntil) {
      armedUntil = Date.now() + 5000;
      armTimer = setTimeout(disarm, 5000);
      say("", true);
      setButton();
      return;
    }
    disarm();
    post("confirm").then(function (res) {
      if (res.status === 200 && res.body.ok) return say("Server: launch confirmed at tick " + res.body.go.tick + ".", true);
      if (res.status === 409) {
        return say("Server refused (409). Failed checks: " + (res.body.failed || []).map(function (f) {
          return f.name + " [" + f.detail + "]";
        }).join("; "), false);
      }
      say("Server answered " + (res.status || "no response") + ": " + (res.body.error || JSON.stringify(res.body)), false);
    });
  });

  $("cancel").addEventListener("click", function () {
    post("cancel").then(function (res) {
      if (res.status === 200) return say(res.body.cancelled ? "Server: confirmation cancelled." : "Server: nothing was pending.", true);
      say("Cancel failed, server answered " + (res.status || "no response") + ": " + (res.body.error || ""), false);
    });
  });

  poll();
  setInterval(poll, 2000);
})();
</script>
</body>
</html>
"""


def make_server(host: str, port: int, db_path: str, status_fn, mission_fn, launch_cfg=None) -> ThreadingHTTPServer:
    local = threading.local()
    if launch_cfg is None:
        from controller.config import LaunchCfg
        launch_cfg = LaunchCfg()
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

        def _send_html(self, html: str) -> None:
            body = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json_body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            try:
                d = json.loads(self.rfile.read(n) or b"{}") if 0 < n <= 10_000 else {}
            except ValueError:
                d = {}
            return d if isinstance(d, dict) else {}

        def _launch_confirm(self):
            st, status = store(), status_fn(brief=False)
            failed = [c for c in launch_checks(status, st.get("launch:ready"), launch_cfg) if not c["ok"]]
            if failed:
                return self._send(409, {"ok": False, "error": "launch checks failed", "failed": failed})
            by = str(self._json_body().get("by") or self.client_address[0])[:80]
            go = {"tick": status.get("tick"), "by": by, "at": time.time()}
            st.put("launch:go", go)
            st.log(status.get("tick"), status.get("cash_usd"), "launch", f"launch confirmation received from {by}")
            return self._send(200, {"ok": True, "go": go})

        def _launch_cancel(self):
            st, status = store(), status_fn(brief=True)
            had = bool(st.get("launch:go"))
            st.put("launch:go", False)
            if had:
                st.log(status.get("tick"), status.get("cash_usd"), "hold",
                       f"launch confirmation cancelled from {self.client_address[0]}")
            return self._send(200, {"ok": True, "cancelled": had})

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.end_headers()

        def do_GET(self):
            p = self.path.split("?")[0].rstrip("/")
            if p in ("/launch", "/v1/launch"):
                return self._send_html(LAUNCH_PAGE)
            if p in ("/launch/conditions", "/v1/launch/conditions"):
                return self._send(200, launch_conditions(status_fn(brief=False), store(), launch_cfg))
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
            if p in ("/launch/confirm", "/v1/launch/confirm"):
                return self._launch_confirm()
            if p in ("/launch/cancel", "/v1/launch/cancel"):
                return self._launch_cancel()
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
