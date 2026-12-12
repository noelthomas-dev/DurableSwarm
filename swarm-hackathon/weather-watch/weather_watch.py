#!/usr/bin/env python3
"""weather-watch: read-only launch-weather monitor for the home spaceport.

Reads ONLY from the local mission-control API (127.0.0.1:8200, read-only /api/sql + GET /api/health),
optionally GETs the local team-controller /v1/status, and runs `docker ps -a`. It never contacts the
match server and never POSTs anything except read-only SELECTs to mission-control's /api/sql.

Stdlib only. Optional Claude briefing (WX_LLM=1) uses the `anthropic` SDK from ./.venv.
Usage:  weather_watch.py            run the service loop + HTTP UI on 127.0.0.1:WX_PORT
        weather_watch.py --once     one analysis against the live DB, print status JSON, exit
        weather_watch.py --selftest synthetic-series assertions, exit 0/1
"""
import argparse
import html
import json
import math
import os
import shutil
import site
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))


def _env(name, default, cast=str):
    v = os.environ.get(name)
    if v is None or v == "":
        return default
    try:
        return cast(v)
    except ValueError:
        return default


MC_URL = _env("MC_URL", "http://127.0.0.1:8200").rstrip("/")
CONTROLLER_URL = _env("CONTROLLER_URL", "http://127.0.0.1:8410").rstrip("/")
WX_PORT = _env("WX_PORT", 8420, int)
WX_INTERVAL_S = _env("WX_INTERVAL_S", 2.0, float)
WX_GO_HORIZON = _env("WX_GO_HORIZON", 8, int)
WX_STALE_S = _env("WX_STALE_S", 20.0, float)
WX_DB = _env("WX_DB", os.path.join(HERE, "data", "weather_watch.db"))
WX_HISTORY_TICKS = _env("WX_HISTORY_TICKS", 1500, int)
WX_SETTLE_TICKS = _env("WX_SETTLE_TICKS", 3, int)      # calm ticks required after a storm before GO
WX_MAX_TICK_LAG = _env("WX_MAX_TICK_LAG", 6, int)      # pulse tick behind server tick -> stale
WX_INFRA_EVERY_S = _env("WX_INFRA_EVERY_S", 15.0, float)
WX_LLM = _env("WX_LLM", "0") == "1"
WX_LLM_MODEL = _env("WX_LLM_MODEL", "claude-opus-5-5")
WX_LLM_MIN_GAP_TICKS = _env("WX_LLM_MIN_GAP_TICKS", 20, int)

FALLBACK_CAUTION = 22.0
FALLBACK_SCRUB = 35.0
FALLBACK_BASELINE = 7.06
FALLBACK_CAUTION_TAIL = 2
SLOPE_EPS = 0.1               # m/s per tick: below this the shear is "flat"
STORM_MERGE_GAP = 2           # clear ticks <= this between bad ticks are part of the same storm
WAITING_STATES = {"AWAITING_WEATHER", "PLANNED", "QUALIFIED", "BUILT", "FUELED", "SOFTWARE_READY"}
WATCHED_CONTAINERS = ("mission-control", "team-controller", "agent-ops")
SEV_ORDER = {"GO": 0, "HOLD": 1, "NO_GO": 2, "UNKNOWN": 3}


def log(msg):
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


# ----------------------------------------------------------------------------- read-only HTTP
def _local_only(url):
    host = urlparse(url).hostname
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise RuntimeError(f"refusing non-local URL {url!r} (weather-watch is local read-only)")


def http_get_json(url, timeout=3.0):
    _local_only(url)
    req = urllib.request.Request(url, method="GET", headers={"accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def mc_sql(sql, params=(), limit=1000, timeout=4.0):
    """Read-only query via mission-control /api/sql (DB opened mode=ro server-side)."""
    head = sql.lstrip().split(None, 1)[0].upper()
    if head not in ("SELECT", "WITH") or ";" in sql.strip().rstrip(";"):
        raise RuntimeError("weather-watch only issues single SELECT/WITH statements")
    url = MC_URL + "/api/sql"
    _local_only(url)
    body = json.dumps({"sql": sql, "params": list(params), "limit": int(limit)}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read().decode())
    cols = out.get("columns") or []
    return [dict(zip(cols, row)) for row in out.get("rows") or []]


# ----------------------------------------------------------------------------- analysis (pure)
def _pct(values, q):
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(q * (len(s) - 1)))))
    return s[k]


def learn_thresholds(series):
    clear = [r["shear"] for r in series if r["clearance"] == "clear" and r["shear"] is not None]
    caut = [r["shear"] for r in series if r["clearance"] == "caution" and r["shear"] is not None]
    scrub = [r["shear"] for r in series if r["clearance"] == "scrub" and r["shear"] is not None]
    obs = {
        "max_clear_shear": max(clear) if clear else None,
        "min_caution_shear": min(caut) if caut else None,
        "max_caution_shear": max(caut) if caut else None,
        "min_scrub_shear": min(scrub) if scrub else None,
        "n_clear": len(clear), "n_caution": len(caut), "n_scrub": len(scrub),
    }
    # caution threshold: between the highest clear and the lowest caution/scrub shear
    lo, hi = obs["max_clear_shear"], obs["min_caution_shear"] or obs["min_scrub_shear"]
    if lo is not None and hi is not None and lo < hi:
        caution, csrc = (lo + hi) / 2.0, "learned"
    elif hi is not None:
        caution, csrc = hi, "learned(min-bad)"
    else:
        caution, csrc = max(FALLBACK_CAUTION, (lo or 0) + 0.5), "fallback"
    lo2, hi2 = obs["max_caution_shear"], obs["min_scrub_shear"]
    if lo2 is not None and hi2 is not None and lo2 < hi2:
        scrub_t, ssrc = (lo2 + hi2) / 2.0, "learned"
    elif hi2 is not None:
        scrub_t, ssrc = hi2, "learned(min-scrub)"
    else:
        scrub_t, ssrc = max(FALLBACK_SCRUB, caution + 1.0), "fallback"
    base = _pct(clear, 0.10)
    baseline = base if base is not None else FALLBACK_BASELINE
    return {"caution_shear": round(caution, 2), "scrub_shear": round(scrub_t, 2),
            "caution_source": csrc, "scrub_source": ssrc,
            "baseline_shear": round(baseline, 3), "baseline_tol": round(max(0.15, 0.02 * baseline), 3),
            "observed": obs}


