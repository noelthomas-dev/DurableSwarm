"""VM error types.

CompileError -> HTTP 400 `compile_error` (field + line reported, $0 charged).
VmError      -> runtime failure inside step()/step_site() (op budget, recursion,
                memory, type errors ...). Flights end with outcome `vm_error`;
                site autonomy latches the previous actuator commands.
"""

from __future__ import annotations


class CompileError(Exception):
    def __init__(self, message: str, line: int | None = None, field: str = "source"):
        super().__init__(message)
        self.message = message
        self.line = line
        self.field = field

    def to_dict(self) -> dict:
        return {"error": "compile_error", "message": self.message, "line": self.line, "field": self.field}

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        where = f" (line {self.line})" if self.line else ""
        return f"{self.field}: {self.message}{where}"


class VmError(Exception):
    def __init__(self, message: str, line: int | None = None):
        super().__init__(message)
        self.message = message
        self.line = line

    def to_dict(self) -> dict:
        return {"error": "vm_error", "message": self.message, "line": self.line}

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        where = f" at line {self.line}" if self.line else ""
        return f"{self.message}{where}"
