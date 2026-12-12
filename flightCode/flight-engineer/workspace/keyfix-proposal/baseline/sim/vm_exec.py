"""Restricted executor for Python-subset VM scripts (local twin only).

The real VM is the organizers' sandboxed interpreter. Locally we:
  1. run tools/lint_vm.py on the source (whitelist grammar; refuses anything the VM would reject),
  2. rewrite the AST to call an op counter before every statement and loop iteration,
  3. exec() the result with an empty __builtins__ plus ONLY the documented VM builtins.

Budgets from docs_flight-vm.txt s1:
  flight: 4,000 ops/step, 12,000,000 ops/flight, 65,536 B persistent mem
  site:   2,400 ops/tick, 16,384 B persistent mem
  collections <= 256 items; recursion depth <= 16

ASSUMED (the docs give no counting rule): one op per AST expression node in a statement, re-counted each
time the statement runs; memory = 8 B per number/bool/None, UTF-8 length + 8 per string, 16 B per container.
Our count is conservative, so a script that fits here should fit on the server.

Real-server strictness (verified 2026-12-12): arithmetic operators only accept numbers. The real VM faults with
"'+' requires numbers, got list" where Python would concatenate. _Strict rewrites every arithmetic BinOp and
AugAssign into a checked helper AFTER op counting, so op counts are unchanged. A missing dict key raises KeyError
here exactly as on the server.

Safe for our own scripts because lint forbids attribute access other than math.* and .get, dunder names,
imports other than math, and every call target is a whitelisted builtin or a top-level def.
"""
from __future__ import annotations

import ast
import copy
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools.lint_vm import lint_source  # noqa: E402

FLIGHT_BUDGET = {"ops_per_call": 4_000, "ops_total": 12_000_000, "mem_bytes": 65_536}
SITE_BUDGET = {"ops_per_call": 2_400, "ops_total": None, "mem_bytes": 16_384}
MAX_COLLECTION = 256
MAX_DEPTH = 16


class VmError(Exception):
    """Runtime error inside the script (server reports vm_error / script_error)."""


class VmCompileError(Exception):
    pass


def _clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


class _MathNS:
    pi = math.pi
    e = math.e
    tau = math.tau


_FUNCS = {
    "abs": abs, "fabs": math.fabs, "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan, "atan2": math.atan2, "hypot": math.hypot,
    "exp": math.exp, "log": math.log, "log10": math.log10, "pow": math.pow, "floor": math.floor,
    "ceil": math.ceil, "round": round, "radians": math.radians, "degrees": math.degrees, "clamp": _clamp,
    "min": min, "max": max, "sum": sum, "len": len, "int": int, "float": float, "bool": bool,
    "isnan": math.isnan, "isinf": math.isinf, "range": range,
}
for _k, _v in _FUNCS.items():
    setattr(_MathNS, _k, staticmethod(_v))


def _count(node: ast.AST) -> int:
    """Expression nodes in a statement, excluding nested statement bodies."""
    n = 0
    stack = [node]
    while stack:
        cur = stack.pop()
        for child in ast.iter_child_nodes(cur):
            if isinstance(child, ast.stmt) or isinstance(child, (ast.expr_context, ast.operator,
                                                                  ast.cmpop, ast.boolop, ast.unaryop)):
                continue
            n += 1
            stack.append(child)
    return max(1, n)


def _tick_stmt(n: int) -> ast.stmt:
    return ast.Expr(ast.Call(func=ast.Name("_vm_tick", ast.Load()), args=[ast.Constant(n)], keywords=[]))


class _Instrument(ast.NodeTransformer):
    def _body(self, body: list[ast.stmt]) -> list[ast.stmt]:
        out: list[ast.stmt] = []
        for stmt in body:
            stmt = self.visit(stmt)
            if isinstance(stmt, ast.Import):
                continue  # 'import math' -> the namespace already provides math
            if isinstance(stmt, ast.FunctionDef):
                out.append(stmt)
                continue
            if isinstance(stmt, ast.If):
                out.append(_tick_stmt(_count(stmt.test)))
            elif isinstance(stmt, ast.While):
                out.append(_tick_stmt(_count(stmt.test)))
                stmt.body.insert(0, _tick_stmt(_count(stmt.test)))
            elif isinstance(stmt, ast.For):
                out.append(_tick_stmt(_count(stmt.iter)))
                stmt.body.insert(0, _tick_stmt(1))
            else:
                out.append(_tick_stmt(_count(stmt)))
            out.append(stmt)
        return out

    def visit_Module(self, node):
        node.body = self._body(node.body)
        return node

    def visit_FunctionDef(self, node):
        node.body = [ast.Expr(ast.Call(func=ast.Name("_vm_enter", ast.Load()), args=[], keywords=[]))] + \
            self._body(node.body)
        # wrap: depth is decremented by the caller wrapper (see Program._wrap_defs)
        return node

    def visit_If(self, node):
        node.body = self._body(node.body)
        node.orelse = self._body(node.orelse)
        return node

    def visit_While(self, node):
        node.body = self._body(node.body)
        return node

    def visit_For(self, node):
        node.body = self._body(node.body)
        return node


_OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "//", ast.Mod: "%", ast.Pow: "**"}


def _vm_arith(sym, a, b):
    for v in (a, b):
        if not isinstance(v, (int, float)):  # bool is an int subclass: allowed
            raise VmError(f"'{sym}' requires numbers, got {type(v).__name__}")
    if sym == "+":
        return a + b
    if sym == "-":
        return a - b
    if sym == "*":
        return a * b
    if sym == "/":
        return a / b
    if sym == "//":
        return a // b
    if sym == "%":
        return a % b
    return a ** b


