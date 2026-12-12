"""Sandboxed closure interpreter for the Python-subset VM.

The validated AST (see compiler.py) is translated once into a tree of Python
closures. Running a program only calls those closures; user source is never
handed to exec/eval and user code can reach only:

* numbers, bools, strings, None, list, tuple, dict, range objects,
* the whitelisted builtins below,
* user-defined top-level functions,
* dict.get/keys/values/items/pop and list.append/pop.

Budgets (docs_flight-vm §1):
* ops: every statement execution costs 1 + the number of expression nodes it
  evaluates (static count per statement; loop headers are re-charged on every
  iteration). Exceeding the per-call budget raises VmError.
* recursion depth 16 (user-function call depth, entry call = depth 1).
* collection length 256 (lists, tuples, dicts created or grown by user code).
* persistent `mem` size, estimated after every call (8 B per number, UTF-8
  length + 8 for strings, 16 B per container + contents).
* integers are 64-bit signed (overflow -> VmError, INVENTED to mirror i64).
* strings are capped at 4,096 characters (INVENTED).
"""

from __future__ import annotations

import ast
import math
import threading
from typing import Any, Callable

from .errors import VmError

MAX_RECURSION = 16
MAX_COLLECTION_LEN = 256
MAX_STR_LEN = 4096  # INVENTED
INT_MIN, INT_MAX = -(2**63), 2**63 - 1
MODULE_INIT_OPS = 50_000  # INVENTED budget for module-level constant assignments


class _Fault(Exception):
    """Internal runtime fault -> converted to VmError with the current line."""


class _Ret:
    __slots__ = ("v",)

    def __init__(self, v):
        self.v = v


_BREAK = object()
_CONTINUE = object()


class _State:
    __slots__ = ("ops", "limit", "line", "depth")

    def __init__(self):
        self.ops = 0
        self.limit = 0
        self.line = 0
        self.depth = 0


class UserFunction:
    __slots__ = ("name", "params", "defaults", "body", "st", "lineno", "_default_exprs")

    def __init__(self, name, params, defaults, body, st, lineno):
        self.name = name
        self.params = params
        self.defaults = defaults
        self.body = body
        self.st = st
        self.lineno = lineno
        self._default_exprs = None

    def __repr__(self):  # pragma: no cover
        return f"<vm function {self.name}>"


# ---------------------------------------------------------------- builtins

def _num(x):
    t = type(x)
    if t is float or t is int or t is bool:
        return x
    raise _Fault(f"expected a number, got {type(x).__name__}")


def _chk_int(v):
    if v < INT_MIN or v > INT_MAX:
        raise _Fault("integer overflow (64-bit)")
    return v


def _chk_len(v):
    t = type(v)
    if t is str:
        if len(v) > MAX_STR_LEN:
            raise _Fault(f"string longer than {MAX_STR_LEN} characters")
    elif len(v) > MAX_COLLECTION_LEN:
        raise _Fault(f"collection longer than {MAX_COLLECTION_LEN} elements")
    return v


def _pow(a, b):
    a = _num(a)
    b = _num(b)
    if type(a) is int and type(b) is int and b >= 0:
        if b > 64 and abs(a) > 1:
            raise _Fault("integer overflow (64-bit)")
        return _chk_int(a**b)
    r = float(a) ** float(b)
    if type(r) is complex:  # pragma: no cover - float**float never returns complex
        raise _Fault("math domain error")
    return r


def _clamp(x, lo, hi):
    x = _num(x)
    lo = _num(lo)
    hi = _num(hi)
    return lo if x < lo else hi if x > hi else x


def _round(x, n=None):
    x = _num(x)
    if n is None:
        return _chk_int(round(x)) if math.isfinite(x) else _raise("cannot round non-finite value")
    return round(x, int(_num(n)))


def _raise(msg):
    raise _Fault(msg)


def _int(x=0):
    if type(x) is str:
        if len(x) > 32:
            raise _Fault("int() string too long")
    try:
        return _chk_int(int(x))
    except (ValueError, OverflowError, TypeError) as exc:
        raise _Fault(f"int(): {exc}") from None


def _float(x=0.0):
    if type(x) is str and len(x) > 64:
        raise _Fault("float() string too long")
    try:
        return float(x)
    except (ValueError, TypeError) as exc:
        raise _Fault(f"float(): {exc}") from None


