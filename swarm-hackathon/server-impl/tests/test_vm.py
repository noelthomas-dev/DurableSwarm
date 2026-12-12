"""Grammar, sandbox and budget tests for the Python-subset VM (docs_flight-vm §1)."""

import math
import time

import pytest

from server_impl.vm import (
    FLIGHT_MEM_BYTES, FLIGHT_OPS_PER_STEP, MAX_SOURCE_BYTES, SITE_OPS_PER_TICK, CompileError, VmError, compile_program,
)


def wrap(body: str) -> str:
    return "def step(telem, mem):\n" + "\n".join("    " + line for line in body.splitlines()) + "\n"


def run(src, telem=None, mem=None, budget=FLIGHT_OPS_PER_STEP, mem_limit=FLIGHT_MEM_BYTES, entry="step"):
    p = compile_program(src, entry)
    return p.run(telem if telem is not None else {}, mem if mem is not None else {}, budget, mem_limit)


# --------------------------------------------------------------- rejected grammar
REJECTED = [
    ("is", wrap("return {'x': telem is None}"), "is / is not"),
    ("is not", wrap("return {'x': telem is not None}"), "is / is not"),
    ("lambda", wrap("f = lambda x: x\nreturn {}"), "lambda"),
    ("class", "class A:\n    pass\n" + wrap("return {}"), "class"),
    ("try", wrap("try:\n    x = 1\nexcept Exception:\n    x = 2\nreturn {}"), "try"),
    ("try-finally", wrap("try:\n    x = 1\nfinally:\n    x = 2\nreturn {}"), "try"),
    ("with", wrap("with telem:\n    pass\nreturn {}"), "with"),
    ("global", wrap("global X\nreturn {}"), "global"),
    ("nonlocal", "def step(telem, mem):\n    def g():\n        nonlocal telem\n    return {}\n", None),
    ("del", wrap("x = 1\ndel x\nreturn {}"), "del"),
    ("assert", wrap("assert True\nreturn {}"), "assert"),
    ("yield", wrap("yield 1"), "yield"),
    ("floordiv-aug", wrap("x = 7\nx //= 2\nreturn {}"), "//="),
    ("mod-aug", wrap("x = 7\nx %= 2\nreturn {}"), "%="),
    ("pow-aug", wrap("x = 7\nx **= 2\nreturn {}"), "**="),
    ("from-import", "from math import sin\n" + wrap("return {}"), "from ... import"),
    ("import os", "import os\n" + wrap("return {}"), "only 'import math'"),
    ("import as", "import math as m\n" + wrap("return {}"), "only 'import math'"),
    ("listcomp", wrap("return {'x': [i for i in range(3)]}"), "comprehension"),
    ("genexp", wrap("return {'x': sum(i for i in range(3))}"), "generator"),
    ("fstring", wrap("return {'x': f'{telem}'}"), "f-string"),
    ("slice", wrap("x = [1, 2, 3]\nreturn {'x': x[0:1]}"), "slice"),
    ("set", wrap("return {'x': {1, 2}}"), "set"),
    ("starred", wrap("f(*telem)"), "starred"),
    ("walrus", wrap("if (n := 3) > 2:\n    pass\nreturn {}"), "walrus"),
    ("raise", wrap("raise ValueError('x')"), "raise"),
    ("dunder name", wrap("return {'x': __import__('os')}"), "dunder"),
    ("dunder attr", wrap("return {'x': telem.__class__}"), "private attribute"),
    ("open attr", wrap("return {'x': telem.update({})}"), "not allowed"),
    ("bitop", wrap("return {'x': 3 & 1}"), "BitAnd"),
    ("matmul", wrap("return {'x': telem @ mem}"), "MatMult"),
    ("decorator", "@x\n" + wrap("return {}"), "decorator"),
    ("nested def", "def step(telem, mem):\n    def g():\n        return 1\n    return {}\n", "nested"),
    ("math other", "import math\n" + wrap("return {'x': math.factorial(3)}"), "not available"),
    ("math w/o import", wrap("return {'x': math.pi}"), "import math"),
    ("for-else", wrap("for i in range(2):\n    pass\nelse:\n    pass\nreturn {}"), "else"),
    ("annotation", wrap("x: int = 1\nreturn {}"), "annotated"),
    ("async", "async def step(telem, mem):\n    return {}\n", None),
    ("missing entry", "def stepper(telem, mem):\n    return {}\n", "missing top-level entry point"),
    ("wrong arity", "def step(telem):\n    return {}\n", "exactly two"),
    ("syntax", "def step(telem, mem)\n    return {}\n", "syntax error"),
    ("bytes", wrap("return {'x': b'abc'}"), "constant"),
    ("module stmt", "x = 1\nfor i in range(3):\n    pass\n" + wrap("return {}"), "module level"),
]


