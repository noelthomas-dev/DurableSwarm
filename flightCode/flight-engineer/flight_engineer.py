#!/usr/bin/env python3
# flight-engineer: updates flight and site programs and tests them on the local twins, without touching
# anything live. It only ever writes inside its own workspace and only ever proposes (see README.md).
#
#   flight_engineer.py test <program> [--kind site|ascent|booster] [--payload-t N] [--azimuth D] [--seeds N]
#   flight_engineer.py compare <baseline> <candidate>
#   flight_engineer.py improve --target <program> --goal "<text>" [--max-usd 4.0] [--max-turns 14] [--model M] [--effort L]
from __future__ import annotations

import argparse
import ast
import asyncio
import contextlib
import difflib
import hashlib
import io
import json
import math
import os
import re
import shutil
import socket
import sys
import time
import tokenize
import urllib.request
from pathlib import Path

MODEL = "claude-fable-5-2"      # default; adaptive thinking, no fixed effort (override: --model / --effort)
SNAP_DIRS = ("flight_sw", "site_sw", "sim", "tools", "config")
PROGRAM_DIRS = ("site_sw", "flight_sw", "local")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")
MAX_SOURCE_BYTES = 24_576
SQL_ROW_CAP = 40
HOME_PAD = {"lat": 30.40, "elev": 17.0}       # earth_tanegashima (ASSUMED elevation; lat from the catalog)
STAND_REFUSAL = ("--allow-stand: refused. The paid qualification stands ($750 site / $2,000 flight) are NOT "
                 "implemented in flight-engineer, on purpose: it never calls the match server. Take the proposal "
                 "package to a teammate; a stand run goes through the team-controller behind the human gate.")


def fe_root() -> Path:
    return Path(os.environ.get("FE_ROOT") or Path(__file__).resolve().parent).resolve()


def src_team() -> Path:
    return Path(os.environ.get("FE_SRC_TEAM", "/src/team-sample"))


def src_local() -> Path:
    return Path(os.environ.get("FE_SRC_LOCAL", "/src/local"))


def mc_url() -> str:
    return os.environ.get("FE_MC_URL", "http://mission-control:8200").rstrip("/")


class ConfinementError(Exception):
    pass


# ---------------------------------------------------------------------------------------------- network guard
_NET_ALLOWED: set[str] = set()
_NET_LOG: list[dict] = []
_GUARD_ON = False


def install_network_guard() -> None:
    """This Python process may open sockets ONLY to mission-control (read-only SQL) and loopback. Anything else
    raises. (The Agent SDK's bundled CLI is a separate process that talks to the Anthropic API only.)"""
    global _GUARD_ON
    if _GUARD_ON:
        return
    host = re.sub(r"^https?://", "", mc_url()).split("/")[0].split(":")[0]
    _NET_ALLOWED.update({"127.0.0.1", "::1", "localhost", host})
    with contextlib.suppress(OSError):
        _NET_ALLOWED.update(i[4][0] for i in socket.getaddrinfo(host, None))

    def hook(event, args):
        if event != "socket.connect":
            return
        addr = args[1]
        if not isinstance(addr, tuple):      # AF_UNIX: local only
            return
        ok = str(addr[0]) in _NET_ALLOWED
        _NET_LOG.append({"t": round(time.time(), 2), "peer": f"{addr[0]}:{addr[1]}", "allowed": ok})
        if not ok:
            raise PermissionError(f"flight-engineer network guard: connection to {addr[0]} refused")

    sys.addaudithook(hook)
    _GUARD_ON = True


def allow_host(url: str) -> None:
    """Add one more compose-network peer (agent-ops, for `preflight --post`) to the socket guard's allowlist."""
    host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
    _NET_ALLOWED.add(host)
    with contextlib.suppress(OSError):
        _NET_ALLOWED.update(i[4][0] for i in socket.getaddrinfo(host, None))


