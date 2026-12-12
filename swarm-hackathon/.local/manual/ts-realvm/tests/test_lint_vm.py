from pathlib import Path

import pytest

from tools.lint_vm import lint_source, main

ROOT = Path(__file__).resolve().parent.parent
GOOD = "import math\n\ndef step(telem, mem):\n    x = telem.get('alt_m', 0.0)\n    a = [1, 2]\n    return {'throttle': clamp(x, 0.0, 1.0)}\n"


def test_good_script_passes():
    assert lint_source(GOOD, "step") == []


@pytest.mark.parametrize("snippet,needle", [
    ("    if x is None:\n        pass\n", "is / is not"),
    ("    f = lambda q: q\n", "lambda"),
    ("    try:\n        pass\n    except Exception:\n        pass\n", "try/except"),
    ("    x //= 2\n", "augmented"),
    ("    y = [i for i in range(3)]\n", "comprehensions"),
    ("    s = f'{x}'\n", "f-strings"),
    ("    y = [1, 2][0:1]\n", "slices"),
    ("    global z\n", "global"),
    ("    del x\n", "del"),
    ("    assert x\n", "assert"),
    ("    print(x)\n", "unknown function print"),
    ("    x = telem.__class__\n", "dunder"),
    ("    l = []\n    l.append(1)\n", "--allow-methods"),
    ("    with x:\n        pass\n", "with"),
    ("    y = undefined_name + 1\n", "undefined name"),
    ("    y = max(1, 2, key=abs)\n", "keyword"),
    # real-server rules (2026-12-12)
    ("    a, b = 1, 2\n", "tuples are not supported"),
    ("    return x, x\n", "tuples are not supported"),
    ("    y = [1] + [2]\n", "arithmetic on a list"),
    ("    y = 'a' + 'b'\n", "arithmetic on a list"),
    ("    s = '''doc'''\n", "triple-quoted"),
])
def test_forbidden_constructs(snippet, needle):
    src = "def step(telem, mem):\n    x = 1.0\n" + snippet + "    return {}\n"
    errs = lint_source(src, "step")
    assert errs and any(needle in e for e in errs), errs


def test_imports_and_entry_and_size():
    assert any("only 'import math'" in e for e in lint_source("import os\ndef step(t, m):\n    return {}\n"))
    assert any("from ... import" in e for e in lint_source("from math import sin\ndef step(t, m):\n    return {}\n"))
    assert any("Missing top-level entry point" in e for e in lint_source("def other(t, m):\n    return {}\n", "step"))
    big = "def step(telem, mem):\n    return {}\n" + "#" * 25_000 + "\n"
    assert any("exceeds 24,576" in e for e in lint_source(big))


def test_all_team_scripts_pass(capsys):
    assert main(["--all"]) == 0
    out = capsys.readouterr().out
    assert out.count("OK:") >= 6


def test_cli_prints_ok(capsys):
    assert main([str(ROOT / "flight_sw/ascent_v1.py"), "step"]) == 0
    assert capsys.readouterr().out.startswith("OK:")


def test_module_docstring_rejected():
    errs = lint_source('"""doc"""\ndef step(telem, mem):\n    return {}\n', "step")
    assert any("triple-quoted" in e for e in errs), errs


def test_runtime_rejects_list_and_string_arithmetic_and_missing_keys():
    from sim.vm_exec import Program, VmError
    cases = {
        "log = mem.get('log', [])\n    new = telem.get('ev', [])\n    log = log + new\n": "requires numbers, got list",
        "x = mem.get('x', [])\n    y = telem.get('ev', [])\n    x += y\n": "requires numbers, got list",
        "a = telem.get('s', '')\n    b = a + a\n": "requires numbers, got str",
        "y = mem['lk']\n": "KeyError",
    }
    for body, needle in cases.items():
        src = "def step_site(telem, mem):\n    " + body + "    return {}\n"
        with pytest.raises(VmError) as exc:
            Program(src, "step_site", "site").run({"ev": [1], "s": "x"})
        assert needle in str(exc.value), (body, str(exc.value))
    ok = Program("def step_site(telem, mem):\n    a = 1.5\n    a += 2\n    return {'v': a * 2 - 1 / 4 + True}\n",
                 "step_site", "site").run({})
    assert ok == {"v": 7.75}