class _Strict(ast.NodeTransformer):
    """Rewrite a <op> b into _vm_arith("<op>", a, b) and x <op>= v into x = _vm_arith("<op>", x, v)."""

    def visit_BinOp(self, node):
        self.generic_visit(node)
        sym = _OPS.get(type(node.op))
        if sym is None:
            return node
        return ast.copy_location(ast.Call(func=ast.Name("_vm_arith", ast.Load()),
                                          args=[ast.Constant(sym), node.left, node.right], keywords=[]), node)

    def visit_AugAssign(self, node):
        self.generic_visit(node)
        sym = _OPS.get(type(node.op))
        if sym is None:
            return node
        load = copy.deepcopy(node.target)
        for n in ast.walk(load):
            if hasattr(n, "ctx"):
                n.ctx = ast.Load()
        call = ast.Call(func=ast.Name("_vm_arith", ast.Load()), args=[ast.Constant(sym), load, node.value],
                        keywords=[])
        return ast.copy_location(ast.Assign(targets=[node.target], value=call), node)


def mem_size(obj, depth: int = 0) -> int:
    if depth > 32:
        raise VmError("mem nesting too deep")
    if obj is None or isinstance(obj, (bool, int, float)):
        return 8
    if isinstance(obj, str):
        return len(obj.encode("utf-8")) + 8
    if isinstance(obj, (list, tuple)):
        if len(obj) > MAX_COLLECTION:
            raise VmError(f"collection length {len(obj)} > {MAX_COLLECTION}")
        return 16 + sum(mem_size(x, depth + 1) for x in obj)
    if isinstance(obj, dict):
        if len(obj) > MAX_COLLECTION:
            raise VmError(f"collection length {len(obj)} > {MAX_COLLECTION}")
        return 16 + sum(mem_size(k, depth + 1) + mem_size(v, depth + 1) for k, v in obj.items())
    raise VmError(f"unsupported value type in mem: {type(obj).__name__}")


class Program:
    """A compiled VM script. Call .run(telem) once per step; `mem` persists across calls."""

    def __init__(self, source: str, entry: str = "step", kind: str = "flight", allow_methods: bool = False):
        errs = lint_source(source, entry, allow_methods=allow_methods)
        if errs:
            raise VmCompileError("; ".join(errs))
        self.entry = entry
        self.budget = FLIGHT_BUDGET if kind == "flight" else SITE_BUDGET
        self.ops_call = 0
        self.ops_total = 0
        self.max_ops_call = 0
        self.depth = 0
        self.mem: dict = {}
        tree = _Instrument().visit(ast.parse(source))
        tree = _Strict().visit(tree)  # after counting: op budgets unchanged
        ast.fix_missing_locations(tree)
        code = compile(tree, "<vm>", "exec")
        self.ns: dict = {"__builtins__": {}, "math": _MathNS, "_vm_tick": self._tick, "_vm_enter": self._enter,
                         "_vm_arith": _vm_arith}
        self.ns.update(_FUNCS)
        self.ops_call = 0
        self._setup = True
        exec(code, self.ns)  # module setup (constants, defs)
        self._setup = False
        # Wrap every top-level def so recursion depth is tracked.
        for name, fn in list(self.ns.items()):
            if callable(fn) and getattr(fn, "__code__", None) is not None and fn.__code__.co_filename == "<vm>":
                self.ns[name] = self._wrap(fn)
        self.fn = self.ns[entry]

    def _wrap(self, fn):
        def wrapper(*a):
            self.depth += 1
            try:
                if self.depth > MAX_DEPTH:
                    raise VmError(f"recursion depth > {MAX_DEPTH}")
                return fn(*a)
            finally:
                self.depth -= 1
        return wrapper

    def _enter(self):
        return None

    def _tick(self, n: int):
        self.ops_call += n
        if self._setup:
            return
        if self.ops_call > self.budget["ops_per_call"]:
            raise VmError(f"op budget exceeded: > {self.budget['ops_per_call']} ops in one call")

    def run(self, telem: dict) -> dict:
        self.ops_call = 0
        self.depth = 0
        try:
            out = self.fn(dict(telem), self.mem)
        except VmError:
            raise
        except RecursionError as exc:
            raise VmError(f"recursion: {exc}") from exc
        except Exception as exc:  # ZeroDivisionError, KeyError, TypeError, ...
            raise VmError(f"{type(exc).__name__}: {exc}") from exc
        self.ops_total += self.ops_call
        self.max_ops_call = max(self.max_ops_call, self.ops_call)
        if self.budget["ops_total"] and self.ops_total > self.budget["ops_total"]:
            raise VmError(f"flight op budget exceeded: > {self.budget['ops_total']}")
        size = mem_size(self.mem)
        if size > self.budget["mem_bytes"]:
            raise VmError(f"persistent mem {size} B > {self.budget['mem_bytes']} B")
        if not isinstance(out, dict):
            raise VmError(f"{self.entry}() must return a dict, got {type(out).__name__}")
        return out


def load_program(path: str | Path, entry: str | None = None, kind: str | None = None) -> Program:
    src = Path(path).read_text()
    entry = entry or ("step_site" if "def step_site(" in src else "step")
    kind = kind or ("site" if entry == "step_site" else "flight")
    return Program(src, entry, kind)