# ---------------------------------------------------------------------------------------------- workspace
class Workspace:
    """workspace/<run-id>/{baseline,candidates,reports,proposals}. Every write goes through path()."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.run_id = self.root.name

    @classmethod
    def create(cls, run_id: str | None = None) -> "Workspace":
        run_id = run_id or time.strftime("%Y%m%dT%H%M%S") + "-" + os.urandom(2).hex()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", run_id) or run_id.startswith("."):
            raise ConfinementError(f"bad run id {run_id!r}")
        ws = cls(fe_root() / "workspace" / run_id)
        for d in ("baseline", "candidates", "reports", "proposals"):
            (ws.root / d).mkdir(parents=True, exist_ok=True)
        manifest = {}
        for d in SNAP_DIRS:
            src = src_team() / d
            if src.is_dir():
                shutil.copytree(src, ws.root / "baseline" / d, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        loc = ws.root / "baseline" / "local"
        loc.mkdir(exist_ok=True)
        if src_local().is_dir():
            for f in sorted(src_local().glob("site_*_v5.py")):
                shutil.copyfile(f, loc / f.name)
        for f in sorted((ws.root / "baseline").rglob("*")):
            if f.is_file():
                manifest[str(f.relative_to(ws.root / "baseline"))] = hashlib.sha256(f.read_bytes()).hexdigest()[:16]
        ws.write("baseline/MANIFEST.json", json.dumps(
            {"run_id": run_id, "snapshot_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "sources": [str(src_team()), str(src_local())], "files": manifest}, indent=1))
        return ws

    def path(self, rel: str | Path) -> Path:
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise ConfinementError(f"path {rel!s} escapes the workspace")
        return p

    def write(self, rel: str | Path, text: str) -> Path:
        p = self.path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def programs(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for d in PROGRAM_DIRS:
            for f in sorted((self.root / "baseline" / d).glob("*.py")):
                out.setdefault(f.stem, {"name": f.stem, "origin": f"baseline/{d}", "path": f})
        for f in sorted((self.root / "candidates").glob("*.py")):
            out.setdefault(f.stem, {"name": f.stem, "origin": "candidates", "path": f})
        for p in out.values():
            src = p["path"].read_text()
            p["kind"], p["bytes"] = detect_kind(p["name"], src), len(src.encode())
        return out

    def resolve(self, name: str) -> dict:
        """A program by name ('site_fdir_v4', 'site_sw/site_fdir_v4.py'), or a .py file under the flight-engineer
        directory (it is copied into candidates/ first)."""
        stem = Path(name).name.removesuffix(".py")
        progs = self.programs()
        if stem in progs and ("/" not in name or not Path(name).is_file()):
            return progs[stem]
        f = Path(name).resolve()
        if f.is_file() and fe_root() in f.parents:
            self.write_candidate(stem, f.read_text())
            return self.programs()[stem]
        if stem in progs:
            return progs[stem]
        raise KeyError(f"unknown program {name!r}; known: {', '.join(sorted(progs))}")

    def write_candidate(self, name: str, source: str) -> Path:
        if not NAME_RE.fullmatch(name or ""):
            raise ConfinementError(f"candidate name must match {NAME_RE.pattern} (got {name!r})")
        if any((self.root / "baseline" / d / f"{name}.py").exists() for d in PROGRAM_DIRS):
            raise ConfinementError(f"{name!r} is a baseline program; pick a new name (e.g. bump the version)")
        if len(source.encode()) > 4 * MAX_SOURCE_BYTES:
            raise ConfinementError("source too large")
        return self.write(f"candidates/{name}.py", source)


def detect_kind(name: str, src: str) -> str:
    if "def step_site(" in src:
        return "site"
    for k in ("booster", "docking", "descent", "reentry"):
        if k in name:
            return k
    return "ascent"


# ---------------------------------------------------------------------------------------------- lint
_BANNED = {
    ast.Is: "'is' (use == None)", ast.IsNot: "'is not' (use != None)", ast.Lambda: "lambda", ast.ClassDef: "class",
    ast.Try: "try/except/finally", ast.With: "with", ast.Global: "global", ast.Nonlocal: "nonlocal",
    ast.Delete: "del", ast.Assert: "assert", ast.Yield: "yield", ast.YieldFrom: "yield from",
    ast.ImportFrom: "from ... import", ast.AsyncFunctionDef: "async def", ast.Await: "await",
    ast.AsyncFor: "async for", ast.AsyncWith: "async with", ast.Raise: "raise", ast.ListComp: "list comprehension",
    ast.DictComp: "dict comprehension", ast.SetComp: "set comprehension", ast.GeneratorExp: "generator expression",
    ast.JoinedStr: "f-string", ast.Set: "set literal", ast.Starred: "star-args", ast.NamedExpr: "walrus :=",
    ast.Slice: "slice", ast.AnnAssign: "annotated assignment", ast.Match: "match",
    ast.BitAnd: "&", ast.BitOr: "|", ast.BitXor: "^", ast.LShift: "<<", ast.RShift: ">>", ast.Invert: "~",
    ast.MatMult: "@",
}
if hasattr(ast, "TryStar"):
    _BANNED[ast.TryStar] = "try/except*"
_AUG_OK = (ast.Add, ast.Sub, ast.Mult, ast.Div)
_IO_NAMES = {"print", "open", "input", "eval", "exec", "compile", "getattr", "setattr", "globals", "locals",
             "vars", "dir", "type", "isinstance", "__import__", "str", "repr", "list", "dict", "tuple", "set",
             "sorted", "enumerate", "zip", "map", "filter", "any", "all"}


def vm_check(src: str, entry: str) -> list[str]:
    """flight-engineer's own check, on top of tools/lint_vm.py: no docstring or bare string statement anywhere
    (a leading docstring is what made the real upload of thermal-fix-v2-1 fail with 'line 1: unterminated string
    literal'), no triple-quoted or prefixed strings, and none of the constructs the VM bans (FLIGHT_VM_SPEC s1,
    live SKILL.md s6.1)."""
    errs: list[str] = []
    size = len(src.encode())
    if size > MAX_SOURCE_BYTES:
        errs.append(f"source is {size} B > {MAX_SOURCE_BYTES} B")
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return errs + [f"line {exc.lineno}: syntax error: {exc.msg}"]
    if tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant) \
            and isinstance(tree.body[0].value.value, str):
        errs.append("line 1: leading docstring is rejected by the VM (compile error); use # comments")
    with contextlib.suppress(tokenize.TokenError, IndentationError):
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.STRING:
                m = re.match(r"([A-Za-z]*)('''|\"\"\"|'|\")", tok.string)
                if m and len(m.group(2)) == 3:
                    errs.append(f"line {tok.start[0]}: triple-quoted string (the VM lexer has no such token)")
                if m and m.group(1):
                    errs.append(f"line {tok.start[0]}: string prefix {m.group(1)!r} not supported")
    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        for bad, label in _BANNED.items():
            if isinstance(node, bad):
                errs.append(f"line {line}: {label} is not supported by the VM")
        if isinstance(node, ast.Compare):
            for op in node.ops:
                if isinstance(op, (ast.Is, ast.IsNot)):
                    errs.append(f"line {line}: {_BANNED[type(op)]} is not supported by the VM")
        elif isinstance(node, (ast.BinOp, ast.UnaryOp)) and type(node.op) in _BANNED:
            errs.append(f"line {line}: operator {_BANNED[type(node.op)]} is not supported by the VM")
        elif isinstance(node, ast.AugAssign) and not isinstance(node.op, _AUG_OK):
            errs.append(f"line {line}: augmented operator {type(node.op).__name__} (only += -= *= /= exist)")
        elif isinstance(node, ast.Import) and any(a.name != "math" or a.asname for a in node.names):
            errs.append(f"line {line}: only 'import math' is permitted")
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and node is not tree.body[0]:
            errs.append(f"line {line}: bare constant / docstring statement")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _IO_NAMES:
            errs.append(f"line {line}: {node.func.id}() is not a VM builtin (no I/O or reflection)")
        elif isinstance(node, ast.Call) and node.keywords:
            errs.append(f"line {line}: keyword arguments are not supported")
        elif isinstance(node, ast.FunctionDef) and (node.decorator_list or node.returns or node not in tree.body):
            errs.append(f"line {line}: decorators, annotations and nested defs are not supported")
        elif isinstance(node, ast.Name) and node.id.startswith("__"):
            errs.append(f"line {line}: dunder name {node.id}")
    if not any(isinstance(n, ast.FunctionDef) and n.name == entry and len(n.args.args) == 2 for n in tree.body):
        errs.append(f"missing entry point def {entry}(telem, mem)")
    seen: set[str] = set()
    return [e for e in errs if not (e in seen or seen.add(e))]


# ---------------------------------------------------------------------------------------------- live telemetry keys
_NOT_KEYS = {"telem", "dict", "str", "s", "step", "mem", "step_site"}


def live_keys(kind: str = "flight") -> set[str]:
    """Telemetry keys the LIVE manual (docs/LIVE_SKILL.md s6.2 flight / s6.3 site) says the computer supplies.
    The manual gives one flight list for all phases. A key that is not here raises KeyError on the server."""
    text = (fe_root() / "docs" / "LIVE_SKILL.md").read_text()
    start = "### 6.3" if kind == "site" else "### 6.2"
    i = text.index(start)
    j = text.index("- **Return", i)
    return set(re.findall(r"`([a-z][a-z0-9_]*)`", text[i:j])) - _NOT_KEYS


def telem_keys_read(src: str) -> list[dict]:
    """Static scan: every constant key read as telem["k"] or telem.get("k", ...)."""
    out = []
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == "telem" \
                and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
            out.append({"key": node.slice.value, "line": node.lineno, "how": "telem[...]"})
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" \
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "telem" and node.args \
                and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            out.append({"key": node.args[0].value, "line": node.lineno, "how": "telem.get(...)"})
    return sorted(out, key=lambda x: (x["line"], x["key"]))


def missing_live_keys(src: str, kind: str) -> list[dict]:
    try:
        keys, reads = live_keys("site" if kind == "site" else "flight"), telem_keys_read(src)
    except (SyntaxError, ValueError, OSError):
        return []
    ok = lambda k: k in keys or (kind == "site" and k.startswith(("inv_", "dep_")))   # noqa: E731
    return [r for r in reads if not ok(r["key"])]


def restrict(prog, keys: set[str]):
    """Make the twin honest: the program sees ONLY live keys, so a missing key raises KeyError as on the server."""
    orig = prog.run
    prog.run = lambda telem: orig({k: v for k, v in telem.items() if k in keys})
    return prog


class Twins:
    """The snapshot's own copies of the teammates' twins and linter (imported from <workspace>/baseline)."""

    def __init__(self, ws: Workspace):
        base = str(ws.root / "baseline")
        for m in [k for k in sys.modules if k.split(".")[0] in ("sim", "tools")]:
            del sys.modules[m]
        sys.path[:] = [p for p in sys.path if not p.endswith("/baseline")]
        sys.path.insert(0, base)
        import sim.flight_twin as flight
        import sim.site_twin as site
        import sim.vm_exec as vm
        import tools.lint_vm as lint
        self.flight, self.site, self.vm, self.lint = flight, site, vm, lint


def lint(tw: Twins, src: str, kind: str) -> dict:
    entry = "step_site" if kind == "site" else "step"
    repo = tw.lint.lint_source(src, entry)
    own = vm_check(src, entry)
    missing = missing_live_keys(src, kind)
    return {"ok": not repo and not own and not missing, "repo_lint_vm": repo, "flight_engineer_vm_check": own,
            "telemetry_keys_missing_live": missing, "source_bytes": len(src.encode())}


# ---------------------------------------------------------------------------------------------- test battery
def _m(value, better: str, tol: float = 0.0) -> dict:
    return {"value": value, "better": better, "tol": tol}


LIFTER_RIG = dict(solar_kw=12.0, battery_cap_kwh=200.0, base_draw_kw=4.7, full_duty_draw_kw=0.0, heat_frac=0.85,
                  rad_cap_kw=15.0)   # live SKILL 4.3: Mk-I spent stage rejects 15 kW against 4 kW base bus heat


def _site_row(name: str, res: dict) -> dict:
    tr = res.get("trace") or []
    return {"scenario": name, "pass": res["outcome"] == "survived", "outcome": res["outcome"],
            "min_health": res["min_health"], "max_bus_temp_k": max([r["t_bus"] for r in tr], default=None),
            "ticks_above_335k": int(res["overheat_ticks"]), "final_battery_pct": res["final_battery_pct"],
            "max_ops_tick": res["max_ops_tick"], "faults": res["faults"][:4], "fault_count": len(res["faults"])}


def test_site(tw: Twins, name: str, src: str, seeds: int = 1, ticks: int = 72, spent_stage: bool | None = None) -> dict:
    site = tw.site
    load = lambda: tw.vm.Program(src, "step_site", "site")   # noqa: E731
    rows = []
    for sc in list(site.SCENARIOS) + list(site.EXTRA_SCENARIOS):
        worst = None
        for seed in range(42, 42 + max(1, seeds)):
            row = _site_row(sc, site.run(load(), sc, ticks, seed=seed, trace=True))
            if worst is None or (row["pass"], row["min_health"]) < (worst["pass"], worst["min_health"]):
                worst = row
        rows.append(worst)
    if spent_stage is None:
        spent_stage = name.startswith("lifter")
    if spent_stage:
        # flight-engineer's own scenario (ASSUMED, not a stand scenario): the twin's cryo_boiloff tank leak on a
        # Starter Lifter Mk-I sized bus (15 kW radiator, 4 kW base heat, no compute, nominal 6 kW solar heat).
        old_rig, old_scn = dict(site.RIG), site._scenario
        try:
            site.RIG.update(LIFTER_RIG)
            site._scenario = lambda n, t, rng: [dict(e, solar_heat_kw=6.0) for e in old_scn("cryo_boiloff", t, rng)]
            rows.append(_site_row("spent_stage_boiloff", site.run(load(), "cryo_boiloff", ticks, trace=True)))
        finally:
            site.RIG.clear()
            site.RIG.update(old_rig)
            site._scenario = old_scn
    contract = site.check_contract(load) if hasattr(site, "check_contract") else []
    metrics = {"contract_violations": _m(len(contract), "lower")}
    for r in rows:
        s = r["scenario"]
        metrics[f"{s}.pass"] = _m(int(r["pass"]), "higher")
        metrics[f"{s}.min_health"] = _m(r["min_health"], "higher", 1e-4)
        metrics[f"{s}.ticks_above_335k"] = _m(r["ticks_above_335k"], "lower")
        # peak temperature only matters once it is in the derate band (> 335 K)
        metrics[f"{s}.max_bus_temp_over_335k"] = _m(round(max(0.0, (r["max_bus_temp_k"] or 0) - 335.0), 1), "lower", 0.5)
        metrics[f"{s}.fault_count"] = _m(r["fault_count"], "lower")
    return {"scenarios": rows, "contract": contract or "ok", "metrics": metrics,
            "pass": all(r["pass"] for r in rows) and not contract,
            "summary": {r["scenario"]: ("PASS" if r["pass"] else "FAIL") for r in rows}}


def test_ascent(tw: Twins, ws: Workspace, name: str, src: str, kind: str, payload_t: float, azimuth: float,
                seeds: int, lat: float, elev: float, shear: float = 0.0, restricted: bool = True,
                with_booster: str | None = None) -> dict:
    fl = tw.flight
    keys = live_keys("flight") if restricted else None
    P = lambda s_: restrict(tw.vm.Program(s_, "step", "flight"), keys) if restricted else tw.vm.Program(s_, "step", "flight")  # noqa: E731
    if with_booster and kind == "ascent":
        asc_only, kind, src = src, "ascent+booster", with_booster
    asc_src = src if kind == "ascent" else (asc_only if kind == "ascent+booster" else
                                            (ws.root / "baseline/flight_sw/ascent_v1.py").read_text())
    both = kind == "ascent+booster"
    kind = "booster" if both else kind
    runs = []
    t0 = time.time()
    for seed in range(1, max(1, seeds) + 1):
        boost = P(src) if kind == "booster" else None
        r = fl.simulate_ascent(P(asc_src), lat_deg=lat, azimuth_deg=azimuth,
                               elevation_m=elev, payload_t=payload_t, live_wind_shear_ms=shear,
                               disp=fl.Dispersion.from_seed(seed), booster_program=boost)
        row = {"seed": seed, "outcome": r.outcome, "diag": r.diagnostic,
               "apo_km": None if r.apoapsis_m in (None, float("inf")) else round(r.apoapsis_m / 1000, 1),
               "peri_km": None if r.periapsis_m is None else round(r.periapsis_m / 1000, 1),
               "peak_q_pa": round(r.peak_q_pa), "peak_g": round(r.peak_g, 2),
               "upper_fuel_left_t": round(r.propellant_remaining_t, 3), "max_ops_step": r.max_ops_step}
        if kind == "booster":
            row["booster"] = r.booster.outcome if r.booster else "not_run"
            row["booster_diag"] = r.booster.diagnostic if r.booster else ""
            row["booster_fuel_left_t"] = round(r.booster.propellant_remaining_t, 3) if r.booster else None
        runs.append(row)
    ok = [r for r in runs if r["outcome"] == "orbit_achieved"]
    rep = {"site": {"lat_deg": lat, "azimuth_deg": azimuth, "elevation_m": elev}, "payload_t": payload_t,
           "wind_shear_ms": shear, "seeds": len(runs),
           "telemetry": f"restricted to the {len(keys)} live keys" if restricted else "UNRESTRICTED (old twin)", "orbit_ok": len(ok), "orbit_rate": len(ok) / len(runs),
           "propellant_margin_t": {"min": min((r["upper_fuel_left_t"] for r in ok), default=None),
                                   "median": sorted(r["upper_fuel_left_t"] for r in ok)[len(ok) // 2] if ok else None},
           "peak_q_pa_max": max(r["peak_q_pa"] for r in runs), "peak_g_max": max(r["peak_g"] for r in runs),
           "max_ops_step": max(r["max_ops_step"] for r in runs), "wall_s": round(time.time() - t0, 1),
           "failures": [r for r in runs if r["outcome"] != "orbit_achieved"][:5], "runs": runs}
    metrics = {}
    if both:
        landed = [r for r in ok if r.get("booster") == "landed"]
        rep.update(booster_landed=len(landed), booster_rate=len(landed) / len(ok) if ok else 0.0,
                   **{"pass": rep["orbit_rate"] == 1.0})
    elif kind == "ascent":
        metrics["orbit_rate"] = _m(rep["orbit_rate"], "higher")
        metrics["propellant_margin_min_t"] = _m(rep["propellant_margin_t"]["min"] or 0.0, "higher", 0.01)
        rep["pass"] = rep["orbit_rate"] == 1.0
    else:
        landed = [r for r in ok if r.get("booster") == "landed"]
        rep["booster_landed"] = len(landed)
        rep["booster_rate"] = len(landed) / len(ok) if ok else 0.0
        rep["booster_fuel_left_min_t"] = min((r["booster_fuel_left_t"] for r in landed), default=None)
        rep["ascent_program"] = "ascent_v1 (baseline)"
        metrics["booster_rate"] = _m(rep["booster_rate"], "higher")
        metrics["booster_fuel_left_min_t"] = _m(rep["booster_fuel_left_min_t"] or 0.0, "higher", 0.01)
        rep["pass"] = bool(ok) and rep["booster_rate"] == 1.0
    rep["metrics"] = metrics
    return rep


def run_battery(ws: Workspace, program: str, kind: str | None = None, payload_t: float = 0.0, azimuth: float = 46.0,
                seeds: int | None = None, lat: float | None = None, elev: float | None = None,
                spent_stage: bool | None = None, save: bool = True) -> dict:
    p = ws.resolve(program)
    src = p["path"].read_text()
    kind = kind or p["kind"]
    tw = Twins(ws)
    rep = {"program": p["name"], "origin": p["origin"], "kind": kind, "run_id": ws.run_id,
           "sha256": hashlib.sha256(src.encode()).hexdigest()[:16], "lint": lint(tw, src, kind),
           "twin": "baseline snapshot of team-sample/sim (local surrogate; ASSUMED parts are listed in its docstrings)"}
    metrics = {"lint_ok": _m(int(rep["lint"]["ok"]), "higher")}
    if rep["lint"]["repo_lint_vm"]:
        rep.update(twin_skipped="tools/lint_vm.py rejects the source, so the twin cannot load it")
        rep["pass"] = False
    elif kind == "site":
        rep.update(test_site(tw, p["name"], src, seeds or 1, spent_stage=spent_stage))
    elif kind in ("ascent", "booster"):
        rep.update(test_ascent(tw, ws, p["name"], src, kind, payload_t, azimuth, seeds or 20,
                               HOME_PAD["lat"] if lat is None else lat, HOME_PAD["elev"] if elev is None else elev))
    else:
        rep.update(twin_skipped=f"no local battery wired for kind {kind!r}: lint only")
        rep["pass"] = rep["lint"]["ok"]
    metrics.update(rep.get("metrics") or {})
    rep["metrics"] = metrics
    rep["twin_pass"] = bool(rep.get("pass")) if "twin_skipped" not in rep else None
    rep["pass"] = bool(rep.get("pass")) and rep["lint"]["ok"]
    if save:
        ws.write(f"reports/test_{p['name']}.json", json.dumps(rep, indent=1))
    return rep


def matrix(ws: Workspace, ascent: str, booster: str | None, restricted: bool, seeds: int = 50) -> dict:
    """Ascent (+ booster) dispersion matrix: 2 targets x 4 payloads x 3 shears x seeds."""
    tw = Twins(ws)
    asrc = ws.resolve(ascent)["path"].read_text()
    bsrc = ws.resolve(booster)["path"].read_text() if booster else None
    az_return = round(math.degrees(math.asin(math.cos(math.radians(51.64)) / math.cos(math.radians(HOME_PAD["lat"])))), 2)
    rows, t0 = [], time.time()
    for target, az in (("leo_return", az_return), ("leo_freeflyer", 90.0)):
        for payload in (0.0, 9.05, 12.6, 13.5):
            for shear in (0.0, 15.0, 30.0):
                r = test_ascent(tw, ws, ascent, asrc, "ascent", payload, az, seeds, HOME_PAD["lat"], HOME_PAD["elev"],
                                shear=shear, restricted=restricted, with_booster=bsrc)
                rows.append({"target": target, "azimuth": az, "payload_t": payload, "shear_ms": shear,
                             "orbit": f"{r['orbit_ok']}/{r['seeds']}", "orbit_ok": r["orbit_ok"], "runs": r["seeds"],
                             "margin_min_t": r["propellant_margin_t"]["min"], "margin_median_t": r["propellant_margin_t"]["median"],
                             "booster_landed": r.get("booster_landed"),
                             "first_failure": (r["failures"][0]["outcome"] + ": " + str(r["failures"][0]["diag"])[:90]) if r["failures"] else None})
    tot = sum(r["runs"] for r in rows)
    ok = sum(r["orbit_ok"] for r in rows)
    out = {"ascent": ascent, "booster": booster, "telemetry": "restricted to live keys" if restricted else "UNRESTRICTED (old twin)",
           "runs": tot, "orbit_ok": ok, "booster_landed": sum(r["booster_landed"] or 0 for r in rows) if booster else None,
           "margin_min_t": min((r["margin_min_t"] for r in rows if r["margin_min_t"] is not None), default=None),
           "wall_s": round(time.time() - t0, 1), "rows": rows}
    ws.write(f"reports/matrix_{ascent}_{'restricted' if restricted else 'unrestricted'}.json", json.dumps(out, indent=1))
    return out


def compare_reports(base: dict, cand: dict) -> dict:
    """verdict 'better' = the candidate is no worse on every metric and better on at least one."""
    worse, better, only = [], [], []
    bm, cm = base.get("metrics") or {}, cand.get("metrics") or {}
    for k in sorted(set(bm) | set(cm)):
        if k not in bm or k not in cm:
            only.append(k)
            continue
        b, c, tol = bm[k]["value"], cm[k]["value"], bm[k].get("tol", 0.0)
        d = (c - b) if bm[k]["better"] == "higher" else (b - c)
        if d > tol:
            better.append({"metric": k, "baseline": b, "candidate": c})
        elif d < -tol:
            worse.append({"metric": k, "baseline": b, "candidate": c})
    if only:    # a metric measured on one side only means one of them could not run: never a win
        worse += [{"metric": k, "baseline": bm.get(k, {}).get("value"), "candidate": cm.get(k, {}).get("value"),
                   "note": "measured on one side only"} for k in only if k not in cm]
    verdict = "worse" if worse else ("better" if better else "equal")
    return {"baseline": base.get("program"), "candidate": cand.get("program"), "verdict": verdict,
            "no_worse_on_every_metric": not worse, "better_on_at_least_one": bool(better),
            "metrics_compared": len(set(bm) & set(cm)), "better": better, "worse": worse}


def run_compare(ws: Workspace, baseline: str, candidate: str, **kw) -> tuple[dict, dict, dict]:
    b = run_battery(ws, baseline, **kw)
    kw = dict(kw, kind=kw.get("kind") or b["kind"])
    if b["kind"] == "site" and kw.get("spent_stage") is None:
        kw["spent_stage"] = any(s["scenario"] == "spent_stage_boiloff" for s in b.get("scenarios", []))
    c = run_battery(ws, candidate, **kw)
    cmp_ = compare_reports(b, c)
    ws.write(f"reports/compare_{b['program']}__{c['program']}.json", json.dumps(cmp_, indent=1))
    return b, c, cmp_


# ---------------------------------------------------------------------------------------------- proposal
def propose(ws: Workspace, baseline: str, candidate: str, rationale: str, assembly_ids: list[str] | None = None,
            **kw) -> dict:
    """Write proposals/<candidate>/ or refuse. Never sends anything anywhere."""
    cp = ws.resolve(candidate)
    if cp["origin"] != "candidates":
        return {"accepted": False, "refused": "the candidate must be a program written with write_candidate"}
    b, c, cmp_ = run_compare(ws, baseline, candidate, **kw)
    if not c["lint"]["ok"]:
        return {"accepted": False, "refused": "candidate fails lint", "lint": c["lint"]}
    if cmp_["worse"]:
        return {"accepted": False, "refused": "candidate is worse than the baseline", "worse": cmp_["worse"]}
    if not cmp_["better"]:
        return {"accepted": False, "refused": "no measured improvement: the twin scores the candidate equal to the "
                "baseline on every metric (report 'no improvement found' instead)"}
    bp = ws.resolve(baseline)
    bsrc, csrc = bp["path"].read_text(), cp["path"].read_text()
    name, kind = cp["name"], c["kind"]
    out = f"proposals/{name}"
    diff = "".join(difflib.unified_diff(bsrc.splitlines(True), csrc.splitlines(True),
                                        f"baseline/{bp['name']}.py", f"candidate/{name}.py"))
    targets = [a for a in (assembly_ids or []) if re.fullmatch(r"[A-Za-z0-9_-]{3,64}", a)] or ["FILL_IN_ASSEMBLY_ID"]
    if kind == "site":
        actions = [{"kind": "upload_site_autonomy", "name": name, "source": csrc}] + [
            {"kind": "bind_site_autonomy", "assembly_id": a, "program_id": name} for a in targets]
    else:
        phase = {"ascent": "ascent", "booster": "booster_landing", "descent": "powered_descent",
                 "reentry": "atmospheric_reentry", "docking": "orbital_docking"}.get(kind, "ascent")
        actions = [{"kind": "upload_flight_software", "name": name, "phase": phase, "source": csrc}] + [
            {"kind": "bind_flight_software", "assembly_id": a, "phase": phase, "program_id": name} for a in targets]
    plan = {"plan_id": f"fe-{name}-{ws.run_id}"[:60], "mission_id": "ops",
            "approval": {"required": True, "approved_by": None},
            "steps": [{"step_name": "upload_bind", "target_tick": None, "preconditions": [], "actions": actions,
                       "confirm": {"packet": "action_receipt", "ok": True}}],
            "spend_cap_usd": 0}
    ws.write(f"{out}/candidate.py", csrc)
    ws.write(f"{out}/baseline.py", bsrc)
    ws.write(f"{out}/diff.patch", diff)
    ws.write(f"{out}/baseline_report.json", json.dumps(b, indent=1))
    ws.write(f"{out}/candidate_report.json", json.dumps(c, indent=1))
    ws.write(f"{out}/comparison.json", json.dumps(cmp_, indent=1))
    ws.write(f"{out}/plan.json", json.dumps(plan, indent=1))
    ws.write(f"{out}/rationale.md", f"# Proposal: {name} replaces {bp['name']}\n\n{rationale.strip()}\n\n"
             f"## Measured on the local twin (not the paid stand)\n\n"
             + "".join(f"- better: `{x['metric']}` {x['baseline']} -> {x['candidate']}\n" for x in cmp_["better"])
             + f"- worse: none ({cmp_['metrics_compared']} metrics compared)\n\n## Human gate\n\n"
             "`plan.json` is NOT approved and was NOT sent anywhere. To use it a teammate must: review `diff.patch`, "
             "set `approval.approved_by` to their name, replace any `FILL_IN_ASSEMBLY_ID`, then POST it to the "
             "team-controller (`/v1/plans`) or drop it into `plans/inbox/`. Qualify on the paid stand first if the "
             "change matters: the twin is a surrogate.\n")
    return {"accepted": True, "proposal_dir": str(ws.path(out)), "verdict": cmp_["verdict"],
            "better": cmp_["better"], "files": sorted(f.name for f in ws.path(out).iterdir()),
            "plan_approved": False, "sent": False}


# ---------------------------------------------------------------------------------------------- docs + logs
SPEC_TOPICS = {
    "grammar": ("FLIGHT_VM_SPEC.md", "## 1.", "## 2."),
    "flight_contract": ("FLIGHT_VM_SPEC.md", "## 2.", "## 3."),
    "site_contract": ("FLIGHT_VM_SPEC.md", "## 3.", "## 4."),
    "live_vm_contract": ("LIVE_SKILL.md", "## 6.", "## 7."),
    "live_thermal_cryo": ("LIVE_SKILL.md", "### 4.3", "3. **Composable"),
    "live_flight_physics": ("LIVE_SKILL.md", "### 4.1", "### 4.2"),
    "site_twin_model": ("@baseline/sim/site_twin.py", '"""', "from __future__"),
    "logs_schema": ("MISSION_CONTROL_SCHEMA.md", "", None),
}


