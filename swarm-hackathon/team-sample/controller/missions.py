"""Launch mission state machine (persisted in SQLite through controller/workflow.py).

    PLANNED --local lint + sweep (+ optional single HITL run)--> QUALIFIED
    QUALIFIED --build_assembly receipt ok (relaunch only)------> BUILT
    QUALIFIED/BUILT --spot_trade x3 + refuel receipts ok-------> FUELED
    FUELED --upload + bind (ascent, booster_landing) ok--------> SOFTWARE_READY
    SOFTWARE_READY ---------------------------------------------> AWAITING_WEATHER
    AWAITING_WEATHER --clearance ok, launch_transit receipt ok-> LAUNCHED
    LAUNCHED --flight_playback(ascent, success)----------------> ARRIVED
    ARRIVED --flight_playback.booster_recovered / event--------> RECOVERED --> DONE   (else ARRIVED --> DONE)
    any --unrecoverable receipt / flight failure---------------> FAILED

Every action batch is saved as an intent before it is sent; its idempotency key is "<mission>:<step>:<attempt>",
so a crash + restart re-sends the same key and the server deduplicates it. States only advance on verified
evidence: a stream packet ("<stream_epoch>:<seq>") or a local check ("local:...").
"""
from __future__ import annotations

import logging
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from astro.azimuth import solve_corridor  # noqa: E402
from controller.qualify import hitl_once, local_qualify, script_hash  # noqa: E402

log = logging.getLogger("controller.missions")

TRANSITIONS: dict[str, set[str]] = {
    "PLANNED": {"QUALIFIED", "FAILED"},
    "QUALIFIED": {"BUILT", "FUELED", "FAILED"},
    "BUILT": {"FUELED", "FAILED"},
    "FUELED": {"SOFTWARE_READY", "FAILED"},
    "SOFTWARE_READY": {"AWAITING_WEATHER", "FAILED"},
    "AWAITING_WEATHER": {"LAUNCHED", "FAILED"},
    "LAUNCHED": {"ARRIVED", "FAILED"},
    "ARRIVED": {"RECOVERED", "DEPLOYING", "DONE"},
    "RECOVERED": {"DEPLOYING", "DONE"},
    "DEPLOYING": {"DONE", "FAILED"},
    "DONE": set(),
    "FAILED": set(),
}

FUEL_FIELD = {"lox": "lox_tonnes", "lh2": "lh2_tonnes", "rp1": "rp1_tonnes", "lch4": "lch4_tonnes",
              "xenon": "xenon_tonnes"}


# The starter as the public quickstart documents it (step 03 + 05). Used only when /v1/catalog has no
# `blueprints` key (the docs never promise one) and company telemetry has none either. build_cost_usd unknown.
STARTER_FALLBACK = {
    "id": "bp_starter_lifter_mk1", "name": "Starter Lifter Mk-I", "fallback": True, "cargo_capacity_t": 13.5,
    "bus_mass_t": 1.4, "build_cost_usd": None, "stage1_cost_share": None,
    "stages": [
        {"name": "Booster-S1", "propellant": "methalox", "propellant_mass_t": 410.0, "engine_count": 9,
         "thrust_per_engine_kn": 890.0, "nozzle_expansion_ratio": 16.0, "reusable": True, "dry_mass_t": 31.6272,
         "lox_capacity_t": 319.8, "fuel_commodity": "lch4", "fuel_capacity_t": 90.2},
        {"name": "Upper-S2", "propellant": "hydrolox", "propellant_mass_t": 110.0, "engine_count": 2,
         "thrust_per_engine_kn": 580.0, "nozzle_expansion_ratio": 78.0, "reusable": False, "dry_mass_t": 9.9887,
         "isp_vac_s": 463.791, "lox_capacity_t": 94.27, "fuel_commodity": "lh2", "fuel_capacity_t": 15.73}],
}


def fuel_order(blueprint: dict) -> dict[str, float]:
    """Exact propellant load from the catalog blueprint (per-stage lox_capacity_t + fuel_capacity_t)."""
    need: dict[str, float] = {}
    for st in blueprint.get("stages", []):
        if st.get("lox_capacity_t"):
            need["lox"] = need.get("lox", 0.0) + st["lox_capacity_t"]
        if st.get("fuel_commodity") and st.get("fuel_capacity_t"):
            need[st["fuel_commodity"]] = need.get(st["fuel_commodity"], 0.0) + st["fuel_capacity_t"]
    return {k: round(v, 3) for k, v in need.items()}