def _iter_arg(args, fname):
    if len(args) == 1 and type(args[0]) in (list, tuple, range, dict):
        seq = list(args[0])
    else:
        seq = list(args)
    if not seq:
        raise _Fault(f"{fname}() arg is an empty sequence")
    return seq


def _min(*args):
    return min(_iter_arg(args, "min"))


def _max(*args):
    return max(_iter_arg(args, "max"))


def _sum(seq, start=0):
    if type(seq) not in (list, tuple, range):
        raise _Fault("sum() expects a list")
    total = start
    for x in seq:
        total = total + _num(x)
    return _chk_int(total) if type(total) is int else total


def _len(x):
    if type(x) not in (list, tuple, dict, str, range):
        raise _Fault(f"object of type {type(x).__name__} has no len()")
    return len(x)


def _range(*args):
    for a in args:
        if type(a) is not int and type(a) is not bool:
            raise _Fault("range() arguments must be integers")
    return range(*args)


def _bool(x=False):
    return bool(x)


def _log(x, base=None):
    if base is None:
        return math.log(x)
    return math.log(x, base)


def _isnan(x):
    return math.isnan(_num(x))


def _isinf(x):
    return math.isinf(_num(x))


MATH_TABLE: dict[str, Any] = {
    "fabs": math.fabs, "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan, "atan2": math.atan2, "hypot": math.hypot,
    "exp": math.exp, "log": _log, "log10": math.log10, "pow": _pow, "floor": lambda x: _chk_int(math.floor(x)),
    "ceil": lambda x: _chk_int(math.ceil(x)), "radians": math.radians, "degrees": math.degrees,
    "isnan": _isnan, "isinf": _isinf, "pi": math.pi, "e": math.e, "tau": math.tau,
}

BUILTINS: dict[str, Any] = {
    "abs": lambda x: abs(_num(x)),
    "fabs": math.fabs, "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan, "atan2": math.atan2, "hypot": math.hypot,
    "exp": math.exp, "log": _log, "log10": math.log10, "pow": _pow,
    "floor": MATH_TABLE["floor"], "ceil": MATH_TABLE["ceil"], "round": _round,
    "radians": math.radians, "degrees": math.degrees, "clamp": _clamp,
    "min": _min, "max": _max, "sum": _sum, "len": _len, "int": _int, "float": _float, "bool": _bool,
    "isnan": _isnan, "isinf": _isinf, "range": _range,
}
_BUILTIN_IDS = {id(v) for v in BUILTINS.values()} | {id(v) for v in MATH_TABLE.values() if callable(v)}


# ------------------------------------------------------------- mem size

def estimate_size(v: Any) -> int:
    """Approximate serialized size in bytes of a VM value (cycle safe)."""
    total = 0
    stack = [v]
    seen: set[int] = set()
    while stack:
        x = stack.pop()
        t = type(x)
        if t is int or t is float:
            total += 8
        elif x is None or t is bool:
            total += 1
        elif t is str:
            total += len(x.encode("utf-8", "replace")) + 8
        elif t is list or t is tuple or t is dict:
            if id(x) in seen:
                total += 8
                continue
            seen.add(id(x))
            total += 16
            if t is dict:
                for k, val in x.items():
                    stack.append(k)
                    stack.append(val)
            else:
                stack.extend(x)
        else:
            total += 8
    return total


# ----------------------------------------------------------- compilation

def _count_nodes(node: ast.AST) -> int:
    return sum(1 for _ in ast.walk(node))


