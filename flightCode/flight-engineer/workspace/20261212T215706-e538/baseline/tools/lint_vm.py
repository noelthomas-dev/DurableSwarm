#!/usr/bin/env python3
"""Space Race Python-subset VM linter.

Usage:
    python3 tools/lint_vm.py flight_sw/ascent_v1.py step
    python3 tools/lint_vm.py site_sw/site_fdir_v1.py step_site
    python3 tools/lint_vm.py --all            # lint every script in flight_sw/ and site_sw/

Rules come from docs_flight-vm.txt section 1 (grammar, builtins, size cap) and the
cb_local-rk4-hitl-pipeline cookbook linter. This is a WHITELIST linter: any AST node the
docs do not list is an error, so a script that passes here should never get a $0
`400 compile_error` back from upload_flight_software or the HITL stand.

REAL-SERVER RULES (verified 2026-12-12 against the live match server; the mock accepted all of these):
  * triple-quoted strings / docstrings -> 400 compile_error "unterminated string literal". Use # comments.
  * tuples of any kind (return a, b / x, y = f() / (1, 2)) -> 400 "unexpected token Comma". Use lists + indexing.
  * arithmetic on non-numbers (list or string concatenation) -> runtime vm_fault "'+' requires numbers, got list".
    Flagged here for literal operands; sim/vm_exec.py enforces it at runtime for everything else.
  * d[k] on a missing key -> runtime KeyError (vm_fault). Use d.get(k, default); sim/vm_exec.py raises it too.

Things the docs leave open, and what we chose (strict side, so the real VM can't surprise us):
  * module-level constants and helper `def`s: allowed (cookbook uses a helper); nested def: error
  * method calls: only `d.get(k, default)` is documented. `.append/.pop/.keys/.values/.items`
    are reported as errors unless --allow-methods is passed.
  * keyword arguments, comprehensions, f-strings, slices, sets, star-args, walrus,
    raise, bit operators, decorators, annotations, for/while-else: error (not in the grammar).
"""
from __future__ import annotations

import ast
import io
import sys
import tokenize
from pathlib import Path

MAX_SOURCE_BYTES = 24_576

BUILTINS = {
    "abs", "fabs", "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "hypot",
    "exp", "log", "log10", "pow", "floor", "ceil", "round", "radians", "degrees", "clamp",
    "min", "max", "sum", "len", "int", "float", "bool", "isnan", "isinf", "range",
}
MATH_CONSTANTS = {"pi", "e", "tau"}
DOCUMENTED_METHODS = {"get"}
EXTENDED_METHODS = {"append", "pop", "keys", "values", "items"}

ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
ALLOWED_AUGOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div)
ALLOWED_UNARY = (ast.USub, ast.UAdd, ast.Not)
ALLOWED_CMPOPS = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn)

ALLOWED_NODES = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.If, ast.While,
    ast.For, ast.Break, ast.Continue, ast.Pass, ast.Assign, ast.AugAssign, ast.Expr,
    ast.Import, ast.alias, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp,
    ast.Call, ast.Name, ast.Constant, ast.List, ast.Dict, ast.Subscript,
    ast.Attribute, ast.Load, ast.Store, ast.And, ast.Or,
) + ALLOWED_BINOPS + ALLOWED_UNARY + ALLOWED_CMPOPS

# Friendly names for the common mistakes.
HINTS = {
    "Is": "use == None / != None instead of is / is not",
    "IsNot": "use == None / != None instead of is / is not",
    "Lambda": "lambda is not supported",
    "ClassDef": "class is not supported",
    "Try": "try/except is not supported; guard with if-checks and d.get()",
    "With": "with is not supported",
    "Global": "global is not supported; keep state in mem",
    "Nonlocal": "nonlocal is not supported",
    "Delete": "del is not supported",
    "Assert": "assert is not supported",
    "Yield": "yield is not supported",
    "ImportFrom": "'from ... import' is not permitted; use 'import math'",
    "ListComp": "comprehensions are not in the VM grammar; use a for loop",
    "DictComp": "comprehensions are not in the VM grammar; use a for loop",
    "SetComp": "comprehensions are not in the VM grammar; use a for loop",
    "GeneratorExp": "generator expressions are not in the VM grammar; use a for loop",
    "JoinedStr": "f-strings are not supported",
    "Slice": "slices are not in the VM grammar; index explicitly",
    "Set": "sets are not supported; use a dict or list",
    "Starred": "star-args are not supported",
    "NamedExpr": "walrus := is not supported",
    "Raise": "raise is not supported",
    "Tuple": "tuples are not supported on the real VM ('unexpected token Comma'); use a list and index it",
    "Lambda_": "",
}