class LaunchMission:
    def __init__(self, ctx, mission_id: str):
        self.ctx = ctx
        self.id = mission_id

    # ----------------------------------------------------------------- helpers
    @property
    def snap(self):
        return self.ctx.wf.get(self.id)

    def data(self) -> dict:
        return self.snap.data

    def set(self, **kw):
        self.ctx.wf.set_data(self.id, kw)

    def advance(self, to: str, event_id: str, evidence: dict) -> bool:
        ok = self.ctx.wf.advance(self.id, to, event_id, evidence)
        if ok:
            v = self.ctx.view
            self.ctx.store.log(v.tick, v.cash, "mission", f"{self.id}: -> {to}", evidence)
            log.info("%s -> %s %s", self.id, to, evidence)
        return ok

    def fail(self, reason: str, evidence: dict | None = None):
        self.advance("FAILED", f"local:fail:{self.ctx.wf.attempt(self.id, 'fail')}", {"reason": reason, **(evidence or {})})

    def _run_step(self, step: str, actions: list[dict]) -> str:
        """Submit the step's batch once per attempt; return 'waiting' | 'ok' | 'failed'."""
        intent = self.ctx.wf.intent(self.id, step, actions)
        state = self.ctx.batch_result(intent.idempotency_key)
        if state == "none":
            self.ctx.submit(f"mission:{self.id}:{step}", intent.idempotency_key, intent.actions)
            state = self.ctx.batch_result(intent.idempotency_key)
            return "waiting" if state == "none" else state
        return state

    def _batch(self, step: str) -> list[dict]:
        key = f"{self.id}:{step}:{self.ctx.wf.attempt(self.id, step)}"
        return self.ctx.store.batch(key)

    def _evidence(self, step: str) -> tuple[str, dict]:
        rows = self._batch(step)
        last = rows[-1] if rows else {}
        eid = f"{last.get('receipt_epoch')}:{last.get('receipt_seq')}"
        return eid, {"step": step, "receipts": [{k: r[k] for k in ("kind", "ok", "summary", "created_id",
                                                                    "receipt_tick")} for r in rows]}

    PAYLOAD_STEPS = ("payload_bp", "payload_kit", "credit", "credit_kit")
    DEPLOY_WAIT_TICKS = 40      # wait this long for a queued deploy_kit to produce the bus, then HUMAN
    SITE_QUEUE_WAIT_TICKS = 12  # a queued bind executes 2-9 ticks later; after this, send the site batch again
    SITE_ATTEMPTS = 6     # site step (upload + bind + set_policy) attempts before deploy_failed
    PRE_LAUNCH = ("PLANNED", "QUALIFIED", "BUILT", "FUELED", "SOFTWARE_READY", "AWAITING_WEATHER")

    def _retry_or_fail(self, step: str) -> None:
        attempt = self.ctx.wf.attempt(self.id, step)
        rows = self._batch(step)
        why = "; ".join(f"{r['kind']}: {r['summary']}" for r in rows if not r["ok"])[:400]
        d = self.data()
        cash_short = any(w in why.lower() for w in ("insufficient cash", "insufficient funds", "not enough cash",
                                                     "insufficient balance", "cash below"))
        if step in self.PAYLOAD_STEPS and cash_short:
            # never drop the kit for lack of cash: wait for cash (credit/revenue) instead (flight 1 and relaunches)
            self.set(kit_cash_ok=False, build_cash_ok=True)
            self.ctx.wf.retry(self.id, step, why)
            if d.get("cash_hold_logged_tick", -10**9) + 30 <= self.ctx.view.tick:
                self.ctx.store.log(self.ctx.view.tick, self.ctx.view.cash, "hold",
                                   f"{self.id}: {step} short of cash ({why[:120]}); waiting, not flying empty")
                self.set(cash_hold_logged_tick=self.ctx.view.tick)
            return
        if attempt > self.ctx.cfg.launch.max_step_retries and step in self.PAYLOAD_STEPS:
            # never fly an empty rocket (relaunch-8, 2026-12-12: kit rejected 3x, payload dropped, $249k lifter lost
            # for nothing): hold with the fuelled lifter on the pad and send nothing more until a human decides
            self._payload_hold(step, f"{step} failed {attempt}x: {why}")
            return
        # a bus without its program dies within ~25 ticks (relaunch-11): the site step retries after 2 ticks, 6 attempts
        limit = self.SITE_ATTEMPTS - 1 if step == "site" else self.ctx.cfg.launch.max_step_retries
        if step in ("deploy", "site") and attempt <= limit:
            self.set(deploy_retry_after=self.ctx.view.tick + (2 if step == "site" else 20))
        if attempt > limit and step in ("deploy", "site"):
            self.set(deploy_failed=f"{step}: {why}")
            self.ctx.store.log(self.ctx.view.tick, self.ctx.view.cash, "warn",
                               f"{self.id}: kit is in orbit but {step} failed {attempt}x ({why}); HUMAN: deploy/bind by hand")
            self.advance("DONE", f"local:deploy-failed:{self.id}", {"deploy_failed": why})
            return
        if step == "launch" and self.data().get("kit_label") and any(w in why.lower() for w in ("kit", "cargo", "payload")):
            # the server refused the launch because of its payload: flying without it wastes the launch
            self._payload_hold(step, f"launch rejected over the kit: {why}")
            return
        if attempt > limit:
            self.fail(f"step {step} failed {attempt}x: {why}")
        else:
            self.ctx.wf.retry(self.id, step, why)
            self.ctx.store.log(self.ctx.view.tick, self.ctx.view.cash, "retry", f"{self.id}: retry {step}: {why}")

    def _receipts_since(self, tick: int) -> list[str]:
        """Summaries of every action_receipt packet since `tick` (raw stream: independent of FIFO receipt matching,
        which a delayed QUEUED-FOR-PASS execution receipt shifts by one)."""
        import json as _json
        rows = self.ctx.store.db.execute("SELECT data FROM packets WHERE kind='action_receipt' AND tick>=? ORDER BY id",
                                         (int(tick),)).fetchall()
        out = []
        for (raw,) in rows:
            try:
                out.append(str(_json.loads(raw).get("summary") or ""))
            except ValueError:
                pass
        return out

    def _resolve_payload_asm(self, d: dict) -> str | None:
        """The deployed bus: from the receipt "deployed kit <kit> as '<label>' (asm-N)", else from fleet telemetry by label."""
        import re
        label, kit = str(d.get("kit_label") or ""), str(d.get("kit_id") or "")
        for summ in reversed(self._receipts_since(int(d.get("deploy_ack_tick") or d.get("playback_tick") or 0))):
            m = re.search(r"deployed kit (\S+) as '([^']*)' \((asm-[\w-]+)\)", summ)
            if m and (m.group(2) == label or (kit and m.group(1) == kit)):
                return m.group(3)
        for row in self.ctx.view.assemblies or []:
            if label and row.get("label") == label and str(row.get("assembly_id") or "").startswith("asm-"):
                return row["assembly_id"]
        return None

    def _site_bound(self, asm: str, since_tick: int) -> bool:
        """True once the server has confirmed "bound Edge Site Autonomy ... to <asm>" (immediately or after a pass)."""
        import re
        pat = re.compile(r"bound Edge Site Autonomy .* to " + re.escape(asm) + r"(?![\w-])")
        return any(pat.search(summ) for summ in self._receipts_since(since_tick))

    def _site_requeue(self, why: str) -> None:
        """A queued site batch was never confirmed: new attempt (fresh program name), or give up after SITE_ATTEMPTS."""
        ctx, attempt = self.ctx, self.ctx.wf.attempt(self.id, "site")
        if attempt >= self.SITE_ATTEMPTS:
            self.set(deploy_failed=f"site: {why}")
            ctx.store.log(ctx.view.tick, ctx.view.cash, "warn", f"{self.id}: kit is in orbit but site failed {attempt}x "
                          f"({why}); HUMAN: deploy/bind by hand")
            self.advance("DONE", f"local:deploy-failed:{self.id}", {"deploy_failed": why})
            return
        self.set(deploy_retry_after=ctx.view.tick + 2)
        ctx.wf.retry(self.id, "site", why)
        ctx.store.log(ctx.view.tick, ctx.view.cash, "retry", f"{self.id}: retry site: {why}")

    def _payload_hold(self, step: str, why: str) -> None:
        """Stop this mission where it is: no retry, no launch_transit. step() does nothing while payload_hold is set.
        A human releases it with POST /v1/clear/payload-<mission> (one more attempt of the held step) or ends the
        mission with POST /v1/clear/abort-<mission>."""
        self.set(payload_hold=why[:400], payload_hold_step=step)
        self.ctx.store.log(self.ctx.view.tick, self.ctx.view.cash, "hold",
                           f"{self.id}: PAYLOAD HOLD, not flying empty: {why[:200]}. The lifter stays on the pad and "
                           f"nothing more is sent. HUMAN: fix the cause, then POST /v1/clear/payload-{self.id} to retry "
                           f"{step} once, or POST /v1/clear/abort-{self.id} to end the mission")

    def _ensure_cash(self, step: str, amount: float) -> str:
        """'ok' when cash covers amount (+reserve), drawing only the credit needed; 'waiting' while a draw
        is in flight; 'short' when even the full credit headroom cannot cover it (caller waits, never fails)."""
        ctx = self.ctx
        reserve = ctx.cfg.payload.cash_reserve_usd
        cash = float(ctx.view.cash or 0.0)
        if cash >= amount + reserve:
            return "ok"
        need = (amount + reserve - cash) / 0.98
        room = credit_headroom(ctx)
        if need > room:
            d = self.data()
            if d.get("short_logged_tick", -10**9) + 30 <= ctx.view.tick:
                ctx.store.log(ctx.view.tick, cash, "hold", f"{self.id}: {step} needs ${amount:,.0f}, cash ${cash:,.0f}, "
                              f"credit headroom ${room:,.0f}: waiting for revenue")
                self.set(short_logged_tick=ctx.view.tick)
            return "short"
        amt = float(min(round(need + 1000.0, -3), int(room // 1000) * 1000))
        r = self._run_step(f"credit_{step}", [{"kind": "draw_credit", "amount": amt}])
        if r == "failed":
            self._retry_or_fail(f"credit_{step}")
            return "waiting"
        if r == "ok" and float(ctx.view.cash or 0.0) < amount + reserve and v_tick_since(ctx, self.data(), step) > 5:
            ctx.wf.retry(self.id, f"credit_{step}", "drawn but still short")   # next loop may draw again
        return "ok" if r == "ok" and float(ctx.view.cash or 0.0) >= amount else "waiting"

    def _recover_playback(self, d: dict) -> None:
        """Missed flight_playback (stream gap): docs say GET /v1/company/events returns pass-gated flights (16 ticks)."""
        try:
            ev = self.ctx.api.get("/v1/company/events", since_tick=max(0, int(d.get("launch_tick", 0)) - 2))
        except Exception:   # noqa: BLE001
            return
        lists = [v for v in (ev.values() if isinstance(ev, dict) else []) if isinstance(v, list)]
        for lst in lists:
            for f in lst:
                if isinstance(f, dict) and f.get("assembly_id") == d.get("assembly_id") and \
                        f.get("phase", "ascent") == "ascent" and f.get("outcome"):
                    self.on_packet({"kind": "flight_playback", "data": f, "tick": f.get("tick", self.ctx.view.tick),
                                    "epoch": "events", "seq": f.get("id", "recovered")})
                    self.ctx.store.log(self.ctx.view.tick, self.ctx.view.cash, "warn",
                                       f"{self.id}: flight_playback recovered from /v1/company/events")
                    return

    # ----------------------------------------------------------------- packets
    def on_packet(self, pkt: dict) -> None:
        d = self.data()
        asm = d.get("assembly_id")
        if pkt["kind"] == "flight_playback":
            p = pkt["data"]
            if p.get("assembly_id") != asm or p.get("phase") != "ascent":
                return
            # launch_tick is only set when step() processes the launch receipt, which can be AFTER the playback
            # is drained (same tick on a high_gain_pass); start_tick keeps replayed older flights out
            if p.get("tick", pkt["tick"]) < max(d.get("launch_tick", -1), d.get("start_tick", -1)):
                return
            keep = {k: p.get(k) for k in ("id", "outcome", "diagnostic", "achieved_apoapsis_m", "achieved_periapsis_m",
                                          "peak_q_pa", "peak_g_load", "booster_recovered", "booster_touchdown_ms",
                                          "booster_pad_error_m", "propellant_remaining_t", "to_node", "flight_time_s")}
            self.set(playback=keep, playback_event=f"{pkt['epoch']}:{pkt['seq']}", playback_tick=pkt["tick"])
        elif pkt["kind"] == "event":
            cat = pkt["data"].get("category", "")
            if cat in ("booster_recovered", "first_orbit", "rud", "arrived") and pkt["tick"] >= d.get("start_tick", 0):
                ev = d.get("events", [])
                ev.append({"tick": pkt["tick"], "category": cat, "message": pkt["data"].get("message"),
                           "event_id": f"{pkt['epoch']}:{pkt['seq']}"})
                self.set(events=ev[-20:])

    # ----------------------------------------------------------------- the machine
    def step(self) -> None:
        ctx, cfg = self.ctx, self.ctx.cfg
        s = self.snap.state
        d = self.data()
        v = ctx.view
        if s in self.PRE_LAUNCH and ctx.store.get(f"cleared:abort-{self.id}"):
            # a human ends a mission that has not lifted off (e.g. its vehicle is gone): no further action is sent
            return self.fail(f"aborted by a human in {s} (POST /v1/clear/abort-{self.id}); nothing more was sent")
        if d.get("payload_hold"):
            if not ctx.store.get(f"cleared:payload-{self.id}"):
                return
            ctx.store.put(f"cleared:payload-{self.id}", None)
            ctx.wf.retry(self.id, d["payload_hold_step"], "human released the payload hold")
            ctx.store.log(v.tick, v.cash, "retry", f"{self.id}: payload hold released by a human: retrying "
                          f"{d['payload_hold_step']} once")
            self.set(payload_hold=None, payload_hold_step=None)
            return
        if s == "PLANNED":
            site = ctx.spaceport(v.home_spaceport_id)
            dest, cor = choose_destination(ctx, site, d["destination"])
            if dest != d["destination"]:
                self.set(destination=dest)
                d["destination"] = dest
            if not (cor["corridor"][0] <= cor["azimuth_deg"] <= cor["corridor"][1]):
                return self.fail("no azimuth inside the spaceport corridor", cor)
            asc, boo = cfg.path(cfg.launch.ascent_script), cfg.path(cfg.launch.booster_script)
            mp = mission_payload_t(ctx, d) + float(sum((d.get("cargo") or {}).values()))
            cap = float(ctx.blueprint(d["blueprint_id"]).get("cargo_capacity_t") or 1e9)
            if mp > cap + 1e-6:
                return self.fail(f"payload {mp:.2f} t exceeds {d['blueprint_id']} cargo_capacity_t {cap:.2f} t")
            import dataclasses
            qcfg = dataclasses.replace(cfg.qualify, sweep_payloads=sorted({0.0, round(mp, 2)} |
                                                                      {p for p in cfg.qualify.sweep_payloads if p <= mp}))
            q = local_qualify(asc, boo, site, cor["azimuth_deg"], float(v.weather.get("wind_shear_ms", 0.0)), qcfg)
            ctx.store.log(v.tick, v.cash, "qualify", f"{self.id}: local sweep {q.get('sweep')}", q)
            if not q["ok"]:
                return self.fail("local qualification failed", q)
            ev = {"azimuth": cor, "destination": dest, "local": q.get("sweep"), "script_hash": q["hash"]}
            budget = plane_change_budget(ctx.blueprint(d["blueprint_id"]), (q.get("sweep") or {}).get("upper_fuel_left_t"),
                                         mp)
            ev["plane_change"] = {"required_ms": cor["dv_plane_ms"], "available_ms": budget}
            if cor["dv_plane_ms"] > 0 and (budget is None or budget < 1.1 * cor["dv_plane_ms"]):
                return self.fail("upper stage cannot pay the plane change into the target shell", ev)
            if cfg.qualify.hitl_enabled:
                h = hitl_once(ctx, asc, boo, site["id"], cor["azimuth_deg"], mp, d["blueprint_id"])
                ev["hitl"] = h
                ctx.store.log(v.tick, v.cash, "hitl", f"{self.id}: HITL {h}", h)
                if h.get("status") == "compile_error":
                    return self.fail("HITL stand rejected the flight script (compile_error): the server would reject "
                                     "the same source at upload; nothing was bought (human decision)", h)
                if not h.get("ok") and h.get("status") == "done":
                    return self.fail("HITL qualification did not reach orbit (not retried; human decision)", h)
                if not h.get("ok"):
                    # the stand did not run (4xx/5xx/transport): our request or the stand is the problem, not the
                    # flight; the local sweep passed, so fly and tell a human
                    ctx.store.log(v.tick, v.cash, "warn", f"{self.id}: HITL stand did not run ({h.get('status')}: "
                                  f"{str(h.get('error') or h.get('http'))[:160]}); flying on the local sweep alone")
            self.set(azimuth_deg=cor["azimuth_deg"], script_hash=q["hash"], inc_achieved_deg=cor["inc_achieved_deg"],
                     swept_max_shear=max(list(qcfg.sweep_shears) + [abs(float(v.weather.get("wind_shear_ms", 0.0)))]))
            self.advance("QUALIFIED", f"local:qualify:{q['hash']}:{cor['azimuth_deg']}", ev)
            return

        if s == "QUALIFIED" and d.get("build"):
            if not d.get("build_cash_ok"):
                if self._ensure_cash("build", lifter_cost(ctx, d["blueprint_id"]) + fuel_cost(ctx, d["blueprint_id"])
                                     + cargo_cost(ctx, d.get("cargo"))) != "ok":
                    return
                self.set(build_cash_ok=True)
            label = f"{self.id}-lifter"
            r = self._run_step("build", [{"kind": "build_assembly", "blueprint_id": d["blueprint_id"],
                                          "node_id": v.home_spaceport_id, "label": label}])
            if r == "ok":
                eid, ev = self._evidence("build")
                asm = ev["receipts"][0]["created_id"] or label
                self.set(assembly_id=asm)
                note_build_price(ctx, d["blueprint_id"], ev["receipts"][0].get("summary"))
                self.advance("BUILT", eid, ev)
            elif r == "failed":
                self._retry_or_fail("build")
            return

        if s == "FUELED" and d.get("payload") and not d.get("kit_label"):
            # Revenue payload (after fuel, so the rocket can always fly): optional credit draw, register the
            # blueprint, then build it as a packed kit at the home pad.
            pl = cfg.payload
            if pl.draw_credit_usd > 0 and not d.get("credit_drawn"):
                r = self._run_step("credit", [{"kind": "draw_credit", "amount": float(pl.draw_credit_usd)}])
                if r == "ok":
                    self.set(credit_drawn=float(pl.draw_credit_usd))
                elif r == "failed":
                    self._retry_or_fail("credit")
                return
            if pl.draw_credit_usd <= 0 and not d.get("kit_cash_ok"):     # borrow only the shortfall (or wait)
                if self._ensure_cash("kit", payload_cost(ctx, d.get("payload_modules"))) != "ok":
                    return
                self.set(kit_cash_ok=True)
            if not d.get("payload_bp"):
                r = self._run_step("payload_bp", [{"kind": "register_blueprint", "name": f"{pl.name}-{self.id}",
                                                   "frame": pl.frame,
                                                   "modules": module_payload(d.get("payload_modules") or pl.modules,
                                                                             pl.modules_format)}])
                if r == "ok":
                    eid, ev = self._evidence("payload_bp")
                    self.set(payload_bp=ev["receipts"][0]["created_id"] or f"{pl.name}-{self.id}",
                             payload_bp_summary=ev["receipts"][0]["summary"])
                    ctx.store.log(v.tick, v.cash, "payload", f"{self.id}: {ev['receipts'][0]['summary']}", ev)
                elif r == "failed":
                    self._retry_or_fail("payload_bp")
                return
            label = f"{pl.name}-{self.id}"
            build = {"kind": "build_assembly", "blueprint_id": d["payload_bp"], "node_id": v.home_spaceport_id,
                     "packed": True, "label": label}
            if pl.insured:
                build["insured"] = True
            r = self._run_step("payload_kit", [build])
            if r == "ok":
                eid, ev = self._evidence("payload_kit")
                self.set(kit_label=label, kit_id=ev["receipts"][0]["created_id"])
                ctx.store.log(v.tick, v.cash, "payload", f"{self.id}: {ev['receipts'][0]['summary']}", ev)
            elif r == "failed":
                self._retry_or_fail("payload_kit")
            return

        if s in ("QUALIFIED", "BUILT") and d.get("prefueled"):
            self.advance("FUELED", f"local:prefueled:{self.id}", {"reused_fuel_from_failed_mission": True})
            return
        if s in ("QUALIFIED", "BUILT"):
            bp = ctx.blueprint(d["blueprint_id"])
            order = fuel_order(bp)
            if not order:
                return self.fail(f"no fuel order for {d['blueprint_id']} (blueprint has no stage capacities): "
                                 "HUMAN: check /v1/catalog blueprints")
            actions = [] if d.get("fuel_bought") else \
                [{"kind": "spot_trade", "node_id": "earth", "commodity": c, "delta_tonnes": t} for c, t in order.items()]
            for c, t in ({} if d.get("fuel_bought") else (d.get("cargo") or {})).items():   # RFP delivery / payload input cargo
                actions.append({"kind": "spot_trade", "node_id": "earth", "commodity": c, "delta_tonnes": float(t)})
            # a retry resends only the buys no earlier attempt got an ok receipt for (persisted in mission data)
            paid = list(d.get("fuel_paid") or [])
            for a in list(actions):
                tag = f"{a['commodity']}:{a['delta_tonnes']}"
                if tag in paid:
                    paid.remove(tag)
                    actions.remove(a)
            refuel = {"kind": "refuel_assembly", "assembly_id": d["assembly_id"]}
            for c, t in order.items():
                refuel[FUEL_FIELD[c]] = t
            batch = actions + ([] if "refuel" in paid else [refuel])
            if not batch:                                       # every part already has an ok receipt
                self.advance("FUELED", f"local:fuel-parts:{self.id}", {"step": "fuel", "order_t": order, "parts": True})
                return
            r = self._run_step("fuel", batch)
            if r == "ok":
                eid, ev = self._evidence("fuel")
                ev["order_t"] = order
                self.advance("FUELED", eid, ev)
            elif r == "failed":
                att = ctx.wf.attempt(self.id, "fuel")
                if d.get("fuel_paid_attempt") != att:           # once per attempt, also after a restart
                    sent = ctx.wf.intent(self.id, "fuel", batch).actions   # what this attempt really sent
                    got = ["refuel" if x["kind"] == "refuel_assembly" else
                           f"{sent[x['idx']]['commodity']}:{sent[x['idx']]['delta_tonnes']}" for x in self._batch("fuel")
                           if x.get("kind") in ("spot_trade", "refuel_assembly") and x.get("ok") and x["idx"] < len(sent)]
                    # never buy a paid load twice: the next attempt skips these
                    self.set(fuel_paid=list(d.get("fuel_paid") or []) + got, fuel_paid_attempt=att)
                self._retry_or_fail("fuel")
            return

        if s == "FUELED":
            h = d.get("script_hash", "x")[:8]
            asc_src = cfg.path(cfg.launch.ascent_script).read_text()
            boo_src = cfg.path(cfg.launch.booster_script).read_text()
            asc_name, boo_name = f"ascent-{script_hash(asc_src)[:8]}", f"booster-{script_hash(boo_src)[:8]}"
            actions = []
            for name, phase, src in ((asc_name, "ascent", asc_src), (boo_name, "booster_landing", boo_src)):
                if not ctx.store.get(f"program:{name}"):
                    actions.append({"kind": "upload_flight_software", "name": name, "phase": phase, "source": src})
            actions += [{"kind": "bind_flight_software", "assembly_id": d["assembly_id"], "phase": "ascent",
                         "program_id": asc_name},
                        {"kind": "bind_flight_software", "assembly_id": d["assembly_id"], "phase": "booster_landing",
                         "program_id": boo_name}]
            r = self._run_step("software", actions)
            if r in ("ok", "failed"):
                # remember every program the server accepted, so a retry only re-binds
                sent = ctx.wf.intent(self.id, "software", actions).actions
                for row in self._batch("software"):
                    a = sent[row["idx"]]
                    if a["kind"] == "upload_flight_software" and row["ok"]:
                        ctx.store.put(f"program:{a['name']}", True)
            if r == "ok":
                eid, ev = self._evidence("software")
                self.set(programs={"ascent": asc_name, "booster_landing": boo_name}, script_tag=h)
                self.advance("SOFTWARE_READY", eid, ev)
            elif r == "failed":
                self._retry_or_fail("software")
            return

        if s == "SOFTWARE_READY":
            self.advance("AWAITING_WEATHER", f"local:await:{self.id}", {"weather": v.weather})
            return

        if s == "AWAITING_WEATHER":
            intent_key = f"{self.id}:launch:{ctx.wf.attempt(self.id, 'launch')}"
            sent = ctx.batch_result(intent_key) != "none"
            if not sent:
                clr = v.weather.get("clearance")
                if clr not in cfg.launch.allowed_clearance:
                    if d.get("hold_logged_tick") != v.tick and v.tick % 10 == 0:
                        ctx.store.log(v.tick, v.cash, "hold", f"{self.id}: weather {clr} "
                                      f"(shear {v.weather.get('wind_shear_ms')} m/s, next clear in "
                                      f"{v.weather.get('next_clear_eta_ticks')} ticks)")
                        self.set(hold_logged_tick=v.tick)
                    return
                shear = abs(float(v.weather.get("wind_shear_ms", 0.0) or 0.0))
                if shear > max(float(d.get("swept_max_shear") or 0.0), 30.0) + 0.5:
                    if v.tick % 10 == 0:
                        ctx.store.log(v.tick, v.cash, "hold", f"{self.id}: shear {shear:.1f} m/s above the swept "
                                      f"{max(float(d.get('swept_max_shear') or 0.0), 30.0)} m/s although clearance is {clr}")
                    return
                sp = ctx.spaceport(v.home_spaceport_id)
                az = d["azimuth_deg"]
                if not (sp["min_azimuth_deg"] <= az <= sp["max_azimuth_deg"]):
                    return self.fail("azimuth outside corridor at launch time", {"az": az, "spaceport": sp["id"]})
            launch = {"kind": "launch_transit", "assembly_id": d["assembly_id"],
                      "destination_node": d["destination"], "launch_azimuth_deg": d["azimuth_deg"]}
            if d.get("kit_label") and not d.get("launch_without_kit"):
                launch["kits"] = [d.get("kit_id") or d["kit_label"]]
            if d.get("cargo"):
                launch["cargo"] = {c: float(t) for c, t in d["cargo"].items()}
            r = self._run_step("launch", [launch])
            if r == "ok":
                eid, ev = self._evidence("launch")
                rec = ev["receipts"][0]
                ev["weather"] = v.weather
                if not rec.get("created_id") and any(w in str(rec.get("summary", "")).lower()
                                                     for w in ("hold", "scrub", "safed", "weather")):
                    ctx.wf.retry(self.id, "launch", f"held on the pad: {rec.get('summary')}")   # wait, new key
                    ctx.store.log(v.tick, v.cash, "hold", f"{self.id}: launch held: {str(rec.get('summary'))[:120]}")
                    return
                self.set(transit_id=rec["created_id"], launch_tick=rec["receipt_tick"] or v.tick)
                self.advance("LAUNCHED", eid, ev)
            elif r == "failed":
                self._retry_or_fail("launch")
            return

        if s == "LAUNCHED":
            pb = d.get("playback")
            if not pb and v.tick - d.get("launch_tick", v.tick) > 30 and v.tick % 15 == 0:
                self._recover_playback(d)
                pb = self.data().get("playback")
            if not pb:
                if v.tick - d.get("launch_tick", v.tick) > 60 and d.get("warned_tick") is None:
                    ctx.store.log(v.tick, v.cash, "warn", f"{self.id}: no flight_playback 60 ticks after launch")
                    self.set(warned_tick=v.tick)
                return
            outcome = str(pb.get("outcome") or "").lower()
            peri = pb.get("achieved_periapsis_m")
            bad = any(w in outcome for w in ("rud", "crash", "fail", "timeout", "abort", "error", "no_"))
            good = outcome in ("success", "orbit_achieved", "arrived", "ok") or \
                (not bad and peri is not None and float(peri) >= 145_000.0)
            if good:
                ctx.store.put("reached_orbit", True)
                self.advance("ARRIVED", d["playback_event"], {"flight": pb})
            else:
                self.fail(f"ascent flight outcome {pb.get('outcome')}: {pb.get('diagnostic')}", {"flight": pb})
            return

        if s == "ARRIVED":
            pb = d.get("playback") or {}
            ev = [e for e in d.get("events", []) if e["category"] == "booster_recovered"]
            if pb.get("booster_recovered") or ev:
                eid = ev[0]["event_id"] if ev else d["playback_event"] + ":booster"
                self.advance("RECOVERED", eid, {"booster_touchdown_ms": pb.get("booster_touchdown_ms"),
                                                "booster_pad_error_m": pb.get("booster_pad_error_m"), "events": ev})
            elif d.get("kit_label") and not d.get("launch_without_kit"):
                self.advance("DEPLOYING", d["playback_event"] + ":deploy", {"booster_recovered": False})
            else:
                self.advance("DONE", d["playback_event"] + ":done", {"booster_recovered": False})
            return

        if s == "RECOVERED":
            if d.get("kit_label") and not d.get("launch_without_kit"):
                self.advance("DEPLOYING", f"local:deploy:{self.id}", {"kit": d["kit_label"]})
            else:
                self.advance("DONE", f"local:done:{self.id}", {"spent_usd": (d.get("start_cash") or 0) - (v.cash or 0)})
            return

        if s == "DEPLOYING":
            pl = cfg.payload
            if v.in_transit_count and not d.get("payload_asm") and not d.get("deploy_ack_tick") \
                    and v.tick - int(d.get("playback_tick") or v.tick) < 30:
                return                                  # let the transit finish
            if not d.get("payload_asm"):
                if not d.get("deploy_ack_tick"):
                    if v.tick < int(d.get("deploy_retry_after", -1)):
                        return                          # back off between deploy attempts
                    r = self._run_step("deploy", [{"kind": "deploy_kit", "kit_id": d.get("kit_id") or d["kit_label"],
                                                   "label": d["kit_label"]}])
                    if r == "ok":
                        eid, ev = self._evidence("deploy")
                        cid = str(ev["receipts"][0].get("created_id") or "")
                        # off a pass the server answers "QUEUED FOR PASS (qcmd-N)": that id is a queued command, not
                        # the bus (relaunch-13 bound its site program to 'qcmd-64712' six times and never to the bus)
                        self.set(deploy_ack_tick=v.tick, deploy_ack_id=cid,
                                 payload_asm=cid if cid.startswith("asm-") else None)
                    elif r == "failed":
                        self._retry_or_fail("deploy")
                    return
                asm = self._resolve_payload_asm(d)
                if asm:
                    self.set(payload_asm=asm)
                    ctx.store.log(v.tick, v.cash, "payload", f"{self.id}: kit deployed as {asm} (deploy answer was "
                                  f"{d.get('deploy_ack_id')})")
                elif v.tick - int(d["deploy_ack_tick"]) > self.DEPLOY_WAIT_TICKS:
                    why = f"no 'deployed kit' receipt and no assembly labelled {d['kit_label']} " \
                          f"{self.DEPLOY_WAIT_TICKS} ticks after deploy_kit was answered with {d.get('deploy_ack_id')}"
                    self.set(deploy_failed=f"deploy: {why}")
                    ctx.store.log(v.tick, v.cash, "warn", f"{self.id}: {why}. HUMAN: find the bus, then bind its site "
                                  f"program and scrap the spent stage {d.get('assembly_id')} by hand")
                    self.advance("DONE", f"local:deploy-unresolved:{self.id}", {"deploy_failed": why})
                return
            asm = d["payload_asm"]
            bound = bool(d.get("site_bound")) or self._site_bound(asm, int(d.get("deploy_ack_tick") or 0))
            if bound and not d.get("site_bound"):
                self.set(site_bound=True)
            scrap_ready = bound
            if not bound and v.tick >= int(d.get("deploy_retry_after", -1)):
                src = cfg.path(pl.site_script).read_text()
                # always upload, under a name unique to this mission and attempt: the server forgot 'site-4fce2860'
                # between flights (relaunch-11: bind alone -> "unknown site autonomy program" x3 -> bus lost)
                name = f"site-{script_hash(src)[:8]}-{self.id}-a{ctx.wf.attempt(self.id, 'site')}"
                actions = [{"kind": "upload_site_autonomy", "name": name, "source": src},
                           {"kind": "bind_site_autonomy", "assembly_id": asm, "program_id": name},
                           {"kind": "set_policy", "assembly_id": asm, "enabled": True, "duty_cycle": pl.duty_cycle}]
                if pl.recipe:                               # factory payload: the recipe it runs on the cargo inputs
                    actions[-1]["recipe"] = pl.recipe
                r = self._run_step("site", actions)
                if r in ("ok", "failed"):
                    scrap_ready = True                      # the site batch has its answers: the scrap can go out now
                    rows = self._batch("site")
                    text = " ".join(str(x.get("summary") or "") for x in rows)
                    att = ctx.wf.attempt(self.id, "site")
                    if d.get("site_answer_attempt") != att:
                        self.set(site_answer_attempt=att, site_answer_tick=v.tick)
                        d = self.data()
                    if "unknown assembly" in text.lower():
                        # wrong target: look the bus up again instead of repeating the same id
                        again = self._resolve_payload_asm(d)
                        if again and again != asm:
                            self.set(payload_asm=again)
                            ctx.store.log(v.tick, v.cash, "payload", f"{self.id}: site batch hit unknown assembly "
                                          f"{asm}; re-resolved the bus as {again}")
                        self._retry_or_fail("site")
                    elif r == "ok" and "QUEUED FOR PASS" not in text:
                        bound = True                        # answered at once (on a pass): bound now
                        self.set(site_bound=True)
                    elif r == "failed" and "QUEUED FOR PASS" not in text:
                        self._retry_or_fail("site")
                    elif v.tick - int(d.get("site_answer_tick") or v.tick) > self.SITE_QUEUE_WAIT_TICKS:
                        # queued for a pass and still no "bound Edge Site Autonomy ... to <asm>" receipt: send it again
                        self._site_requeue(f"queued site batch not confirmed bound after {self.SITE_QUEUE_WAIT_TICKS} ticks")
                    # else: queued for a pass -> wait for the bound receipt (neither success nor failure)
                if self.snap.state != "DEPLOYING":
                    return                                  # the site step gave up (deploy_failed -> DONE)
            scrap = cfg.relaunch.scrap_spent_stage and d.get("assembly_id") and not d.get("stage_disposed")
            if scrap and scrap_ready:
                # spent upper stage: an idle, programless assembly at the bus's node is an uncontrolled object the server
                # shatters. Scrap it as soon as the kit is deployed, whether or not the site step has succeeded.
                r2 = self._run_step("scrap", [{"kind": "scrap_assembly", "assembly_id": d["assembly_id"]}])
                if r2 == "ok":
                    self.set(stage_disposed="scrapped")
                    scrap = False
                elif r2 == "failed":
                    rows = self._batch("scrap")
                    self.set(stage_disposed="scrap_rejected")
                    scrap = False
                    ctx.store.log(v.tick, v.cash, "warn", f"{self.id}: scrap_assembly {d['assembly_id']} rejected "
                                  f"({str(rows[-1].get('summary') if rows else '?')[:120]}). HUMAN: the spent stage is "
                                  f"still at {d.get('destination')}")
            if bound and not scrap:
                rows = self._batch("site")
                ev = {"step": "site", "payload_asm": asm, "receipts": [{k: x.get(k) for k in ("kind", "ok", "summary")}
                                                                      for x in rows],
                      "spent_usd": (d.get("start_cash") or 0) - (v.cash or 0)}
                self.advance("DONE", f"local:site-bound:{self.id}:{asm}", ev)
            return


# ---------------------------------------------------------------- money helpers (estimates from /v1/catalog)
def v_tick_since(ctx, d: dict, step: str) -> int:
    """Ticks since this mission's credit step for `step` was first recorded (0 if unknown)."""
    t = d.get(f"credit_{step}_tick")
    if t is None:
        return 999
    return ctx.view.tick - int(t)


def credit_ceiling(ctx) -> float:
    cr = (ctx.catalog.get("economy") or {}).get("credit") or {}
    base = float(cr.get("base_ceiling_usd", 1_000_000.0))
    post = float(cr.get("post_orbit_ceiling_usd", 2_500_000.0))
    return post if ctx.store.get("reached_orbit") else base


def credit_headroom(ctx) -> float:
    if not getattr(ctx.cfg.payload, "allow_credit", True):
        return 0.0                                    # no-debt mode: every caller sees zero borrowable room
    return max(0.0, credit_ceiling(ctx) - float(ctx.view.credit_debt or 0.0))


def _mods(ctx) -> dict:
    return {m.get("kind"): m for m in ctx.catalog.get("modules", [])}


def payload_cost(ctx, modules=None) -> float:
    pl = ctx.cfg.payload
    modules = modules if modules is not None else pl.modules
    if not (pl.enabled and modules):
        return 0.0
    mods = _mods(ctx)
    mult = float((ctx.view.home or {}).get("manufacturing_cost_mult", 1.0))
    total = sum(float(mods.get(k, {}).get("build_cost_usd") or 0.0) for k in [pl.frame] + module_list(modules))
    return total * mult * (1.08 if pl.insured else 1.0)


BOOSTER_DISCOUNT_GUESS = 0.69   # DOC: -62% on Stage 1's share; S1 share unknown -> assume 50% until a receipt shows it


def booster_stock(ctx, blueprint_id: str) -> int:
    """Recovered boosters of this blueprint not yet used by a rebuild (counted from our own missions)."""
    rec = used = 0
    for w in ctx.wf.all():
        if w.data.get("kind") != "launch" or w.data.get("blueprint_id") != blueprint_id:
            continue
        for h in ctx.wf.history(w.workflow_id):
            if h.get("type") != "advanced":
                continue
            if h.get("to") == "RECOVERED":
                rec += 1
            if h.get("to") == "BUILT":
                for r in (h.get("evidence") or {}).get("receipts", []):
                    if "recovered booster" in str(r.get("summary") or "").lower():
                        used += 1
    return rec - used


def bus_duty(ctx, modules) -> float:
    """Fraction of full compute a bus with these modules can run on its own solar (catalog power_gen/draw kW,
    0.66 sunlit). The flight-1 bus is power-limited by the 13.5 t cargo cap; relaunch buses carry more arrays."""
    mods = _mods(ctx)
    draw = gen = 0.0
    for m in module_list(modules or []):
        c = mods.get(m) or {}
        draw += float(c.get("power_draw_kw") or (180.0 if m == "compute_cluster" else 0.0))
        gen += float(c.get("power_gen_kw") or 0.0)
    if draw <= 0:
        return 1.0
    return max(0.05, min(1.0, gen * 0.66 / draw)) if gen > 0 else 1.0


def note_build_price(ctx, blueprint_id: str, summary) -> None:
    """Remember what a discounted rebuild really cost (receipt: '... for $889,706 (recovered booster -62% S1)')."""
    import re
    s = str(summary or "")
    m = re.search(r"\$([0-9][0-9,]*(?:\.[0-9]+)?)", s)
    if m and "recovered booster" in s.lower():
        ctx.store.put(f"lifter_discounted:{blueprint_id}", float(m.group(1).replace(",", "")))
    elif m and booster_stock(ctx, blueprint_id) > 0:
        # a booster was in stock but the server billed full price: no discount for this blueprint (U7) -> list price
        ctx.store.put(f"lifter_nodiscount:{blueprint_id}", True)
        ctx.store.log(ctx.view.tick, ctx.view.cash, "warn", f"rebuild of {blueprint_id} billed full price with a recovered "
                      f"booster in stock ({s[:120]}): costing lifters at list price from now on (U7)")


def lifter_cost(ctx, blueprint_id: str) -> float:
    """Cash a new lifter of this blueprint costs now: the recovered-booster price when one is in stock."""
    bp = ctx.blueprint(blueprint_id)
    mult = float((ctx.view.home or {}).get("manufacturing_cost_mult", 1.0))
    full = float(bp.get("build_cost_usd") or 0.0) * mult
    if full > 0 and not ctx.store.get(f"lifter_nodiscount:{blueprint_id}") and booster_stock(ctx, blueprint_id) > 0:
        seen = ctx.store.get(f"lifter_discounted:{blueprint_id}")
        return float(seen) if seen else full * BOOSTER_DISCOUNT_GUESS
    if full <= 0:
        # real catalog without blueprints: no list price -> the last billed rebuild, else the observed ~$133k
        return float(ctx.store.get(f"lifter_discounted:{blueprint_id}") or LIFTER_COST_FALLBACK_USD)
    return full


LIFTER_COST_FALLBACK_USD = 133_000.0


def cargo_cost(ctx, cargo: dict | None) -> float:
    """Cash to buy this cargo ({commodity: tonnes}) on Earth at the home spaceport (same AMM estimate as fuel)."""
    if not cargo:
        return 0.0
    hub = ctx.catalog.get("spot_prices_by_hub", {})
    prices = hub.get(ctx.view.home_spaceport_id) or hub.get("earth") or {}
    tot = 0.0
    for c, t in cargo.items():
        p = prices.get(c, {})
        ask = float(p.get("ask") or float(p.get("mid", 0.0)) * 1.07)
        tot += ask * float(t) * (1.0 + 0.00013 * float(t))
    return tot * 1.1       # +10% for AMM drift since the catalog snapshot


def fuel_cost(ctx, blueprint_id: str) -> float:
    hub = ctx.catalog.get("spot_prices_by_hub", {})
    prices = hub.get(ctx.view.home_spaceport_id) or hub.get("earth") or {}
    mult = float((ctx.view.home or {}).get("propellant_cost_mult", 1.0))
    tot = 0.0
    for c, t in fuel_order(ctx.blueprint(blueprint_id)).items():
        p = prices.get(c, {})
        ask = float(p.get("ask") or float(p.get("mid", 0.0)) * 1.07)
        tot += ask * t * (1.0 + 0.00013 * t) * mult
    return tot * 1.1       # +10% for AMM drift since the catalog snapshot


def mission_payload_t(ctx, d: dict) -> float:
    """Kit mass this mission carries (frame + modules from the catalog); 0 without a payload."""
    if not d.get("payload"):
        return 0.0
    mods = _mods(ctx)
    pl = ctx.cfg.payload
    names = [pl.frame] + module_list(d.get("payload_modules") or pl.modules)
    m = sum(float(mods.get(k, {}).get("dry_mass_t", 0.0)) for k in names)
    return m if m > 0 else float(ctx.cfg.launch.payload_t)


def module_payload(mods, fmt: str = "names") -> list:
    if fmt == "objects":
        counts: dict[str, int] = {}
        for k in module_list(mods):
            counts[k] = counts.get(k, 0) + 1
        return [{"kind": k, "count": n} for k, n in counts.items()]
    return module_list(mods)


def module_list(mods) -> list[str]:
    """register_blueprint takes a flat list of ModuleKind names (repeat a name for more than one)."""
    out: list[str] = []
    for m in mods or []:
        if isinstance(m, str):
            out.append(m)
        else:
            out += [m["kind"]] * int(m.get("count", 1))
    return out


def choose_destination(ctx, site: dict, configured: str):
    """configured shell, or with "auto" the market-hub LEO shell (<= 700 km) with the smallest plane change."""
    cands = [configured]
    if configured == "auto":
        cands = [n["id"] for n in ctx.catalog.get("earth_orbital_shells", [])
                 if n.get("market_hub") and n.get("altitude_km", 1e9) <= 700.0] or ["leo_return"]
    best = None
    for node in cands:
        shell = ctx.shell(node)
        v_orb = math.sqrt(398_600.4418 / shell["semi_major_axis_km"]) * 1000.0
        cor = solve_corridor(site, shell["inclination_deg"], v_orb)
        rank = (cor["dv_plane_ms"], node != "leo_return")
        if best is None or rank < best[0]:
            best = (rank, node, cor)
    return best[1], best[2]


def plane_change_budget(blueprint: dict, upper_fuel_left: dict | None, payload_t: float) -> float | None:
    """Worst-case upper-stage dv left after SECO (rocket equation on the sweep's minimum leftover fuel)."""
    if not upper_fuel_left or not blueprint.get("stages"):
        return None
    up = blueprint["stages"][-1]
    dry = up.get("dry_mass_t", 0.0) + blueprint.get("bus_mass_t", 0.0) + payload_t
    fuel = upper_fuel_left.get("min", 0.0)
    isp = up.get("isp_vac_s", 450.0)
    return round(isp * 9.80665 * math.log((dry + fuel) / dry), 1) if dry > 0 else None


def start_launch_mission(ctx, mission_id: str, *, build: bool, assembly_id: str | None = None,
                         blueprint_id: str | None = None, payload_modules: list | None = None,
                         destination: str | None = None, no_payload: bool = False, purpose: str = "",
                         cargo: dict | None = None) -> None:
    cfg = ctx.cfg.launch
    mods = [] if no_payload else (payload_modules if payload_modules else ctx.cfg.payload.modules)
    ctx.wf.start(mission_id, {"kind": "launch", "build": build, "assembly_id": assembly_id or cfg.assembly_id,
                              "blueprint_id": blueprint_id or cfg.blueprint_id,
                              "destination": destination or cfg.destination_node, "purpose": purpose,
                              "cargo": cargo or {},
                              "payload_modules": list(mods or []),
                              "payload": bool(ctx.cfg.payload.enabled and mods),
                              "start_tick": ctx.view.tick, "start_cash": ctx.view.cash})
    ctx.store.log(ctx.view.tick, ctx.view.cash, "mission", f"{mission_id}: started (build={build})")