def read_spec(ws: Workspace, topic: str, limit: int = 9000) -> str:
    if topic not in SPEC_TOPICS:
        return f"unknown topic; topics: {', '.join(SPEC_TOPICS)}"
    fname, start, end = SPEC_TOPICS[topic]
    f = ws.root / fname[1:] if fname.startswith("@") else fe_root() / "docs" / fname
    if not f.is_file():
        return f"{fname} is not available"
    text = f.read_text()
    i = text.find(start) if start else 0
    if i < 0:
        return f"section {start!r} not found in {fname}"
    j = text.find(end, i + len(start)) if end else -1
    text = text[i: j if j > 0 else len(text)]
    return text if len(text) <= limit else text[:limit] + f"\n... [truncated at {limit} chars]"


_SELECT = re.compile(r"^\s*(select|with)\b", re.I)
_WRITE_WORDS = re.compile(r"\b(insert|update|delete|replace|upsert|drop|create|alter|attach|detach|pragma|vacuum|"
                          r"reindex|begin|commit|rollback|savepoint|release|load_extension)\b", re.I)


def check_select(sql: str) -> str | None:
    s = (sql or "").strip().rstrip(";").strip()
    if not s:
        return "empty query"
    if ";" in s:
        return "one statement only"
    if not _SELECT.match(s):
        return "only SELECT / WITH (read-only)"
    m = _WRITE_WORDS.search(re.sub(r"'(?:[^']|'')*'", "''", s))
    return f"keyword {m.group(1).upper()} not allowed (read-only)" if m else None


