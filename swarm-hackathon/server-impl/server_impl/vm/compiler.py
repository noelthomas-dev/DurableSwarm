"""Static validator for the deterministic Python-subset VM (docs_flight-vm §1).

`compile_program(source, entry)` parses the source with `ast.parse` (parsing
only, nothing is executed), walks every node against a strict allow-list and
then hands the validated tree to `vm.interpreter.Program`, which compiles it
into sandboxed closures. User code is never passed to exec/eval.

Supported grammar (docs): import math, def, return, if/elif/else, while,
for x in range(...)/list, break, continue, pass, + - * / // % **, += -= *= /=,
and/or/not, in/not in, comparisons, ternary, floats/ints/bools/strings/None,
list, dict (d[k], d.get(k, default)).

Decisions where the docs are silent (INVENTED, documented in README):
* tuples are allowed (literals, return a, b, and unpacking `a, b = f()`),
  because the official cookbook skeleton uses them.
* method calls allowed: dict.get (documented) plus dict.keys/values/items/pop
  and list.append/pop (INVENTED convenience).
* comprehensions, f-strings, slices, sets, starred args, walrus, decorators,
  nested defs, for/while-else, raise, bit operators, annotations are rejected.
* module level may contain only `import math`, `def`, simple constant
  assignments and docstrings.
"""

from __future__ import annotations

import ast

from .errors import CompileError

MAX_SOURCE_BYTES = 24_576

MATH_FUNCS = {
    "fabs", "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "hypot", "exp", "log",
    "log10", "pow", "floor", "ceil", "radians", "degrees", "isnan", "isinf",
}
MATH_CONSTS = {"pi", "e", "tau"}
METHODS = {"get", "keys", "values", "items", "append", "pop"}

_ALLOWED_BINOPS = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)
_ALLOWED_AUG = (ast.Add, ast.Sub, ast.Mult, ast.Div)
_ALLOWED_CMP = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn)

# Friendly names for rejected constructs (message text for compile_error).
_FORBIDDEN = {
    ast.Lambda: "lambda is not supported",
    ast.ClassDef: "class is not supported",
    ast.Try: "try / except / finally is not supported",
    ast.With: "with is not supported",
    ast.AsyncWith: "with is not supported",
    ast.Global: "global is not supported",
    ast.Nonlocal: "nonlocal is not supported",
    ast.Delete: "del is not supported",
    ast.Assert: "assert is not supported",
    ast.Yield: "yield is not supported",
    ast.YieldFrom: "yield is not supported",
    ast.Await: "await is not supported",
    ast.AsyncFunctionDef: "async def is not supported",
    ast.AsyncFor: "async for is not supported",
    ast.ImportFrom: "'from ... import' is not supported; use 'import math'",
    ast.ListComp: "comprehensions are not supported",
    ast.SetComp: "comprehensions are not supported",
    ast.DictComp: "comprehensions are not supported",
    ast.GeneratorExp: "generator expressions are not supported",
    ast.JoinedStr: "f-strings are not supported",
    ast.FormattedValue: "f-strings are not supported",
    ast.Starred: "starred expressions are not supported",
    ast.Slice: "slices are not supported",
    ast.Set: "sets are not supported",
    ast.NamedExpr: "walrus operator is not supported",
    ast.Raise: "raise is not supported",
    ast.AnnAssign: "annotated assignment is not supported",
    ast.Match: "match is not supported",
}
if hasattr(ast, "TryStar"):
    _FORBIDDEN[ast.TryStar] = "try / except / finally is not supported"


def _err(node: ast.AST | None, msg: str, field: str) -> CompileError:
    return CompileError(msg, getattr(node, "lineno", None), field)


