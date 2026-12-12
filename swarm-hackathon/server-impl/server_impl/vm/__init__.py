"""Deterministic Python-subset onboard VM (docs_flight-vm §1).

Public API:
    compile_program(source, entry="step", field="source") -> Program
    Program.run(telem, mem, op_budget, mem_limit_bytes) -> result
    CompileError, VmError
and the documented budgets below.
"""

from .compiler import MAX_SOURCE_BYTES, compile_program, validate_source
from .errors import CompileError, VmError
from .interpreter import MAX_COLLECTION_LEN, MAX_RECURSION, Program, estimate_size

FLIGHT_OPS_PER_STEP = 4_000
FLIGHT_OPS_PER_FLIGHT = 12_000_000
FLIGHT_MEM_BYTES = 65_536
SITE_OPS_PER_TICK = 2_400
SITE_MEM_BYTES = 16_384

__all__ = [
    "compile_program", "validate_source", "Program", "CompileError", "VmError", "estimate_size",
    "MAX_SOURCE_BYTES", "MAX_COLLECTION_LEN", "MAX_RECURSION",
    "FLIGHT_OPS_PER_STEP", "FLIGHT_OPS_PER_FLIGHT", "FLIGHT_MEM_BYTES", "SITE_OPS_PER_TICK", "SITE_MEM_BYTES",
]