def query_logs(sql: str, limit: int = SQL_ROW_CAP) -> dict:
    err = check_select(sql)
    if err:
        return {"error": f"rejected: {err}"}
    limit = max(1, min(int(limit or SQL_ROW_CAP), SQL_ROW_CAP))
    req = urllib.request.Request(mc_url() + "/api/sql", method="POST", headers={"content-type": "application/json"},
                                 data=json.dumps({"sql": sql.strip().rstrip(";"), "params": [], "limit": limit}).encode())
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            body = json.loads(r.read())
    except Exception as exc:  # noqa: BLE001 - the caller sees why and can fix the query
        detail = exc.read().decode()[:300] if hasattr(exc, "read") else ""
        return {"error": f"mission-control: {str(exc)[:200]} {detail}"}
    rows = body.get("rows", body) if isinstance(body, dict) else body
    rows = rows[:limit] if isinstance(rows, list) else rows
    return {"rows": rows, "row_cap": limit}


# ---------------------------------------------------------------------------------------------- improve (Agent SDK)
BUILTIN_TOOLS = ["Agent", "Task", "Bash", "BashOutput", "KillShell", "Read", "Write", "Edit", "MultiEdit", "Glob",
                 "Grep", "LS", "NotebookEdit", "NotebookRead", "WebFetch", "WebSearch", "TodoWrite", "Skill",
                 "SlashCommand", "ExitPlanMode", "ListMcpResourcesTool", "ReadMcpResourceTool"]
