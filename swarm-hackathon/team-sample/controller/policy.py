"""Ongoing deterministic policy, run once per tick after the first-orbit mission is DONE.

Every behaviour is off unless enabled in the config (config/controller.toml), and every action uses a
deterministic idempotency key "policy:<name>:<tick or n>".

 relaunch   every `every_ticks`, if cash >= min_cash_usd and no launch mission is active, start
            mission relaunch-<n>: build a new bp_starter_lifter_mk1 at home (Stage-1 share is 62% cheaper when a
            recovered booster core is stored), fuel, upload/bind, weather hold, launch, verify, recover.
 macro_sell every `check_every_ticks` (compact telemetry has 2 free pulls per 16 ticks), sell provenance-backed
            exports we hold at home into the Earth demand curves while price >= min_price_frac * base.
 quotes     keep one bid (and one ask if we hold stock) on the uniform-price batch orderbook around the Earth
            mid price; cancel and re-post every `refresh_ticks`.
"""
from __future__ import annotations

import logging

from controller.missions import (bus_duty, cargo_cost, credit_headroom, fuel_cost, lifter_cost, payload_cost,  # noqa: F401
                                 start_launch_mission)

log = logging.getLogger("controller.policy")


class Policy:
    def __init__(self, ctx):
        self.ctx = ctx

    def step(self) -> None:
        cfg, v = self.ctx.cfg, self.ctx.view
        if v.tick < 0:
            return
        self._endgame()
        self._idle_repay()
        step = v.tick - getattr(self, "_last_tick", v.tick)
        self._last_tick = v.tick
        hist = getattr(self, "_rev_hist", [])
        hist.append((v.tick, float(getattr(v, "revenue_total", 0.0) or 0.0)))
        self._rev_hist = [h for h in hist if v.tick - h[0] <= 120]
        self._ticks_per_loop = max(1, step) if step > 0 else getattr(self, "_ticks_per_loop", 1)
        if cfg.rfp.enabled and v.tick - getattr(self, "_last_rfp_poll", -10**9) >= cfg.rfp.poll_ticks:
            self._last_rfp_poll = v.tick
            self._rfps()
        self._retry_first_orbit()
        if cfg.relaunch.enabled:
            self._relaunch()
        self.fleet_watch()
        if cfg.macro_sell.enabled and v.tick % max(1, cfg.macro_sell.check_every_ticks) == 0:
            self._macro_sell()
        if cfg.quotes.enabled and v.tick % max(1, cfg.quotes.refresh_ticks) == 0:
            self._quotes()

    # ------------------------------------------------------------------ relaunch cadence
    def _relaunch(self) -> None:
        ctx, rc, v = self.ctx, self.ctx.cfg.relaunch, self.ctx.view
        if any(s.data.get("kind") == "launch" for s in ctx.wf.active()):
            return
        end = ctx.store.get("match_end_tick")
        if end and end - v.tick < rc.stop_before_end_ticks:
            return                       # endgame: no new launches
        finished = [w for w in ctx.wf.all() if w.data.get("kind") == "launch" and w.state in ("DONE", "FAILED")]
        if finished and finished[-1].state == "FAILED" and not ctx.store.get(f"cleared:{finished[-1].workflow_id}"):
            if ctx.store.get("policy:relaunch_blocked_logged") != finished[-1].workflow_id:
                ctx.store.log(v.tick, v.cash, "hold", f"relaunch paused: {finished[-1].workflow_id} FAILED. HUMAN: "
                              f"POST /v1/clear/{finished[-1].workflow_id} (or store cleared:<id>) after diagnosis")
                ctx.store.put("policy:relaunch_blocked_logged", finished[-1].workflow_id)
            return
        n = ctx.store.get("policy:relaunch_count", 0)
        if n >= rc.max_missions:
            return
        if rc.health_gate:
            ok, why = self.fleet_gate()
            if not ok:
                ctx.store.put("launch:blocked", {"tick": v.tick, "why": f"fleet-health gate: {why}"})
                if ctx.store.get("policy:fleet_gate_logged") != why:
                    ctx.store.log(v.tick, v.cash, "hold", f"relaunch held by fleet-health gate: {why}")
                    ctx.store.put("policy:fleet_gate_logged", why)
                return
        last = ctx.store.get("policy:relaunch_last_tick", -10**9)
        if rc.mode == "afford" and not ctx.store.get("reached_orbit"):
            return
        bp = self._relaunch_blueprint()
        if bp is None:
            return                                   # custom lifter design still in flight
        mods = ctx.cfg.payload.modules if ctx.store.get("policy:relaunch_use_base_modules") else \
            (ctx.cfg.payload.relaunch_modules or ctx.cfg.payload.modules)
        if rc.mode == "afford":
            if not ctx.store.get("reached_orbit"):
                return
            need = lifter_cost(ctx, bp) + fuel_cost(ctx, bp) + payload_cost(ctx, mods) + \
                cargo_cost(ctx, ctx.cfg.payload.cargo) + ctx.cfg.payload.cash_reserve_usd
            if not self._bus_pays_back(bp):
                return
            if (v.cash or 0) + credit_headroom(ctx) * 0.98 < need or v.tick - last < rc.every_ticks:
                ctx.store.put("launch:blocked", {"tick": v.tick, "why": f"cash ${(v.cash or 0):,.0f} < cost + reserve ${need:,.0f}"
                                                 if (v.cash or 0) + credit_headroom(ctx) * 0.98 < need else "launch spacing"})
                return
        elif v.tick - last < rc.every_ticks or (v.cash or 0) < rc.min_cash_usd:
            return
        mid = f"relaunch-{n + 1}"
        if ctx.cfg.launch.require_confirm:
            # every automatic check passed: the launch now waits for a human on the launch page (POST /v1/launch/confirm)
            est = lifter_cost(ctx, bp) + fuel_cost(ctx, bp) + payload_cost(ctx, mods) + cargo_cost(ctx, ctx.cfg.payload.cargo)
            ctx.store.put("launch:ready", {"tick": v.tick, "mission": mid, "est_cost_usd": est, "modules": mods})
            go = ctx.store.get("launch:go")
            if not go or v.tick - int(go.get("tick", -10**9)) > ctx.cfg.launch.confirm_ttl_ticks:
                if go:
                    ctx.store.put("launch:go", False)
                    ctx.store.log(v.tick, v.cash, "hold", f"{mid}: launch confirmation from tick {go.get('tick')} expired")
                if ctx.store.get("policy:confirm_logged") != mid:
                    ctx.store.put("policy:confirm_logged", mid)
                    ctx.store.log(v.tick, v.cash, "hold", f"{mid}: ready, waiting for a human launch confirmation "
                                  f"(est ${est:,.0f})")
                return
            ctx.store.put("launch:go", False)
            ctx.store.log(v.tick, v.cash, "launch", f"{mid}: launch CONFIRMED by {go.get('by')} at tick {go.get('tick')}")
        ctx.store.put("policy:batch_launched", int(ctx.store.get("policy:batch_launched", 0)) + 1)
        ctx.store.put("policy:relaunch_count", n + 1)
        ctx.store.put("policy:relaunch_last_tick", v.tick)
        # input cargo of a factory payload: bought with the fuel, loaded on launch_transit, and left in our node
        # inventory at the destination (purpose stays "", so no RFP delivery bookkeeping ever sees this flight)
        cargo = {c: float(t) for c, t in (ctx.cfg.payload.cargo or {}).items() if float(t) > 0}
        start_launch_mission(ctx, mid, build=True, blueprint_id=bp, payload_modules=mods, cargo=cargo or None)

    # ------------------------------------------------------------------ fleet health (plan2)
    def fleet_buses(self) -> list[dict]:
        """Deployed buses, oldest first: {mission, asm, row} where row is the telemetry_pulse assemblies[] entry
        (ctx.view.assemblies, filled by daemon.py from every telemetry_pulse) or None when the bus is gone."""
        ctx = self.ctx
        rows = {a.get("assembly_id"): a for a in (ctx.view.assemblies or [])}
        out = []
        for w in ctx.wf.all():
            asm = w.data.get("payload_asm") if w.data.get("kind") == "launch" else None
            if asm and not ctx.store.get(f"cleared:bus-{asm}"):      # POST /v1/clear/bus-<asm> writes off a lost bus
                out.append({"mission": w.workflow_id, "asm": asm, "row": rows.get(asm)})
        return out

    @staticmethod
    def _bus_bad(row: dict | None, max_temp: float, min_health: float) -> str | None:
        if row is None:
            return "missing from telemetry (destroyed?)"
        if row.get("has_fault") or row.get("fault_flag") or row.get("alive") is False:
            return "fault flag set"
        if row.get("health_bucket") not in (None, "nominal"):
            return f"health_bucket {row.get('health_bucket')}"
        t, h = row.get("bus_temp_k"), row.get("health")
        if t is not None and float(t) > max_temp:
            return f"bus_temp_k {float(t):.1f} > {max_temp:.0f}"
        if h is not None and float(h) < min_health:
            return f"health {float(h):.2f} < {min_health:.2f}"
        return None

    def fleet_watch(self) -> None:
        """Every tick: track each bus, hard-stop relaunch on a thermal/health alarm, and send survival actions."""
        ctx, rc, v = self.ctx, self.ctx.cfg.relaunch, self.ctx.view
        if not rc.health_gate or not v.assemblies and not ctx.store.get("fleet:seen"):
            return
        seen = ctx.store.get("fleet:seen", {})            # asm -> {first_tick, health, rev_mark}
        for b in self.fleet_buses():
            asm, row = b["asm"], b["row"]
            st = seen.get(asm)
            if st is None:
                if row is None:
                    continue                              # deploy receipt in, first pulse not yet
                st = seen[asm] = {"first_tick": v.tick, "health": row.get("health"), "tick": v.tick}
                ctx.store.put("fleet:rev_mark", {"tick": v.tick, "revenue": v.revenue_total})
                continue
            why = self._bus_bad(row, rc.halt_bus_temp_k, 0.0)
            h = None if row is None else row.get("health")
            if why is None and h is not None and st.get("health") is not None and v.tick > st["tick"]:
                drop = (float(st["health"]) - float(h)) / (v.tick - st["tick"])
                if drop > rc.max_health_drop_per_tick:
                    why = f"health falling {drop:.3f}/tick ({st['health']} -> {h})"
            st["health"], st["tick"] = (h if h is not None else st.get("health")), v.tick
            if row is not None and rc.repair_below_health and h is not None:
                # repair below the threshold while cool; below repair_critical_health always (hot, faulted or halted),
                # and never more than once per repair_min_interval_ticks per bus (survives a restart via fleet:seen)
                hot = float(row.get("bus_temp_k") or 0) > rc.max_bus_temp_k
                every = max(1, int(rc.repair_min_interval_ticks))
                if (float(h) < rc.repair_critical_health or (float(h) < rc.repair_below_health and not hot)) \
                        and v.tick - int(st.get("repair_tick", -10**9)) >= every:
                    st["repair_tick"] = v.tick
                    ctx.store.put("fleet:seen", seen)
                    ctx.submit("policy:fleet", f"{ctx.store.get('key_prefix', '')}policy:repair:{asm}:{v.tick // every}",
                               [{"kind": "repair_assembly", "assembly_id": asm}])
            if why is None:
                continue
            if not ctx.store.get("policy:relaunch_halt"):
                ctx.store.put("policy:relaunch_halt", {"tick": v.tick, "asm": asm, "why": why})
                ctx.store.log(v.tick, v.cash, "warn", f"FLEET HALT: {b['mission']} bus {asm}: {why}. Relaunch stopped. "
                              f"HUMAN: diagnose, then POST /v1/clear/fleet-halt-{v.tick}")
            if row is not None:                           # controller-side safe mode, at most once per 10 ticks per bus
                t = float(row.get("bus_temp_k") or 0.0)
                pol = {"kind": "set_policy", "assembly_id": asm, "duty_cycle": rc.safe_duty_cycle}
                if t > rc.kill_bus_temp_k:
                    pol = {"kind": "set_policy", "assembly_id": asm, "enabled": False, "duty_cycle": 0.0}
                ctx.submit("policy:fleet", f"{ctx.store.get('key_prefix', '')}policy:safe:{asm}:{v.tick // 10}", [pol])
        ctx.store.put("fleet:seen", seen)

    def fleet_gate(self) -> tuple[bool, str]:
        """(ok, reason). False while any deployed bus is unproven or unhealthy; see RelaunchCfg."""
        ctx, rc, v = self.ctx, self.ctx.cfg.relaunch, self.ctx.view
        halt = ctx.store.get("policy:relaunch_halt")
        if halt and ctx.store.get(f"cleared:fleet-halt-{halt['tick']}"):     # POST /v1/clear/fleet-halt-<tick>
            ctx.store.put("policy:relaunch_halt", None)
            halt = None
        if halt:
            return False, f"halted at t{halt['tick']}: {halt['asm']}: {halt['why']}"
        buses = self.fleet_buses()
        done = [w for w in ctx.wf.all() if w.data.get("kind") == "launch" and w.data.get("kit_label")
                and not w.data.get("launch_without_kit") and w.state in ("DONE", "FAILED")
                and not (w.data.get("payload_asm") and ctx.store.get(f"cleared:bus-{w.data['payload_asm']}"))]
        if len(buses) < len(done):
            return False, f"{len(done) - len(buses)} flown kit(s) never became a bus"
        seen = ctx.store.get("fleet:seen", {})
        for b in buses:                                    # instantaneous: every bus, not only the last K
            why = self._bus_bad(b["row"], rc.max_bus_temp_k, rc.min_bus_health)
            if why:
                return False, f"{b['mission']} bus {b['asm']}: {why}"
        cap = int(round(rc.batch_growth ** int(ctx.store.get("policy:gate_passes", 0))))
        if not buses or int(ctx.store.get("policy:batch_launched", 0)) < cap and ctx.store.get("policy:gate_passes", 0):
            return True, ""                                # inside an already-earned batch
        for b in buses[-max(1, rc.health_gate_last_k):]:
            first = (seen.get(b["asm"]) or {}).get("first_tick")
            if first is None or v.tick - first < rc.health_gate_ticks:
                return False, f"{b['mission']} bus {b['asm']} proven {0 if first is None else v.tick - first}/{rc.health_gate_ticks} ticks"
        mark = ctx.store.get("fleet:rev_mark")
        if mark and v.tick > mark["tick"]:
            per = (v.revenue_total - float(mark["revenue"])) / (v.tick - mark["tick"]) / len(buses)
            if per < rc.min_revenue_per_bus_tick:
                return False, f"revenue ${per:,.0f}/bus/tick < ${rc.min_revenue_per_bus_tick:,.0f}"
        ctx.store.put("policy:gate_passes", int(ctx.store.get("policy:gate_passes", 0)) + 1)
        ctx.store.put("policy:batch_launched", 0)
        ctx.store.log(v.tick, v.cash, "policy", f"fleet-health gate passed ({len(buses)} buses): next batch = "
                      f"{int(round(rc.batch_growth ** int(ctx.store.get('policy:gate_passes'))))} launch(es)")
        return True, ""

    def _relaunch_blueprint(self) -> str | None:
        """Blueprint id for relaunches. A custom design (same stages as the starter, bigger cargo_capacity_t) is
        submitted once; until its receipt arrives, returns None. The design is mirrored into ctx.catalog so fuel
        order, costs and plane-change checks work for it."""
        ctx, rc = self.ctx, self.ctx.cfg.relaunch
        if not rc.design_file:
            return rc.blueprint_id or ctx.cfg.launch.blueprint_id
        known = ctx.store.get("policy:relaunch_bp")
        if known:
            if not ctx.blueprint(known["id"]):
                ctx.catalog.setdefault("blueprints", []).append(known)
            return known["id"]
        import copy
        import json as _json
        design = _json.loads(ctx.cfg.path(rc.design_file).read_text())
        key = f"{ctx.store.get('key_prefix', '')}policy:design:{design.get('name')}"
        state = ctx.batch_result(key)
        if state == "none":
            ctx.submit("policy:design", key, [design])
            return None
        if state == "failed":
            rows = ctx.store.batch(key)
            log.warning("relaunch design rejected (%s); falling back to %s", rows[-1].get("summary") if rows else "?",
                        ctx.cfg.launch.blueprint_id)
            ctx.store.put("policy:relaunch_bp", copy.deepcopy(ctx.blueprint(ctx.cfg.launch.blueprint_id)))
            ctx.store.put("policy:relaunch_use_base_modules", True)     # the starter cannot carry the 20 t bus
            return ctx.cfg.launch.blueprint_id
        if state != "ok":
            return None
        rows = ctx.store.batch(key)
        bp_id = rows[0].get("created_id") or design["name"]
        starter = ctx.blueprint(ctx.cfg.launch.blueprint_id)
        synth = copy.deepcopy(starter)
        # the server's price for the design: from the receipt summary ("..., $1,588,059") when present
        import re as _re
        m = _re.search(r"\$([0-9][0-9,]*(?:\.[0-9]+)?)\s*$", str(rows[0].get("summary") or ""))
        real_cost = float(m.group(1).replace(",", "")) if m else None
        if real_cost is None:
            ctx.store.log(ctx.view.tick, ctx.view.cash, "warn", f"relaunch lifter {design['name']}: price not in the "
                          f"receipt ({str(rows[0].get('summary'))[:100]}); HUMAN: check it before relaunch-1 builds")
        if real_cost is not None:
            synth["build_cost_usd"] = real_cost
            if real_cost > rc.max_price_ratio * float(starter.get("build_cost_usd") or real_cost):
                ctx.store.log(ctx.view.tick, ctx.view.cash, "warn", f"relaunch lifter {design['name']} costs "
                              f"${real_cost:,.0f} > {rc.max_price_ratio}x starter: falling back to the starter design "
                              f"and the flight-1 bus")
                ctx.store.put("policy:relaunch_bp", copy.deepcopy(starter))
                ctx.store.put("policy:relaunch_use_base_modules", True)
                return ctx.cfg.launch.blueprint_id
        synth.update({"id": bp_id, "name": design["name"], "starter": False,
                      "cargo_capacity_t": float(design.get("cargo_capacity_t", synth.get("cargo_capacity_t", 13.5)))})
        ctx.store.put("policy:relaunch_bp", synth)
        ctx.catalog.setdefault("blueprints", []).append(synth)
        ctx.store.log(ctx.view.tick, ctx.view.cash, "policy", f"relaunch lifter {design['name']} = {bp_id}: "
                      f"{rows[0].get('summary')}")
        return bp_id

    # ------------------------------------------------------------------ endgame: repay credit before scoring
    def _endgame(self) -> None:
        ctx, rc, v = self.ctx, self.ctx.cfg.relaunch, self.ctx.view
        end = ctx.store.get("match_end_tick")
        if not (rc.endgame_repay and end and end - v.tick < rc.stop_before_end_ticks):
            return
        debt = float(v.credit_debt or 0.0)
        if debt < 1.0 or any(s.data.get("kind") == "launch" and s.state in ("PLANNED", "QUALIFIED", "BUILT", "FUELED")
                             for s in ctx.wf.active()):
            return
        amount = float(int(min(debt, max(0.0, float(v.cash or 0.0) - 1000.0))))
        if amount < 1.0:
            return
        key = f"policy:endgame_repay:{v.tick // 30}"
        if ctx.batch_result(key) == "none":
            ctx.submit("policy:endgame", key, [{"kind": "repay_credit", "amount": amount}])
            ctx.store.log(v.tick, v.cash, "policy", f"endgame: repay_credit ${amount:,.0f} (debt ${debt:,.0f})")

    # ------------------------------------------------------------------ no orbit yet + a cleared failure: fly again
    def _retry_first_orbit(self) -> None:
        """Flight 1 failed before we ever reached orbit and a human cleared it (R3): start first-orbit-r<n>. If the
        failed mission never launched, the same rocket flies (its kit, blueprint and fuel are reused); if it launched,
        a new starter is built. Relaunches need an orbit first, so without this the match would stall."""
        ctx, v = self.ctx, self.ctx.view
        if ctx.store.get("reached_orbit") or any(s.data.get("kind") == "launch" for s in ctx.wf.active()):
            return
        launches = [w for w in ctx.wf.all() if w.data.get("kind") == "launch"]
        if not launches or launches[-1].state != "FAILED" or not ctx.store.get(f"cleared:{launches[-1].workflow_id}"):
            return
        n = ctx.store.get("policy:orbit_retry", 0)
        if n >= 3:
            return
        last = launches[-1]
        went = [h.get("to") for h in ctx.wf.history(last.workflow_id) if h.get("type") == "advanced"]
        launched = "LAUNCHED" in went
        mid = f"first-orbit-r{n + 1}"
        ctx.store.put("policy:orbit_retry", n + 1)
        start_launch_mission(ctx, mid, build=launched, blueprint_id=ctx.cfg.launch.blueprint_id,
                             no_payload=not ctx.cfg.payload.first_flight)
        carry = {}
        if not launched:
            carry = {k: last.data[k] for k in ("assembly_id", "kit_label", "kit_id", "payload_bp", "payload_bp_summary",
                                               "kit_cash_ok", "credit_drawn") if last.data.get(k)}
            if "FUELED" in went:
                carry["prefueled"] = True            # the rocket on the pad is already fuelled: never buy it twice
            ctx.wf.set_data(mid, carry)
        ctx.store.log(v.tick, v.cash, "policy", f"{mid}: retrying first orbit after cleared {last.workflow_id} "
                      f"({'new starter' if launched else 'same rocket'}; reused {sorted(carry) or 'nothing'})")

    # ------------------------------------------------------------------ idle repay: never carry debt nobody uses
    def _idle_repay(self) -> None:
        """Debt accrues 0.015%/tick (~151% over a match) and a later re-draw costs 2%: repay from spare cash when no
        launch is spending cash and the next relaunch bus is not affordable within idle_repay_eta_ticks."""
        ctx, rc, v = self.ctx, self.ctx.cfg.relaunch, self.ctx.view
        debt = float(v.credit_debt or 0.0)
        if not rc.idle_repay or debt < 1.0 or not ctx.store.get("reached_orbit"):
            return
        if v.tick - getattr(self, "_idle_repay_tick", -10**9) < 30:
            return
        PRE = ("PLANNED", "QUALIFIED", "BUILT", "FUELED", "SOFTWARE_READY", "AWAITING_WEATHER", "DEPLOYING")
        if any(s.data.get("kind") == "launch" and s.state in PRE for s in ctx.wf.active()):
            return
        spare = float(v.cash or 0.0) - ctx.cfg.payload.cash_reserve_usd
        if spare < rc.idle_repay_min_usd:
            return
        if self._next_bus_eta() <= rc.idle_repay_eta_ticks:
            return
        amount = float(int(min(debt, spare)))
        key = f"policy:idle_repay:{v.tick // 30}"
        self._idle_repay_tick = v.tick
        if ctx.batch_result(key) == "none":
            ctx.submit("policy:idle_repay", key, [{"kind": "repay_credit", "amount": amount}])
            ctx.store.log(v.tick, v.cash, "policy", f"idle repay_credit ${amount:,.0f} (debt ${debt:,.0f}; next bus "
                          f"not within {rc.idle_repay_eta_ticks} ticks)")

    def _next_bus_eta(self) -> float:
        """Ticks until the controller would start the next relaunch bus; inf if it never will (cap, payback, off)."""
        ctx, v, rcfg = self.ctx, self.ctx.view, self.ctx.cfg.relaunch
        if not rcfg.enabled or rcfg.mode != "afford" or ctx.store.get("policy:relaunch_count", 0) >= rcfg.max_missions:
            return float("inf")
        end = ctx.store.get("match_end_tick")
        if end and end - v.tick < rcfg.stop_before_end_ticks:
            return float("inf")
        known = ctx.store.get("policy:relaunch_bp")
        bp = known["id"] if known else (rcfg.blueprint_id or ctx.cfg.launch.blueprint_id)
        if not self._bus_pays_back(bp):
            return float("inf")
        mods = ctx.cfg.payload.relaunch_modules or ctx.cfg.payload.modules
        need = lifter_cost(ctx, bp) + fuel_cost(ctx, bp) + payload_cost(ctx, mods) + \
                cargo_cost(ctx, ctx.cfg.payload.cargo) + ctx.cfg.payload.cash_reserve_usd
        deficit = need - ((v.cash or 0.0) + credit_headroom(ctx) * 0.98)
        if deficit <= 0:
            return 0.0
        rate = self.revenue_per_tick()
        return deficit / rate if rate > 0 else float("inf")

    # ------------------------------------------------------------------ RFP bidder (deterministic fast path)
    def _rfps(self) -> None:
        ctx, rc, v = self.ctx, self.ctx.cfg.rfp, self.ctx.view
        if not ctx.store.get("reached_orbit"):
            return                       # never take a bond before our own rocket has proven it reaches orbit
        try:
            data = ctx.api.rfps()
        except Exception as exc:
            log.warning("rfp poll failed: %s", exc)
            return
        from controller.catalog_compat import normalize_rfps        # real-server RFP rows -> bidder fields
        data = normalize_rfps(data, ctx.company_id)
        rfps = data.get("rfps", []) if isinstance(data, dict) else []
        for r in rfps:                                    # a bid the server rejected must not look like a bid
            rid = r.get("rfp_id") if isinstance(r, dict) else None
            key = f"policy:rfp_bid:{rid}"
            if rid and ctx.store.get(key) and not ctx.store.get(key + ":checked") and ctx.batch_result(key) == "failed":
                rows = ctx.store.batch(key)
                why = "; ".join(str(x.get("summary") or x.get("error") or "") for x in rows if not x.get("ok"))[:200]
                ctx.store.put(key + ":checked", True)
                ctx.store.log(v.tick, v.cash, "warn", f"rfp bid {rid} REJECTED by the server: {why}")
        won = [r for r in rfps if r.get("winner_company_id") == ctx.company_id
               and r.get("status") in ("awarded", "in_delivery", "won", "active")]
        finished = [w for w in ctx.wf.all() if w.data.get("kind") == "launch" and w.state in ("DONE", "FAILED")]
        if finished and finished[-1].state == "FAILED" and not ctx.store.get(f"cleared:{finished[-1].workflow_id}"):
            return                       # last flight failed: no deliveries, no bids until a human clears it (R3/R4)
        end = ctx.store.get("match_end_tick")
        endgame = bool(end and end - v.tick < ctx.cfg.relaunch.stop_before_end_ticks + 120)
        # 1. every won RFP needs a flight to its shell
        active = [s for s in ctx.wf.active() if s.data.get("kind") == "launch"]
        PRE = ("PLANNED", "QUALIFIED", "BUILT", "FUELED", "SOFTWARE_READY", "AWAITING_WEATHER")
        busy = any(s.state in PRE for s in active)          # another launch is spending cash right now
        for r in won:
            key = f"policy:rfp_mission:{r['rfp_id']}"
            if ctx.store.get(key):
                continue
            ride = next((s for s in active if s.data.get("destination") == r.get("node_id") and s.state == "PLANNED"), None)
            if ride is not None:
                cargo = dict(ride.data.get("cargo") or {})
                com = r.get("commodity") or rc.delivery_cargo_commodity
                if com and float(r.get("quantity") or 0) > 0:
                    cargo[com] = cargo.get(com, 0.0) + float(r["quantity"])
                ctx.wf.set_data(ride.workflow_id, {"cargo": cargo})
                ctx.store.put(key, "rides-planned")
                ctx.store.log(v.tick, v.cash, "rfp", f"{r['rfp_id']} won: rides the planned launch to {r['node_id']}")
                continue
            if busy or endgame:
                continue                                      # start its flight once the current launch is away
            mid = f"rfp-{r['rfp_id']}"
            ctx.store.put(key, mid)
            ctx.store.log(v.tick, v.cash, "rfp", f"{r['rfp_id']} won (${r.get('award_usd') or 0:,.0f}): "
                          f"dedicated delivery flight {mid} to {r['node_id']}, deadline tick {r.get('delivery_deadline_tick')}")
            com = r.get("commodity") or rc.delivery_cargo_commodity
            cargo = {com: float(r.get("quantity") or 0.0)} if com and float(r.get("quantity") or 0.0) > 0 else None
            start_launch_mission(ctx, mid, build=True, blueprint_id=ctx.cfg.launch.blueprint_id,
                                 destination=r["node_id"], no_payload=True, purpose=f"deliver {r['rfp_id']}", cargo=cargo)
            busy = True                                       # one launch spends cash at a time
        open_obl = len([r for r in won if r.get("status") != "settled"])
        if open_obl >= rc.max_open:
            return
        if busy or endgame:
            return                                            # no new obligation while a launch spends cash / at the end
        # 2. bid late on the ones we can fly -- unless the next relaunch bus is affordable soon (buses come first)
        if ctx.cfg.relaunch.enabled and rc.bus_first_gate_ticks > 0 and self._bus_soon(rc.bus_first_gate_ticks):
            if ctx.store.get("policy:rfp_gate_logged") != v.tick // 300:
                ctx.store.put("policy:rfp_gate_logged", v.tick // 300)
                ctx.store.log(v.tick, v.cash, "rfp", f"bidder paused: the next bus is affordable within "
                              f"{rc.bus_first_gate_ticks} ticks (buses first)")
            return
        bp = ctx.cfg.launch.blueprint_id
        flight_cash = lifter_cost(ctx, bp) + fuel_cost(ctx, bp)
        flight_cost = lifter_cost(ctx, bp) * rc.lifter_nev_frac + fuel_cost(ctx, bp)
        self._cargo_price = self._commodity_ask(rc.delivery_cargo_commodity) if rc.delivery_cargo_commodity else 0.0
        for r in rfps:
            try:
                open_obl = self._consider_rfp(r, rc, v, flight_cash, flight_cost, open_obl)
            except (KeyError, TypeError, ValueError) as exc:     # an unexpected field shape never kills the loop
                log.warning("rfp %s skipped: %r", r.get("rfp_id") if isinstance(r, dict) else r, exc)
            if open_obl >= rc.max_open:
                return

    def _consider_rfp(self, r, rc, v, flight_cash, flight_cost, open_obl) -> int:
        ctx = self.ctx
        if True:
            if r.get("status") != "open" or r.get("kind") not in rc.kinds or r.get("my_bid") or not r.get("rfp_id"):
                return open_obl
            if r.get("ceiling_usd") is None or r.get("node_id") is None or r.get("bid_deadline_tick") is None:
                return open_obl
            left = int(r.get("bid_deadline_tick", 0)) - v.tick
            late = max(rc.bid_at_ticks_left, 2 * getattr(self, "_ticks_per_loop", 1) + 1)   # never skip the window
            if left > late or left < 2:                  # executes next tick: never bid on the last tick
                return open_obl
            if ctx.store.get(f"policy:rfp_bid:{r['rfp_id']}"):
                return open_obl
            if float(r.get("quantity") or 0.0) > rc.max_mass_t or int(r.get("bid_count") or 0) > rc.max_bidders:
                return open_obl
            if int(r.get("delivery_deadline_tick", 0)) - int(r.get("bid_deadline_tick", 0)) < rc.min_lead_ticks:
                return open_obl
            shell = ctx.shell(r.get("node_id", ""))
            if not shell or shell.get("kind", "earth_orbit") != "earth_orbit":
                return open_obl
            # docs: Earth surface launches reach LEO/SSO only; MEO/GEO need an orbital transfer (tof_hours) we do not fly
            if float(shell.get("altitude_km") or 1e9) > rc.max_altitude_km:
                return open_obl
            from controller.missions import choose_destination
            _, cor = choose_destination(ctx, ctx.spaceport(v.home_spaceport_id), r["node_id"])
            if cor["dv_plane_ms"] > 50:
                return open_obl
            com = r.get("commodity")
            if com:                                       # commodity_delivery: carry the RFP's own commodity
                price = self._commodity_ask(com)
                if price <= 0:
                    return open_obl                       # not buyable at our home hub: cannot fly it
            else:
                price = getattr(self, "_cargo_price", 0.0)
            cargo_usd = float(r.get("quantity") or 0.0) * price
            flight_cash, flight_cost = flight_cash + cargo_usd, flight_cost + cargo_usd
            frac = rc.ask_frac_no_bids if int(r.get("bid_count") or 0) == 0 else rc.ask_frac_contested
            ask = max(float(r.get("min_ask_usd") or 0.0),
                      round(float(r["ceiling_usd"]) * frac, -3) - rc.ask_tie_undercut_usd)
            bond = ask * float(r.get("bond_pct", 10.0)) / 100.0
            if ask - flight_cost < rc.min_margin_usd:
                self._skip(r, f"margin ${ask - flight_cost:,.0f} < ${rc.min_margin_usd:,.0f} (ask ${ask:,.0f}, "
                              f"flight+cargo ${flight_cost:,.0f})")
                return open_obl
            have = (v.cash or 0) + credit_headroom(ctx) * 0.98
            need = bond + flight_cash + ctx.cfg.payload.cash_reserve_usd
            if have < need:
                self._skip(r, f"cash+credit ${have:,.0f} < bond+flight+reserve ${need:,.0f}")
                return open_obl
            key = f"policy:rfp_bid:{r['rfp_id']}"
            ctx.store.put(key, {"ask": ask, "tick": v.tick})
            actions = [{"kind": "submit_rfp_bid", "rfp_id": r["rfp_id"], "ask_payout": ask}]
            # the server takes the bond from CASH: draw the shortfall first (idle repay keeps cash low). The reserve
            # on top covers a repayment already in flight.
            short = bond + ctx.cfg.payload.cash_reserve_usd - (v.cash or 0.0)
            draw = float(round(short + 500, -3)) if short > 0 else 0.0
            if draw > 0:
                actions.insert(0, {"kind": "draw_credit", "amount": draw})
            ctx.submit("policy:rfp", key, actions)
            ctx.store.log(v.tick, v.cash, "rfp", f"bid {r['rfp_id']} ({r.get('title')}) ask ${ask:,.0f} "
                          f"(ceiling ${r['ceiling_usd']:,.0f}, {r.get('bid_count')} bids, flight ${flight_cost:,.0f}, "
                          f"bond ${bond:,.0f}, drew ${draw:,.0f})")
            return open_obl + 1
        return open_obl

    def _skip(self, r: dict, why: str) -> None:
        """One timeline line per flyable RFP we decided not to bid on (silent skips looked like bugs in rehearsal)."""
        key = f"policy:rfp_skip:{r.get('rfp_id')}"
        if not self.ctx.store.get(key):
            self.ctx.store.put(key, why)
            v = self.ctx.view
            self.ctx.store.log(v.tick, v.cash, "rfp", f"skip {r.get('rfp_id')} ({r.get('kind')} {r.get('quantity')} t to "
                               f"{r.get('node_id')}, ceiling ${float(r.get('ceiling_usd') or 0):,.0f}): {why}")

    def _bus_pays_back(self, bp: str) -> bool:
        """MC stop rule with MEASURED numbers: a new bus must earn back what a launch really consumes (fuel + the
        lifter's non-appraised share) before the match ends, at today's revenue per deployed bus (crowding, pass gating
        and duty included). Unknown (no bus earning yet / no end tick) -> allow."""
        ctx, v = self.ctx, self.ctx.view
        end = ctx.store.get("match_end_tick")
        deployed = [w for w in ctx.wf.all() if w.data.get("kind") == "launch" and w.data.get("payload_asm")]
        buses = len(deployed)
        rate = self.revenue_per_tick()
        if not end or buses == 0 or rate <= 0:
            return True
        ticks_left = end - v.tick - 60                       # ~1 min to build, fuel and fly
        consumed = fuel_cost(ctx, bp) + lifter_cost(ctx, bp) * ctx.cfg.rfp.lifter_nev_frac
        mods = ctx.cfg.payload.relaunch_modules or ctx.cfg.payload.modules
        consumed -= ctx.cfg.relaunch.appraisal_uplift * payload_cost(ctx, mods)     # U8 NEV uplift on the new bus
        # scale by power: the measured rate comes from the deployed buses (the flight-1 bus is power-limited by the
        # 13.5 t cap); a relaunch bus with more solar earns proportionally more (mirror match: 1-array bus ~$500/tick,
        # 5-array bus ~$2,400/tick -> without this, two copies never relaunched and sat on $7M)
        duty_now = sum(bus_duty(ctx, w.data.get("payload_modules")) for w in deployed) or float(buses)
        new_bus = rate / duty_now * bus_duty(ctx, mods)
        ok = new_bus * ticks_left >= 1.1 * max(0.0, consumed)
        if not ok and ctx.store.get("policy:payback_logged") != v.tick // 300:
            ctx.store.put("policy:payback_logged", v.tick // 300)
            ctx.store.log(v.tick, v.cash, "hold", f"relaunch skipped: a new bus would earn ~${new_bus:,.0f}/tick x "
                          f"{ticks_left} ticks left < 1.1 x ${consumed:,.0f} launch cost (crowded or late)")
        return ok

    def revenue_per_tick(self) -> float:
        h = getattr(self, "_rev_hist", [])
        if len(h) < 2 or h[-1][0] <= h[0][0]:
            return 0.0
        return max(0.0, (h[-1][1] - h[0][1]) / (h[-1][0] - h[0][0]))

    def _commodity_ask(self, com: str) -> float:
        hub = self.ctx.catalog.get("spot_prices_by_hub", {})
        p = (hub.get(self.ctx.view.home_spaceport_id) or hub.get("earth") or {}).get(com, {})
        return float(p.get("ask") or float(p.get("mid", 0.0)) * 1.07)

    def _bus_soon(self, gate_ticks: int) -> bool:
        ctx, v, rcfg = self.ctx, self.ctx.view, self.ctx.cfg.relaunch
        n = ctx.store.get("policy:relaunch_count", 0)
        if n >= rcfg.max_missions or rcfg.mode != "afford" or not ctx.store.get("reached_orbit"):
            return False
        end = ctx.store.get("match_end_tick")
        if end and end - v.tick < rcfg.stop_before_end_ticks + gate_ticks:
            return False
        known = ctx.store.get("policy:relaunch_bp")
        bp = known["id"] if known else (ctx.cfg.relaunch.blueprint_id or ctx.cfg.launch.blueprint_id)
        mods = ctx.cfg.payload.relaunch_modules or ctx.cfg.payload.modules
        need = lifter_cost(ctx, bp) + fuel_cost(ctx, bp) + payload_cost(ctx, mods) + \
                cargo_cost(ctx, ctx.cfg.payload.cargo) + ctx.cfg.payload.cash_reserve_usd
        have = (v.cash or 0.0) + credit_headroom(ctx) * 0.98 + self.revenue_per_tick() * gate_ticks
        # a bus the payback rule would refuse (crowded compute, late match) does not block RFP flights
        return have >= need and self._bus_pays_back(bp)

    # ------------------------------------------------------------------ sell into macro demand
    def _macro_sell(self) -> None:
        ctx, mc, v = self.ctx, self.ctx.cfg.macro_sell, self.ctx.view
        try:
            macro = ctx.api.macro()
            snap = ctx.api.telemetry_compact()
        except Exception as exc:
            log.warning("macro_sell skipped: %s", exc)
            return
        inv = {}
        for a in snap.get("inventories") or []:
            if a.get("node_id") in (v.home_spaceport_id, "earth"):
                inv.update(a.get("commodities") or a.get("inventory") or {})
        prices = {}
        for curve in macro.values() if isinstance(macro, dict) else []:
            if isinstance(curve, dict):
                for c, p in (curve.get("prices") or {}).items():
                    prices[c] = p
        actions = []
        for c in mc.commodities:
            qty = float(inv.get(c, 0.0))
            if qty <= 0:
                continue
            base = next((x.get("export_price_usd_per_t") for x in ctx.catalog.get("commodities", []) if x["id"] == c), None)
            price = prices.get(c, base)
            if base and price and price < mc.min_price_frac * base:
                continue
            actions.append({"kind": "spot_trade", "node_id": "earth", "commodity": c,
                            "delta_tonnes": -round(min(qty, mc.max_tonnes_per_tick), 3)})
        if actions:
            ctx.submit("policy:macro_sell", f"policy:macro_sell:{v.tick}", actions)

    # ------------------------------------------------------------------ orderbook quotes
    def _quotes(self) -> None:
        ctx, qc, v = self.ctx, self.ctx.cfg.quotes, self.ctx.view
        node = qc.node_id or v.home_spaceport_id
        live = ctx.store.get("policy:quote_orders", [])
        actions = [{"kind": "cancel_market_order", "order_id": oid} for oid in live]
        hub = ctx.catalog.get("spot_prices_by_hub", {}).get(node) or ctx.catalog.get("spot_prices_by_hub", {}).get("earth", {})
        mid = (hub.get(qc.commodity) or {}).get("mid")
        if not mid:
            return
        actions.append({"kind": "post_market_order", "node_id": node, "commodity": qc.commodity, "side": "buy",
                        "limit_price": round(mid * (1 - qc.spread_frac), 2), "quantity": qc.size_t,
                        "ttl_ticks": qc.ttl_ticks})
        key = f"policy:quotes:{v.tick}"
        ctx.submit("policy:quotes", key, actions)
        ctx.store.put("policy:quote_key", key)
        ctx.store.put("policy:quote_orders", [])

    def after_receipts(self) -> None:
        """Collect order ids from the last quotes batch so the next refresh cancels them."""
        key = self.ctx.store.get("policy:quote_key")
        if not key:
            return
        ids = [r["created_id"] for r in self.ctx.store.batch(key)
               if r["kind"] == "post_market_order" and r["status"] == "done" and r["ok"] and r["created_id"]]
        if ids and ids != self.ctx.store.get("policy:quote_orders", []):
            self.ctx.store.put("policy:quote_orders", ids)
