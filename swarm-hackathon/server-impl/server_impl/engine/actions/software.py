"""Onboard Flight & Edge Site Software (6 actions).

upload_flight_software / upload_site_autonomy compile through the sandboxed VM
(`server_impl.vm`) at execution time; compile errors become failed receipts.
"""

from __future__ import annotations

from ..state import Program
from ..world import ActionError
from .common import v

MAX_FLIGHT_PROGRAMS = 48
MAX_SITE_PROGRAMS = 32


def _compile(source: str, entry: str, field: str = "source"):
    from ...vm import CompileError, compile_program
    try:
        return compile_program(source, entry, field=field)
    except CompileError as e:
        line = getattr(e, "line", None)
        raise ActionError(f"compile_error ({field}{', line ' + str(line) if line else ''}): {e}")


def find_program(store: dict, ref: str) -> Program:
    if ref in store:
        return store[ref]
    matches = [p for p in store.values() if p.name == ref]
    if not matches:
        raise ActionError(f"unknown program '{ref}'")
    return max(matches, key=lambda p: (p.uploaded_tick, p.program_id))


def upload_flight_software(world, co, a):
    if len(co.flight_programs) >= MAX_FLIGHT_PROGRAMS:
        raise ActionError(f"flight program cap reached ({MAX_FLIGHT_PROGRAMS})")
    compiled = _compile(a.source, "step")
    pid = world.new_id("gnc")
    co.flight_programs[pid] = Program(program_id=pid, name=a.name, kind="flight", phase=v(a.phase), source=a.source,
                                      compiled=compiled, uploaded_tick=world.tick)
    return {"summary": f"Compiled flight program {a.name} ({pid}) for phase {v(a.phase)} ({len(a.source.encode())} B)",
            "created_id": pid}


def bind_flight_software(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    prog = find_program(co.flight_programs, a.program_id)
    phase = v(a.phase)
    if prog.phase != phase:
        raise ActionError(f"program {prog.program_id} was compiled for phase {prog.phase}, not {phase}")
    asm.flight_software[phase] = prog.program_id
    return {"summary": f"Bound {prog.program_id} ({prog.name}) to {asm.assembly_id} for {phase}",
            "created_id": prog.program_id}


def delete_flight_software(world, co, a):
    prog = find_program(co.flight_programs, a.program_id)
    users = [x.assembly_id for x in co.assemblies.values() if prog.program_id in x.flight_software.values()]
    if users:
        raise ActionError(f"program {prog.program_id} is bound to {', '.join(users)}")
    del co.flight_programs[prog.program_id]
    return {"summary": f"Deleted flight program {prog.program_id}"}


def upload_site_autonomy(world, co, a):
    if len(co.site_programs) >= MAX_SITE_PROGRAMS:
        raise ActionError(f"site program cap reached ({MAX_SITE_PROGRAMS})")
    compiled = _compile(a.source, "step_site")
    pid = world.new_id("edge")
    co.site_programs[pid] = Program(program_id=pid, name=a.name, kind="site", phase=None, source=a.source,
                                    compiled=compiled, uploaded_tick=world.tick)
    return {"summary": f"Compiled site autonomy {a.name} ({pid})", "created_id": pid}


def bind_site_autonomy(world, co, a):
    asm = world.find_assembly(co, a.assembly_id)
    prog = find_program(co.site_programs, a.program_id)
    asm.site_program = prog.program_id
    asm.site_mem = {}
    asm.latched = False
    return {"summary": f"Bound site autonomy {prog.program_id} to {asm.assembly_id}", "created_id": prog.program_id}


def delete_site_autonomy(world, co, a):
    prog = find_program(co.site_programs, a.program_id)
    for x in co.assemblies.values():
        if x.site_program == prog.program_id:
            x.site_program = None
    del co.site_programs[prog.program_id]
    return {"summary": f"Deleted site program {prog.program_id} and unbound referencing assemblies"}


HANDLERS = {
    "upload_flight_software": upload_flight_software,
    "bind_flight_software": bind_flight_software,
    "delete_flight_software": delete_flight_software,
    "upload_site_autonomy": upload_site_autonomy,
    "bind_site_autonomy": bind_site_autonomy,
    "delete_site_autonomy": delete_site_autonomy,
}