SERVER = "flighteng"

SYSTEM = """You are the flight engineer of a Space Race team. You improve ONE onboard program (a Python-subset VM \
script: `step_site(telem, mem)` site autonomy or `step(telem, mem)` flight software) and prove the change on the \
team's local twins. You cannot upload anything: you only produce a proposal package that a teammate approves.

Rules:
- Your only tools are the flighteng tools. Work in few turns: call several tools in one turn when you can. You have \
about {max_turns} turns and ${max_usd:.2f}; keep 3 turns in reserve for compare + propose.
- Evidence first: read the target, the relevant spec topics and (if useful) the flight logs; run the baseline tests \
before changing anything, so you know which metrics the twin can actually measure.
- Write the full candidate source with write_candidate under a NEW name (bump the version). VM rules: no docstrings \
or triple-quoted strings (use # comments), no is / lambda / class / try / with / global / del / assert / \
comprehensions / f-strings / keyword arguments / method calls other than d.get(k, default); `== None` checks on \
every telemetry read; never raise (a VmError latches actuators at full draw).
- Keep changes minimal and safe. Never make any scenario worse. The twin is a surrogate: do not tune to its quirks, \
and say in the rationale which parts of your change the twin cannot measure.
- End with exactly one of: propose(candidate, rationale) once compare says the candidate is better; or, if nothing \
measurably better exists, a final plain-text message starting with `NO IMPROVEMENT FOUND:` and the reason.
"""