def find_storms(series, baseline, tol):
    """Storm = run of caution/scrub ticks (short clear gaps merged). Adds lead/tail stats."""
    storms, cur, gap = [], None, 0
    for i, r in enumerate(series):
        bad = r["clearance"] in ("caution", "scrub")
        if cur and i > 0 and r["tick"] - series[i - 1]["tick"] > 5:   # data hole: close storm
            storms.append(cur); cur, gap = None, 0
        if bad:
            if cur is None:
                cur = {"start": r["tick"], "end": r["tick"], "i0": i, "i1": i}
            cur["end"], cur["i1"], gap = r["tick"], i, 0
        elif cur is not None:
            gap += 1
            if gap > STORM_MERGE_GAP:
                storms.append(cur); cur, gap = None, 0
    if cur:
        storms.append(cur)
    out = []
    last_tick = series[-1]["tick"] if series else None
    for s in storms:
        seg = series[s["i0"]:s["i1"] + 1]
        shears = [r["shear"] for r in seg if r["shear"] is not None]
        scrub_ticks = [r["tick"] for r in seg if r["clearance"] == "scrub"]
        # lead: walk back from first bad tick while shear is still elevated above baseline
        j = s["i0"]
        while j - 1 >= 0 and series[j - 1]["shear"] is not None and series[j - 1]["shear"] > baseline + tol \
                and series[j - 1]["clearance"] == "clear" and series[j]["tick"] - series[j - 1]["tick"] == 1:
            j -= 1
        lead = s["start"] - series[j]["tick"] if j < s["i0"] else None
        tail = (s["end"] - max(scrub_ticks)) if scrub_ticks else None
        out.append({
            "start": s["start"], "end": s["end"], "duration": s["end"] - s["start"] + 1,
            "peak_shear": round(max(shears), 2) if shears else None,
            "scrub_ticks": len(scrub_ticks),
            "caution_ticks": sum(1 for r in seg if r["clearance"] == "caution"),
            "building_lead_ticks": lead, "caution_tail_ticks": tail,
            "ongoing": s["end"] == last_tick,
        })
    return out


def climatology(series, storms, base_prob):
    n = len(series)
    clear_n = sum(1 for r in series if r["clearance"] == "clear")
    done = [s for s in storms if not s["ongoing"]]
    clear_runs = [storms[k + 1]["start"] - storms[k]["end"] - 1 for k in range(len(storms) - 1)]
    leads = [s["building_lead_ticks"] for s in storms if s["building_lead_ticks"]]
    tails = [s["caution_tail_ticks"] for s in done if s["caution_tail_ticks"] is not None]
    last_tick = series[-1]["tick"] if series else None
    return {
        "ticks_observed": n,
        "first_tick": series[0]["tick"] if series else None,
        "last_tick": last_tick,
        "observed_clear_fraction": round(clear_n / n, 3) if n else None,
        "catalog_base_clear_prob": base_prob,
        "storm_count": len(storms),
        "mean_storm_ticks": round(sum(s["duration"] for s in done) / len(done), 1) if done else None,
        "mean_clear_run_ticks": round(sum(clear_runs) / len(clear_runs), 1) if clear_runs else None,
        "ticks_since_last_storm": (last_tick - done[-1]["end"]) if done and last_tick is not None and not (storms and storms[-1]["ongoing"]) else (0 if storms and storms[-1]["ongoing"] else None),
        "mean_building_lead_ticks": round(sum(leads) / len(leads), 1) if leads else None,
        "learned_caution_tail_ticks": round(sum(tails) / len(tails), 1) if tails else None,
        "storms": storms[-20:],
    }


def staleness(ctx, latest_tick):
    """Returns list of reasons the data is stale (empty = fresh)."""
    reasons = []
    now = ctx.get("now", time.time())
    if ctx.get("mc_error"):
        reasons.append(f"mission-control unreachable: {ctx['mc_error']}")
    if latest_tick is None:
        reasons.append("no telemetry pulses in DB")
    ing = ctx.get("ingestor")
    srv = ctx.get("server") or {}
    paused = bool(srv.get("paused"))
    if ing is None:
        reasons.append("ingestor_health missing")
    else:
        st = ing.get("state")
        if st != "streaming":
            reasons.append(f"ingestor state={st!r} (not streaming)")
        age = ing.get("last_packet_age_s")
        if age is not None:
            age = float(age) + max(0.0, now - float(ing.get("_updated_at") or now))
            if age > WX_STALE_S and not paused:
                reasons.append(f"last packet {age:.0f}s ago (> {WX_STALE_S:.0f}s)")
    if srv.get("tick") is not None and latest_tick is not None:
        est = float(srv["tick"])
        if not paused and srv.get("tick_ms"):
            dt = min(15.0, max(0.0, now - float(srv.get("_updated_at") or now)))
            est += dt * 1000.0 / float(srv["tick_ms"])
        lag = est - latest_tick
        if lag > WX_MAX_TICK_LAG:
            reasons.append(f"latest pulse tick {latest_tick} is {lag:.0f} ticks behind server tick ~{est:.0f}")
    return reasons


