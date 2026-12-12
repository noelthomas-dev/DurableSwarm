"""Query API (read side) + live push channel + static UI.

All routes are under /api. Every read opens its own SQLite connection (WAL lets readers run beside the writer).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import Settings, load_settings
from .db import connect
from .service import Service

log = logging.getLogger("mission_control.api")


def _rows(conn: sqlite3.Connection, sql: str, params: tuple | list = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]


def _one(conn: sqlite3.Connection, sql: str, params: tuple | list = ()) -> dict | None:
    r = conn.execute(sql, tuple(params)).fetchone()
    return dict(r) if r else None


def _j(v: str | None, default: Any = None) -> Any:
    if v is None:
        return default
    try:
        return json.loads(v)
    except Exception:
        return default


class SqlIn(BaseModel):
    sql: str
    params: list = []
    limit: int = 1000


def downsample(rows: list, max_points: int) -> list:
    if max_points <= 0 or len(rows) <= max_points:
        return rows
    step = len(rows) / max_points
    out = [rows[int(i * step)] for i in range(max_points)]
    if out[-1] is not rows[-1]:
        out[-1] = rows[-1]
    return out


def create_app(settings: Settings | None = None, start_service: bool | None = None) -> FastAPI:
    s = settings or load_settings()
    svc = Service(s)
    run_bg = (s.ingest or s.poll) if start_service is None else start_service

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if run_bg:
            await svc.start()
        yield
        if run_bg:
            await svc.stop()

    app = FastAPI(title="mission-control", version="0.1.0", lifespan=lifespan,
                  description="Space Race ground segment: query API over the ingested SQLite store. Schema: see README.")
    app.state.svc = svc
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @contextmanager
    def db():
        conn = connect(s.db_path)
        try:
            yield conn
        finally:
            conn.close()

    def now_tick(c: sqlite3.Connection) -> int:
        r = _one(c, "SELECT tick FROM v_now")
        return (r or {}).get("tick") or 0

    # ------------------------------------------------------------------ health / overview
    @app.get("/api/health")
    def health():
        h = svc.health()
        with db() as c:
            h["server"] = svc.store.kv_get("server_health")
            h["db"] = {"path": str(s.db_path), "packets": _one(c, "SELECT COUNT(*) AS n FROM stream_packets")["n"],
                       "size_mb": round(Path(s.db_path).stat().st_size / 1e6, 2) if Path(s.db_path).exists() else 0}
            h["gaps"] = _rows(c, "SELECT * FROM stream_gaps ORDER BY id DESC LIMIT 20")
            h["epochs"] = _rows(c, "SELECT stream_epoch, first_seen_at, previous_epoch, previous_last_seq FROM stream_epochs ORDER BY stream_epoch DESC")
        return h

    def compute_alerts(c: sqlite3.Connection) -> list[dict]:
        out: list[dict] = []
        tick = now_tick(c)
        ing = svc.ingestor.health()
        srv = svc.store.kv_get("server_health") or {}

        def add(sev, key, title, detail="", plane="stream", t=None):
            out.append({"severity": sev, "key": key, "title": title, "detail": detail, "plane": plane, "tick": t})

        if not s.token:
            add("critical", "no_token", "No team token configured", "Set SPACERACE_API_TOKEN or run `mission-control register`.")
        elif ing["state"] != "streaming":
            add("critical", "stream_down", f"Stream {ing['state']}", ing.get("last_error") or "reconnecting with backoff")
        elif ing.get("last_packet_age_s") and ing["last_packet_age_s"] > 5 and not srv.get("paused"):
            add("warning", "stream_stale", f"No packet for {ing['last_packet_age_s']:.0f}s", "server may be slow or socket stuck")
        if srv.get("paused"):
            add("info", "paused", "Server clock is paused", "ticks are not advancing", "discovery")
        lost = _one(c, "SELECT COUNT(*) AS n, COALESCE(SUM(to_seq-from_seq+1-recovered_count),0) AS seqs FROM stream_gaps "
                       "WHERE unrecoverable=1 AND detected_at > ?", (time.time() - 600,))
        if lost and lost["n"]:
            add("warning", "gaps", f"{lost['seqs']} stream packets lost in the last 10 min",
                f"{lost['n']} gap(s) evicted from the 16-tick ring; cold recovery attempted")
        p = _one(c, "SELECT * FROM telemetry_pulses ORDER BY stream_epoch DESC, seq DESC LIMIT 1")
        if p:
            if p["wx_clearance"] and p["wx_clearance"] != "clear":
                add("warning" if p["wx_clearance"] in ("scrub", "no_go", "hold", "red") else "info", "weather",
                    f"Home weather: {p['wx_clearance']}",
                    f"{p['home_spaceport_id']} wind {p['wx_wind_shear_ms'] or 0:.0f} m/s, lightning {100 * (p['wx_lightning_risk'] or 0):.0f}%"
                    + (f", clear in {p['wx_next_clear_eta_ticks']} ticks" if p['wx_next_clear_eta_ticks'] else ""), "actions", p["tick"])
            if p["cash"] is not None and p["cash"] < 250_000:
                add("warning", "cash_low", f"Cash low: ${p['cash']:,.0f}", "HITL stands need $2,000 / $750", "markets", p["tick"])
        for a in _rows(c, "SELECT * FROM v_our_fleet_status"):
            name = a["label"] or a["assembly_id"]
            if a["has_fault"] or a["fault_flag"]:
                add("warning", f"fault:{a['assembly_id']}", f"{name}: fault", f"at {a['node_id']}", "actions", a["tick"])
            if a["health"] is not None and a["health"] < 0.5:
                add("warning", f"health:{a['assembly_id']}", f"{name}: health {100 * a['health']:.0f}%", f"at {a['node_id']}", "actions", a["tick"])
            if a["bus_temp_k"] is not None and (a["bus_temp_k"] > 380 or a["bus_temp_k"] < 200):
                add("warning", f"temp:{a['assembly_id']}", f"{name}: bus {a['bus_temp_k']:.0f} K", "thermal limits ~200-395 K", "actions", a["tick"])
            if a["alive"] == 0:
                add("critical", f"dead:{a['assembly_id']}", f"{name}: not alive", f"at {a['node_id']}", "actions", a["tick"])
        for r in _rows(c, "SELECT * FROM action_receipts WHERE ok=0 AND tick >= ? ORDER BY tick DESC LIMIT 5", (tick - 10,)):
            add("warning", f"receipt:{r['stream_epoch']}:{r['seq']}", f"Action failed: {r['action_kind'] or 'action'}", r["summary"] or "", "actions", r["tick"])
        # a forfeited RFP bond is the costliest silent failure seen in practice: keep it on screen for 120 ticks
        for e in _rows(c, "SELECT * FROM events WHERE category='rfp_default' AND tick >= ? ORDER BY tick DESC LIMIT 3", (tick - 120,)):
            add("critical", f"forfeit:{e['stream_epoch']}:{e['seq']}", "RFP bond forfeited", e["message"] or "", "markets", e["tick"])
        for e in _rows(c, "SELECT * FROM events WHERE severity IN ('warning','error','critical','alert') AND category != 'rfp_default' "
                          "AND tick >= ? ORDER BY tick DESC LIMIT 5", (tick - 20,)):
            add("critical" if e["severity"] in ("critical", "error") else "warning", f"event:{e['stream_epoch']}:{e['seq']}",
                f"{e['category']}", e["message"] or "", "stream", e["tick"])
        for f in _rows(c, "SELECT * FROM flights WHERE tick >= ? AND outcome NOT IN ('success','orbit_achieved','landed','docked') ORDER BY tick DESC LIMIT 3", (tick - 20,)):
            add("warning", f"flight:{f['stream_epoch']}:{f['seq']}", f"Flight {f['phase']}: {f['outcome']}", f["diagnostic"] or "", "actions", f["tick"])
        for d in _rows(c, "SELECT * FROM dms WHERE tick >= ? ORDER BY tick DESC LIMIT 3", (tick - 20,)):
            add("info", f"dm:{d['stream_epoch']}:{d['seq']}", f"DM from {d['sender_id']}: {d['topic']}", d["body"] or "", "markets", d["tick"])
        # open RFPs closing soon are listed under Overview > Deadlines; alert only for ones we bid on
        for r in _rows(c, "SELECT * FROM v_rfp_deadline WHERE ticks_to_bid_deadline BETWEEN 0 AND 5 AND my_bid_json IS NOT NULL ORDER BY ticks_to_bid_deadline"):
            mine = True
            add("info", f"rfp:{r['rfp_id']}", f"RFP closes in {r['ticks_to_bid_deadline']} ticks{' (we bid)' if mine else ''}",
                r["title"] or "", "markets", tick)
        me = (svc.store.kv_get("whoami") or {}).get("company_id")
        for r in _rows(c, "SELECT * FROM rfps WHERE winner_company_id=? AND status='awarded' ORDER BY delivery_deadline_tick", (me,)):
            left = (r["delivery_deadline_tick"] or 0) - tick
            # a won RFP is a bond at risk from the moment it is awarded: never just "info"
            add("critical" if left <= 60 else "warning", f"owe:{r['rfp_id']}",
                f"We owe delivery: {r['rfp_id']} in {left} ticks", f"{r['title']} at {r['node_id']} (award ${r['award_usd'] or 0:,.0f}; bond forfeited if late)",
                "markets", tick)
        for k in _rows(c, "SELECT * FROM contracts WHERE status='defaulted' AND last_seen_tick >= ?", (tick - 30,)):
            add("warning", f"contract:{k['contract_id']}", f"Contract {k['contract_id']} defaulted", "", "markets", k["last_seen_tick"])
        dsn = ing.get("dsn") or {}
        if dsn.get("skipped_to_save_cash"):
            add("info", "dsn", "Cold recovery skipped (free DSN quota used)", "set MC_ALLOW_PAID_DSN=1 to allow paid pulls", "stream")
        order = {"critical": 0, "warning": 1, "info": 2}
        out.sort(key=lambda a: (order.get(a["severity"], 3), -(a["tick"] or 0)))
        return out

    @app.get("/api/alerts")
    def alerts():
        with db() as c:
            return {"tick": now_tick(c), "alerts": compute_alerts(c)}

    @app.get("/api/overview")
    def overview():
        with db() as c:
            tick = now_tick(c)
            p = _one(c, "SELECT * FROM telemetry_pulses ORDER BY stream_epoch DESC, seq DESC LIMIT 1")
            who = svc.store.kv_get("whoami") or {}
            ev = svc.store.kv_get("event_info") or {}
            srv = svc.store.kv_get("server_health") or {}
            me = _one(c, "SELECT * FROM v_leaderboard_latest WHERE me=1")
            ncos = _one(c, "SELECT COUNT(*) AS n FROM v_leaderboard_latest")["n"]
            nev_hist = _rows(c, "SELECT tick, net_economic_value AS nev FROM whoami WHERE tick >= ? ORDER BY tick", (tick - 60,))
            fleet = _rows(c, "SELECT * FROM v_our_fleet_status")
            fin = _rows(c, "SELECT tick, cash, credit_debt FROM telemetry_pulses WHERE stream_epoch=(SELECT stream_epoch FROM stream_cursor) "
                           "ORDER BY seq DESC LIMIT 300")
            fin.reverse()
            recent = _rows(c, "SELECT stream_epoch, seq, tick, kind, payload_json FROM stream_packets WHERE kind != 'telemetry_pulse' "
                              "ORDER BY stream_epoch DESC, seq DESC LIMIT 12")
            last_lb = _rows(c, "SELECT company_id, name, rank, nev, me, is_bot FROM v_leaderboard_latest ORDER BY rank LIMIT 8")
            ing = svc.ingestor.health()
            me_id = who.get("company_id")
            obligations = _rows(c, "SELECT rfp_id, title, node_id, award_usd, delivery_deadline_tick, delivery_deadline_tick - ? AS ticks_left "
                                   "FROM rfps WHERE winner_company_id=? AND status='awarded' ORDER BY delivery_deadline_tick", (tick, me_id))
            closing = _rows(c, "SELECT rfp_id, title, ceiling_usd, bid_count, my_bid_json IS NOT NULL AS we_bid, ticks_to_bid_deadline "
                               "FROM v_rfp_deadline WHERE ticks_to_bid_deadline >= 0 ORDER BY ticks_to_bid_deadline LIMIT 5")
            return {
                "obligations": obligations, "closing_rfps": closing,
                # browser-side link to the agent-ops dashboard; empty = same host as this page, port 8301
                "links": {"agent_ops": os.environ.get("AO_UI_URL", "")},
                "tick": tick, "stream_epoch": ing.get("stream_epoch"), "match_ticks": ev.get("default_match_ticks") or srv.get("default_match_ticks"),
                "tick_ms": srv.get("tick_ms"), "sim_speed": srv.get("sim_speed"), "paused": srv.get("paused"),
                "world_id": srv.get("world_id"), "server_tick": srv.get("tick"), "api_url": s.api_url,
                "company": {"id": who.get("company_id"), "name": who.get("name"), "home_spaceport_id": who.get("home_spaceport_id"),
                            "home_spaceport": who.get("home_spaceport")},
                "cash": p["cash"] if p else who.get("cash_usd"), "credit_debt": p["credit_debt"] if p else who.get("credit_debt"),
                "credit_limit": who.get("credit_limit_usd"), "nev": who.get("net_economic_value"), "nev_hist": nev_hist,
                "reached_orbit": who.get("reached_orbit"), "rank": me["rank"] if me else None, "companies": ncos,
                "beamed_power_revenue_usd": p["beamed_power_revenue_usd"] if p else None,
                "orbital_compute_revenue_usd": p["orbital_compute_revenue_usd"] if p else None,
                "weather": {"clearance": p["wx_clearance"], "wind_shear_ms": p["wx_wind_shear_ms"], "cloud_cover": p["wx_cloud_cover"],
                            "lightning_risk": p["wx_lightning_risk"], "next_clear_eta_ticks": p["wx_next_clear_eta_ticks"],
                            "spaceport_id": p["home_spaceport_id"]} if p else None,
                "in_transit_count": p["in_transit_count"] if p else None, "command_queue_len": p["command_queue_len"] if p else None,
                "fleet": fleet, "finance": downsample(fin, 300), "leaderboard": last_lb,
                "recent": [{**{k: r[k] for k in ("stream_epoch", "seq", "tick", "kind")}, "data": _j(r["payload_json"], {})} for r in recent],
                "alerts": compute_alerts(c), "ingestor": ing,
            }

    # ------------------------------------------------------------------ finance / fleet / flights
    @app.get("/api/series/finance")
    def finance(since_tick: int = 0, max_points: int = 600):
        with db() as c:
            pulses = _rows(c, "SELECT tick, cash, credit_debt, beamed_power_revenue_usd, orbital_compute_revenue_usd FROM telemetry_pulses "
                              "WHERE stream_epoch=(SELECT stream_epoch FROM stream_cursor) AND tick >= ? ORDER BY seq", (since_tick,))
            nev = _rows(c, "SELECT tick, net_economic_value AS nev FROM whoami WHERE tick >= ? ORDER BY tick", (since_tick,))
        return {"pulses": downsample(pulses, max_points), "nev": downsample(nev, max_points)}

    @app.get("/api/fleet")
    def fleet(history_ticks: int = 200):
        with db() as c:
            tick = now_tick(c)
            latest = _rows(c, "SELECT * FROM v_our_fleet_status ORDER BY assembly_id")
            hist = {}
            for a in latest:
                rows = _rows(c, "SELECT tick, health, fuel_t, battery_kwh, bus_temp_k, power_ratio FROM assembly_vitals "
                                "WHERE assembly_id=? AND stream_epoch=? AND tick >= ? ORDER BY tick", (a["assembly_id"], a["stream_epoch"], tick - history_ticks))
                hist[a["assembly_id"]] = downsample(rows, 200)
            snap = _one(c, "SELECT tick, fetched_at, endpoint, reason, body_json FROM state_snapshots ORDER BY id DESC LIMIT 1")
            sbody = _j(snap["body_json"], {}) if snap else {}
            cmds = _rows(c, "SELECT * FROM commands_queued ORDER BY stream_epoch DESC, seq DESC LIMIT 30")
        return {"tick": tick, "assemblies": latest, "history": hist,
                "snapshot": {"tick": snap["tick"], "fetched_at": snap["fetched_at"], "endpoint": snap["endpoint"], "reason": snap["reason"],
                             "transits": sbody.get("transits"), "inventories": sbody.get("inventories"), "pads": sbody.get("pads"),
                             "kits": sbody.get("kits"), "blueprints": [b.get("id") or b.get("blueprint_id") for b in sbody.get("blueprints") or []],
                             "flight_programs": sbody.get("flight_programs"), "orders": sbody.get("orders"),
                             "command_queue": sbody.get("command_queue")} if snap else None,
                "commands_queued": cmds}

    @app.get("/api/flights")
    def flights(limit: int = 200):
        with db() as c:
            return {"flights": _rows(c, "SELECT * FROM flights ORDER BY stream_epoch DESC, seq DESC LIMIT ?", (limit,))}

    @app.get("/api/flights/{epoch}/{seq}")
    def flight_detail(epoch: int, seq: int, max_points: int = 1500):
        with db() as c:
            f = _one(c, "SELECT * FROM flights WHERE stream_epoch=? AND seq=?", (epoch, seq))
            if not f:
                raise HTTPException(404, "flight not found")
            f["events"] = _j(f.pop("events_json"), [])
            main = _rows(c, "SELECT * FROM flight_trace WHERE stream_epoch=? AND flight_seq=? AND track='main' ORDER BY i", (epoch, seq))
            boost = _rows(c, "SELECT * FROM flight_trace WHERE stream_epoch=? AND flight_seq=? AND track='booster' ORDER BY i", (epoch, seq))
            raw = _one(c, "SELECT payload_json FROM stream_packets WHERE stream_epoch=? AND seq=?", (epoch, seq))
            extra = {k: v for k, v in (_j(raw["payload_json"], {}) if raw else {}).items() if k not in ("telemetry", "booster_telemetry")}
        return {"flight": f, "trace": downsample(main, max_points), "booster_trace": downsample(boost, max_points), "raw": extra}

    # ------------------------------------------------------------------ markets
    @app.get("/api/markets/macro")
    def macro(since_tick: int = 0, max_points: int = 400):
        with db() as c:
            last_tick = _one(c, "SELECT MAX(tick) AS t FROM macro_curves")["t"]
            latest = _rows(c, "SELECT * FROM macro_curves WHERE tick=?", (last_tick,)) if last_tick is not None else []
            series: dict[str, list] = {}
            for m in latest:
                rows = _rows(c, "SELECT tick, current_price, saturation, implied_q_world, q_world_last_tick FROM macro_curves "
                                "WHERE market=? AND tick >= ? ORDER BY tick", (m["market"], since_tick))
                series[m["market"]] = downsample(rows, max_points)
            cps = _rows(c, "SELECT * FROM macro_commodity_prices WHERE tick=?", (last_tick,)) if last_tick is not None else []
        return {"tick": last_tick, "curves": latest, "series": series, "commodity_prices": cps}

    @app.get("/api/markets/orderbook")
    def orderbook(node_id: str | None = None, commodity: str | None = None, max_points: int = 400):
        with db() as c:
            snap = _one(c, "SELECT tick, body_json FROM orderbook_snapshots ORDER BY tick DESC LIMIT 1")
            body = _j(snap["body_json"], {}) if snap else {}
            orders = body.get("orders") or (body.get("bids") or []) + (body.get("asks") or [])
            books: dict[str, dict] = {}
            for o in orders:
                k = f"{o.get('node_id')}|{o.get('commodity')}"
                b = books.setdefault(k, {"node_id": o.get("node_id"), "commodity": o.get("commodity"), "bids": [], "asks": []})
                (b["bids"] if o.get("side") == "buy" else b["asks"]).append(o)
            for b in books.values():
                b["bids"].sort(key=lambda o: -(o.get("limit_price") or 0))
                b["asks"].sort(key=lambda o: o.get("limit_price") or 0)
                bb = b["bids"][0]["limit_price"] if b["bids"] else None
                ba = b["asks"][0]["limit_price"] if b["asks"] else None
                b["best_bid"], b["best_ask"] = bb, ba
                b["spread_pct"] = (ba - bb) / ((ba + bb) / 2) * 100 if bb and ba else None
            series = []
            if node_id and commodity:
                series = downsample(_rows(c, "SELECT tick, best_bid, best_ask, bid_qty, ask_qty FROM book_top WHERE node_id=? AND commodity=? ORDER BY tick",
                                          (node_id, commodity)), max_points)
            pairs = _rows(c, "SELECT node_id, commodity, COUNT(*) AS polls FROM book_top GROUP BY node_id, commodity ORDER BY node_id, commodity")
        return {"tick": snap["tick"] if snap else None, "books": sorted(books.values(), key=lambda b: (b["node_id"] or "", b["commodity"] or "")),
                "series": series, "pairs": pairs}

    @app.get("/api/markets/trades")
    def trades(limit: int = 200):
        with db() as c:
            return {"trades": _rows(c, "SELECT * FROM trades ORDER BY tick DESC, trade_id DESC LIMIT ?", (limit,)),
                    "fills": _rows(c, "SELECT * FROM order_fills ORDER BY stream_epoch DESC, seq DESC LIMIT ?", (limit,))}

    # ------------------------------------------------------------------ contracts / rivals / comms
    @app.get("/api/contracts")
    def contracts():
        with db() as c:
            tick = now_tick(c)
            rfps = _rows(c, "SELECT * FROM rfps ORDER BY CASE status WHEN 'open' THEN 0 WHEN 'awarded' THEN 1 ELSE 2 END, bid_deadline_tick")
            for r in rfps:
                r["my_bid"] = _j(r.pop("my_bid_json"))
                r.pop("body_json", None)
                r["ticks_to_bid_deadline"] = (r["bid_deadline_tick"] - tick) if r["bid_deadline_tick"] is not None else None
                r["ticks_to_delivery_deadline"] = (r["delivery_deadline_tick"] - tick) if r["delivery_deadline_tick"] is not None else None
            hist = _rows(c, "SELECT * FROM rfp_history WHERE rfp_id IN (SELECT rfp_id FROM rfps WHERE status='open') ORDER BY tick")
            listings = _rows(c, "SELECT listing_id, company_id, company_name, service_kind, node_id, destination_node, unit_price, capacity, "
                                "description, status, mine, created_tick, first_seen_tick, last_seen_tick FROM listings ORDER BY status, service_kind")
            ks = _rows(c, "SELECT * FROM contracts ORDER BY last_seen_tick DESC")
            for k in ks:
                k["body"] = _j(k.pop("body_json"), {})
            cons = _rows(c, "SELECT * FROM consortiums ORDER BY last_seen_tick DESC")
            for k in cons:
                k["body"] = _j(k.pop("body_json"), {})
            utils = _rows(c, "SELECT * FROM public_utilities ORDER BY node_id")
            for u in utils:
                u["tariff"] = _j(u.pop("tariff_json"), {})
                u.pop("body_json", None)
        return {"tick": tick, "company_id": (svc.store.kv_get("whoami") or {}).get("company_id"), "rfps": rfps, "rfp_history": hist, "listings": listings, "contracts": ks, "consortiums": cons,
                "public_utilities": utils}

    @app.get("/api/leaderboard")
    def leaderboard(since_tick: int = 0, max_points: int = 300):
        with db() as c:
            latest = _rows(c, "SELECT * FROM v_leaderboard_latest ORDER BY rank")
            for r in latest:
                r["score"] = _j(r.pop("score_json"), {})
            activity = _rows(c, "SELECT * FROM v_rival_activity ORDER BY rank")
            ticks = [r["tick"] for r in _rows(c, "SELECT DISTINCT tick FROM leaderboard WHERE tick >= ? ORDER BY tick", (since_tick,))]
            keep = set(downsample(ticks, max_points))
            rows = _rows(c, "SELECT tick, company_id, nev, rank FROM leaderboard WHERE tick >= ? ORDER BY tick", (since_tick,))
            series: dict[int, dict] = {}
            for r in rows:
                if r["tick"] in keep:
                    series.setdefault(r["tick"], {"tick": r["tick"]})[r["company_id"]] = r["nev"]
            companies = _rows(c, "SELECT company_id, MAX(name) AS name, MAX(is_bot) AS is_bot, MAX(me) AS me FROM leaderboard GROUP BY company_id")
        return {"latest": latest, "activity": activity, "series": [series[t] for t in sorted(series)], "companies": companies}

    @app.get("/api/comms")
    def comms(limit: int = 300):
        with db() as c:
            return {"public": _rows(c, "SELECT * FROM comms ORDER BY tick DESC, msg_id DESC LIMIT ?", (limit,)),
                    "dms": _rows(c, "SELECT * FROM dms ORDER BY stream_epoch DESC, seq DESC LIMIT ?", (limit,)),
                    "company_id": (svc.store.kv_get("whoami") or {}).get("company_id")}

    # ------------------------------------------------------------------ log / surveys / catalog / raw
    LOG_KINDS = ("event", "action_receipt", "command_queued", "order_fill", "dm_received", "flight_playback", "recon_geoscan", "assay_discovery")

    @app.get("/api/log")
    def event_log(kinds: str | None = None, severity: str | None = None, q: str | None = None, limit: int = 300,
                  before_epoch: int | None = None, before_seq: int | None = None):
        ks = [k for k in (kinds.split(",") if kinds else LOG_KINDS) if k in LOG_KINDS or k == "telemetry_pulse"]
        if not ks:
            return {"items": []}
        sql = f"SELECT stream_epoch, seq, tick, kind, payload_json, source, received_at FROM stream_packets WHERE kind IN ({','.join('?' * len(ks))})"
        params: list[Any] = list(ks)
        if q:
            sql += " AND payload_json LIKE ?"
            params.append(f"%{q}%")
        if severity == "problems":
            sql += (" AND ((kind='event' AND json_extract(payload_json,'$.severity') IN ('warning','error','critical','alert'))"
                    " OR (kind='action_receipt' AND json_extract(payload_json,'$.ok') = 0)"
                    " OR (kind='flight_playback' AND json_extract(payload_json,'$.outcome') NOT IN ('success','orbit_achieved','landed','docked')))")
        if before_epoch is not None and before_seq is not None:
            sql += " AND (stream_epoch < ? OR (stream_epoch = ? AND seq < ?))"
            params += [before_epoch, before_epoch, before_seq]
        sql += " ORDER BY stream_epoch DESC, seq DESC LIMIT ?"
        params.append(min(limit, 2000))
        with db() as c:
            rows = _rows(c, sql, params)
        items = []
        for r in rows:
            d = _j(r.pop("payload_json"), {})
            if r["kind"] == "flight_playback":
                d = {k: v for k, v in d.items() if k not in ("telemetry", "booster_telemetry")}
            if r["kind"] == "recon_geoscan":
                d = {k: v for k, v in d.items() if k != "cells"}
            items.append({**r, "data": d})
        return {"items": items}

    @app.get("/api/surveys")
    def surveys():
        with db() as c:
            cells = _rows(c, "SELECT g.* FROM geoscan_cells g JOIN (SELECT body_id, lat_deg, lon_deg, MAX(scanned_tick) AS st FROM geoscan_cells "
                             "GROUP BY body_id, lat_deg, lon_deg) l ON g.body_id=l.body_id AND g.lat_deg=l.lat_deg AND g.lon_deg=l.lon_deg "
                             "AND g.scanned_tick=l.st ORDER BY g.body_id, g.lat_deg, g.lon_deg")
            for x in cells:
                x["grades"] = _j(x.pop("grades_json"), {})
            assays = _rows(c, "SELECT * FROM assay_discoveries ORDER BY stream_epoch DESC, seq DESC")
            for a in assays:
                a["revealed_deposits"] = _j(a.pop("revealed_deposits_json"), {})
            scans = _rows(c, "SELECT * FROM geoscans ORDER BY stream_epoch DESC, seq DESC LIMIT 100")
        return {"cells": cells, "assays": assays, "scans": scans}

    @app.get("/api/catalog")
    def catalog():
        with db() as c:
            row = _one(c, "SELECT fetched_at, tick, catalog_version, body_json FROM catalog WHERE id=1")
            if not row:
                return {"loaded": False}
            body = _j(row["body_json"], {})
            return {"loaded": True, "fetched_at": row["fetched_at"], "tick": row["tick"], "catalog_version": row["catalog_version"],
                    "spaceports": body.get("earth_spaceports") or [], "modules": body.get("modules") or [],
                    "commodities": body.get("commodities") or [], "nodes": body.get("nodes") or [], "bodies": body.get("bodies") or [],
                    "recipes": body.get("recipes") or [], "propellants": body.get("propellants") or {},
                    "blueprints": body.get("blueprints") or [], "economy": body.get("economy") or {},
                    "spot_prices_by_hub": body.get("spot_prices_by_hub") or {}, "space_catalog": body.get("space_catalog") or []}

    @app.get("/api/packets")
    def packets(kind: str | None = None, epoch: int | None = None, after_seq: int = 0, limit: int = 200):
        with db() as c:
            ep = epoch if epoch is not None else (_one(c, "SELECT stream_epoch FROM stream_cursor") or {}).get("stream_epoch")
            sql, params = "SELECT * FROM stream_packets WHERE stream_epoch=? AND seq > ?", [ep, after_seq]
            if kind:
                sql += " AND kind=?"
                params.append(kind)
            rows = _rows(c, sql + " ORDER BY seq LIMIT ?", params + [min(limit, 1000)])
        for r in rows:
            r["data"] = _j(r.pop("payload_json"), {})
        return {"stream_epoch": ep, "packets": rows}

    @app.get("/api/triggers")
    def triggers(after_id: int = 0, kind: str | None = None, limit: int = 200):
        sql, params = "SELECT * FROM triggers WHERE id > ?", [after_id]
        if kind:
            sql += " AND kind IN (%s)" % ",".join("?" * len(kind.split(",")))
            params += kind.split(",")
        with db() as c:
            rows = _rows(c, sql + " ORDER BY id DESC LIMIT ?", params + [min(limit, 2000)])
        for r in rows:
            r["payload"] = _j(r.pop("payload_json"))
        return {"triggers": rows}

    @app.get("/api/schema")
    def schema():
        with db() as c:
            objs = _rows(c, "SELECT type, name, sql FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY type, name")
            for o in objs:
                o["columns"] = [r["name"] for r in _rows(c, f"PRAGMA table_info('{o['name']}')")]
                if o["type"] == "table":
                    o["rows"] = _one(c, f"SELECT COUNT(*) AS n FROM \"{o['name']}\"")["n"]
        return {"objects": objs}

    @app.post("/api/sql")
    def sql_query(body: SqlIn):
        """Read-only SQL for agents (SELECT / WITH only; opened with mode=ro)."""
        stmt = body.sql.strip().rstrip(";")
        if not re.match(r"(?is)^\s*(select|with)\b", stmt) or ";" in stmt:
            raise HTTPException(400, "only a single SELECT/WITH statement is allowed")
        conn = connect(s.db_path, readonly=True)
        try:
            cur = conn.execute(stmt, tuple(body.params))
            cols = [d[0] for d in cur.description or []]
            rows = cur.fetchmany(max(1, min(body.limit, 10000)))
            return {"columns": cols, "rows": [list(r) for r in rows]}
        except sqlite3.Error as exc:
            raise HTTPException(400, str(exc))
        finally:
            conn.close()

    @app.post("/api/admin/cold-recovery")
    async def cold_recovery(prefer_full: bool = False):
        """Manual cold-recovery snapshot. Stays inside the free DSN quota unless MC_ALLOW_PAID_DSN=1."""
        tick = svc.ingestor.last_tick or svc.pollers.health_tick or 0
        return await svc.dsn.cold_recovery("manual", tick, svc.ingestor.epoch, prefer_full=prefer_full, force=True)

    # ------------------------------------------------------------------ live push
    @app.websocket("/api/live")
    async def live_ws(ws: WebSocket):
        await ws.accept()
        q = svc.bus.subscribe()
        try:
            await ws.send_json({"topic": "hello", "ts": time.time(), "health": svc.ingestor.health()})
            while True:
                msg = await q.get()
                await ws.send_json(msg)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            svc.bus.unsubscribe(q)

    @app.get("/api/live/sse")
    async def live_sse():
        q = svc.bus.subscribe()

        async def gen():
            try:
                yield f"data: {json.dumps({'topic': 'hello', 'ts': time.time()})}\n\n"
                while True:
                    try:
                        msg = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {json.dumps(msg, default=str)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keepalive\n\n"
            finally:
                svc.bus.unsubscribe(q)

        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    @app.get("/api/{rest:path}")
    def api_404(rest: str):
        return JSONResponse({"error": "not_found", "path": f"/api/{rest}"}, status_code=404)

    # ------------------------------------------------------------------ static UI
    static = s.static_dir
    if static.exists() and (static / "index.html").exists():
        if (static / "assets").exists():
            app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/{path:path}")
        def spa(path: str):
            f = static / path
            if path and f.is_file() and static in f.resolve().parents:
                return FileResponse(f)
            return FileResponse(static / "index.html")
    else:
        @app.get("/")
        def no_ui():
            return {"service": "mission-control", "ui": "not built (cd frontend && npm run build)", "api": "/api/health", "docs": "/docs"}

    return app