def _tool_result(payload, limit: int = 14000, is_error: bool = False) -> dict:
    s = payload if isinstance(payload, str) else json.dumps(payload, default=str, separators=(",", ":"))
    if len(s) > limit:
        s = s[:limit] + f"... [truncated, {len(s)} chars]"
    out = {"content": [{"type": "text", "text": s}]}
    if is_error:
        out["is_error"] = True
    return out


def _brief(rep: dict) -> dict:
    out = {k: v for k, v in rep.items() if k not in ("runs", "metrics", "twin")}
    if "failures" in out:
        out["failures"] = out["failures"][:3]
    return out


class Toolkit:
    def __init__(self, ws: Workspace, target: str, test_kw: dict):
        self.ws, self.target, self.test_kw = ws, target, test_kw
        self.trace: list[dict] = []
        self.proposal: dict | None = None
        self.sql_calls = 0

    def specs(self):
        S = lambda props, req: {"type": "object", "properties": props, "required": req}   # noqa: E731
        s, n = {"type": "string"}, {"type": "number"}
        tk = {"payload_t": n, "azimuth": n, "seeds": {"type": "integer"}}
        return [
            ("list_programs", "List baseline programs (the snapshot of the team's current files) and your candidates.",
             S({}, []), self.list_programs),
            ("read_program", "Read the source of one program by name.", S({"name": s}, ["name"]), self.read_program),
            ("read_spec", "Read one spec topic: " + ", ".join(SPEC_TOPICS) + ".", S({"topic": s}, ["topic"]),
             self.read_spec),
            ("query_logs", f"Read-only SELECT against the mission-control SQLite log store (max {SQL_ROW_CAP} rows). "
             "Discover tables with: select name from sqlite_master where type='table'. Topic logs_schema of read_spec "
             "describes them.", S({"sql": s, "limit": {"type": "integer"}}, ["sql"]), self.query_logs),
            ("write_candidate", "Write the FULL source of a candidate program under a new name; returns its lint result.",
             S({"name": s, "source": s}, ["name", "source"]), self.write_candidate),
            ("run_tests", "Lint + local twin battery for one program (site: 7 hazard scenarios + coolant_leak, plus "
             "spent_stage_boiloff for lifter programs; ascent/booster: dispersion sweep). Returns the JSON report.",
             S({"program": s, **tk}, ["program"]), self.run_tests),
            ("compare", "Run baseline and candidate through the same battery; says if the candidate is no worse on "
             "every metric and better on at least one.", S({"baseline": s, "candidate": s, **tk}, ["baseline", "candidate"]),
             self.compare),
            ("propose", "Write the proposal package (diff, both reports, rationale, plan JSON awaiting human approval) "
             "for a candidate against the run's target. Refuses a candidate that fails lint, is worse on any metric, "
             "or is not measurably better.", S({"candidate": s, "rationale": s,
                                               "assembly_ids": {"type": "array", "items": s}}, ["candidate", "rationale"]),
             self.propose),
        ]

    def tool_names(self) -> list[str]:
        return [f"mcp__{SERVER}__{n}" for n, *_ in self.specs()]

    def _kw(self, a: dict) -> dict:
        kw = dict(self.test_kw)
        for k in ("payload_t", "azimuth", "seeds"):
            if a.get(k) is not None:
                kw[k] = min(int(a[k]), 12) if k == "seeds" else float(a[k])
        return kw

    async def list_programs(self, a):
        return [{k: v for k, v in p.items() if k != "path"} for p in self.ws.programs().values()]

    async def read_program(self, a):
        return self.ws.resolve(str(a.get("name") or ""))["path"].read_text()

    async def read_spec(self, a):
        return read_spec(self.ws, str(a.get("topic") or ""))

    async def query_logs(self, a):
        self.sql_calls += 1
        if self.sql_calls > 12:
            return {"error": "query_logs call limit (12) reached"}
        return await asyncio.to_thread(query_logs, str(a.get("sql") or ""), a.get("limit") or SQL_ROW_CAP)

    async def write_candidate(self, a):
        name, src = str(a.get("name") or ""), str(a.get("source") or "")
        self.ws.write_candidate(name, src)
        kind = detect_kind(name, src)
        return {"written": f"candidates/{name}.py", "kind": kind, "lint": lint(Twins(self.ws), src, kind)}

    async def run_tests(self, a):
        return _brief(await asyncio.to_thread(run_battery, self.ws, str(a.get("program") or ""), **self._kw(a)))

    async def compare(self, a):
        b, c, cmp_ = await asyncio.to_thread(run_compare, self.ws, str(a.get("baseline") or ""),
                                             str(a.get("candidate") or ""), **self._kw(a))
        return {"comparison": cmp_, "candidate_lint": c["lint"], "candidate_summary": c.get("summary"),
                "baseline_summary": b.get("summary")}

    async def propose(self, a):
        res = await asyncio.to_thread(propose, self.ws, self.target, str(a.get("candidate") or ""),
                                      str(a.get("rationale") or ""), a.get("assembly_ids"), **self.test_kw)
        if res.get("accepted"):
            self.proposal = res
        return res

    def _traced(self, name, fn):
        async def handler(args):
            t0 = time.time()
            rec = {"n": len(self.trace) + 1, "tool": name, "ok": True,
                   "input": json.dumps({k: (v if len(str(v)) < 200 else f"<{len(str(v))} chars>")
                                        for k, v in (args or {}).items()}, default=str)}
            self.trace.append(rec)
            try:
                payload = await fn(args or {})
                bad = isinstance(payload, dict) and ("error" in payload or "refused" in payload)
                out = _tool_result(payload, is_error=bad)
            except Exception as exc:  # noqa: BLE001 - the agent sees the error and can correct itself
                rec["ok"] = False
                out = _tool_result(f"{type(exc).__name__}: {str(exc)[:500]}", is_error=True)
            rec["ms"] = round((time.time() - t0) * 1000)
            rec["result"] = out["content"][0]["text"][:300]
            return out
        return handler

    def server(self):
        from claude_agent_sdk import create_sdk_mcp_server, tool
        return create_sdk_mcp_server(SERVER, version="1.0.0",
                                     tools=[tool(n, d, s)(self._traced(n, fn)) for n, d, s, fn in self.specs()])