class _Compiler:
    def __init__(self, st: _State, globals_: dict):
        self.st = st
        self.g = globals_

    # -------------------------------------------------------------- blocks
    def block(self, stmts: list[ast.stmt]) -> Callable:
        fs = [self.stmt(s) for s in stmts]
        if not fs:
            return lambda env: None
        if len(fs) == 1:
            return fs[0]
        fs_t = tuple(fs)

        def run_block(env):
            for f in fs_t:
                r = f(env)
                if r is not None:
                    return r
            return None

        return run_block

    def stmt(self, s: ast.stmt) -> Callable:
        st = self.st
        line = s.lineno
        if isinstance(s, (ast.If, ast.While)):
            cost = 1 + _count_nodes(s.test)
        elif isinstance(s, ast.For):
            cost = 1 + _count_nodes(s.target) + _count_nodes(s.iter)
        elif isinstance(s, ast.FunctionDef):
            cost = 1
        else:
            cost = _count_nodes(s)
        inner = getattr(self, "s_" + type(s).__name__)(s, cost)

        if isinstance(s, (ast.While, ast.For)):
            return inner  # loops charge themselves per iteration

        def charged(env):
            st.line = line
            st.ops += cost
            if st.ops > st.limit:
                raise _Fault("op budget exceeded")
            return inner(env)

        return charged

    def _charge(self, cost, line):
        st = self.st

        def charge():
            st.line = line
            st.ops += cost
            if st.ops > st.limit:
                raise _Fault("op budget exceeded")

        return charge

    # -------------------------------------------------------- statements
    def s_Pass(self, s, cost):
        return lambda env: None

    def s_Break(self, s, cost):
        return lambda env: _BREAK

    def s_Continue(self, s, cost):
        return lambda env: _CONTINUE

    def s_Import(self, s, cost):
        return lambda env: None

    def s_FunctionDef(self, s, cost):
        raise _Fault("nested function definitions are not supported")  # pragma: no cover (validator)

    def s_Expr(self, s, cost):
        f = self.expr(s.value)

        def run(env):
            f(env)
            return None

        return run

    def s_Return(self, s, cost):
        if s.value is None:
            return lambda env: _Ret(None)
        f = self.expr(s.value)
        return lambda env: _Ret(f(env))

    def s_If(self, s, cost):
        test = self.expr(s.test)
        body = self.block(s.body)
        orelse = self.block(s.orelse) if s.orelse else None
        if orelse is None:
            def run(env):
                if test(env):
                    return body(env)
                return None
        else:
            def run(env):
                if test(env):
                    return body(env)
                return orelse(env)
        return run

    def s_While(self, s, cost):
        test = self.expr(s.test)
        body = self.block(s.body)
        charge = self._charge(cost, s.lineno)

        def run(env):
            while True:
                charge()
                if not test(env):
                    return None
                r = body(env)
                if r is not None:
                    if r is _BREAK:
                        return None
                    if r is _CONTINUE:
                        continue
                    return r

        return run

    def s_For(self, s, cost):
        it = self.expr(s.iter)
        assign = self.assigner(s.target)
        body = self.block(s.body)
        charge = self._charge(cost, s.lineno)

        def run(env):
            charge()
            seq = it(env)
            t = type(seq)
            if t is dict:
                seq = list(seq.keys())
            elif t is not list and t is not tuple and t is not range and t is not str:
                raise _Fault(f"'{t.__name__}' object is not iterable")
            for x in seq:
                charge()
                assign(env, x)
                r = body(env)
                if r is not None:
                    if r is _BREAK:
                        return None
                    if r is _CONTINUE:
                        continue
                    return r
            return None

        return run

    def s_Assign(self, s, cost):
        val = self.expr(s.value)
        assigners = [self.assigner(t) for t in s.targets]
        if len(assigners) == 1:
            a = assigners[0]

            def run(env):
                a(env, val(env))
                return None
        else:
            def run(env):
                v = val(env)
                for a in assigners:
                    a(env, v)
                return None
        return run

    def s_AugAssign(self, s, cost):
        op = _BINOPS[type(s.op)]
        val = self.expr(s.value)
        t = s.target
        if isinstance(t, ast.Name):
            load = self.expr(ast.copy_location(ast.Name(id=t.id, ctx=ast.Load()), t))
            name = t.id

            def run(env):
                env[name] = op(load(env), val(env))
                return None
        else:
            obj = self.expr(t.value)
            key = self.expr(t.slice)

            def run(env):
                o = obj(env)
                k = key(env)
                cur = _getitem(o, k)
                _setitem(o, k, op(cur, val(env)))
                return None
        return run

    def assigner(self, t: ast.expr) -> Callable:
        if isinstance(t, ast.Name):
            name = t.id

            def a(env, v):
                env[name] = v

            return a
        if isinstance(t, ast.Subscript):
            obj = self.expr(t.value)
            key = self.expr(t.slice)

            def a(env, v):
                _setitem(obj(env), key(env), v)

            return a
        names = [e.id for e in t.elts]  # Tuple / List of names
        n = len(names)

        def a(env, v):
            if type(v) not in (list, tuple):
                raise _Fault("cannot unpack non-sequence")
            if len(v) != n:
                raise _Fault(f"expected {n} values to unpack, got {len(v)}")
            for nm, x in zip(names, v):
                env[nm] = x

        return a

    # ------------------------------------------------------- expressions
    def expr(self, e: ast.expr) -> Callable:
        return getattr(self, "e_" + type(e).__name__)(e)

    def e_Constant(self, e):
        v = e.value
        return lambda env: v

    def e_Name(self, e):
        name = e.id
        g = self.g
        b = BUILTINS

        def load(env):
            try:
                return env[name]
            except KeyError:
                pass
            try:
                return g[name]
            except KeyError:
                pass
            try:
                return b[name]
            except KeyError:
                raise _Fault(f"name '{name}' is not defined") from None

        return load

    def e_Attribute(self, e):  # only math.<const|func> survives validation
        v = MATH_TABLE[e.attr]
        return lambda env: v

    def e_BinOp(self, e):
        op = _BINOPS[type(e.op)]
        left = self.expr(e.left)
        right = self.expr(e.right)
        return lambda env: op(left(env), right(env))

    def e_UnaryOp(self, e):
        f = self.expr(e.operand)
        if isinstance(e.op, ast.Not):
            return lambda env: not f(env)
        if isinstance(e.op, ast.USub):
            def neg(env):
                v = f(env)
                t = type(v)
                if t is float:
                    return -v
                if t is int or t is bool:
                    return _chk_int(-v)
                raise _Fault(f"bad operand type for unary -: '{t.__name__}'")
            return neg

        def pos(env):
            return _num(f(env))

        return pos

    def e_BoolOp(self, e):
        fs = tuple(self.expr(v) for v in e.values)
        if isinstance(e.op, ast.And):
            def run_and(env):
                v = None
                for f in fs:
                    v = f(env)
                    if not v:
                        return v
                return v
            return run_and

        def run_or(env):
            v = None
            for f in fs:
                v = f(env)
                if v:
                    return v
            return v

        return run_or

    def e_Compare(self, e):
        left = self.expr(e.left)
        ops = tuple(_CMPOPS[type(o)] for o in e.ops)
        comps = tuple(self.expr(c) for c in e.comparators)
        if len(ops) == 1:
            op0 = ops[0]
            c0 = comps[0]
            return lambda env: op0(left(env), c0(env))

        def run(env):
            a = left(env)
            for op, c in zip(ops, comps):
                b = c(env)
                if not op(a, b):
                    return False
                a = b
            return True

        return run

    def e_IfExp(self, e):
        test = self.expr(e.test)
        body = self.expr(e.body)
        orelse = self.expr(e.orelse)
        return lambda env: body(env) if test(env) else orelse(env)

    def e_Subscript(self, e):
        obj = self.expr(e.value)
        key = self.expr(e.slice)
        return lambda env: _getitem(obj(env), key(env))

    def e_List(self, e):
        fs = tuple(self.expr(x) for x in e.elts)
        if len(fs) > MAX_COLLECTION_LEN:
            raise _Fault(f"collection longer than {MAX_COLLECTION_LEN} elements")
        return lambda env: [f(env) for f in fs]

    def e_Tuple(self, e):
        fs = tuple(self.expr(x) for x in e.elts)
        if len(fs) > MAX_COLLECTION_LEN:
            raise _Fault(f"collection longer than {MAX_COLLECTION_LEN} elements")
        return lambda env: tuple(f(env) for f in fs)

    def e_Dict(self, e):
        ks = tuple(self.expr(k) for k in e.keys)
        vs = tuple(self.expr(v) for v in e.values)
        if len(ks) > MAX_COLLECTION_LEN:
            raise _Fault(f"collection longer than {MAX_COLLECTION_LEN} elements")
        pairs = tuple(zip(ks, vs))

        def build(env):
            d = {}
            for k, v in pairs:
                kk = k(env)
                if type(kk) in (list, dict):
                    raise _Fault("unhashable dict key")
                d[kk] = v(env)
            return d

        return build

    def e_Call(self, e):
        args = tuple(self.expr(a) for a in e.args)
        kwargs = tuple((kw.arg, self.expr(kw.value)) for kw in e.keywords)
        f = e.func
        st = self.st
        if isinstance(f, ast.Attribute):
            if isinstance(f.value, ast.Name) and f.value.id == "math":
                fn = MATH_TABLE[f.attr]
                if kwargs:
                    raise _Fault("builtins do not take keyword arguments")
                return lambda env: _call_builtin(fn, [a(env) for a in args])
            obj = self.expr(f.value)
            meth = f.attr
            if kwargs:
                raise _Fault("methods do not take keyword arguments")
            return lambda env: _call_method(obj(env), meth, [a(env) for a in args])
        name = f.id
        load = self.e_Name(f)

        def call(env):
            fn = load(env)
            argv = [a(env) for a in args]
            if type(fn) is UserFunction:
                kw = {k: v(env) for k, v in kwargs}
                return _call_user(fn, argv, kw, st)
            if callable(fn) and id(fn) in _BUILTIN_IDS:
                if kwargs:
                    raise _Fault(f"{name}() does not take keyword arguments")
                return _call_builtin(fn, argv)
            raise _Fault(f"'{name}' is not callable")

        return call

    # --------------------------------------------------------- functions
    def function(self, fn: ast.FunctionDef) -> UserFunction:
        params = tuple(a.arg for a in fn.args.args)
        defaults_src = fn.args.defaults
        body = self.block(fn.body)
        uf = UserFunction(fn.name, params, (), body, self.st, fn.lineno)
        # defaults evaluated lazily at module init (see Program)
        uf._default_exprs = None if not defaults_src else tuple(self.expr(d) for d in defaults_src)
        return uf