def analyze(series, ctx):
    """series: list of {tick, clearance, shear, cloud, lightning, eta}, sorted, deduped. ctx: freshness info."""
    now = ctx.get("now", time.time())
    th = learn_thresholds(series)
    base, tol = th["baseline_shear"], th["baseline_tol"]
    storms = find_storms(series, base, tol)
    clim = climatology(series, storms, ctx.get("base_clear_prob"))
    latest = series[-1] if series else None
    tick = latest["tick"] if latest else None
    a = {"generated_at": now, "tick": tick, "home_spaceport": ctx.get("home"), "thresholds": th,
         "climatology": clim, "reasons": [], "warnings": []}
    stale = staleness(ctx, tick)
    if latest is None:
        a.update(verdict="UNKNOWN", front_state="UNKNOWN", weather=None, stale=True, stale_reasons=stale)
        a["reasons"] = stale or ["no data"]
        return a

    # slope: conservative = max of the last two one-tick diffs (normalised by tick gap)
    diffs = []
    for k in (1, 2):
        if len(series) > k:
            r1, r0 = series[-k], series[-k - 1]
            if r1["shear"] is not None and r0["shear"] is not None and r1["tick"] > r0["tick"]:
                diffs.append((r1["shear"] - r0["shear"]) / (r1["tick"] - r0["tick"]))
    slope = max(diffs) if diffs else 0.0
    shear = latest["shear"] if latest["shear"] is not None else base
    clr = latest["clearance"]
    elevated = shear > base + tol

    # ticks since the last bad tick, and consecutive calm ticks since then
    last_bad = None
    for r in reversed(series):
        if r["clearance"] in ("caution", "scrub"):
            last_bad = r["tick"]; break
    calm_run = 0
    for r in reversed(series):
        if r["clearance"] == "clear" and r["shear"] is not None and r["shear"] <= base + tol:
            calm_run += 1
        else:
            break

    # building start: first tick of the current monotone rise off baseline
    if clr in ("caution", "scrub"):
        front = "STORM"
    elif slope > SLOPE_EPS and (elevated or slope > tol):
        front = "BUILDING"
    elif elevated and slope < -SLOPE_EPS:
        front = "CLEARING"
    elif elevated and last_bad is not None and tick - last_bad <= 10 and slope <= SLOPE_EPS:
        front = "CLEARING"
    else:
        front = "CALM"
    building_since = None
    if front == "BUILDING":
        j = len(series) - 1
        while j - 1 >= 0 and series[j - 1]["shear"] is not None and series[j - 1]["shear"] > base + tol \
                and series[j - 1]["clearance"] == "clear":
            j -= 1
        building_since = series[j]["tick"]

    def proj(thr):
        if shear >= thr:
            return 0
        if slope <= SLOPE_EPS:
            return None
        return int(math.ceil((thr - shear) / slope))

    to_caution, to_scrub = proj(th["caution_shear"]), proj(th["scrub_shear"])
    lead = clim["mean_building_lead_ticks"]
    if front == "BUILDING" and lead is not None and building_since is not None:
        empirical = max(1, int(round(lead - (tick - building_since))))
        to_caution = empirical if to_caution is None else min(to_caution, empirical)
    tail = clim["learned_caution_tail_ticks"]
    tail_i = int(math.ceil(tail)) if tail is not None else FALLBACK_CAUTION_TAIL

    weather = {"clearance": clr, "wind_shear_ms": round(shear, 2), "cloud_cover": latest.get("cloud"),
               "lightning_risk": latest.get("lightning"), "next_clear_eta_ticks": latest.get("eta")}
    for k in ("cloud_cover", "lightning_risk"):
        if isinstance(weather[k], float):
            weather[k] = round(weather[k], 3)
    a.update(weather=weather, front_state=front, slope=round(slope, 3), building_since_tick=building_since,
             projected_ticks_to_caution=to_caution, projected_ticks_to_scrub=to_scrub,
             calm_ticks=calm_run, last_bad_tick=last_bad, est_go_tick=None, stale=bool(stale),
             stale_reasons=stale)
    R = a["reasons"]
    s = f"shear {shear:.2f} m/s (baseline {base:.2f}, caution>{th['caution_shear']}, scrub>{th['scrub_shear']})"

    if stale:
        verdict = "UNKNOWN"
        R.extend(stale)
        R.append(f"last known: {clr}, {s}")
    elif clr == "scrub":
        verdict = "NO_GO"
        eta = latest.get("eta") or 0
        a["est_go_tick"] = tick + int(eta) + tail_i + WX_SETTLE_TICKS
        R.append(f"clearance SCRUB: launch held on pad; {s}")
        R.append(f"server next_clear_eta {eta} ticks; + learned caution tail {tail_i} + settle {WX_SETTLE_TICKS} "
                 f"=> est GO at tick {a['est_go_tick']}")
        R.append("fronts can re-pulse after caution (seen at tick 285-288): treat estimate as earliest, not promise")
    elif clr == "caution":
        verdict = "HOLD"
        a["est_go_tick"] = tick + tail_i + WX_SETTLE_TICKS if slope < 0 else None
        R.append(f"clearance CAUTION: shear degrades ascent; {s}")
        R.append("shear rising: may escalate to scrub" if slope > SLOPE_EPS else
                 f"shear falling {slope:+.2f}/tick" if slope < -SLOPE_EPS else "shear flat")
    else:
        verdict = "GO"
        if front == "BUILDING":
            verdict = "HOLD"
            R.append(f"front BUILDING since tick {building_since}: shear rising {slope:+.2f} m/s/tick; {s}")
            if to_caution is not None:
                R.append(f"projected caution in ~{to_caution} ticks (tick ~{tick + to_caution})"
                         + (f", scrub in ~{to_scrub} (linear)" if to_scrub else ""))
        elif front == "CLEARING":
            verdict = "HOLD"
            R.append(f"front CLEARING: shear decaying ({slope:+.2f}/tick) after storm; {s}")
        elif last_bad is not None and calm_run < WX_SETTLE_TICKS and (tick - last_bad) <= 40:
            verdict = "HOLD"
            a["est_go_tick"] = tick + (WX_SETTLE_TICKS - calm_run)
            R.append(f"recently cleared (last bad tick {last_bad}); {calm_run}/{WX_SETTLE_TICKS} calm ticks so far")
        elif to_caution is not None and to_caution < WX_GO_HORIZON:
            verdict = "HOLD"
            R.append(f"projected caution in {to_caution} ticks (< horizon {WX_GO_HORIZON}); {s}")
        else:
            R.append(f"clear and {'calm' if not elevated else 'stable'}; {s}")
            R.append(f"no rise projected within {WX_GO_HORIZON}-tick horizon; data fresh")
    a["verdict"] = verdict
    if verdict == "GO" and lead:
        a["warnings"].append(f"fronts ramp from baseline to caution in ~{lead} ticks; re-check right before launch")
    return a


# ----------------------------------------------------------------------------- persistence
SCHEMA = """
CREATE TABLE IF NOT EXISTS assessments (
  tick INTEGER PRIMARY KEY, created_at REAL, verdict TEXT, front_state TEXT, clearance TEXT,
  shear REAL, slope REAL, reasons TEXT, infra_ok INTEGER, est_go_tick INTEGER);
CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, tick INTEGER, created_at REAL, severity TEXT, kind TEXT, message TEXT);
"""


