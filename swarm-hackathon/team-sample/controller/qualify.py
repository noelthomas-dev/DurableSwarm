"""Pre-flight qualification: lint -> local dispersion sweep -> (optional) ONE $2,000 HITL flight-stand run.

The HITL call is guarded by a kv record written BEFORE the request, keyed by the hash of both scripts and the
launch site. If a record exists (pass, fail or unknown because the process died mid-call) we never call again:
a human decides (docs_protocol s2: never blindly retry metered stands).
"""
from __future__ import annotations

import hashlib
import logging
import sys
from pathlib import Path

from controller.api import ApiError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sim.ascent_sweep import sweep  # noqa: E402
from tools.lint_vm import lint_source  # noqa: E402

log = logging.getLogger("controller.qualify")


def script_hash(*sources: str) -> str:
    h = hashlib.sha256()
    for s in sources:
        h.update(s.encode())
        h.update(b"\0")
    return h.hexdigest()[:12]


def local_qualify(ascent_path: Path, booster_path: Path, site: dict, az: float, shear_ms: float, qcfg) -> dict:
    asc, boo = ascent_path.read_text(), booster_path.read_text()
    errs = lint_source(asc, "step") + lint_source(boo, "step")
    if errs:
        return {"ok": False, "stage": "lint", "errors": errs}
    shears = sorted(set(list(qcfg.sweep_shears) + [round(abs(shear_ms), 1)]))
    rep = sweep(ascent_path, booster_path, qcfg.sweep_seeds, qcfg.sweep_payloads, shears,
                site["lat_deg"], az, site.get("elevation_m", 0.0))
    ok = rep["pass_rate"] >= qcfg.min_pass_rate and rep.get("booster_rate", 0.0) >= qcfg.min_booster_rate
    brief = {k: rep.get(k) for k in ("runs", "orbit_ok", "pass_rate", "booster_rate", "apoapsis_km", "periapsis_km",
                                     "peak_q_pa", "upper_fuel_left_t", "booster_fuel_left_t", "wall_s")}
    return {"ok": ok, "stage": "sweep", "sweep": brief, "failures": rep.get("failures", [])[:3],
            "hash": script_hash(asc, boo)}


def _is_compile_error(body) -> bool:
    if isinstance(body, dict):
        return body.get("error") == "compile_error"
    return "compile_error" in str(body)


def hitl_once(ctx, ascent_path: Path, booster_path: Path, site_id: str, az: float, payload_t: float,
              blueprint_id: str | None = None) -> dict:
    """ONE $2,000 stand run per (scripts, site, azimuth, blueprint, payload): flight 1 with its kit mass, and the
    Lifter-20 relaunch at its (heavier) bus mass, each get exactly one qualification run."""
    asc, boo = ascent_path.read_text(), booster_path.read_text()
    bp = blueprint_id or ctx.cfg.launch.blueprint_id
    key = f"hitl:{script_hash(asc, boo)}:{site_id}:{az:.2f}:{bp}:{payload_t:.1f}"
    prev = ctx.store.get(key)
    if prev is not None:
        return {**prev, "reused": True}
    ctx.store.put(key, {"status": "in_flight"})
    body = {"blueprint_id": bp, "phase": "ascent", "spaceport_id": site_id,
            "launch_azimuth_deg": az, "payload_mass_t": payload_t, "script": asc, "booster_script": boo}
    try:
        res = ctx.api.flight_stand(body)
        # the real stand reports a good ascent as "success" (the mock said "orbit_achieved")
        out = {"status": "done", "outcome": res.get("outcome"), "ok": res.get("outcome") in ("success", "orbit_achieved"),
               "booster_recovered": res.get("booster_recovered"), "fee": res.get("fee_charged_usd"),
               "apoapsis_m": res.get("achieved_apoapsis_m"), "periapsis_m": res.get("achieved_periapsis_m"),
               "peak_q_pa": res.get("peak_q_pa"), "diagnostic": res.get("diagnostic")}
    except ApiError as exc:
        # 400/402/429 are $0 per docs_flight-vm s4.3; still recorded so we do not loop on it
        out = {"status": "error", "ok": False, "http": exc.status, "error": str(exc.body)[:500]}
        if exc.status == 400 and _is_compile_error(exc.body):
            # the stand DID answer: the server cannot compile this source ($0). upload_flight_software uses the same
            # compiler, so this is a failed qualification, not "the stand did not run"
            out["status"] = "compile_error"
    except Exception as exc:  # transport failure: unknown whether we were charged -> never retry automatically
        out = {"status": "unknown", "ok": False, "error": repr(exc)[:500]}
    ctx.store.put(key, out)
    return out