def _call_user(fn, argv, kw, st):
    params = fn.params
    n = len(params)
    if kw:
        argv = list(argv)
        for i in range(len(argv), n):
            p = params[i]
            if p in kw:
                argv.append(kw.pop(p))
            else:
                break
        if kw:
            raise _Fault(f"{fn.name}() got unexpected keyword argument(s): {', '.join(kw)}")
    na = len(argv)
    if na < n:
        nd = len(fn.defaults)
        if na < n - nd:
            raise _Fault(f"{fn.name}() missing {n - na} required positional argument(s)")
        argv = list(argv) + list(fn.defaults[nd - (n - na):])
    elif na > n:
        raise _Fault(f"{fn.name}() takes {n} positional argument(s) but {na} were given")
    st.depth += 1
    if st.depth > MAX_RECURSION:
        st.depth -= 1
        raise _Fault(f"maximum recursion depth ({MAX_RECURSION}) exceeded")
    env = dict(zip(params, argv))
    try:
        r = fn.body(env)
    finally:
        st.depth -= 1
    if type(r) is _Ret:
        return r.v
    return None


def _call_builtin(fn, argv):
    try:
        r = fn(*argv)
    except _Fault:
        raise
    except TypeError as exc:
        raise _Fault(f"bad arguments: {exc}") from None
    except (ValueError, OverflowError, ZeroDivisionError) as exc:
        raise _Fault(f"math error: {exc}") from None
    if type(r) is int:
        _chk_int(r)
    return r