class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.path = path
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    def put_assessment(self, a, infra_ok):
        if a.get("tick") is None:
            return
        w = a.get("weather") or {}
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO assessments VALUES (?,?,?,?,?,?,?,?,?,?)", (
                a["tick"], time.time(), a["verdict"], a["front_state"], w.get("clearance"),
                w.get("wind_shear_ms"), a.get("slope"), json.dumps(a["reasons"]), int(bool(infra_ok)),
                a.get("est_go_tick")))
            self.db.commit()

    def alert(self, tick, severity, kind, message):
        with self.lock:
            cur = self.db.execute("INSERT INTO alerts (tick, created_at, severity, kind, message) VALUES (?,?,?,?,?)",
                                  (tick, time.time(), severity, kind, message))
            self.db.commit()
            aid = cur.lastrowid
        log(f"ALERT #{aid} [{severity}] {kind} @tick {tick}: {message}")

    def alerts(self, after_id=0, limit=200):
        with self.lock:
            rows = self.db.execute("SELECT id,tick,created_at,severity,kind,message FROM alerts WHERE id>? "
                                   "ORDER BY id DESC LIMIT ?", (after_id, limit)).fetchall()
        return [dict(zip(("id", "tick", "created_at", "severity", "kind", "message"), r)) for r in rows]

    def assessments(self, since_tick):
        with self.lock:
            rows = self.db.execute("SELECT tick,verdict,front_state,clearance,shear,slope,infra_ok,est_go_tick "
                                   "FROM assessments WHERE tick>=? ORDER BY tick", (since_tick,)).fetchall()
        return [dict(zip(("tick", "verdict", "front_state", "clearance", "shear", "slope", "infra_ok",
                          "est_go_tick"), r)) for r in rows]


# ----------------------------------------------------------------------------- live collector
PULSE_COLS = ("tick, stream_epoch, home_spaceport_id, wx_clearance, wx_wind_shear_ms, wx_cloud_cover, "
              "wx_lightning_risk, wx_next_clear_eta_ticks")


def _row_to_wx(r):
    return {"tick": r["tick"], "epoch": r["stream_epoch"], "home": r["home_spaceport_id"],
            "clearance": (r["wx_clearance"] or "").lower() or None, "shear": r["wx_wind_shear_ms"],
            "cloud": r["wx_cloud_cover"], "lightning": r["wx_lightning_risk"], "eta": r["wx_next_clear_eta_ticks"]}