def build_options(tk: Toolkit, max_usd: float, max_turns: int, home: Path, model: str = MODEL,
                  effort: str | None = None):
    from claude_agent_sdk import ClaudeAgentOptions, HookMatcher
    prefix = f"mcp__{SERVER}__"

    async def pre_tool(inp, _id, _ctx):
        name = str((inp or {}).get("tool_name") or "")
        if name.startswith(prefix):
            return {}
        tk.trace.append({"n": len(tk.trace) + 1, "tool": name, "ok": False, "ms": 0, "input": "",
                         "result": "denied: only flighteng tools are allowed"})
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": "only flighteng tools are allowed"}}

    async def post_tool(inp, _id, _ctx):
        if (inp or {}).get("tool_name") == prefix + "propose" and tk.proposal is not None:
            return {"continue_": False, "stopReason": "proposal written"}
        return {}

    (home / ".claude").mkdir(parents=True, exist_ok=True)
    (home / "cwd").mkdir(exist_ok=True)
    env = {"HOME": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude"), "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
           "DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1", "DISABLE_AUTOUPDATER": "1", "DISABLE_BUG_COMMAND": "1",
           **{k: "" for k in ("SPACERACE_API_TOKEN", "CONTROLLER_TOKEN", "CONTROLLER_HTTP_TOKEN",
                              "TEAM_CONTROLLER_TOKEN", "SPACERACE_PASSCODE")}}
    return ClaudeAgentOptions(
        system_prompt=SYSTEM.format(max_turns=max_turns, max_usd=max_usd), model=model,
        # default: adaptive thinking and no effort level; an explicit --effort makes that level the setting
        thinking={"type": "adaptive"}, effort=effort,
        tools=[], allowed_tools=tk.tool_names(), disallowed_tools=list(BUILTIN_TOOLS),
        mcp_servers={SERVER: tk.server()}, strict_mcp_config=True, permission_mode="dontAsk", setting_sources=[],
        cwd=str(home / "cwd"), max_turns=max_turns, max_budget_usd=max_usd, env=env,
        extra_args={"no-session-persistence": None}, verbatim_prompts=True,
        hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[pre_tool])],
               "PostToolUse": [HookMatcher(matcher=None, hooks=[post_tool])]},
        stderr=lambda line: None)


async def improve(ws: Workspace, target: str, goal: str, max_usd: float, max_turns: int, test_kw: dict,
                  timeout_s: float = 900.0, model: str = MODEL, effort: str | None = None) -> dict:
    from claude_agent_sdk import AssistantMessage, ClaudeSDKError, ResultMessage, TextBlock, query
    tgt = ws.resolve(target)
    tk = Toolkit(ws, tgt["name"], test_kw)
    home = Path(os.environ.get("FE_SDK_HOME", "/tmp/fe-sdk-home"))
    options = build_options(tk, max_usd, max_turns, home, model, effort)
    prompt = (f"Target program: {tgt['name']} ({tgt['kind']}, {tgt['origin']}).\nGoal: {goal}\n"
              f"Workspace run: {ws.run_id}. Start with read_program + run_tests on the target.")
    texts, result, error, usage = [], None, None, {}
    t0 = time.time()
    try:
        async with asyncio.timeout(timeout_s):
            stream = query(prompt=prompt, options=options)
            async with contextlib.aclosing(stream):
                async for m in stream:
                    if isinstance(m, AssistantMessage):
                        if m.usage:
                            usage[getattr(m, "message_id", None) or str(len(usage))] = m.usage
                        texts += [b.text for b in m.content if isinstance(b, TextBlock) and b.text.strip()]
                    elif isinstance(m, ResultMessage):
                        result = m
    except TimeoutError:
        error = f"session timed out after {timeout_s:.0f} s"
    except ClaudeSDKError as exc:   # after a cap (turns, budget) the CLI exits non-zero; the ResultMessage says why
        error = None if result is not None else f"agent SDK error: {exc}"[:400]
    stop = result.subtype if result is not None else "incomplete"
    final = texts[-1] if texts else ""
    if tk.proposal:
        outcome = "proposal"
    elif "NO IMPROVEMENT FOUND" in final.upper():
        outcome = "no_improvement_found"
    elif stop in ("error_max_turns", "error_max_budget_usd"):
        outcome = f"stopped_at_cap ({stop}): no improvement found within the cap"
    else:
        outcome = "no_proposal"
    rec = {"run_id": ws.run_id, "target": tgt["name"], "goal": goal, "model": model, "thinking": "adaptive",
           "effort": effort, "outcome": outcome,
           "proposal": tk.proposal, "caps": {"max_usd": max_usd, "max_turns": max_turns},
           "cost_usd": getattr(result, "total_cost_usd", None), "num_turns": getattr(result, "num_turns", None),
           "stop_reason": stop, "error": error, "wall_s": round(time.time() - t0, 1),
           "usage": getattr(result, "usage", None) or {"per_message": list(usage.values())},
           "tool_calls": tk.trace, "denied_tool_calls": sum(1 for t in tk.trace if "denied" in str(t.get("result"))),
           "python_socket_peers": sorted({f"{x['peer']} allowed={x['allowed']}" for x in _NET_LOG}),
           "final_text": final[:3000]}
    ws.write("reports/improve_session.json", json.dumps(rec, indent=1, default=str))
    return rec


# ---------------------------------------------------------------------------------------------- CLI
def _print_summary(rep: dict) -> None:
    e = sys.stderr
    print(f"[{rep['program']}] kind={rep['kind']} lint={'ok' if rep['lint']['ok'] else 'FAIL'} "
          f"twin={'PASS' if rep.get('twin_pass') else 'FAIL'} overall={'PASS' if rep['pass'] else 'FAIL'}", file=e)
    for msg in rep["lint"]["repo_lint_vm"] + rep["lint"]["flight_engineer_vm_check"] + [
            f"line {m['line']}: {m['how']} key {m['key']!r} is NOT supplied by the live flight computer"
            for m in rep["lint"].get("telemetry_keys_missing_live", [])]:
        print(f"  lint: {msg}", file=e)
    for r in rep.get("scenarios", []):
        print(f"  {r['scenario']:<20} {'PASS' if r['pass'] else 'FAIL'}  min_health={r['min_health']:.3f} "
              f"max_bus_temp_k={r['max_bus_temp_k']} ticks_above_335k={r['ticks_above_335k']}", file=e)
    if "orbit_rate" in rep:
        print(f"  orbit_rate={rep['orbit_rate']:.2f} ({rep['orbit_ok']}/{rep['seeds']}) propellant_margin_t="
              f"{rep['propellant_margin_t']} booster_rate={rep.get('booster_rate')}", file=e)