def _call_method(obj, meth, argv):
    t = type(obj)
    if t is dict:
        if meth == "get":
            if not 1 <= len(argv) <= 2:
                raise _Fault("get() takes 1 or 2 arguments")
            k = argv[0]
            if type(k) in (list, dict):
                raise _Fault("unhashable dict key")
            return obj.get(k, argv[1] if len(argv) == 2 else None)
        if meth == "keys" and not argv:
            return list(obj.keys())
        if meth == "values" and not argv:
            return list(obj.values())
        if meth == "items" and not argv:
            return [(k, v) for k, v in obj.items()]
        if meth == "pop" and 1 <= len(argv) <= 2:
            k = argv[0]
            if type(k) in (list, dict):
                raise _Fault("unhashable dict key")
            if len(argv) == 2:
                return obj.pop(k, argv[1])
            if k not in obj:
                raise _Fault(f"KeyError: {k!r}")
            return obj.pop(k)
    elif t is list:
        if meth == "append" and len(argv) == 1:
            if len(obj) >= MAX_COLLECTION_LEN:
                raise _Fault(f"collection longer than {MAX_COLLECTION_LEN} elements")
            obj.append(argv[0])
            return None
        if meth == "pop" and len(argv) <= 1:
            if not obj:
                raise _Fault("pop from empty list")
            if argv:
                i = argv[0]
                if type(i) is not int:
                    raise _Fault("list index must be an integer")
                if not -len(obj) <= i < len(obj):
                    raise _Fault("pop index out of range")
                return obj.pop(i)
            return obj.pop()
    raise _Fault(f"'{t.__name__}' object has no method '{meth}' with {len(argv)} argument(s)")