class Watcher:
    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()
        self.series = {}             # tick -> wx row (highest epoch wins)
        self.epoch = None
        self.latest_tick = None
        self.last_full_tick = None
        self.home = None
        self.base_prob = None
        self.home_name = None
        self.ingestor = None
        self.server = None
        self.mc_error = None
        self.health = None
        self.containers = {}
        self.docker_error = None
        self.controller = None
        self.controller_error = None
        self.last_infra = 0.0
        self.status = {"verdict": "UNKNOWN", "reasons": ["starting"]}
        self.prev = None
        self.alerted_waiting = set()
        self.brief = None
        self.brief_tick = None
        self.brief_running = False
        self.persisted = (None, None)

    # -- cheap per-loop reads
    def poll_cheap(self):
        try:
            top = mc_sql("SELECT stream_epoch, tick FROM telemetry_pulses ORDER BY stream_epoch DESC, seq DESC LIMIT 1",
                         limit=1)
            kv = mc_sql("SELECT key, value_json, updated_at FROM kv WHERE key IN ('ingestor_health','server_health')",
                        limit=5)
            self.mc_error = None
        except Exception as e:  # noqa: BLE001
            self.mc_error = f"{type(e).__name__}: {e}"[:200]
            return False
        for r in kv:
            try:
                v = json.loads(r["value_json"]) if r["value_json"] else {}
            except ValueError:
                v = {}
            v["_updated_at"] = r["updated_at"]
            if r["key"] == "ingestor_health":
                self.ingestor = v
            else:
                self.server = v
        if not top:
            return False
        ep, tk = top[0]["stream_epoch"], top[0]["tick"]
        advanced = ep != self.epoch or tk != self.latest_tick
        if advanced:
            self.fetch_series(ep, tk)
        return advanced

    def fetch_series(self, ep, tk):
        full = (ep != self.epoch or self.last_full_tick is None or tk < (self.latest_tick or 0)
                or tk - self.last_full_tick >= 100)
        lo = tk - WX_HISTORY_TICKS if full else (self.latest_tick or tk) - 3
        rows = mc_sql(f"SELECT {PULSE_COLS} FROM telemetry_pulses WHERE tick > ? AND tick <= ? ORDER BY tick",
                      (lo, tk), limit=10000)
        if full:
            self.series = {}
            self.last_full_tick = tk
        for r in rows:
            w = _row_to_wx(r)
            old = self.series.get(w["tick"])
            if old is None or w["epoch"] >= old["epoch"]:
                self.series[w["tick"]] = w
        for t in [t for t in self.series if t <= tk - WX_HISTORY_TICKS]:
            del self.series[t]
        self.epoch, self.latest_tick = ep, tk
        last = self.series.get(tk)
        home = last["home"] if last else None
        if home and home != self.home:
            self.home = home
            try:
                c = mc_sql("SELECT name, base_clear_weather_prob FROM catalog_spaceports WHERE id = ?", (home,), limit=1)
                if c:
                    self.home_name, self.base_prob = c[0]["name"], c[0]["base_clear_weather_prob"]
            except Exception as e:  # noqa: BLE001
                log(f"catalog lookup failed: {e}")

    # -- slower infra reads (every WX_INFRA_EVERY_S)
    def poll_infra(self):
        self.last_infra = time.time()
        try:
            self.health = http_get_json(MC_URL + "/api/health", timeout=3)
        except Exception as e:  # noqa: BLE001
            self.health = {"error": f"{type(e).__name__}: {e}"[:200]}
        try:
            out = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}"],
                                 capture_output=True, text=True, timeout=5)
            cs = {}
            for line in out.stdout.splitlines():
                if "\t" in line:
                    n, st = line.split("\t", 1)
                    cs[n] = st
            self.containers, self.docker_error = cs, (out.stderr.strip()[:200] or None) if out.returncode else None
        except Exception as e:  # noqa: BLE001
            self.docker_error = f"{type(e).__name__}: {e}"[:200]
        try:
            self.controller = http_get_json(CONTROLLER_URL + "/v1/status", timeout=1.0)
            self.controller_error = None
        except Exception as e:  # noqa: BLE001
            self.controller = None
            self.controller_error = f"unreachable ({type(e).__name__})"

    def infra_summary(self):
        ing = self.ingestor or {}
        h = self.health or {}
        polls = h.get("polls") or []
        poll_err = [{"endpoint": p.get("endpoint"), "error_count": p.get("error_count"),
                     "last_error": p.get("last_error")} for p in polls if p.get("last_error")]
        du = shutil.disk_usage("/")
        cont = {}
        for n in WATCHED_CONTAINERS:
            st = self.containers.get(n)
            cont[n] = {"status": st or "absent", "up": bool(st and st.startswith("Up")),
                       "unhealthy": bool(st and "unhealthy" in st)}
        age = ing.get("last_packet_age_s")
        if age is not None and ing.get("_updated_at"):
            age = round(float(age) + max(0.0, time.time() - float(ing["_updated_at"])), 1)
        mc_up = cont["mission-control"]["up"] if self.containers else None
        ok = (self.mc_error is None and ing.get("state") == "streaming" and mc_up is not False
              and not cont["mission-control"]["unhealthy"])
        return {
            "ok": bool(ok),
            "mission_control_reachable": self.mc_error is None, "mc_error": self.mc_error,
            "ingestor": {k: ing.get(k) for k in ("state", "stream_epoch", "seq_lag", "last_tick",
                                                 "unrecoverable_gaps", "reconnects", "epoch_resets", "last_error")}
            | {"last_packet_age_s": age},
            "server": {k: (self.server or {}).get(k) for k in ("tick", "tick_ms", "paused", "status")},
            "poller_errors": poll_err,
            "containers": cont, "docker_error": self.docker_error,
            "db_size_mb": (h.get("db") or {}).get("size_mb"),
            "disk_free_gb": round(du.free / 1e9, 1), "disk_used_pct": round(100 * du.used / du.total, 1),
            "health_error": h.get("error"),
        }

    def controller_summary(self, a):
        if self.controller is None:
            return {"reachable": False, "error": self.controller_error, "waiting": []}
        waiting = []
        for m in (self.controller.get("missions") or []):
            st = str(m.get("state") or "")
            if st in WAITING_STATES:
                note = f"mission {m.get('id')} {st}, verdict {a['verdict']}"
                if a.get("est_go_tick"):
                    note += f", est GO at tick {a['est_go_tick']}"
                waiting.append({"id": m.get("id"), "state": st, "note": note})
        return {"reachable": True, "tick": self.controller.get("tick"),
                "weather": self.controller.get("weather"), "waiting": waiting}

    def step(self):
        advanced = self.poll_cheap()
        if time.time() - self.last_infra >= WX_INFRA_EVERY_S:
            self.poll_infra()
        series = [self.series[t] for t in sorted(self.series)]
        ctx = {"now": time.time(), "ingestor": self.ingestor, "server": self.server, "mc_error": self.mc_error,
               "home": {"id": self.home, "name": self.home_name}, "base_clear_prob": self.base_prob}
        a = analyze(series, ctx)
        infra = self.infra_summary()
        a["infra"] = infra
        a["controller"] = self.controller_summary(a)
        a["llm"] = {"enabled": WX_LLM, "model": WX_LLM_MODEL if WX_LLM else None, "brief": self.brief,
                    "brief_tick": self.brief_tick}
        with self.lock:
            self.status = a
        key = (a.get("tick"), a["verdict"])
        if key != self.persisted and a.get("tick") is not None:
            self.store.put_assessment(a, infra["ok"])
            self.persisted = key
        self.transitions(a, infra)
        return advanced

    def transitions(self, a, infra):
        tick = a.get("tick")
        clr = (a.get("weather") or {}).get("clearance")
        cur = {"verdict": a["verdict"], "front": a.get("front_state"), "clear": clr, "stale": a.get("stale"),
               "cont": {n: c["up"] for n, c in infra["containers"].items()}}
        p = self.prev
        self.prev = cur
        if p is None:
            self.store.alert(tick, "info", "startup",
                             f"weather-watch started: verdict {a['verdict']} ({'; '.join(a['reasons'][:2])})")
            return
        A = self.store.alert
        if cur["stale"] and not p["stale"]:
            A(tick, "warn", "data_stale", "; ".join(a.get("stale_reasons") or []))
        elif p["stale"] and not cur["stale"]:
            A(tick, "info", "data_recovered", "telemetry fresh again")
        if cur["front"] == "BUILDING" and p["front"] != "BUILDING":
            A(tick, "warn", "front_building",
              f"front building: shear {a['weather']['wind_shear_ms']} rising {a['slope']:+.2f}/tick, "
              f"caution projected in ~{a.get('projected_ticks_to_caution')} ticks")
        if clr == "scrub" and p["clear"] != "scrub":
            A(tick, "crit", "scrub_start", f"SCRUB at home pad; est GO tick {a.get('est_go_tick')}")
        elif p["clear"] == "scrub" and clr != "scrub" and clr is not None:
            A(tick, "info", "scrub_end", f"scrub ended -> {clr}")
        if cur["verdict"] != p["verdict"]:
            sev = {"GO": "info", "HOLD": "warn", "NO_GO": "crit", "UNKNOWN": "warn"}[cur["verdict"]]
            A(tick, sev, "verdict_change", f"{p['verdict']} -> {cur['verdict']}: {a['reasons'][0] if a['reasons'] else ''}")
            self.maybe_brief(a)
        for n, up in cur["cont"].items():
            was = p["cont"].get(n)
            if was and not up:
                A(tick, "crit" if n == "mission-control" else "warn", "container_down",
                  f"container {n} not up: {infra['containers'][n]['status']}")
            elif up and was is False:
                A(tick, "info", "container_up", f"container {n} up")
        if a["verdict"] == "GO":
            for w in a["controller"]["waiting"]:
                if w["id"] not in self.alerted_waiting:
                    self.alerted_waiting.add(w["id"])
                    A(tick, "info", "mission_waiting_go", f"{w['note']}: launch weather window is open")
        else:
            self.alerted_waiting.clear()

    # -- optional Claude narration (never affects the verdict)
    def maybe_brief(self, a):
        if not WX_LLM or self.brief_running or a.get("tick") is None:
            return
        if self.brief_tick is not None and a["tick"] - self.brief_tick < WX_LLM_MIN_GAP_TICKS:
            return
        self.brief_running = True
        self.brief_tick = a["tick"]
        digest = {k: a.get(k) for k in ("tick", "verdict", "front_state", "weather", "slope", "reasons",
                                        "projected_ticks_to_caution", "projected_ticks_to_scrub", "est_go_tick")}
        c = a["climatology"]
        digest["climatology"] = {k: c.get(k) for k in ("observed_clear_fraction", "catalog_base_clear_prob",
                                                      "storm_count", "mean_storm_ticks", "mean_clear_run_ticks",
                                                      "ticks_since_last_storm", "mean_building_lead_ticks")}
        digest["thresholds"] = {k: a["thresholds"][k] for k in ("caution_shear", "scrub_shear", "baseline_shear")}
        threading.Thread(target=self._brief_worker, args=(digest,), daemon=True).start()

    def _brief_worker(self, digest):
        try:
            text = llm_brief(digest)
            if text:
                self.brief = text
                self.store.alert(digest["tick"], "info", "llm_brief", text)
        except Exception as e:  # noqa: BLE001
            log(f"llm brief failed (ignored): {type(e).__name__}: {e}")
        finally:
            self.brief_running = False

    def snapshot(self):
        with self.lock:
            return self.status