def lint_source(src: str, expected_entry: str = "step", filename: str = "<vm>",
                allow_methods: bool = False) -> list[str]:
    """Return a list of human-readable errors; an empty list means the script passes."""
    errs: list[str] = []
    size = len(src.encode("utf-8"))
    if size > MAX_SOURCE_BYTES:
        errs.append(f"Source exceeds {MAX_SOURCE_BYTES:,} bytes ({size:,} B)")
    try:
        tree = ast.parse(src, filename=filename)
    except SyntaxError as exc:
        return errs + [f"Line {exc.lineno}: syntax error: {exc.msg}"]

    # Real VM: triple-quoted strings do not tokenize ("unterminated string literal").
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.STRING:
                body = tok.string.lstrip("rRbBuUfF")
                if body.startswith(('"""', "'''")):
                    errs.append(f"Line {tok.start[0]}: triple-quoted strings/docstrings are not supported on the "
                                f"real VM ('unterminated string literal'); use # comments")
    except (tokenize.TokenError, IndentationError):
        pass

    methods = DOCUMENTED_METHODS | (EXTENDED_METHODS if allow_methods else set())
    top_defs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}

    entry = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == expected_entry]
    if not entry:
        errs.append(f"Missing top-level entry point: def {expected_entry}(telem, mem):")
    else:
        a = entry[0].args
        if len(a.args) != 2 or a.vararg or a.kwarg or a.kwonlyargs or a.defaults:
            errs.append(f"Line {entry[0].lineno}: entry point must be def {expected_entry}(telem, mem):")

    # Names that are bound somewhere (assignments, loop targets, params, defs, import math).
    bound: set[str] = set(top_defs) | {"math"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.add(node.id)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)

    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.Assign, ast.Import, ast.Expr)):
            errs.append(f"Line {node.lineno}: only defs, constants and 'import math' allowed at top level")
        if isinstance(node, ast.Expr) and not (isinstance(node.value, ast.Constant)
                                               and isinstance(node.value.value, str)):
            errs.append(f"Line {node.lineno}: top-level expressions are not allowed")

    for node in ast.walk(tree):
        line = getattr(node, "lineno", "?")
        name = type(node).__name__
        if not isinstance(node, ALLOWED_NODES):
            hint = HINTS.get(name, f"unsupported VM syntax {name}")
            errs.append(f"Line {line}: {hint}")
            continue
        if isinstance(node, ast.FunctionDef):
            if node not in tree.body:
                errs.append(f"Line {line}: nested def is not supported; define helpers at top level")
            if node.decorator_list:
                errs.append(f"Line {line}: decorators are not supported")
            if node.returns or any(x.annotation for x in node.args.args):
                errs.append(f"Line {line}: type annotations are not supported")
            if node.args.vararg or node.args.kwarg or node.args.kwonlyargs:
                errs.append(f"Line {line}: *args / **kwargs are not supported")
        elif isinstance(node, ast.Import):
            if any(a.name != "math" or a.asname for a in node.names):
                errs.append(f"Line {line}: only 'import math' is permitted")
        elif isinstance(node, ast.BinOp) and not isinstance(node.op, ALLOWED_BINOPS):
            errs.append(f"Line {line}: operator {type(node.op).__name__} not supported")
        elif isinstance(node, (ast.BinOp, ast.AugAssign)) and any(
                isinstance(x, (ast.List, ast.Dict, ast.JoinedStr))
                or (isinstance(x, ast.Constant) and isinstance(x.value, str))
                for x in ((node.left, node.right) if isinstance(node, ast.BinOp) else (node.value,))):
            errs.append(f"Line {line}: arithmetic on a list/dict/string is not supported on the real VM "
                        f"('+ requires numbers'); write list items by index instead")
        elif isinstance(node, ast.AugAssign) and not isinstance(node.op, ALLOWED_AUGOPS):
            errs.append(f"Line {line}: augmented {type(node.op).__name__} (//=, %=, **=, bit ops) not supported")
        elif isinstance(node, ast.UnaryOp) and not isinstance(node.op, ALLOWED_UNARY):
            errs.append(f"Line {line}: unary {type(node.op).__name__} not supported")
        elif isinstance(node, ast.Compare):
            for op in node.ops:
                if not isinstance(op, ALLOWED_CMPOPS):
                    errs.append(f"Line {line}: {HINTS.get(type(op).__name__, 'comparison not supported')}")
        elif isinstance(node, (ast.For, ast.While)) and node.orelse:
            errs.append(f"Line {line}: for/while ... else is not supported")
        elif isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, bool, str, type(None))):
            errs.append(f"Line {line}: constant of type {type(node.value).__name__} not supported")
        elif isinstance(node, ast.Call):
            if node.keywords:
                errs.append(f"Line {line}: keyword arguments are not supported")
            f = node.func
            if isinstance(f, ast.Name):
                if f.id not in BUILTINS and f.id not in top_defs:
                    errs.append(f"Line {line}: unknown function {f.id}() (not a VM builtin or top-level def)")
            elif isinstance(f, ast.Attribute):
                if isinstance(f.value, ast.Name) and f.value.id == "math":
                    if f.attr not in BUILTINS:
                        errs.append(f"Line {line}: math.{f.attr}() is not a VM builtin")
                elif f.attr not in methods:
                    extra = " (pass --allow-methods if your VM supports it)" if f.attr in EXTENDED_METHODS else ""
                    errs.append(f"Line {line}: method .{f.attr}() not in VM grammar{extra}")
            else:
                errs.append(f"Line {line}: only named functions can be called")
        elif isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "math":
                if node.attr not in MATH_CONSTANTS and node.attr not in BUILTINS:
                    errs.append(f"Line {line}: math.{node.attr} is not available in the VM")
            elif node.attr not in methods:
                errs.append(f"Line {line}: attribute access .{node.attr} not supported")
            if node.attr.startswith("_"):
                errs.append(f"Line {line}: dunder/private attribute access not allowed")
        elif isinstance(node, ast.Name):
            if node.id.startswith("__"):
                errs.append(f"Line {line}: dunder names are not allowed")
            if isinstance(node.ctx, ast.Load) and node.id not in bound and node.id not in BUILTINS \
                    and node.id not in ("True", "False", "None"):
                errs.append(f"Line {line}: undefined name '{node.id}'")
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if not isinstance(t, (ast.Name, ast.Subscript)):
                    errs.append(f"Line {line}: unsupported assignment target")
    # de-duplicate, keep order
    seen: set[str] = set()
    return [e for e in errs if not (e in seen or seen.add(e))]


def lint_vm_source(path: Path, expected_entry: str, allow_methods: bool = False) -> list[str]:
    return lint_source(Path(path).read_text(), expected_entry, str(path), allow_methods)


def _entry_for(path: Path) -> str:
    return "step_site" if "def step_site(" in path.read_text() else "step"


def main(argv: list[str]) -> int:
    allow = "--allow-methods" in argv
    args = [a for a in argv if not a.startswith("--")]
    if "--all" in argv:
        root = Path(__file__).resolve().parent.parent
        targets = [(p, _entry_for(p)) for d in ("flight_sw", "site_sw") for p in sorted((root / d).glob("*.py"))]
    elif args:
        targets = [(Path(args[0]), args[1] if len(args) > 1 else "step")]
    else:
        print(__doc__)
        return 2
    bad = 0
    for path, entry in targets:
        issues = lint_vm_source(path, entry, allow)
        if issues:
            bad += 1
            for msg in issues:
                print(f"VM LINT ERROR: {path}: {msg}")
        else:
            size = len(path.read_bytes())
            print(f"OK: {path} passes Space Race Python-subset VM checks ({entry}, {size:,} B)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