class _Validator:
    def __init__(self, field: str):
        self.field = field
        self.math_imported = False
        self.func_depth = 0

    # ---- module level -------------------------------------------------
    def module(self, tree: ast.Module) -> None:
        for st in tree.body:
            if isinstance(st, ast.Import):
                self.import_(st)
            elif isinstance(st, ast.FunctionDef):
                self.funcdef(st)
            elif isinstance(st, ast.Assign):
                for t in st.targets:
                    if not isinstance(t, ast.Name):
                        raise _err(st, "module-level assignment must target a simple name", self.field)
                    self.name(t.id, t)
                self.expr(st.value)
            elif isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant) and isinstance(st.value.value, str):
                pass  # docstring
            elif isinstance(st, ast.Pass):
                pass
            else:
                self.forbidden(st)
                raise _err(st, f"{type(st).__name__} is not allowed at module level", self.field)

    def import_(self, st: ast.Import) -> None:
        for alias in st.names:
            if alias.name != "math" or alias.asname not in (None, "math"):
                raise _err(st, f"only 'import math' is permitted (got '{alias.name}')", self.field)
        self.math_imported = True

    def forbidden(self, node: ast.AST) -> None:
        msg = _FORBIDDEN.get(type(node))
        if msg:
            raise _err(node, msg, self.field)

    def name(self, ident: str, node: ast.AST) -> None:
        if ident.startswith("__"):
            raise _err(node, f"dunder names are not allowed ('{ident}')", self.field)

    def funcdef(self, fn: ast.FunctionDef) -> None:
        if self.func_depth > 0:
            raise _err(fn, "nested function definitions are not supported", self.field)
        if fn.decorator_list:
            raise _err(fn, "decorators are not supported", self.field)
        if fn.returns is not None:
            raise _err(fn, "annotations are not supported", self.field)
        a = fn.args
        if a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs:
            raise _err(fn, "only plain positional parameters are supported", self.field)
        for arg in a.args:
            if arg.annotation is not None:
                raise _err(fn, "annotations are not supported", self.field)
            self.name(arg.arg, fn)
        for d in a.defaults:
            self.expr(d)
        self.name(fn.name, fn)
        self.func_depth += 1
        try:
            self.body(fn.body)
        finally:
            self.func_depth -= 1

    # ---- statements -----------------------------------------------------
    def body(self, stmts: list[ast.stmt]) -> None:
        for st in stmts:
            self.stmt(st)

    def stmt(self, st: ast.stmt) -> None:
        self.forbidden(st)
        if isinstance(st, ast.Return):
            if st.value is not None:
                self.expr(st.value)
        elif isinstance(st, ast.If):
            self.expr(st.test)
            self.body(st.body)
            self.body(st.orelse)
        elif isinstance(st, ast.While):
            if st.orelse:
                raise _err(st, "while ... else is not supported", self.field)
            self.expr(st.test)
            self.body(st.body)
        elif isinstance(st, ast.For):
            if st.orelse:
                raise _err(st, "for ... else is not supported", self.field)
            self.target(st.target)
            self.expr(st.iter)
            self.body(st.body)
        elif isinstance(st, (ast.Break, ast.Continue, ast.Pass)):
            pass
        elif isinstance(st, ast.Assign):
            for t in st.targets:
                self.target(t)
            self.expr(st.value)
        elif isinstance(st, ast.AugAssign):
            if not isinstance(st.op, _ALLOWED_AUG):
                op = {ast.FloorDiv: "//=", ast.Mod: "%=", ast.Pow: "**="}.get(type(st.op), type(st.op).__name__)
                raise _err(st, f"augmented operator {op} is not supported", self.field)
            if not isinstance(st.target, (ast.Name, ast.Subscript)):
                raise _err(st, "invalid augmented assignment target", self.field)
            self.target(st.target)
            self.expr(st.value)
        elif isinstance(st, ast.Expr):
            self.expr(st.value)
        elif isinstance(st, ast.Import):
            self.import_(st)
        elif isinstance(st, ast.FunctionDef):
            self.funcdef(st)
        else:
            raise _err(st, f"unsupported statement {type(st).__name__}", self.field)

    def target(self, t: ast.expr) -> None:
        if isinstance(t, ast.Name):
            self.name(t.id, t)
        elif isinstance(t, ast.Subscript):
            if isinstance(t.slice, ast.Slice):
                raise _err(t, "slices are not supported", self.field)
            self.expr(t.value)
            self.expr(t.slice)
        elif isinstance(t, (ast.Tuple, ast.List)):
            for e in t.elts:
                if not isinstance(e, ast.Name):
                    raise _err(t, "unpacking targets must be simple names", self.field)
                self.name(e.id, e)
        else:
            self.forbidden(t)
            raise _err(t, f"invalid assignment target {type(t).__name__}", self.field)

    # ---- expressions ----------------------------------------------------
    def expr(self, e: ast.expr) -> None:
        self.forbidden(e)
        if isinstance(e, ast.Constant):
            v = e.value
            if not (v is None or isinstance(v, (bool, int, float, str))):
                raise _err(e, f"unsupported constant type {type(v).__name__}", self.field)
        elif isinstance(e, ast.Name):
            self.name(e.id, e)
            if e.id == "math":
                raise _err(e, "the math module can only be used as math.<name>", self.field)
        elif isinstance(e, ast.BinOp):
            if not isinstance(e.op, _ALLOWED_BINOPS):
                raise _err(e, f"operator {type(e.op).__name__} is not supported", self.field)
            self.expr(e.left)
            self.expr(e.right)
        elif isinstance(e, ast.UnaryOp):
            if not isinstance(e.op, (ast.USub, ast.UAdd, ast.Not)):
                raise _err(e, f"unary operator {type(e.op).__name__} is not supported", self.field)
            self.expr(e.operand)
        elif isinstance(e, ast.BoolOp):
            for v in e.values:
                self.expr(v)
        elif isinstance(e, ast.Compare):
            for op in e.ops:
                if isinstance(op, (ast.Is, ast.IsNot)):
                    raise _err(e, "is / is not are not supported; use == None / != None", self.field)
                if not isinstance(op, _ALLOWED_CMP):
                    raise _err(e, f"comparison {type(op).__name__} is not supported", self.field)
            self.expr(e.left)
            for c in e.comparators:
                self.expr(c)
        elif isinstance(e, ast.IfExp):
            self.expr(e.test)
            self.expr(e.body)
            self.expr(e.orelse)
        elif isinstance(e, ast.Call):
            self.call(e)
        elif isinstance(e, ast.Attribute):
            self.attribute(e)
        elif isinstance(e, ast.Subscript):
            if isinstance(e.slice, ast.Slice):
                raise _err(e, "slices are not supported", self.field)
            self.expr(e.value)
            self.expr(e.slice)
        elif isinstance(e, (ast.List, ast.Tuple)):
            for x in e.elts:
                self.expr(x)
        elif isinstance(e, ast.Dict):
            for k in e.keys:
                if k is None:
                    raise _err(e, "dict unpacking (**) is not supported", self.field)
                self.expr(k)
            for v in e.values:
                self.expr(v)
        else:
            raise _err(e, f"unsupported expression {type(e).__name__}", self.field)

    def attribute(self, e: ast.Attribute) -> None:
        if e.attr.startswith("_"):
            raise _err(e, f"private attribute access is not allowed ('{e.attr}')", self.field)
        if isinstance(e.value, ast.Name) and e.value.id == "math":
            if not self.math_imported:
                raise _err(e, "math is used but 'import math' is missing", self.field)
            if e.attr not in MATH_FUNCS and e.attr not in MATH_CONSTS:
                raise _err(e, f"math.{e.attr} is not available in the VM", self.field)
            return
        raise _err(e, f"attribute access '.{e.attr}' is not allowed", self.field)

    def call(self, e: ast.Call) -> None:
        f = e.func
        for kw in e.keywords:
            if kw.arg is None:
                raise _err(e, "**kwargs are not supported", self.field)
            self.expr(kw.value)
        for a in e.args:
            self.expr(a)
        if isinstance(f, ast.Name):
            self.name(f.id, f)
            if f.id == "math":
                raise _err(e, "math is not callable", self.field)
        elif isinstance(f, ast.Attribute):
            if isinstance(f.value, ast.Name) and f.value.id == "math":
                self.attribute(f)
            else:
                if f.attr not in METHODS:
                    raise _err(e, f"method '.{f.attr}()' is not allowed (allowed: {', '.join(sorted(METHODS))})", self.field)
                self.expr(f.value)
        else:
            raise _err(e, "only named functions and whitelisted methods can be called", self.field)


