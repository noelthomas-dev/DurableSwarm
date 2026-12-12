"""Packet -> typed tables. Called inside the writer transaction, so a packet and its typed rows land atomically."""

from __future__ import annotations

import sqlite3
import time
from typing import Any

from .db import Store, dumps

PACKET_KINDS = ("telemetry_pulse", "action_receipt", "command_queued", "recon_geoscan", "assay_discovery",
                "flight_playback", "order_fill", "event", "dm_received")

_VITAL_COLS = ("label", "blueprint_id", "node_id", "in_transit", "link_tier", "health", "battery_kwh", "fuel_t",
               "power_ratio", "bus_temp_k", "has_fault", "alive", "health_bucket", "power_ok", "fault_flag", "status",
               "next_pass_tick", "stage_idx")
_TRACE_COLS = ("t", "alt_m", "downrange_m", "v_radial_ms", "v_tangential_ms", "speed_ms", "mass_t", "q_pa", "mach",
               "g_load", "heat_wm2", "throttle", "pitch_deg", "stage_idx", "stage_fuel_t")
SEVERE = {"warning", "error", "critical", "alert"}


def _b(v: Any) -> int | None:
    return None if v is None else int(bool(v))


class PacketWriter:
    """Holds the little bit of cross-packet memory needed to emit change triggers (weather, faults)."""

    def __init__(self, store: Store):
        self.store = store
        self.company_id: str | None = None
        self._last_clearance: str | None = None
        self._faulted: set[str] = set()

    def persist(self, epoch: int, packets: list[dict], source: str) -> tuple[int, int, list[dict]]:
        """Insert packets idempotently. Returns (inserted, duplicates, inserted_packets)."""
        inserted, dup, new = 0, 0, []
        now = time.time()
        with self.store.lock:
            c = self.store.conn
            for p in packets:
                seq, tick, kind, data = p["seq"], p.get("tick", 0), p.get("kind", "?"), p.get("data") or {}
                cur = c.execute("INSERT OR IGNORE INTO stream_packets (stream_epoch, seq, tick, kind, payload_json, source, received_at) "
                                "VALUES (?,?,?,?,?,?,?)", (epoch, seq, tick, kind, dumps(data), source, now))
                if cur.rowcount == 0:
                    dup += 1
                    continue
                inserted += 1
                new.append(p)
                try:
                    self._typed(c, epoch, seq, tick, kind, data)
                except Exception as exc:  # a malformed packet must never stop ingestion; raw JSON is already saved
                    self.store.trigger("ingest_parse_error", f"{epoch}:{seq}", tick, f"{kind}: {exc!r}", "warning", conn=c)
            c.commit()
        return inserted, dup, new

    # ---------- per kind ----------
    def _typed(self, c: sqlite3.Connection, epoch: int, seq: int, tick: int, kind: str, d: dict) -> None:
        fn = getattr(self, f"_k_{kind}", None)
        if fn:
            fn(c, epoch, seq, tick, d)

    def _k_telemetry_pulse(self, c, epoch, seq, tick, d):
        wx = d.get("home_weather") or {}
        asms = d.get("assemblies") or []
        c.execute("INSERT OR REPLACE INTO telemetry_pulses VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            epoch, seq, d.get("tick", tick), d.get("cash"), d.get("credit_debt"), d.get("beamed_power_revenue_usd"),
            d.get("orbital_compute_revenue_usd"), d.get("home_spaceport_id"), wx.get("clearance"), wx.get("wind_shear_ms"),
            wx.get("cloud_cover"), wx.get("lightning_risk"), wx.get("next_clear_eta_ticks"), d.get("in_transit_count"),
            d.get("command_queue_len"), len(asms)))
        for a in asms:
            aid = a.get("assembly_id") or a.get("id") or "?"
            extra = {k: v for k, v in a.items() if k not in _VITAL_COLS and k not in ("assembly_id", "id")}
            vals = [a.get(k) for k in _VITAL_COLS]
            for i, k in enumerate(_VITAL_COLS):
                if k in ("in_transit", "has_fault", "alive", "power_ok", "fault_flag"):
                    vals[i] = _b(vals[i])
            c.execute("INSERT OR REPLACE INTO assembly_vitals (stream_epoch, seq, tick, assembly_id, label, blueprint_id, node_id, "
                      "in_transit, link_tier, health, battery_kwh, fuel_t, power_ratio, bus_temp_k, has_fault, alive, health_bucket, "
                      "power_ok, fault_flag, status, next_pass_tick, stage_idx, extra_json) VALUES "
                      "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (epoch, seq, tick, aid, *vals, dumps(extra) if extra else None))
            faulted = bool(a.get("has_fault") or a.get("fault_flag"))
            if faulted and aid not in self._faulted:
                self.store.trigger("assembly_fault", aid, tick, f"{a.get('label') or aid} reports a fault at {a.get('node_id')}",
                                   "warning", a, conn=c)
            (self._faulted.add if faulted else self._faulted.discard)(aid)
        clr = wx.get("clearance")
        if clr and self._last_clearance is not None and clr != self._last_clearance:
            self.store.trigger("weather_change", d.get("home_spaceport_id"), tick,
                               f"Home weather {self._last_clearance} -> {clr}", "info", wx, conn=c)
        if clr:
            self._last_clearance = clr

    def _k_action_receipt(self, c, epoch, seq, tick, d):
        kind = d.get("kind") or d.get("action_kind")
        c.execute("INSERT OR REPLACE INTO action_receipts VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            epoch, seq, d.get("tick", tick), _b(d.get("ok")), d.get("summary"), d.get("created_id"), kind,
            d.get("idempotency_key"), d.get("command_id"), d.get("target_node"), d.get("queued_for_pass_tick"),
            d.get("execute_tick"), dumps(d)))
        if d.get("ok") is False:
            self.store.trigger("failed_receipt", d.get("created_id") or kind, tick,
                               f"{kind or 'action'} failed: {d.get('summary')}", "warning", d, conn=c)

    def _k_command_queued(self, c, epoch, seq, tick, d):
        c.execute("INSERT OR REPLACE INTO commands_queued VALUES (?,?,?,?,?,?,?,?,?)", (
            epoch, seq, tick, d.get("command_id"), d.get("target_node"), d.get("queued_tick"),
            d.get("queued_for_pass_tick"), d.get("execute_tick"), dumps(d)))

    def _k_flight_playback(self, c, epoch, seq, tick, d):
        tel, btel = d.get("telemetry") or [], d.get("booster_telemetry") or []
        c.execute("INSERT OR REPLACE INTO flights VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            epoch, seq, d.get("tick", tick), d.get("id"), d.get("company_id"), d.get("assembly_id"), d.get("assembly_label"),
            d.get("body_id"), d.get("from_node"), d.get("to_node"), d.get("phase"), d.get("outcome"), d.get("diagnostic"),
            d.get("flight_time_s"), d.get("peak_q_pa"), d.get("peak_mach"), d.get("peak_g_load"), d.get("peak_heat_wm2"),
            d.get("achieved_apoapsis_m"), d.get("achieved_periapsis_m"), _b(d.get("booster_recovered")),
            d.get("booster_touchdown_ms"), d.get("booster_pad_error_m"), d.get("delta_v_expended_ms"),
            d.get("propellant_used_t"), d.get("propellant_remaining_t"), dumps(d.get("events") or []), len(tel), len(btel)))
        for track, rows in (("main", tel), ("booster", btel)):
            for i, pt in enumerate(rows):
                if not isinstance(pt, dict):
                    continue
                extra = {k: v for k, v in pt.items() if k not in _TRACE_COLS}
                c.execute("INSERT OR REPLACE INTO flight_trace VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (epoch, seq, track, i, *[pt.get(k) for k in _TRACE_COLS], dumps(extra) if extra else None))
        ok = d.get("outcome") in ("success", "orbit_achieved", "landed", "docked", "arrived")
        self.store.trigger("flight_playback", d.get("id"), tick,
                           f"{d.get('phase')} {d.get('outcome')}: {d.get('diagnostic', '')[:160]}",
                           "info" if ok else "warning", {"flight_id": d.get("id"), "seq": seq, "outcome": d.get("outcome")},
                           conn=c)

    def _k_order_fill(self, c, epoch, seq, tick, d):
        me = self.company_id
        side = None
        if me:
            b, s = d.get("buyer_id") == me, d.get("seller_id") == me
            side = "both" if b and s else "buy" if b else "sell" if s else None
        c.execute("INSERT OR REPLACE INTO order_fills VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
            epoch, seq, d.get("tick", tick), d.get("id"), d.get("node_id"), d.get("commodity"), d.get("buyer_id"),
            d.get("seller_id"), d.get("price"), d.get("quantity"), side))

    def _k_event(self, c, epoch, seq, tick, d):
        sev = (d.get("severity") or "info").lower()
        c.execute("INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?,?,?)", (
            epoch, seq, d.get("tick", tick), sev, d.get("category"), d.get("message"), d.get("company_id"), dumps(d)))
        if sev in SEVERE:
            self.store.trigger("event_warning", d.get("category"), tick, d.get("message") or "", sev, d, conn=c)
        elif d.get("category") in ("rfp_award", "contract_settled", "first_orbit", "booster_recovered", "arrived"):
            self.store.trigger("event_" + str(d.get("category")), d.get("category"), tick, d.get("message") or "", "info", d, conn=c)

    def _k_dm_received(self, c, epoch, seq, tick, d):
        c.execute("INSERT OR REPLACE INTO dms VALUES (?,?,?,?,?,?,?,?)", (
            epoch, seq, d.get("tick", tick), d.get("id"), d.get("sender_id"), d.get("recipient_id"), d.get("topic"), d.get("body")))
        self.store.trigger("dm_received", d.get("id"), tick, f"DM from {d.get('sender_id')}: {d.get('topic')}", "info", d, conn=c)

    def _k_recon_geoscan(self, c, epoch, seq, tick, d):
        cells = d.get("cells") or []
        c.execute("INSERT OR REPLACE INTO geoscans VALUES (?,?,?,?,?,?)", (
            epoch, seq, tick, d.get("body_id"), d.get("pass_bandwidth_kbps"), d.get("cells_count", len(cells))))
        for i, cell in enumerate(cells):
            c.execute("INSERT OR REPLACE INTO geoscan_cells VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                epoch, seq, i, cell.get("body_id", d.get("body_id")), cell.get("lat_deg"), cell.get("lon_deg"),
                cell.get("scanned_tick"), cell.get("noise_sigma"), dumps(cell.get("grades") or {}),
                cell.get("terrain_slope_deg"), cell.get("boulder_hazard"), cell.get("horizon_sun_mask"),
                _b(cell.get("co2_atm_available"))))
        self.store.trigger("geoscan_flush", d.get("body_id"), tick, f"{len(cells)} cells downlinked for {d.get('body_id')}",
                           "info", {"seq": seq}, conn=c)

    def _k_assay_discovery(self, c, epoch, seq, tick, d):
        c.execute("INSERT OR REPLACE INTO assay_discoveries VALUES (?,?,?,?,?,?,?,?)", (
            epoch, seq, tick, d.get("node_id"), d.get("survey_level"), _b(d.get("direct_survey")),
            dumps(d.get("revealed_deposits") or {}), d.get("discovered_quirk")))
        self.store.trigger("assay_discovery", d.get("node_id"), tick,
                           f"{d.get('node_id')} survey level {d.get('survey_level')}", "info", d, conn=c)