def _getitem(o, k):
    t = type(o)
    if t is dict:
        if type(k) in (list, dict):
            raise _Fault("unhashable dict key")
        try:
            return o[k]
        except KeyError:
            raise _Fault(f"KeyError: {k!r}") from None
    if t is list or t is tuple or t is str or t is range:
        if type(k) is not int and type(k) is not bool:
            raise _Fault("index must be an integer")
        try:
            return o[k]
        except IndexError:
            raise _Fault("index out of range") from None
    raise _Fault(f"'{t.__name__}' object is not subscriptable")


def _setitem(o, k, v):
    t = type(o)
    if t is dict:
        if type(k) in (list, dict):
            raise _Fault("unhashable dict key")
        if k not in o and len(o) >= MAX_COLLECTION_LEN:
            raise _Fault(f"collection longer than {MAX_COLLECTION_LEN} elements")
        o[k] = v
        return
    if t is list:
        if type(k) is not int and type(k) is not bool:
            raise _Fault("index must be an integer")
        try:
            o[k] = v
        except IndexError:
            raise _Fault("index out of range") from None
        return
    raise _Fault(f"'{t.__name__}' object does not support item assignment")


# ----------------------------------------------------------- operators

def _add(a, b):
    try:
        v = a + b
    except TypeError:
        raise _Fault(f"unsupported operand types for +: '{type(a).__name__}' and '{type(b).__name__}'") from None
    t = type(v)
    if t is int:
        return _chk_int(v)
    if t is str or t is list or t is tuple:
        return _chk_len(v)
    if t is dict:  # pragma: no cover
        raise _Fault("cannot add dicts")
    return v


def _sub(a, b):
    try:
        v = a - b
    except TypeError:
        raise _Fault(f"unsupported operand types for -: '{type(a).__name__}' and '{type(b).__name__}'") from None
    if type(v) is int:
        return _chk_int(v)
    return v


def _mul(a, b):
    ta, tb = type(a), type(b)
    if ta in (str, list, tuple) or tb in (str, list, tuple):
        seq, n = (a, b) if ta in (str, list, tuple) else (b, a)
        if type(n) is not int and type(n) is not bool:
            raise _Fault("can only multiply sequences by an integer")
        cap = MAX_STR_LEN if type(seq) is str else MAX_COLLECTION_LEN
        if n > 0 and len(seq) * n > cap:
            raise _Fault(f"sequence repetition longer than {cap}")
        return seq * n
    try:
        v = a * b
    except TypeError:
        raise _Fault(f"unsupported operand types for *: '{ta.__name__}' and '{tb.__name__}'") from None
    if type(v) is int:
        return _chk_int(v)
    return v


def _div(a, b):
    a = _num(a)
    b = _num(b)
    if b == 0:
        raise _Fault("division by zero")
    return a / b


def _floordiv(a, b):
    a = _num(a)
    b = _num(b)
    if b == 0:
        raise _Fault("division by zero")
    v = a // b
    return _chk_int(v) if type(v) is int else v


def _mod(a, b):
    a = _num(a)
    b = _num(b)
    if b == 0:
        raise _Fault("modulo by zero")
    return a % b


def _powop(a, b):
    try:
        return _pow(a, b)
    except ZeroDivisionError:
        raise _Fault("zero to a negative power") from None
    except OverflowError:
        raise _Fault("numeric overflow in **") from None


_BINOPS = {
    ast.Add: _add, ast.Sub: _sub, ast.Mult: _mul, ast.Div: _div,
    ast.FloorDiv: _floordiv, ast.Mod: _mod, ast.Pow: _powop,
}


def _cmp(fn, sym):
    def run(a, b):
        try:
            return fn(a, b)
        except TypeError:
            raise _Fault(f"'{sym}' not supported between '{type(a).__name__}' and '{type(b).__name__}'") from None
    return run


