#!/usr/bin/env python3
"""Generate per-site step_site() programs from the safety template + parameters, and lint them strictly.

    python3 onboard/gen.py --site SIM-1 --out /tmp/x.py          # render with defaults
    python3 onboard/gen.py --lint some_program.py                 # strict real-server lint only

Strict lint = team-sample/tools/lint_vm.py (imported read-only) PLUS the real-server findings the team's mock
accepts: no triple-quoted strings, no tuples, no is/is not, no attribute calls other than .get / math.*,
no str(), no '+' on lists/strings (stand run 1: "'+' requires numbers, got list"), no //= %= **=, source <= 24,576 bytes.
"""
from __future__ import annotations

import ast
import io
import json
import sys
import tokenize
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEAM = Path("/root/swarm-hackathon/team-sample")
if str(TEAM) not in sys.path:
    sys.path.insert(0, str(TEAM))

TEMPLATE = HERE / "site_safety_template.py"
MAX_SRC = 24_576

LOG_CODES = {1: "BOOT", 2: "NEW_PROGRAM", 3: "FLARE_SAFE_ON", 4: "FLARE_SAFE_OFF", 5: "SHED", 6: "RESTORE",
             7: "COMMS_LOST", 8: "COMMS_BACK", 9: "HOLD_PLAN", 10: "SEL_POWER_CYCLE", 11: "EVADE", 12: "HOT",
             13: "COLD", 14: "BUDGET_CAP"}

# shed order: first entry is cut first. EECOM owns this list (flight rule FR-EECOM-SHED).
DEFAULT_PARAMS = {
    "ver": 1,
    "site": "unset",
    "plan": {"id": 0, "duty": 1.0, "recipe": "", "extract": ""},
    "max_duty": 1.0,                      # Treasury power/budget cap (controller enforces the same cap)
    "plan_expires_tick": 10_000_000,      # INCO: last expected contact + margin; beyond it the site is "out of contact"
    "comms_loss_ticks": 3,                # INCO: hold-last-safe-plan after N ticks without contact
    "hold_duty": 0.5,
    "cme_lead_ticks": 2.0,
    "flare_duty": 0.15,
    "shed_order": ["industry", "dust_sweep", "bakeout", "repair", "cryocooler", "heater"],
    "shed_batt": [0.45, 0.35, 0.28, 0.22, 0.16, 0.10],
    "night_pre_shed_batt": 0.70,
    "hyst": 0.06,
    "cryo_min_kw": 10.0,
    "log_cap": 32,
}


def vm_literal(v) -> str:
    """Render a Python value as a VM-safe literal (no tuples, double-quoted strings)."""
    if v is True:
        return "True"
    if v is False:
        return "False"
    if v is None:
        return "None"
    if isinstance(v, (int, float)):
        return repr(float(v)) if isinstance(v, float) else str(int(v))
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(vm_literal(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{json.dumps(str(k))}: {vm_literal(x)}" for k, x in v.items()) + "}"
    raise TypeError(f"unsupported param type {type(v)}")


def merge_params(over: dict | None) -> dict:
    p = json.loads(json.dumps(DEFAULT_PARAMS))
    for k, v in (over or {}).items():
        if k == "plan":
            p["plan"].update(v)
        else:
            p[k] = v
    p["log_keys"] = ["L%02d" % i for i in range(int(p["log_cap"]))]
    p["ev_keys"] = ["E%d" % i for i in range(8)]
    if len(p["shed_order"]) != len(p["shed_batt"]):
        raise ValueError("shed_order and shed_batt must have equal length")
    if any(x not in DEFAULT_PARAMS["shed_order"] for x in p["shed_order"]):
        raise ValueError(f"unknown load in shed_order: {p['shed_order']}")
    return p


def render(over: dict | None = None) -> tuple[str, dict]:
    p = merge_params(over)
    src = TEMPLATE.read_text().replace("@@PARAMS@@", vm_literal(p))
    return src, p


def strict_lint(src: str, entry: str = "step_site") -> list[str]:
    errs: list[str] = []
    if len(src.encode()) > MAX_SRC:
        errs.append(f"source {len(src.encode())} B > {MAX_SRC} B")
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.STRING and (tok.string.lstrip("rbuRBU").startswith(('"""', "'''"))):
                errs.append(f"line {tok.start[0]}: triple-quoted string (real VM: unterminated string literal)")
    except tokenize.TokenError as e:
        errs.append(f"tokenize: {e}")
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return errs + [f"syntax: {e}"]
    for n in ast.walk(tree):
        ln = getattr(n, "lineno", "?")
        if isinstance(n, ast.Tuple):
            errs.append(f"line {ln}: tuple (real VM: unexpected token Comma)")
        elif isinstance(n, ast.Compare) and any(isinstance(o, (ast.Is, ast.IsNot)) for o in n.ops):
            errs.append(f"line {ln}: is / is not")
        elif isinstance(n, (ast.Lambda, ast.ClassDef, ast.Try, ast.With, ast.Global, ast.Nonlocal, ast.Delete,
                            ast.Assert, ast.Yield, ast.YieldFrom, ast.ListComp, ast.DictComp, ast.SetComp,
                            ast.GeneratorExp, ast.Set, ast.JoinedStr, ast.Starred)):
            errs.append(f"line {ln}: unsupported construct {type(n).__name__}")
        elif isinstance(n, ast.AugAssign) and isinstance(n.op, (ast.FloorDiv, ast.Mod, ast.Pow)):
            errs.append(f"line {ln}: augmented //= %= **=")
        elif isinstance(n, ast.Attribute):
            ok = (isinstance(n.value, ast.Name) and n.value.id == "math") or n.attr == "get"
            if not ok:
                errs.append(f"line {ln}: attribute/method .{n.attr} not supported")
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("str", "print", "repr", "type",
                                                                                         "isinstance", "open", "eval"):
            errs.append(f"line {ln}: builtin {n.func.id}() not in the VM builtin list")
        elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and any(
                isinstance(x, (ast.List, ast.Dict)) or (isinstance(x, ast.Constant) and isinstance(x.value, str))
                for x in (n.left, n.right)):
            errs.append(f"line {ln}: '+' on list/dict/str (real VM: '+' requires numbers)")
        elif isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            errs.append(f"line {ln}: bare string expression (docstring)")
    try:
        from tools.lint_vm import lint_source  # team-sample, read-only
        errs += [f"team lint: {e}" for e in lint_source(src, entry)]
    except Exception as e:  # pragma: no cover
        errs.append(f"team lint unavailable: {e!r}")
    return errs


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="SIM-1")
    ap.add_argument("--params", help="JSON overrides")
    ap.add_argument("--out")
    ap.add_argument("--lint", help="lint an existing file only")
    a = ap.parse_args(argv)
    if a.lint:
        errs = strict_lint(Path(a.lint).read_text())
    else:
        over = json.loads(a.params) if a.params else {}
        over["site"] = a.site
        src, _ = render(over)
        errs = strict_lint(src)
        if a.out:
            Path(a.out).write_text(src)
    for e in errs:
        print("LINT:", e)
    print("OK strict lint" if not errs else f"FAIL {len(errs)} lint errors")
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
