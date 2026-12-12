"""Apply the real-server VM rules to a team-sample tree (argv[1]). Idempotent-ish: asserts each anchor once."""
import sys
from pathlib import Path

root = Path(sys.argv[1])


def patch(rel, pairs):
    p = root / rel
    s = p.read_text()
    for old, new in pairs:
        assert s.count(old) == 1, f"{rel}: anchor not unique/missing: {old[:70]!r}"
        s = s.replace(old, new)
    p.write_text(s)
    print("patched", rel)


patch("tools/lint_vm.py", [
    ("""Things the docs leave open, and what we chose (strict side, so the real VM can't surprise us):
  * tuple assignment / tuple return: allowed (the official cookbook skeleton uses it)""",
     """REAL-SERVER RULES (verified 2026-12-12 against the live match server; the mock accepted all of these):
  * triple-quoted strings / docstrings -> 400 compile_error "unterminated string literal". Use # comments.
  * tuples of any kind (return a, b / x, y = f() / (1, 2)) -> 400 "unexpected token Comma". Use lists + indexing.
  * arithmetic on non-numbers (list or string concatenation) -> runtime vm_fault "'+' requires numbers, got list".
    Flagged here for literal operands; sim/vm_exec.py enforces it at runtime for everything else.
  * d[k] on a missing key -> runtime KeyError (vm_fault). Use d.get(k, default); sim/vm_exec.py raises it too.

Things the docs leave open, and what we chose (strict side, so the real VM can't surprise us):"""),
    ("import ast\nimport sys\n", "import ast\nimport io\nimport sys\nimport tokenize\n"),
    ("ast.Call, ast.Name, ast.Constant, ast.List, ast.Dict, ast.Tuple, ast.Subscript,",
     "ast.Call, ast.Name, ast.Constant, ast.List, ast.Dict, ast.Subscript,"),
    ('    "Raise": "raise is not supported",',
     '    "Raise": "raise is not supported",\n'
     '    "Tuple": "tuples are not supported on the real VM (\'unexpected token Comma\'); use a list and index it",'),
    ("    methods = DOCUMENTED_METHODS",
     '''    # Real VM: triple-quoted strings do not tokenize ("unterminated string literal").
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.STRING:
                body = tok.string.lstrip("rRbBuUfF")
                if body.startswith(('"""', "\'\'\'")):
                    errs.append(f"Line {tok.start[0]}: triple-quoted strings/docstrings are not supported on the "
                                f"real VM ('unterminated string literal'); use # comments")
    except (tokenize.TokenError, IndentationError):
        pass

    methods = DOCUMENTED_METHODS'''),
    ('''        elif isinstance(node, ast.BinOp) and not isinstance(node.op, ALLOWED_BINOPS):
            errs.append(f"Line {line}: operator {type(node.op).__name__} not supported")''',
     '''        elif isinstance(node, ast.BinOp) and not isinstance(node.op, ALLOWED_BINOPS):
            errs.append(f"Line {line}: operator {type(node.op).__name__} not supported")
        elif isinstance(node, (ast.BinOp, ast.AugAssign)) and any(
                isinstance(x, (ast.List, ast.Dict, ast.JoinedStr))
                or (isinstance(x, ast.Constant) and isinstance(x.value, str))
                for x in ((node.left, node.right) if isinstance(node, ast.BinOp) else (node.value,))):
            errs.append(f"Line {line}: arithmetic on a list/dict/string is not supported on the real VM "
                        f"('+ requires numbers'); write list items by index instead")'''),
    ("                if not isinstance(t, (ast.Name, ast.Subscript, ast.Tuple)):",
     "                if not isinstance(t, (ast.Name, ast.Subscript)):"),
])

patch("sim/vm_exec.py", [
    ("Safe for our own scripts because",
     """Real-server strictness (verified 2026-12-12): arithmetic operators only accept numbers. The real VM faults with
"'+' requires numbers, got list" where Python would concatenate. _Strict rewrites every arithmetic BinOp and
AugAssign into a checked helper AFTER op counting, so op counts are unchanged. A missing dict key raises KeyError
here exactly as on the server.

Safe for our own scripts because"""),
    ("def mem_size(obj, depth: int = 0) -> int:",
     '''_OPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "//", ast.Mod: "%", ast.Pow: "**"}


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


def mem_size(obj, depth: int = 0) -> int:'''),
    ("import ast\nimport math\n", "import ast\nimport copy\nimport math\n"),
    ("""        tree = _Instrument().visit(ast.parse(source))
        ast.fix_missing_locations(tree)""",
     """        tree = _Instrument().visit(ast.parse(source))
        tree = _Strict().visit(tree)  # after counting: op budgets unchanged
        ast.fix_missing_locations(tree)"""),
    ('self.ns: dict = {"__builtins__": {}, "math": _MathNS, "_vm_tick": self._tick, "_vm_enter": self._enter}',
     'self.ns: dict = {"__builtins__": {}, "math": _MathNS, "_vm_tick": self._tick, "_vm_enter": self._enter,\n'
     '                         "_vm_arith": _vm_arith}'),
])

patch("tests/test_lint_vm.py", [
    ("    a, b = 1, 2\\n", "    a = [1, 2]\\n"),
    ('''    ("    y = max(1, 2, key=abs)\\n", "keyword"),
])''',
     '''    ("    y = max(1, 2, key=abs)\\n", "keyword"),
    # real-server rules (2026-12-12)
    ("    a, b = 1, 2\\n", "tuples are not supported"),
    ("    return x, x\\n", "tuples are not supported"),
    ("    y = [1] + [2]\\n", "arithmetic on a list"),
    ("    y = 'a' + 'b'\\n", "arithmetic on a list"),
    ("    s = \'\'\'doc\'\'\'\\n", "triple-quoted"),
])'''),
])
p = root / "tests/test_lint_vm.py"
p.write_text(p.read_text() + '''

def test_module_docstring_rejected():
    errs = lint_source(\'"""doc"""\\ndef step(telem, mem):\\n    return {}\\n\', "step")
    assert any("triple-quoted" in e for e in errs), errs


def test_runtime_rejects_list_and_string_arithmetic_and_missing_keys():
    from sim.vm_exec import Program, VmError
    cases = {
        "log = mem.get('log', [])\\n    new = telem.get('ev', [])\\n    log = log + new\\n": "requires numbers, got list",
        "x = mem.get('x', [])\\n    y = telem.get('ev', [])\\n    x += y\\n": "requires numbers, got list",
        "a = telem.get('s', '')\\n    b = a + a\\n": "requires numbers, got str",
        "y = mem['lk']\\n": "KeyError",
    }
    for body, needle in cases.items():
        src = "def step_site(telem, mem):\\n    " + body + "    return {}\\n"
        with pytest.raises(VmError) as exc:
            Program(src, "step_site", "site").run({"ev": [1], "s": "x"})
        assert needle in str(exc.value), (body, str(exc.value))
    ok = Program("def step_site(telem, mem):\\n    a = 1.5\\n    a += 2\\n    return {'v': a * 2 - 1 / 4 + True}\\n",
                 "step_site", "site").run({})
    assert ok == {"v": 7.75}
''')
print("appended tests")