@pytest.mark.parametrize("name,src,needle", REJECTED, ids=[r[0] for r in REJECTED])
def test_rejected_constructs(name, src, needle):
    with pytest.raises(CompileError) as ei:
        compile_program(src)
    if needle:
        assert needle.lower() in ei.value.message.lower(), ei.value.message
    assert ei.value.field == "source"


def test_compile_error_reports_line_and_field():
    src = "def step(telem, mem):\n    x = 1\n    return {'a': telem is None}\n"
    with pytest.raises(CompileError) as ei:
        compile_program(src, field="script")
    assert ei.value.line == 3
    assert ei.value.field == "script"
    assert ei.value.to_dict()["error"] == "compile_error"


def test_size_cap():
    filler = "# " + "x" * 100 + "\n"
    src = wrap("return {}") + filler * (MAX_SOURCE_BYTES // len(filler) + 1)
    assert len(src.encode()) > MAX_SOURCE_BYTES
    with pytest.raises(CompileError, match="24,576"):
        compile_program(src)
    ok = wrap("return {}") + filler * ((MAX_SOURCE_BYTES - 200) // len(filler))
    compile_program(ok)


# --------------------------------------------------------------- accepted grammar
def test_full_supported_grammar():
    src = '''
import math
"""docstring"""
GAIN = 0.5
LIMITS = [1, 2, 3]

def helper(a, b=2):
    return a * b, a + b

def step(telem, mem):
    x, y = helper(telem["v"])
    z = helper(1, b=3)
    n = mem.get("n", 0) + 1
    mem["n"] = n
    acc = 0
    i = 0
    while i < 10:
        i += 1
        if i == 2:
            continue
        elif i > 7:
            break
        else:
            pass
        acc += i
    for k in range(3):
        acc -= 1
    for item in LIMITS:
        acc *= 1
    total = 0.0
    total /= 1.0
    lst = [1, 2]
    lst.append(3)
    d = {"a": 1, "b": 2}
    keys = d.keys()
    vals = d.values()
    its = d.items()
    popped = d.pop("a")
    ok = (1 < 2 <= 3) and not False or None
    tern = 1 if x > 3 else 0
    member = ("a" in {"a": 1}) and (5 not in lst)
    s = "ab" + "cd"
    return {
        "x": x, "y": y, "z": z, "n": n, "acc": acc, "len": len(lst), "keys": keys, "vals": vals,
        "its": its, "popped": popped, "ok": ok, "tern": tern, "member": member, "s": s,
        "pi": math.pi, "tau": math.tau, "e": math.e, "sq": math.sqrt(16.0), "fl": 7 // 2, "mod": 7 % 3,
        "pw": 2 ** 10, "neg": -x, "none": telem.get("missing") == None, "nn": telem.get("v") != None,
        "b": [abs(-1), fabs(-2.0), sqrt(4.0), round(2.5), round(1.234, 2), floor(1.7), ceil(1.2), int(3.9),
              float(2), bool(0), min(3, 1, 2), max([4, 5]), sum([1, 2, 3]), clamp(5, 0, 3), hypot(3, 4),
              degrees(math.pi), radians(180.0), isnan(1.0), isinf(1.0), pow(2, 3), atan2(1.0, 1.0), log(math.e),
              log10(100.0), exp(0.0), sin(0.0), cos(0.0), tan(0.0), asin(0.0), acos(1.0), atan(0.0)],
        "gain": GAIN,
    }
'''
    mem = {}
    out = run(src, {"v": 4}, mem)
    assert out["x"] == 8 and out["y"] == 6 and out["z"] == (3, 4)
    assert out["acc"] == 3 + 4 + 5 + 6 + 7 + 1 - 3
    assert out["len"] == 3 and out["popped"] == 1 and out["s"] == "abcd"
    assert out["keys"] == ["a", "b"] and out["its"] == [("a", 1), ("b", 2)]
    assert out["none"] is True and out["nn"] is True and out["member"] is True
    assert out["fl"] == 3 and out["mod"] == 1 and out["pw"] == 1024
    assert out["b"][3] == 2 and out["b"][13] == 3 and out["b"][14] == 5.0
    assert mem == {"n": 1}
    out2 = run(src, {"v": 4}, mem)
    assert out2["n"] == 2  # mem persists across calls


def test_determinism():
    src = wrap("a = 0.1\nfor i in range(100):\n    a = a * 1.0001 + sin(a)\nreturn {'a': a}")
    p = compile_program(src)
    r1 = p.run({}, {}, 4000)
    r2 = p.run({}, {}, 4000)
    p2 = compile_program(src)
    assert r1 == r2 == p2.run({}, {}, 4000)
    assert p.ops_used_last == p2.ops_used_last > 0


# --------------------------------------------------------------- runtime limits
def test_op_budget_exhaustion():
    p = compile_program(wrap("while True:\n    pass"))
    with pytest.raises(VmError, match="op budget"):
        p.run({}, {}, FLIGHT_OPS_PER_STEP)
    assert p.ops_used_last > FLIGHT_OPS_PER_STEP
    with pytest.raises(VmError, match="op budget"):
        compile_program(wrap("for i in range(100000):\n    x = i"), ).run({}, {}, SITE_OPS_PER_TICK)


def test_recursion_limit():
    src = "def f(n):\n    return f(n + 1)\n" + wrap("return {'x': f(0)}")
    with pytest.raises(VmError, match="recursion"):
        run(src)
    ok = "def f(n):\n    if n <= 0:\n        return 0\n    return 1 + f(n - 1)\n" + wrap("return {'x': f(14)}")
    assert run(ok)["x"] == 14


def test_collection_limits():
    with pytest.raises(VmError, match="256"):
        run(wrap("x = []\nfor i in range(300):\n    x.append(i)\nreturn {}"))
    with pytest.raises(VmError, match="256"):
        run(wrap("x = [0] * 1000\nreturn {}"))
    with pytest.raises(VmError, match="256"):
        run(wrap("d = {}\nfor i in range(300):\n    d[i] = i\nreturn {}"), budget=100_000)
    assert len(run(wrap("x = [0] * 256\nreturn {'x': x}"))["x"]) == 256


def test_mem_cap():
    src = wrap("i = mem.get('i', 0)\nmem['k' + str_(i)] = 'y' * 4000\nmem['i'] = i + 1\nreturn {}").replace("str_(i)", "'a'")
    p = compile_program(wrap("for i in range(40):\n    mem[i] = 'y' * 4000\nreturn {}"))
    with pytest.raises(VmError, match="persistent mem"):
        p.run({}, {}, 100_000, FLIGHT_MEM_BYTES)
    p.run({}, {}, 100_000, None)  # no limit when not requested
    assert src  # keep variable used


def test_runtime_errors_have_lines():
    with pytest.raises(VmError) as ei:
        run("def step(telem, mem):\n    a = 1\n    return {'x': telem['missing']}\n")
    assert ei.value.line == 3 and "KeyError" in ei.value.message
    for body in ["return {'x': 1 / 0}", "return {'x': 'a' + 1}", "return {'x': sqrt(-1.0)}", "return {'x': [1][5]}",
                 "return {'x': undefined_name}", "return {'x': 2 ** 200}", "return {'x': telem.get([1])}",
                 "x = 5\nreturn x()", "return {'x': len(5)}", "return {'x': (1, 2)[0] < 'a'}"]:
        with pytest.raises(VmError):
            run(wrap(body))


def test_integer_overflow_is_vm_error():
    with pytest.raises(VmError, match="overflow"):
        run(wrap("x = 9223372036854775807\nx += 1\nreturn {}"))


# --------------------------------------------------------------- sandbox
@pytest.mark.parametrize("body", [
    "return {'x': open('/etc/passwd')}",
    "return {'x': __import__('os')}",
    "return {'x': eval('1')}",
    "return {'x': exec('1')}",
    "return {'x': getattr(telem, 'x')}",
    "return {'x': globals()}",
    "return {'x': type(telem)}",
    "return {'x': print(1)}",
    "return {'x': compile('1', 'a', 'eval')}",
])
def test_no_escape_hatches(body):
    with pytest.raises((CompileError, VmError)):
        run(wrap(body))


def test_builtin_shadowing_is_local_only():
    src = "def abs(x):\n    return 42\n" + wrap("return {'x': abs(-1)}")
    assert run(src)["x"] == 42
    assert run(wrap("return {'x': abs(-1)}"))["x"] == 1


def test_performance_1000_steps():
    src = open("server_impl/data/example_scripts/ascent_leo.py").read()
    p = compile_program(src)
    telem = {"alt_m": 50000.0, "dyn_pressure_pa": 1000.0, "max_q_limit_pa": 54000.0, "v_radial_ms": 800.0,
             "r_m": 6421000.0, "body_mu_m3_s2": 3.986004418e14, "body_radius_m": 6371000.0, "v_tangential_ms": 2000.0,
             "stage_idx": 1, "stage_fuel_t": 100.0, "fairing_attached": True, "local_g_ms2": 9.6,
             "max_thrust_kn": 1160.0, "mass_t": 120.0}
    t0 = time.perf_counter()
    mem = {}
    for _ in range(1000):
        p.run(dict(telem), mem, FLIGHT_OPS_PER_STEP)
    dt = time.perf_counter() - t0
    assert p.ops_used_last > 100
    assert dt < 1.0, f"1000 VM steps took {dt:.3f}s"
    assert math.isfinite(dt)