def _in(a, b):
    t = type(b)
    if t is dict:
        if type(a) in (list, dict):
            raise _Fault("unhashable dict key")
        return a in b
    if t in (list, tuple, range):
        return a in b
    if t is str:
        if type(a) is not str:
            raise _Fault("'in <string>' requires string as left operand")
        return a in b
    raise _Fault(f"argument of type '{t.__name__}' is not iterable")


_CMPOPS = {
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
    ast.Lt: _cmp(lambda a, b: a < b, "<"),
    ast.LtE: _cmp(lambda a, b: a <= b, "<="),
    ast.Gt: _cmp(lambda a, b: a > b, ">"),
    ast.GtE: _cmp(lambda a, b: a >= b, ">="),
    ast.In: _in,
    ast.NotIn: lambda a, b: not _in(a, b),
}


# -------------------------------------------------------------- program

class Program:
    """A compiled, sandboxed VM program.

    `run(telem, mem, op_budget, mem_limit_bytes)` calls the entry function and
    returns its result. `mem` is mutated in place. `ops_used_last` holds the
    ops of the most recent call and `ops_total` accumulates across calls until
    `reset_counters()`.
    """

    def __init__(self, source: str, tree: ast.Module, entry: str, field: str = "source"):
        from .errors import CompileError

        self.source = source
        self.entry = entry
        self.field = field
        self._tree = tree
        self._lock = threading.Lock()
        self.ops_used_last = 0
        self.ops_total = 0
        self._st = _State()
        self._globals: dict[str, Any] = {}
        comp = _Compiler(self._st, self._globals)
        init_stmts: list[tuple[ast.Assign, Callable]] = []
        try:
            for node in tree.body:
                if isinstance(node, ast.FunctionDef):
                    self._globals[node.name] = comp.function(node)
                elif isinstance(node, ast.Assign):
                    init_stmts.append((node, comp.stmt(node)))
        except _Fault as exc:
            raise CompileError(str(exc), None, field) from None
        # module init: constants, then function defaults
        st = self._st
        st.ops, st.limit, st.depth = 0, MODULE_INIT_OPS, 0
        try:
            for node, f in init_stmts:
                f(self._globals)
            for v in list(self._globals.values()):
                if type(v) is UserFunction and v._default_exprs:
                    v.defaults = tuple(d(self._globals) for d in v._default_exprs)
        except _Fault as exc:
            raise CompileError(f"module initialisation failed: {exc}", st.line or None, field) from None
        except RecursionError:
            raise CompileError("module initialisation failed: nesting too deep", st.line or None, field) from None
        self._entry_fn = self._globals.get(entry)
        if type(self._entry_fn) is not UserFunction:
            raise CompileError(f"missing top-level entry point: def {entry}(telem, mem):", None, field)

    @property
    def size_bytes(self) -> int:
        return len(self.source.encode("utf-8"))

    def fork(self) -> "Program":
        """Return an independent copy (separate op counters, safe for another thread)."""
        return Program(self.source, self._tree, self.entry, self.field)

    def reset_counters(self) -> None:
        self.ops_total = 0
        self.ops_used_last = 0

    def run(self, telem: dict, mem: dict, op_budget: int, mem_limit_bytes: int | None = None) -> Any:
        with self._lock:
            st = self._st
            st.ops = 0
            st.limit = op_budget
            st.depth = 0
            st.line = self._entry_fn.lineno
            try:
                result = _call_user(self._entry_fn, [telem, mem], None, st)
            except _Fault as exc:
                self._account()
                raise VmError(str(exc), st.line or None) from None
            except RecursionError:
                self._account()
                raise VmError("expression nesting too deep", st.line or None) from None
            except (TypeError, ValueError, ArithmeticError, KeyError, IndexError, AttributeError) as exc:
                self._account()
                raise VmError(f"runtime error: {exc}", st.line or None) from None
            self._account()
            if mem_limit_bytes is not None:
                size = estimate_size(mem)
                if size > mem_limit_bytes:
                    raise VmError(f"persistent mem exceeds {mem_limit_bytes} bytes ({size} B)", None)
            return result

    def _account(self) -> None:
        self.ops_used_last = self._st.ops
        self.ops_total += self._st.ops