def llm_brief(digest):
    venv_site = os.path.join(HERE, ".venv", "lib", f"python{sys.version_info.major}.{sys.version_info.minor}",
                             "site-packages")
    if os.path.isdir(venv_site) and venv_site not in sys.path:
        site.addsitedir(venv_site)
    import anthropic  # noqa: PLC0415  (optional dependency, only when WX_LLM=1)

    client = anthropic.Anthropic(timeout=60.0, max_retries=1)   # key from ANTHROPIC_API_KEY env
    try:
        resp = client.beta.messages.create(
            model=WX_LLM_MODEL,
            max_tokens=1024,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low"},
            system=("You are the launch weather officer for a space-race simulation team. Write a 2-3 sentence "
                    "launch-weather brief from the JSON digest. The digest's verdict is authoritative and computed "
                    "deterministically: restate it, never change or second-guess it. Mention shear trend and when "
                    "the window is expected to open or close if the digest says. Plain text, no markdown."),
            messages=[{"role": "user", "content": json.dumps(digest, default=str)}],
        )
    except anthropic.AuthenticationError:
        log("llm brief: authentication failed (check ANTHROPIC_API_KEY)")
        return None
    except anthropic.RateLimitError:
        log("llm brief: rate limited")
        return None
    except anthropic.APIStatusError as e:
        log(f"llm brief: API error {e.status_code}")
        return None
    except anthropic.APIConnectionError:
        log("llm brief: connection error")
        return None
    if resp.stop_reason == "refusal":
        return None
    return " ".join(b.text for b in resp.content if b.type == "text").strip() or None


# ----------------------------------------------------------------------------- HTTP UI
VCOL = {"GO": "#1f9d55", "HOLD": "#d69e2e", "NO_GO": "#e53e3e", "UNKNOWN": "#718096"}
CCOL = {"clear": "#48bb78", "caution": "#ecc94b", "scrub": "#f56565"}


def sparkline(series, th, w=760, h=170):
    pts = series[-150:]
    if len(pts) < 2:
        return "<svg width='%d' height='%d'></svg>" % (w, h)
    ymax = max(max((r["shear"] or 0) for r in pts), th["scrub_shear"]) * 1.08
    t0, t1 = pts[0]["tick"], pts[-1]["tick"]
    X = lambda t: 34 + (w - 44) * (t - t0) / max(1, t1 - t0)  # noqa: E731
    Y = lambda v: h - 18 - (h - 28) * (v / ymax)  # noqa: E731
    out = [f"<svg width='{w}' height='{h}' style='background:#11161f;border-radius:6px'>"]
    for v, col, lab in ((th["caution_shear"], "#ecc94b", "caution"), (th["scrub_shear"], "#f56565", "scrub"),
                        (th["baseline_shear"], "#4a5568", "base")):
        out.append(f"<line x1='34' x2='{w-10}' y1='{Y(v):.1f}' y2='{Y(v):.1f}' stroke='{col}' stroke-dasharray='4 3'/>"
                   f"<text x='2' y='{Y(v)+4:.1f}' fill='{col}' font-size='10'>{v:.0f}</text>")
    path = " ".join(f"{'M' if i == 0 else 'L'}{X(r['tick']):.1f},{Y(r['shear'] or 0):.1f}" for i, r in enumerate(pts))
    out.append(f"<path d='{path}' fill='none' stroke='#90cdf4' stroke-width='1.5'/>")
    for r in pts:
        if r["clearance"] != "clear":
            out.append(f"<circle cx='{X(r['tick']):.1f}' cy='{Y(r['shear'] or 0):.1f}' r='2.2' "
                       f"fill='{CCOL.get(r['clearance'], '#fff')}'/>")
    out.append(f"<text x='34' y='{h-4}' fill='#a0aec0' font-size='10'>tick {t0}</text>"
               f"<text x='{w-70}' y='{h-4}' fill='#a0aec0' font-size='10'>tick {t1}</text></svg>")
    return "".join(out)