def _preflight_cmd(ws: Workspace, a) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.modules.setdefault("flight_engineer", sys.modules[__name__])
    import preflight as pfm
    subs = dict(x.split("=", 1) for x in getattr(a, "substitute", []) or [])
    rep = pfm.run_preflight(ws, a.seeds, substitute=subs)
    out = {"first": rep}
    if a.cmd == "launch-check" and rep["verdict"] == "NO-GO":
        role = next((r for r in ("site", "ascent") if any(f["item"].startswith((f"site ", f"lint {r}") if r == "site"
                     else ("ascent", f"lint {r}")) for f in rep["failing"])), None)
        prog = (rep["what_would_fly"]["programs"] or {}).get(role or "")
        if not role or not prog:
            out["improve"] = "skipped: the NO-GO is not a program failure in simulation"
        elif not os.environ.get("ANTHROPIC_API_KEY"):
            out["improve"] = "skipped: no ANTHROPIC_API_KEY"
        else:
            goal = ("Preflight NO-GO. Fix these failing items without making any scenario worse: "
                    + json.dumps([f for f in rep["failing"] if f["item"] != "money"], default=str)[:1500])
            rec = asyncio.run(improve(ws, Path(prog).stem, goal, min(a.max_usd, 8.0), a.max_turns,
                                      dict(payload_t=rep["what_would_fly"]["payload"].get("mass_t") or 0.0,
                                           azimuth=rep["what_would_fly"]["target"].get("azimuth_deg") or 46.0),
                                      model=a.model))
            out["improve"] = {k: rec[k] for k in ("outcome", "cost_usd", "num_turns", "proposal")}
            if rec.get("proposal"):
                cand = Path(rec["proposal"]["proposal_dir"]).name
                (ws.path("reports/preflight.json")).rename(ws.path("reports/preflight_first.json"))
                (ws.path("reports/preflight.md")).rename(ws.path("reports/preflight_first.md"))
                out["second"] = rep = pfm.run_preflight(ws, a.seeds, substitute={role: cand})
    final = out.get("second", out["first"])
    print(pfm.to_markdown(final))
    if "second" in out or "improve" in out:
        print(json.dumps({"first_verdict": out["first"]["verdict"], "improve": out.get("improve"),
                          "second_verdict": out.get("second", {}).get("verdict")}, indent=1, default=str))
    if a.post:
        res = pfm.post_idea(final)
        ws.write("reports/preflight_post.json", json.dumps(res, indent=1, default=str))
        print("posted to agent-ops: " + json.dumps(res, default=str)[:700], file=sys.stderr)
    print(f"VERDICT: {final['verdict']}  report: {ws.root}/reports/preflight.md", file=sys.stderr)
    return 0 if final["verdict"] == "GO" else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="flight_engineer.py", description="Test and improve flight/site programs on "
                                 "the local twins. Never uploads, never calls the match server.")
    ap.add_argument("--allow-stand", action="store_true", help="exists only to refuse: paid stands are not implemented")
    ap.add_argument("--run-id", help="workspace run id (default: timestamp)")
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--kind", choices=["site", "ascent", "booster"])
        p.add_argument("--payload-t", type=float, default=0.0)
        p.add_argument("--azimuth", type=float, default=46.0)
        p.add_argument("--seeds", type=int)
        p.add_argument("--lat", type=float)
        p.add_argument("--elev", type=float)
        p.add_argument("--spent-stage", action="store_true", default=None,
                       help="site: also run flight-engineer's spent_stage_boiloff rig (default for lifter_* programs)")
        p.add_argument("--allow-stand", action="store_true", dest="allow_stand_sub")

    t = sub.add_parser("test"); t.add_argument("program"); common(t)
    c = sub.add_parser("compare"); c.add_argument("baseline"); c.add_argument("candidate"); common(c)
    i = sub.add_parser("improve"); i.add_argument("--target", required=True); i.add_argument("--goal", required=True)
    i.add_argument("--max-usd", type=float, default=4.0); i.add_argument("--max-turns", type=int, default=14)
    i.add_argument("--model", default=MODEL)
    i.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"],
                   help="fixed effort level; default is adaptive thinking with no level")
    common(i)
    mx = sub.add_parser("matrix"); mx.add_argument("ascent"); mx.add_argument("--booster")
    mx.add_argument("--unrestricted", action="store_true"); mx.add_argument("--seeds", type=int, default=50)
    pr = sub.add_parser("propose"); pr.add_argument("baseline"); pr.add_argument("candidate")
    pr.add_argument("--rationale", required=True); pr.add_argument("--payload-t", type=float, default=12.6)
    pr.add_argument("--azimuth", type=float, default=46.0)
    pf = sub.add_parser("preflight"); pf.add_argument("--seeds", type=int, default=20)
    pf.add_argument("--substitute", action="append", default=[], metavar="ROLE=PROGRAM",
                    help="re-run with a candidate in place of the configured ascent/booster/site program")
    pf.add_argument("--post", action="store_true", help="post the summary to agent-ops as an idea")
    lc = sub.add_parser("launch-check"); lc.add_argument("--seeds", type=int, default=20)
    lc.add_argument("--max-usd", type=float, default=3.0); lc.add_argument("--max-turns", type=int, default=14)
    lc.add_argument("--model", default=MODEL); lc.add_argument("--post", action="store_true")
    a = ap.parse_args(argv)
    if a.allow_stand or getattr(a, "allow_stand_sub", False):
        print(STAND_REFUSAL, file=sys.stderr)
        return 2
    if not a.cmd:
        ap.print_help()
        return 2
    install_network_guard()
    ws = Workspace.create(a.run_id)
    if a.cmd == "matrix":
        out = matrix(ws, a.ascent, a.booster, not a.unrestricted, a.seeds)
        for r in out["rows"]:
            print(f"{r['target']:<14} az {r['azimuth']:<6} payload {r['payload_t']:<5} shear {r['shear_ms']:<4} orbit {r['orbit']:<6} "
                  f"margin_min {r['margin_min_t']} booster {r['booster_landed']} {r['first_failure'] or ''}")
        print(json.dumps({k: v for k, v in out.items() if k != "rows"}))
        return 0 if out["orbit_ok"] == out["runs"] else 1
    if a.cmd == "propose":
        res = propose(ws, a.baseline, a.candidate, a.rationale, payload_t=a.payload_t, azimuth=a.azimuth)
        print(json.dumps(res, indent=1, default=str))
        return 0 if res.get("accepted") else 1
    if a.cmd in ("preflight", "launch-check"):
        return _preflight_cmd(ws, a)
    kw = dict(kind=a.kind, payload_t=a.payload_t, azimuth=a.azimuth, seeds=a.seeds, lat=a.lat, elev=a.elev,
              spent_stage=a.spent_stage)
    print(f"workspace: {ws.root}", file=sys.stderr)
    if a.cmd == "test":
        rep = run_battery(ws, a.program, **kw)
        print(json.dumps({k: v for k, v in rep.items() if k != "metrics"}, indent=1))
        _print_summary(rep)
        return 0 if rep["pass"] else 1
    if a.cmd == "compare":
        b, c_, cmp_ = run_compare(ws, a.baseline, a.candidate, **kw)
        print(json.dumps(cmp_, indent=1))
        _print_summary(b)
        _print_summary(c_)
        print(f"verdict: candidate is {cmp_['verdict'].upper()}", file=sys.stderr)
        return 0 if cmp_["verdict"] == "better" else 1
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("improve needs ANTHROPIC_API_KEY (run.sh passes only that one variable)", file=sys.stderr)
        return 2
    a.max_usd = min(a.max_usd, 8.0)
    rec = asyncio.run(improve(ws, a.target, a.goal, a.max_usd, a.max_turns, kw, model=a.model, effort=a.effort))
    for tcall in rec["tool_calls"]:
        print(f"  #{tcall['n']} {tcall['tool']} {'ok' if tcall['ok'] else 'ERR'} {tcall.get('ms', 0)}ms {tcall['input'][:140]}",
              file=sys.stderr)
    print(json.dumps({k: rec[k] for k in ("run_id", "target", "outcome", "cost_usd", "num_turns", "stop_reason",
                                          "error", "proposal", "final_text")}, indent=1, default=str))
    return 0 if rec["outcome"] in ("proposal", "no_improvement_found") else 1


if __name__ == "__main__":
    sys.exit(main())
