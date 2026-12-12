"""Pollers for the FREE endpoints only. Never touches /v1/company/state or /v1/company/telemetry
(those are DSN-metered and handled by DsnGuard for cold recovery only).

Cadence is in game ticks (the stream's tick, or /v1/health when the stream is down), with a wall-clock floor
(min_interval_s) so a sped-up server does not multiply our request rate, and an idle refresh when ticks stop."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

from .bus import Bus
from .client import GameClient
from .config import PollSpec, Settings
from .db import Store, dumps

log = logging.getLogger("mission_control.pollers")
MACRO_MOVE_PCT = 0.05     # agent-orchestration-spec s3: macro price move > 5% in 30 ticks
MACRO_MOVE_TICKS = 30
RIVAL_DROP_PCT = 0.15     # rival NEV drop > 15% (likely RUD)


def implied_supply(p_base: float | None, price: float | None, q_cap: float | None, elasticity: float | None):
    """Invert P = P_base / (1 + e * Q_world / Q_cap)  (docs_physics s6)."""
    if not p_base or not price or not q_cap or not elasticity:
        return None, None
    q = max(0.0, (p_base / price - 1.0) * q_cap / elasticity)
    return q, q / q_cap


class Pollers:
    def __init__(self, settings: Settings, store: Store, client: GameClient, bus: Bus,
                 tick_source: Callable[[], int | None], on_company: Callable[[str], None] | None = None):
        self.s, self.store, self.client, self.bus = settings, store, client, bus
        self.tick_source = tick_source
        self.on_company = on_company
        self.last: dict[str, dict[str, Any]] = {p.name: {"tick": None, "at": 0.0} for p in settings.polls}
        self.health_tick: int | None = None
        self.paused = False
        self.company_id: str | None = None
        self.company_name: str | None = None
        self.catalog_loaded = False
        self._stop = asyncio.Event()
        self._prev_ranks: dict[str, int] = {}
        for p in settings.polls:
            store.execute("INSERT OR IGNORE INTO poll_status (endpoint, path, cadence_ticks) VALUES (?,?,?)",
                          (p.name, p.path, p.cadence_ticks))
            store.execute("UPDATE poll_status SET path=?, cadence_ticks=? WHERE endpoint=?", (p.path, p.cadence_ticks, p.name))

    def stop(self) -> None:
        self._stop.set()

    def current_tick(self) -> int | None:
        t = self.tick_source()
        if t is None or (self.health_tick is not None and self.health_tick > t + 3):
            return self.health_tick  # stream down or behind: trust /v1/health
        return t

    async def run(self) -> None:
        catalog_task = asyncio.create_task(self.load_catalog())
        try:
            while not self._stop.is_set():
                tick = self.current_tick()
                now = time.time()
                due = [p for p in self.s.polls if self._due(p, tick, now)]
                if due:
                    await asyncio.gather(*(self.poll_once(p) for p in due))
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=0.25)
                except asyncio.TimeoutError:
                    pass
        finally:
            catalog_task.cancel()

    def _due(self, p: PollSpec, tick: int | None, now: float) -> bool:
        st = self.last[p.name]
        if st.get("inflight"):
            return False
        if now - st["at"] < p.min_interval_s:
            return False
        if st["tick"] is None:
            return True
        if tick is not None and not self.paused and tick - st["tick"] >= p.cadence_ticks:
            return True
        if tick is not None and tick < st["tick"]:  # world reset: tick went backwards
            return True
        return now - st["at"] >= p.idle_interval_s

    async def poll_once(self, p: PollSpec) -> bool:
        st = self.last[p.name]
        st["inflight"] = True
        st["at"] = time.time()
        t0 = time.perf_counter()
        try:
            body = await self.client.get(p.path, params=p.params or None, auth=p.auth)
            tick = body.get("tick", body.get("current_tick", self.current_tick())) if isinstance(body, dict) else self.current_tick()
            await asyncio.to_thread(self._handle, p.name, body, tick if tick is not None else 0)
            st["tick"] = tick if tick is not None else (st["tick"] or 0)
            self.store.execute("UPDATE poll_status SET last_tick=?, last_ok_at=?, last_attempt_at=?, last_error=NULL, "
                               "ok_count=ok_count+1, last_latency_ms=? WHERE endpoint=?",
                               (tick, time.time(), time.time(), (time.perf_counter() - t0) * 1000, p.name))
            self.bus.publish("poll", endpoint=p.name, tick=tick)
            return True
        except Exception as exc:
            log.warning("poll %s failed: %s", p.name, exc)
            # never hammer a failing endpoint: a failure counts as a poll at the current tick, so the normal cadence
            # applies (the real server may bill responses; a parse error once retried ~1/s for a whole hour)
            cur = self.current_tick()
            st["tick"] = cur if cur is not None else (st["tick"] if st["tick"] is not None else -10**9)
            self.store.execute("UPDATE poll_status SET last_attempt_at=?, last_error=?, error_count=error_count+1 WHERE endpoint=?",
                               (time.time(), str(exc)[:500], p.name))
            return False
        finally:
            st["inflight"] = False

    async def load_catalog(self, force: bool = False) -> None:
        delay = 1.0
        while not self._stop.is_set():
            try:
                if not force and self.store.one("SELECT 1 AS x FROM catalog WHERE id=1") and self.catalog_loaded:
                    return
                body = await self.client.get("/v1/catalog", auth=False)
                await asyncio.to_thread(self.store_catalog, body)
                self.catalog_loaded = True
                self.bus.publish("poll", endpoint="catalog", tick=body.get("tick"))
                return
            except Exception as exc:
                log.warning("catalog fetch failed: %s", exc)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30.0)

    # ------------------------------------------------------------------ handlers
    def _handle(self, name: str, body: dict, tick: int) -> None:
        fn = getattr(self, f"_h_{name}", None)
        if fn:
            fn(body, tick)

    def _raw(self, c, endpoint: str, tick: int, body: Any) -> None:
        c.execute("INSERT OR REPLACE INTO poll_raw (endpoint, tick, fetched_at, body_json) VALUES (?,?,?,?)",
                  (endpoint, tick, time.time(), dumps(body)))

    def _h_health(self, b: dict, tick: int) -> None:
        self.health_tick = b.get("tick")
        was = self.paused
        self.paused = bool(b.get("paused"))
        self.store.execute("INSERT OR REPLACE INTO health_snapshots VALUES (?,?,?,?,?,?,?,?,?,?)", (
            time.time(), b.get("tick"), b.get("tick_ms"), b.get("sim_speed"), int(bool(b.get("paused"))), b.get("companies"),
            b.get("stream_epoch"), b.get("world_id"), int(bool(b.get("registration_locked"))), b.get("default_match_ticks")))
        self.store.kv_set("server_health", b)
        if was != self.paused:
            self.store.trigger("server_paused" if self.paused else "server_resumed", None, tick,
                               "Server clock paused" if self.paused else "Server clock resumed", "info")

    def _h_event(self, b: dict, tick: int) -> None:
        self.store.kv_set("event_info", b)

    def _h_whoami(self, b: dict, tick: int) -> None:
        wx = ((b.get("home_spaceport") or {}).get("live_weather")) or {}
        with self.store.lock:
            c = self.store.conn
            c.execute("INSERT OR REPLACE INTO whoami VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                tick, time.time(), b.get("company_id"), b.get("name"), b.get("cash_usd"), b.get("net_economic_value"),
                b.get("credit_debt"), b.get("credit_limit_usd"), b.get("physical_off_earth_assets_value"),
                b.get("beamed_power_revenue_usd"), b.get("orbital_compute_revenue_usd"), int(bool(b.get("reached_orbit"))),
                int(bool(b.get("connected"))), b.get("stream_latest_seq"), b.get("stream_epoch"), b.get("home_spaceport_id"),
                wx.get("clearance"), wx.get("next_clear_eta_ticks"), dumps(b)))
            c.commit()
        self.store.kv_set("whoami", b)
        if b.get("company_id") and b["company_id"] != self.company_id:
            self.company_id, self.company_name = b["company_id"], b.get("name")
            if self.on_company:
                self.on_company(b["company_id"])

    def _h_leaderboard(self, b: dict, tick: int) -> None:
        rows = b.get("leaderboard") or []
        trig = []
        with self.store.lock:
            c = self.store.conn
            for r in rows:
                sc = r.get("score") or {}
                # real server: rows are {rank, score:{company_id, name, earth_orbit_achieved, assembly_count, ...}}
                cid = r.get("company_id") or sc.get("company_id")
                if not cid:
                    continue
                me = bool(r.get("me")) or (self.company_id is not None and cid == self.company_id)
                r = {**r, "company_id": cid, "name": r.get("name") or sc.get("name"), "me": me}
                pick = lambda *ks: next((sc[k] for k in ks if sc.get(k) is not None), None)  # noqa: E731
                c.execute("INSERT OR REPLACE INTO leaderboard VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    tick, cid, r.get("name"), r.get("rank"), int(bool(r.get("is_bot") or sc.get("is_bot"))), int(me),
                    sc.get("net_economic_value"), int(bool(pick("reached_orbit", "earth_orbit_achieved"))),
                    pick("assemblies", "assembly_count"), pick("off_earth_assets", "physical_off_earth_assets_value"),
                    pick("cash_usd", "cash"), sc.get("credit_debt"), dumps(sc)))
                prev = self._prev_ranks.get(cid)
                rank = r.get("rank")
                if prev is not None and rank is not None and prev != rank and (rank <= 10 or prev <= 10 or r.get("me")):
                    trig.append(("rank_change", cid, f"{r.get('name')} rank {prev} -> {rank}", "info" if not r.get("me") else "warning", r))
                if rank is not None:
                    self._prev_ranks[cid] = rank
                nev = sc.get("net_economic_value")
                if nev is not None and not r.get("me"):
                    ref = c.execute("SELECT MAX(nev) FROM leaderboard WHERE company_id=? AND tick >= ? AND tick < ?",
                                    (cid, tick - 30, tick)).fetchone()[0]
                    if ref and ref > 0 and (ref - nev) / ref > RIVAL_DROP_PCT:
                        recent = c.execute("SELECT 1 FROM triggers WHERE kind='rival_nev_drop' AND ref=? AND tick >= ?",
                                           (cid, tick - 30)).fetchone()
                        if not recent:
                            trig.append(("rival_nev_drop", cid, f"{r.get('name')} NEV fell {100 * (ref - nev) / ref:.0f}% "
                                         f"(${ref:,.0f} -> ${nev:,.0f}); possible RUD", "info", r))
            for k, ref, summ, sev, payload in trig:
                self.store.trigger(k, ref, tick, summ, sev, payload, conn=c)
            c.commit()

    def _h_macro(self, b: dict, tick: int) -> None:
        curves = b.get("curves") or {}
        with self.store.lock:
            c = self.store.conn
            c.execute("INSERT OR REPLACE INTO macro_snapshots VALUES (?,?,?)", (tick, time.time(), dumps(b)))
            for market, cv in curves.items():
                q, sat = implied_supply(cv.get("p_base"), cv.get("current_price"), cv.get("q_cap"), cv.get("elasticity"))
                c.execute("INSERT OR REPLACE INTO macro_curves VALUES (?,?,?,?,?,?,?,?,?,?)", (
                    tick, market, cv.get("unit"), cv.get("p_base"), cv.get("current_price"), cv.get("q_cap"), cv.get("elasticity"),
                    cv.get("q_world_last_tick"), q, sat))
                for com, px in (cv.get("commodity_prices") or {}).items():
                    c.execute("INSERT OR REPLACE INTO macro_commodity_prices VALUES (?,?,?,?)", (tick, market, com, px))
                old = c.execute("SELECT current_price FROM macro_curves WHERE market=? AND tick <= ? ORDER BY tick DESC LIMIT 1",
                                (market, tick - MACRO_MOVE_TICKS)).fetchone()
                px = cv.get("current_price")
                if old and old[0] and px is not None and abs(px - old[0]) / old[0] > MACRO_MOVE_PCT:
                    recent = c.execute("SELECT 1 FROM triggers WHERE kind='price_move' AND ref=? AND tick > ?",
                                       (market, tick - MACRO_MOVE_TICKS)).fetchone()
                    if not recent:
                        self.store.trigger("price_move", market, tick,
                                           f"{market} {100 * (px - old[0]) / old[0]:+.1f}% in {MACRO_MOVE_TICKS} ticks "
                                           f"(${old[0]:,.0f} -> ${px:,.0f})", "info",
                                           {"market": market, "old": old[0], "new": px}, conn=c)
            c.commit()

    def _h_orderbook(self, b: dict, tick: int) -> None:
        orders = b.get("orders") or (b.get("bids") or []) + (b.get("asks") or [])
        top: dict[tuple, dict] = {}
        new_trades = 0
        with self.store.lock:
            c = self.store.conn
            c.execute("INSERT OR REPLACE INTO orderbook_snapshots VALUES (?,?,?)", (tick, time.time(), dumps(b)))
            for o in orders:
                c.execute("INSERT INTO orders_seen VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(order_id) DO UPDATE SET "
                          "remaining=excluded.remaining, limit_price=excluded.limit_price, expires_tick=excluded.expires_tick, "
                          "last_seen_tick=excluded.last_seen_tick", (
                              o.get("order_id"), o.get("company_id"), o.get("node_id"), o.get("commodity"), o.get("side"),
                              o.get("limit_price"), o.get("quantity"), o.get("remaining"), o.get("placed_tick"),
                              o.get("expires_tick"), tick, tick))
                k = (o.get("node_id"), o.get("commodity"))
                t = top.setdefault(k, {"bid": None, "bq": 0.0, "ask": None, "aq": 0.0, "nb": 0, "na": 0})
                px, rem = o.get("limit_price"), o.get("remaining") or o.get("quantity") or 0
                if o.get("side") == "buy":
                    t["nb"] += 1
                    if t["bid"] is None or px > t["bid"]:
                        t["bid"], t["bq"] = px, rem
                    elif px == t["bid"]:
                        t["bq"] += rem
                elif o.get("side") == "sell":
                    t["na"] += 1
                    if t["ask"] is None or px < t["ask"]:
                        t["ask"], t["aq"] = px, rem
                    elif px == t["ask"]:
                        t["aq"] += rem
            for (node, com), t in top.items():
                c.execute("INSERT OR REPLACE INTO book_top VALUES (?,?,?,?,?,?,?,?,?)",
                          (tick, node, com, t["bid"], t["bq"], t["ask"], t["aq"], t["nb"], t["na"]))
            for tr in b.get("recent_trades") or []:
                cur = c.execute("INSERT OR IGNORE INTO trades VALUES (?,?,?,?,?,?,?,?,?)", (
                    tr.get("id") or tr.get("trade_id"), tr.get("tick"), tr.get("node_id"), tr.get("commodity"), tr.get("buyer_id"),
                    tr.get("seller_id"), tr.get("price"), tr.get("quantity"), time.time()))
                new_trades += cur.rowcount
            c.commit()
        if new_trades:
            self.bus.publish("trades", count=new_trades, tick=tick)

    def _h_rfps(self, b: dict, tick: int) -> None:
        with self.store.lock:
            c = self.store.conn
            for r in b.get("rfps") or []:
                # real server rows: {id, target_node, payout, deadline_tick, bid_deadline_tick, winners, ...}, no status
                if r.get("rfp_id") is None and r.get("id") is not None:
                    bd = r.get("bid_deadline_tick")
                    r = {**r, "rfp_id": r["id"], "node_id": r.get("node_id") or r.get("target_node"),
                         "ceiling_usd": r.get("ceiling_usd") if r.get("ceiling_usd") is not None else r.get("payout"),
                         "delivery_deadline_tick": r.get("delivery_deadline_tick") or r.get("deadline_tick"),
                         "opened_tick": r.get("opened_tick") or r.get("release_tick"),
                         "status": r.get("status") or ("awarded" if r.get("winners") else
                                                       ("open" if bd is None or tick <= bd else "closed"))}
                rid = r.get("rfp_id")
                if rid is None:
                    continue
                old = c.execute("SELECT status, bid_count, my_bid_json FROM rfps WHERE rfp_id=?", (rid,)).fetchone()
                my_bid = dumps(r.get("my_bid")) if r.get("my_bid") is not None else None
                c.execute("INSERT INTO rfps VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(rfp_id) DO UPDATE SET "
                          "status=excluded.status, winner_company_id=excluded.winner_company_id, award_usd=excluded.award_usd, "
                          "bid_count=excluded.bid_count, my_bid_json=excluded.my_bid_json, last_seen_tick=excluded.last_seen_tick, "
                          "body_json=excluded.body_json, bid_deadline_tick=excluded.bid_deadline_tick, "
                          "delivery_deadline_tick=excluded.delivery_deadline_tick", (
                              rid, r.get("kind"), r.get("title"), r.get("issuer"), r.get("node_id"), r.get("commodity"),
                              r.get("quantity"), r.get("min_kw"), r.get("sustain_ticks"), r.get("ceiling_usd"), r.get("min_ask_usd"),
                              r.get("bond_pct"), r.get("opened_tick"), r.get("bid_deadline_tick"), r.get("delivery_deadline_tick"),
                              r.get("status"), r.get("winner_company_id"), r.get("award_usd"), r.get("bid_count"), my_bid,
                              tick, tick, dumps(r)))
                changed = old is None or (old["status"], old["bid_count"], old["my_bid_json"]) != (r.get("status"), r.get("bid_count"), my_bid)
                if changed:
                    c.execute("INSERT OR REPLACE INTO rfp_history VALUES (?,?,?,?,?)", (tick, rid, r.get("status"), r.get("bid_count"), my_bid))
                if old is None and r.get("status") == "open":
                    self.store.trigger("new_rfp", rid, tick, f"{r.get('title')} (ceiling ${r.get('ceiling_usd') or 0:,.0f}, "
                                       f"bids close tick {r.get('bid_deadline_tick')})", "info", r, conn=c)
                elif old is not None and old["bid_count"] != r.get("bid_count"):
                    self.store.trigger("rfp_bid_count_change", rid, tick, f"{rid} bids {old['bid_count']} -> {r.get('bid_count')}",
                                       "info", r, conn=c)
                if old is not None and old["status"] != r.get("status"):
                    won = r.get("winner_company_id") and r.get("winner_company_id") == self.company_id
                    self.store.trigger("rfp_status_change", rid, tick, f"{rid} {old['status']} -> {r.get('status')}"
                                       + (" (WE WON)" if won else f" winner {r.get('winner_company_id')}" if r.get("winner_company_id") else ""),
                                       "warning" if won else "info", r, conn=c)
            for cs in b.get("consortiums") or []:
                cid = cs.get("consortium_id") or cs.get("id")
                old = c.execute("SELECT status FROM consortiums WHERE consortium_id=?", (cid,)).fetchone()
                c.execute("INSERT INTO consortiums VALUES (?,?,?,?,?) ON CONFLICT(consortium_id) DO UPDATE SET status=excluded.status, "
                          "last_seen_tick=excluded.last_seen_tick, body_json=excluded.body_json",
                          (cid, cs.get("status"), tick, tick, dumps(cs)))
                if old is None:
                    self.store.trigger("new_consortium", cid, tick, f"Consortium {cid} proposed", "info", cs, conn=c)
            for u in b.get("public_utilities") or []:
                key = u.get("pad_id") or u.get("utility_id") or u.get("id") or f"{u.get('company_id')}:{u.get('node_id')}:{u.get('kind')}"
                old = c.execute("SELECT tariff_json FROM public_utilities WHERE utility_key=?", (key,)).fetchone()
                tj = dumps(u.get("tariff"))
                c.execute("INSERT INTO public_utilities VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(utility_key) DO UPDATE SET "
                          "operational=excluded.operational, tariff_json=excluded.tariff_json, last_seen_tick=excluded.last_seen_tick, "
                          "body_json=excluded.body_json", (key, u.get("company_id"), u.get("node_id"), u.get("kind"),
                                                           int(bool(u.get("operational"))), tj, tick, tick, dumps(u)))
                if old is None:
                    self.store.trigger("new_public_utility", key, tick, f"{u.get('kind')} at {u.get('node_id')} by {u.get('company_id')}",
                                       "info", u, conn=c)
                elif old["tariff_json"] != tj:
                    self.store.trigger("tariff_change", key, tick, f"Tariff change at {u.get('node_id')} ({u.get('company_id')})",
                                       "info", u, conn=c)
            c.commit()

    def _h_listings(self, b: dict, tick: int) -> None:
        with self.store.lock:
            c = self.store.conn
            for li in b.get("listings") or []:
                lid = li.get("listing_id") or li.get("id")
                old = c.execute("SELECT unit_price, capacity, status FROM listings WHERE listing_id=?", (lid,)).fetchone()
                c.execute("INSERT INTO listings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(listing_id) DO UPDATE SET "
                          "unit_price=excluded.unit_price, capacity=excluded.capacity, status=excluded.status, description=excluded.description, "
                          "last_seen_tick=excluded.last_seen_tick, body_json=excluded.body_json", (
                              lid, li.get("company_id"), li.get("company_name"), li.get("service_kind"), li.get("node_id"),
                              li.get("destination_node"), li.get("unit_price"), li.get("capacity"), li.get("description"),
                              li.get("status"), int(bool(li.get("mine"))), li.get("created_tick"), tick, tick, dumps(li)))
                if old is None or (old["unit_price"], old["capacity"], old["status"]) != (li.get("unit_price"), li.get("capacity"), li.get("status")):
                    c.execute("INSERT OR REPLACE INTO listing_history VALUES (?,?,?,?,?)",
                              (tick, lid, li.get("unit_price"), li.get("capacity"), li.get("status")))
                if old is None:
                    self.store.trigger("new_listing", lid, tick, f"{li.get('company_name')}: {li.get('service_kind')} at {li.get('node_id')} "
                                       f"${li.get('unit_price') or 0:,.0f}", "info", li, conn=c)
            c.commit()

    def _h_contracts(self, b: dict, tick: int) -> None:
        items = list(b.get("contracts") or [])
        seen = {x.get("contract_id") for x in items}
        for bucket in ("proposed", "active", "completed", "defaulted"):
            for x in b.get(bucket) or []:
                if x.get("contract_id") not in seen:
                    items.append(x)
                    seen.add(x.get("contract_id"))
        with self.store.lock:
            c = self.store.conn
            for x in items:
                cid = x.get("contract_id") or x.get("id")
                old = c.execute("SELECT status FROM contracts WHERE contract_id=?", (cid,)).fetchone()
                c.execute("INSERT INTO contracts VALUES (?,?,?,?,?,?,?) ON CONFLICT(contract_id) DO UPDATE SET status=excluded.status, "
                          "last_seen_tick=excluded.last_seen_tick, body_json=excluded.body_json",
                          (cid, x.get("status"), x.get("proposer_id"), x.get("counterparty_id"), tick, tick, dumps(x)))
                if old is None or old["status"] != x.get("status"):
                    c.execute("INSERT OR REPLACE INTO contract_history VALUES (?,?,?)", (tick, cid, x.get("status")))
                    self.store.trigger("contract_state_change", cid, tick,
                                       f"Contract {cid} {old['status'] if old else 'new'} -> {x.get('status')}",
                                       "warning" if x.get("status") == "defaulted" else "info", x, conn=c)
            c.commit()

    def _h_comms(self, b: dict, tick: int) -> None:
        new = 0
        names = [n.lower() for n in (self.company_id, self.company_name) if n]
        with self.store.lock:
            c = self.store.conn
            for m in b.get("messages") or []:
                cur = c.execute("INSERT OR IGNORE INTO comms VALUES (?,?,?,?,?,?,?)", (
                    m.get("id"), m.get("tick"), m.get("sender_id"), m.get("sender_name"), m.get("topic"), m.get("body"), time.time()))
                if cur.rowcount:
                    new += 1
                    body = (m.get("body") or "").lower()
                    if names and any(n in body for n in names) and m.get("sender_id") != self.company_id:
                        self.store.trigger("comms_mention", m.get("id"), tick, f"{m.get('sender_name')} mentioned us: {m.get('body')}",
                                           "info", m, conn=c)
            c.commit()
        if new:
            self.bus.publish("comms", count=new, tick=tick)

    def store_catalog(self, b: dict) -> None:
        with self.store.lock:
            c = self.store.conn
            c.execute("INSERT OR REPLACE INTO catalog VALUES (1,?,?,?,?)", (time.time(), b.get("tick"), b.get("catalog_version"), dumps(b)))
            for sp in b.get("earth_spaceports") or []:
                c.execute("INSERT OR REPLACE INTO catalog_spaceports VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    sp.get("id"), sp.get("name"), sp.get("region"), sp.get("archetype"), sp.get("lat_deg"), sp.get("lon_deg"),
                    sp.get("elevation_m"), sp.get("min_azimuth_deg"), sp.get("max_azimuth_deg"), sp.get("manufacturing_cost_mult"),
                    sp.get("propellant_cost_mult"), sp.get("base_clear_weather_prob"), dumps(sp)))
            for m in b.get("modules") or []:
                c.execute("INSERT OR REPLACE INTO catalog_modules VALUES (?,?,?,?,?,?,?,?,?)", (
                    m.get("kind"), m.get("category"), m.get("dry_mass_t"), m.get("power_draw_kw"), m.get("power_gen_kw"),
                    m.get("build_cost_usd"), int(bool(m.get("vacuum_only"))), m.get("description"), dumps(m)))
            for cm in b.get("commodities") or []:
                c.execute("INSERT OR REPLACE INTO catalog_commodities VALUES (?,?,?,?,?,?,?)", (
                    cm.get("id"), cm.get("category"), cm.get("earth_mid_price_usd_per_t"), cm.get("export_curve"),
                    cm.get("export_price_usd_per_t"), int(bool(cm.get("earth_buyable"))), dumps(cm)))
            for n in b.get("nodes") or []:
                c.execute("INSERT OR REPLACE INTO catalog_nodes VALUES (?,?,?,?,?,?,?,?,?)", (
                    n.get("id"), n.get("name"), n.get("kind"), n.get("body_id"), n.get("altitude_km"), n.get("inclination_deg"),
                    int(bool(n.get("market_hub"))), n.get("typical_role"), dumps(n)))
            c.commit()
