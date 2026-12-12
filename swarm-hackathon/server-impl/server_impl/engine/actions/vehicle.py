"""Vehicle & Blueprint Engineering (3 actions): register_blueprint, design_parametric_vehicle, delete_blueprint."""

from __future__ import annotations

from ..world import ActionError
from .common import dump, v

MAX_BLUEPRINTS = 80


def _norm_modules(mods) -> list[dict]:
    out = []
    for m in mods or []:
        if isinstance(m, str) or hasattr(m, "value"):
            out.append({"kind": v(m), "count": 1})
        elif isinstance(m, dict):
            out.append({"kind": v(m.get("kind")), "count": int(m.get("count", 1))})
        else:
            d = dump(m)
            out.append({"kind": d.get("kind"), "count": int(d.get("count", 1))})
    return out


def _check_cap(co):
    if len(co.blueprints) >= MAX_BLUEPRINTS:
        raise ActionError(f"blueprint cap reached ({MAX_BLUEPRINTS})")


def register_blueprint(world, co, a):
    _check_cap(co)
    frame = v(a.frame)
    mods = _norm_modules(a.modules)
    dry = 0.0
    cost = 0.0
    vac = frame == "frame_shipyard"
    bom: dict[str, float] = {}
    for m in [{"kind": frame, "count": 1}] + mods:
        spec = world.modules.get(m["kind"])
        if spec is None:
            raise ActionError(f"unknown module kind '{m['kind']}'")
        dry += float(spec.get("dry_mass_t", 0.0)) * m["count"]
        cost += float(spec.get("build_cost_usd", 0.0)) * m["count"]
        vac = vac or bool(spec.get("vacuum_only"))
        for com, t in (spec.get("bom") or {}).items():
            bom[com] = bom.get(com, 0.0) + t * m["count"]
    bp_id = world.new_id("bp")
    co.blueprints[bp_id] = {
        "blueprint_id": bp_id, "id": bp_id, "name": a.name, "kind": "modular", "frame": frame, "modules": mods, "stages": [],
        "dry_mass_t": round(dry, 3), "vacuum_only": vac, "build_cost_usd": round(cost, 2), "bom": bom,
        "stage1_cost_share": 0.0, "created_tick": world.tick,
    }
    return {"summary": f"Registered modular blueprint {a.name} ({bp_id}, {dry:.1f} t dry, ${cost:,.0f})",
            "created_id": bp_id}


def design_parametric_vehicle(world, co, a):
    _check_cap(co)
    from ...physics.propulsion import finalize_parametric_blueprint
    spec = dump(a)
    spec.pop("kind", None)
    spec["modules"] = _norm_modules(spec.get("modules"))
    try:
        bp = finalize_parametric_blueprint(spec)
    except (ValueError, KeyError) as e:
        raise ActionError(str(e))
    bp_id = world.new_id("bp")
    bp["blueprint_id"] = bp_id
    bp["id"] = bp_id
    bp["name"] = a.name
    bp["kind"] = "parametric"
    bp["created_tick"] = world.tick
    co.blueprints[bp_id] = bp
    return {"summary": (f"Designed {a.name} ({bp_id}): {len(bp.get('stages') or [])} stages, "
                        f"{bp.get('dry_mass_t', 0):.1f} t dry, vacuum_only={bp.get('vacuum_only')}, "
                        f"${bp.get('build_cost_usd', 0):,.0f}"),
            "created_id": bp_id}


def delete_blueprint(world, co, a):
    bp = world.blueprint(co, a.blueprint_id)
    bp_id = bp["blueprint_id"]
    if any(x.blueprint_id == bp_id for x in co.assemblies.values()) or any(k.blueprint_id == bp_id for k in co.kits.values()):
        raise ActionError(f"blueprint {bp_id} is in use")
    del co.blueprints[bp_id]
    return {"summary": f"Deleted blueprint {bp_id}"}


HANDLERS = {
    "register_blueprint": register_blueprint,
    "design_parametric_vehicle": design_parametric_vehicle,
    "delete_blueprint": delete_blueprint,
}