def render_html(a, series, alerts):
    e = lambda x: html.escape(str(x))  # noqa: E731
    v = a.get("verdict", "UNKNOWN")
    w = a.get("weather") or {}
    th = a.get("thresholds") or {"caution_shear": 22, "scrub_shear": 35, "baseline_shear": 7}
    c = a.get("climatology") or {}
    inf = a.get("infra") or {}
    ctl = a.get("controller") or {}
    rows = lambda d: "".join(f"<tr><td>{e(k)}</td><td>{e(val)}</td></tr>" for k, val in d)  # noqa: E731
    cur = rows([("tick", a.get("tick")), ("clearance", w.get("clearance")), ("wind shear m/s", w.get("wind_shear_ms")),
                ("slope m/s/tick", a.get("slope")), ("front", a.get("front_state")),
                ("cloud", w.get("cloud_cover")), ("lightning", w.get("lightning_risk")),
                ("next clear eta", w.get("next_clear_eta_ticks")), ("ticks to caution", a.get("projected_ticks_to_caution")),
                ("ticks to scrub", a.get("projected_ticks_to_scrub")), ("est GO tick", a.get("est_go_tick"))])
    cl = rows([("observed clear fraction", c.get("observed_clear_fraction")),
               ("catalog base clear prob", c.get("catalog_base_clear_prob")), ("storms", c.get("storm_count")),
               ("mean storm ticks", c.get("mean_storm_ticks")), ("mean clear run ticks", c.get("mean_clear_run_ticks")),
               ("ticks since last storm", c.get("ticks_since_last_storm")),
               ("mean building lead", c.get("mean_building_lead_ticks")),
               ("caution tail", c.get("learned_caution_tail_ticks")),
               ("thresholds", f"base {th.get('baseline_shear')} / caution {th.get('caution_shear')} ({th.get('caution_source')}) / scrub {th.get('scrub_shear')} ({th.get('scrub_source')})")])
    storms = "".join(f"<tr><td>{s['start']}-{s['end']}</td><td>{s['duration']}</td><td>{s['peak_shear']}</td>"
                     f"<td>{s['scrub_ticks']}</td><td>{s['building_lead_ticks']}</td></tr>"
                     for s in reversed(c.get("storms") or []))
    ing = inf.get("ingestor") or {}
    cont = " ".join(f"<span class='pill' style='background:{'#22543d' if x['up'] else '#742a2a'}'>{e(n)}: {e(x['status'])}</span>"
                    for n, x in (inf.get("containers") or {}).items())
    infr = rows([("infra ok", inf.get("ok")), ("ingestor", f"{ing.get('state')} lag={ing.get('seq_lag')} age={ing.get('last_packet_age_s')}s gaps={ing.get('unrecoverable_gaps')}"),
                 ("server", inf.get("server")), ("db size MB", inf.get("db_size_mb")),
                 ("disk free GB", f"{inf.get('disk_free_gb')} ({inf.get('disk_used_pct')}% used)"),
                 ("poller errors", ", ".join(f"{p['endpoint']}: {p['last_error']}" for p in inf.get("poller_errors") or []) or "none"),
                 ("controller", "reachable" if ctl.get("reachable") else ctl.get("error"))])
    waiting = "".join(f"<li>{e(m['note'])}</li>" for m in ctl.get("waiting") or [])
    al = "".join(f"<tr class='{e(x['severity'])}'><td>{e(x['id'])}</td><td>{e(x['tick'])}</td>"
                 f"<td>{time.strftime('%H:%M:%S', time.localtime(x['created_at']))}</td><td>{e(x['severity'])}</td>"
                 f"<td>{e(x['kind'])}</td><td>{e(x['message'])}</td></tr>" for x in alerts)
    brief = (a.get("llm") or {}).get("brief")
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="3">
<title>weather-watch {e(v)}</title><style>
body{{background:#0b0f16;color:#e2e8f0;font:14px/1.45 -apple-system,Segoe UI,Roboto,sans-serif;margin:18px}}
h2{{font-size:15px;color:#90cdf4;margin:14px 0 6px}} table{{border-collapse:collapse}} td,th{{padding:2px 10px 2px 0;vertical-align:top}}
td:first-child{{color:#a0aec0}} .badge{{display:inline-block;font-size:42px;font-weight:800;padding:6px 26px;border-radius:10px;background:{VCOL.get(v)}}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:8px 28px}} .pill{{padding:2px 8px;border-radius:9px;margin-right:6px;font-size:12px}}
.crit td{{color:#feb2b2}} .warn td{{color:#faf089}} ul{{margin:4px 0}} .muted{{color:#718096;font-size:12px}}</style></head><body>
<div><span class="badge">{e(v)}</span> <span style="font-size:18px;margin-left:14px">launch-now verdict for {e((a.get('home_spaceport') or {}).get('name') or (a.get('home_spaceport') or {}).get('id'))} at tick {e(a.get('tick'))} &middot; front {e(a.get('front_state'))}</span></div>
<ul>{''.join(f'<li>{e(r)}</li>' for r in a.get('reasons') or [])}{''.join(f'<li class=muted>{e(r)}</li>' for r in a.get('warnings') or [])}</ul>
{f'<p><b>Brief:</b> {e(brief)}</p>' if brief else ''}
<h2>Wind shear (last 150 ticks)</h2>{sparkline(series, th)}
<div class="grid"><div><h2>Current</h2><table>{cur}</table></div><div><h2>Climatology</h2><table>{cl}</table></div></div>
<div class="grid"><div><h2>Storms</h2><table><tr><th>ticks</th><th>dur</th><th>peak</th><th>scrub</th><th>lead</th></tr>{storms}</table></div>
<div><h2>Infra</h2><div>{cont}</div><table>{infr}</table>{f'<h2>Missions waiting</h2><ul>{waiting}</ul>' if waiting else ''}</div></div>
<h2>Recent alerts</h2><table>{al}</table>
<p class="muted">read-only: local mission-control SQL + health only; refreshes every 3 s. JSON: /api/status /api/alerts /api/history</p>
</body></html>"""


def make_handler(watcher, store):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # quiet
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(data)))
            self.send_header("cache-control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                if u.path == "/healthz":
                    s = watcher.snapshot()
                    return self._send(200, json.dumps({"ok": True, "tick": s.get("tick"), "verdict": s.get("verdict")}))
                if u.path == "/api/status":
                    return self._send(200, json.dumps(watcher.snapshot(), default=str))
                if u.path == "/api/alerts":
                    after = int(q.get("after_id", ["0"])[0])
                    return self._send(200, json.dumps({"alerts": store.alerts(after)}))
                if u.path == "/api/history":
                    n = max(1, min(int(q.get("ticks", ["200"])[0]), WX_HISTORY_TICKS))
                    ser = [watcher.series[t] for t in sorted(watcher.series)][-n:]
                    since = ser[0]["tick"] if ser else 0
                    ver = {r["tick"]: r for r in store.assessments(since)}
                    hist = [{"tick": r["tick"], "clearance": r["clearance"], "shear": r["shear"], "cloud": r["cloud"],
                             "lightning": r["lightning"], "eta": r["eta"],
                             "verdict": (ver.get(r["tick"]) or {}).get("verdict"),
                             "front_state": (ver.get(r["tick"]) or {}).get("front_state")} for r in ser]
                    return self._send(200, json.dumps({"ticks": len(hist), "history": hist}))
                if u.path in ("/", "/index.html"):
                    ser = [watcher.series[t] for t in sorted(watcher.series)]
                    return self._send(200, render_html(watcher.snapshot(), ser, store.alerts(0, 25)),
                                      "text/html; charset=utf-8")
                return self._send(404, json.dumps({"error": "not found"}))
            except Exception as ex:  # noqa: BLE001
                return self._send(500, json.dumps({"error": f"{type(ex).__name__}: {ex}"}))
    return H


# ----------------------------------------------------------------------------- self-test
OBSERVED = [  # ticks 264..298 from the real server (epoch 5): (clearance, shear, eta)
    ("clear", 7.35, 0), ("clear", 9.09, 0), ("clear", 12.08, 0), ("clear", 15.99, 0), ("clear", 20.51, 0),
    ("caution", 25.36, 0), ("caution", 30.30, 0),
    ("scrub", 35.11, 14), ("scrub", 39.59, 13), ("scrub", 43.61, 12), ("scrub", 47.01, 11), ("scrub", 49.70, 10),
    ("scrub", 51.60, 9), ("scrub", 52.66, 8), ("scrub", 52.86, 7), ("scrub", 52.20, 6), ("scrub", 50.70, 5),
    ("scrub", 48.43, 4), ("scrub", 45.44, 3), ("scrub", 41.83, 2), ("scrub", 37.73, 1),
    ("caution", 33.68, 0), ("caution", 30.12, 0), ("caution", 26.88, 0),
    ("scrub", 36.29, 7), ("scrub", 44.78, 6), ("scrub", 50.85, 5), ("scrub", 53.77, 4), ("scrub", 53.23, 3),
    ("scrub", 49.32, 2), ("scrub", 42.50, 1),
    ("caution", 33.63, 0), ("caution", 23.94, 0), ("clear", 14.99, 0), ("clear", 8.70, 0),
]


def selftest():
    series = [{"tick": t, "clearance": "clear", "shear": 7.06, "cloud": 0.058, "lightning": 0.0, "eta": 0}
              for t in range(200, 264)]
    for i, (c, s, eta) in enumerate(OBSERVED):
        series.append({"tick": 264 + i, "clearance": c, "shear": s, "cloud": 0.1, "lightning": 0.1, "eta": eta})
    series += [{"tick": t, "clearance": "clear", "shear": 7.06, "cloud": 0.058, "lightning": 0.0, "eta": 0}
               for t in range(299, 320)]
    res = {}
    for k in range(10, len(series) + 1):
        sub = series[:k]
        t = sub[-1]["tick"]
        ctx = {"now": 1000.0, "ingestor": {"state": "streaming", "last_packet_age_s": 1.0, "_updated_at": 1000.0},
               "server": {"tick": t, "tick_ms": 2500, "paused": False, "_updated_at": 1000.0}, "home": {"id": "synthetic"}}
        a = analyze(sub, ctx)
        res[t] = a
    timeline = []
    for t in sorted(res):
        a = res[t]
        if not timeline or timeline[-1][1] != a["verdict"] or timeline[-1][2] != a["front_state"]:
            timeline.append((t, a["verdict"], a["front_state"]))
    print("timeline (first tick, verdict, front_state):")
    for row in timeline:
        print("  ", row)
    fails = []

    def check(cond, msg):
        print(("PASS " if cond else "FAIL ") + msg)
        if not cond:
            fails.append(msg)

    check(all(res[t]["verdict"] == "GO" for t in range(220, 264)), "calm 220-263 -> GO")
    first_building = min((t for t in res if res[t]["front_state"] == "BUILDING"), default=None)
    first_caution = 269
    check(first_building is not None and first_caution - first_building >= 4,
          f"BUILDING flagged at tick {first_building}, {first_caution - (first_building or 0)} ticks before caution (>=4)")
    check(all(res[t]["verdict"] == "HOLD" and res[t]["front_state"] == "BUILDING" for t in range(264, 269)),
          "clear but building 264-268 -> HOLD/BUILDING")
    check(all(res[t]["verdict"] == "HOLD" for t in (269, 270, 285, 286, 287, 295, 296)), "caution ticks -> HOLD")
    scrubs = [264 + i for i, o in enumerate(OBSERVED) if o[0] == "scrub"]
    check(all(res[t]["verdict"] == "NO_GO" and res[t]["est_go_tick"] for t in scrubs),
          f"scrub ticks -> NO_GO with est GO tick (first: {res[271]['est_go_tick']}, last: {res[294]['est_go_tick']})")
    check(all(res[t]["verdict"] == "HOLD" for t in (297, 298)), "clearing 297-298 -> HOLD")
    go_back = min((t for t in res if t > 298 and res[t]["verdict"] == "GO"), default=None)
    check(go_back is not None and go_back <= 305, f"back to GO at tick {go_back} (after settle)")
    seq = [v for _, v, _ in timeline]
    compact = [v for i, v in enumerate(seq) if i == 0 or seq[i - 1] != v]
    check(compact == ["GO", "HOLD", "NO_GO", "HOLD", "NO_GO", "HOLD", "GO"], f"verdict sequence {compact}")
    st = res[319]["climatology"]
    check(st["storm_count"] == 1 and st["storms"][0]["start"] == 269 and st["storms"][0]["end"] == 296,
          f"storm detected {st['storms'][0]['start']}-{st['storms'][0]['end']} peak {st['storms'][0]['peak_shear']}")
    th = res[319]["thresholds"]
    check(20.51 < th["caution_shear"] < 23.94 and 33.68 < th["scrub_shear"] < 35.11, f"learned thresholds {th['caution_shear']}/{th['scrub_shear']}")
    stale_ctx = {"now": 1000.0, "ingestor": {"state": "reconnecting", "last_packet_age_s": 60, "_updated_at": 1000.0},
                 "server": {"tick": 400, "tick_ms": 2500, "paused": False, "_updated_at": 1000.0}}
    sa = analyze(series, stale_ctx)
    check(sa["verdict"] == "UNKNOWN" and len(sa["reasons"]) >= 2, f"stale data -> UNKNOWN ({sa['reasons'][:2]})")
    print("SELFTEST", "PASSED" if not fails else f"FAILED ({len(fails)})")
    return 0 if not fails else 1


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="one live analysis, print status JSON")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(selftest())
    if args.once:
        w = Watcher(Store(":memory:" if os.environ.get("WX_ONCE_NO_DB", "1") == "1" else WX_DB))
        w.prev = {}  # suppress startup alert noise
        w.poll_cheap(); w.poll_infra()
        series = [w.series[t] for t in sorted(w.series)]
        ctx = {"now": time.time(), "ingestor": w.ingestor, "server": w.server, "mc_error": w.mc_error,
               "home": {"id": w.home, "name": w.home_name}, "base_clear_prob": w.base_prob}
        a = analyze(series, ctx)
        a["infra"] = w.infra_summary()
        a["controller"] = w.controller_summary(a)
        print(json.dumps(a, indent=2, default=str))
        return
    store = Store(WX_DB)
    watcher = Watcher(store)
    srv = ThreadingHTTPServer(("127.0.0.1", WX_PORT), make_handler(watcher, store))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log(f"weather-watch on http://127.0.0.1:{WX_PORT}  MC={MC_URL}  controller={CONTROLLER_URL}  llm={WX_LLM}")
    while True:
        t0 = time.time()
        try:
            watcher.step()
        except Exception:  # noqa: BLE001
            log("loop error:\n" + traceback.format_exc(limit=5))
        time.sleep(max(0.2, WX_INTERVAL_S - (time.time() - t0)))


if __name__ == "__main__":
    main()