def validate_source(source: str, entry: str = "step", field: str = "source") -> ast.Module:
    """Parse + validate. Returns the AST module or raises CompileError."""
    if not isinstance(source, str):
        raise CompileError("source must be a string", None, field)
    size = len(source.encode("utf-8"))
    if size > MAX_SOURCE_BYTES:
        raise CompileError(f"source exceeds {MAX_SOURCE_BYTES:,} bytes ({size:,} B)", None, field)
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as exc:
        raise CompileError(f"syntax error: {exc.msg}", exc.lineno, field) from None
    except (ValueError, RecursionError, MemoryError) as exc:
        raise CompileError(f"could not parse source: {exc}", None, field) from None
    v = _Validator(field)
    try:
        v.module(tree)
    except RecursionError:
        raise CompileError("source nesting is too deep", None, field) from None
    entry_fn = None
    for st in tree.body:
        if isinstance(st, ast.FunctionDef) and st.name == entry:
            entry_fn = st
    if entry_fn is None:
        raise CompileError(f"missing top-level entry point: def {entry}(telem, mem):", None, field)
    if len(entry_fn.args.args) != 2:
        raise CompileError(f"def {entry}(telem, mem) must take exactly two parameters", entry_fn.lineno, field)
    return tree


def compile_program(source: str, entry: str = "step", field: str = "source"):
    """Validate `source` and return a runnable sandboxed `Program`."""
    from .interpreter import Program

    tree = validate_source(source, entry, field)
    return Program(source, tree, entry, field)
