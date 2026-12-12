"""Validate proposed actions against the match server's action JSON schema (GET /v1/schema, strict:
additionalProperties=false, `docs_actions.txt`) and plan preconditions against the controller's grammar.

At boot we try to fetch the live schema; otherwise we use the vendored snapshot data/server_schema.json.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import httpx
from jsonschema import Draft202012Validator

log = logging.getLogger("agent_ops.actions")
VENDORED = Path(__file__).parent / "data" / "server_schema.json"


class ActionValidator:
    def __init__(self, schema_doc: dict, source: str):
        self.source = source
        acts = schema_doc["actions"]
        self.notes: dict[str, str] = {}
        if isinstance(acts, list):
            self.notes = {a["kind"]: str(a.get("notes") or "") for a in acts if a.get("kind") and a.get("notes")}
            # real match server: actions = [{kind, fields: {name: "type text"}, required: [...], notes}] -> JSON schemas
            defs = {}
            for a in acts:
                k = a.get("kind")
                if not k:
                    continue
                props = {"kind": {"const": k}}
                props.update({f: {"x-type": str(t)} for f, t in (a.get("fields") or {}).items()})
                defs[k] = {"type": "object", "properties": props, "required": list(a.get("required") or ["kind"]),
                           "additionalProperties": False}
            acts = {"$defs": defs, "discriminator": {"mapping": {k: f"#/$defs/{k}" for k in defs}}}
        self.defs = acts["$defs"]
        self.mapping = {k: v.split("/")[-1] for k, v in acts["discriminator"]["mapping"].items()}
        self.kinds = sorted(self.mapping)
        self.domains = schema_doc.get("action_domains", {})
        self._validators: dict[str, Draft202012Validator] = {}

    @classmethod
    def load(cls, server_url: str | None = None) -> "ActionValidator":
        if server_url:
            try:
                import os
                tok = os.environ.get("SPACERACE_API_TOKEN", "")
                # with the site password gate on, /v1/schema needs the team token (docs_protocol 1.2)
                r = httpx.get(f"{server_url}/v1/schema", timeout=5,
                              headers={"Authorization": f"Bearer {tok}"} if tok else None)
                r.raise_for_status()
                return cls(r.json(), f"{server_url}/v1/schema")
            except Exception as exc:  # noqa: BLE001 - fall back to the vendored copy
                log.warning("schema fetch failed (%s); using vendored snapshot", exc)
        return cls(json.loads(VENDORED.read_text()), "vendored data/server_schema.json")

    def _validator(self, kind: str) -> Draft202012Validator:
        v = self._validators.get(kind)
        if v is None:
            schema = {"$defs": self.defs, "$ref": f"#/$defs/{self.mapping[kind]}"}
            v = Draft202012Validator(schema)
            self._validators[kind] = v
        return v

    def validate(self, action) -> str | None:
        """None if valid, else a short error string."""
        if not isinstance(action, dict):
            return f"action is not an object: {action!r:.80}"
        kind = action.get("kind")
        if kind not in self.mapping:
            return f"unknown action kind {kind!r}"
        errs = sorted(self._validator(kind).iter_errors(action), key=lambda e: list(e.path))
        if not errs:
            return None
        e = errs[0]
        where = ".".join(str(p) for p in e.path) or "(root)"
        return f"{kind}: {where}: {e.message[:200]}"

    def normalize(self, actions: list) -> list:
        """Fix common LLM shapes before strict validation: {"submit_rfp_bid": {...}} or {"action": "x", ...} ->
        {"kind": "submit_rfp_bid", ...}. Field names/values are never guessed beyond that."""
        out = []
        for a in actions or []:
            if isinstance(a, dict) and "kind" not in a:
                if len(a) == 1:
                    (k, v), = a.items()
                    if k in self.mapping and isinstance(v, dict):
                        a = {"kind": k, **v}
                for alt in ("action", "type", "action_kind"):
                    if isinstance(a, dict) and a.get(alt) in self.mapping and "kind" not in a:
                        a = {"kind": a[alt], **{x: y for x, y in a.items() if x != alt}}
            out.append(a)
        return out

    def validate_all(self, actions: list) -> str | None:
        for i, a in enumerate(actions or []):
            err = self.validate(a)
            if err:
                return f"action[{i}] {err}"
        return None

    def _type(self, sch: dict) -> str:
        if "x-type" in sch:
            return sch["x-type"].split(" (")[0][:40]
        if "$ref" in sch:
            ref = self.defs.get(sch["$ref"].split("/")[-1], {})
            if "enum" in ref:
                vals = ref["enum"]
                return "|".join(map(str, vals[:8])) + ("|..." if len(vals) > 8 else "")
            return self._type(ref)
        if "anyOf" in sch:
            ts = [self._type(x) for x in sch["anyOf"] if x.get("type") != "null"]
            return "|".join(ts) if ts else "null"
        if "enum" in sch:
            return "|".join(map(str, sch["enum"][:8]))
        t = sch.get("type")
        if t == "object":
            ap = sch.get("additionalProperties")
            key = "commodity" if "propertyNames" in sch else "str"
            return "{" + key + ": " + (self._type(ap) if isinstance(ap, dict) else "any") + "}"
        if t == "array":
            return "[" + self._type(sch.get("items", {})) + "]"
        return {"string": "str", "number": "num", "integer": "int", "boolean": "bool"}.get(t, t or "any")

    def schema_for(self, kind: str) -> dict | None:
        """The schema slice for one action kind (the agent_sdk `get_action_schema` tool): its JSON schema with the
        referenced $defs inlined one level, the compact field line, and the server notes when it has any."""
        if kind not in self.mapping:
            return None
        d = self.defs[self.mapping[kind]]
        refs = {}
        for v in (d.get("properties") or {}).values():
            for r in [v.get("$ref")] + [x.get("$ref") for x in v.get("anyOf") or [] if isinstance(x, dict)]:
                if r:
                    name = r.split("/")[-1]
                    refs[name] = self.defs.get(name)
        out = {"kind": kind, "fields": self.summary_for_prompt([kind]), "json_schema": d}
        if refs:
            out["referenced_defs"] = refs
        if self.notes.get(kind):
            out["notes"] = self.notes[kind]
        return out

    def summary_for_prompt(self, kinds: list[str] | None = None) -> str:
        """Compact field list per action kind for prompts: kind(field*: type, ...). * = required."""
        out = []
        for k in (kinds or self.kinds):
            d = self.defs[self.mapping[k]]
            req = set(d.get("required", []))
            fields = [f"{f}{'*' if f in req else ''}: {self._type(v)}" for f, v in d.get("properties", {}).items()
                      if f != "kind"]
            out.append(f"{k}({', '.join(fields)})")
        return "\n".join(out)


# ------------------------------------------------------------------ controller precondition grammar
# Mirrors team-sample/controller/plans.py (FIELDS, _CMP, _RCPT, _TWICE). Anything else is rejected before handoff.
FIELDS = {"cash_usd", "tick", "credit_debt", "in_transit_count", "home_weather.clearance",
          "home_weather.wind_shear_ms", "home_weather.lightning_risk"}
_CMP = re.compile(r"^\s*([a-z_.]+)\s*(>=|<=|==|!=|>|<)\s*(-?\d+(?:\.\d+)?|'[^']*'|\"[^\"]*\")\s*$")
_RCPT = re.compile(r"^\s*receipt\(([A-Za-z0-9_.:-]+)\)\.ok\s*$")
_TWICE = re.compile(r"^\s*any step receipt ok\s*=\s*false twice\s*$")
GRAMMAR_DOC = ("<field> <op> <literal> with field in {" + ", ".join(sorted(FIELDS)) + "}, op in >= <= > < == !=, "
               "literal a number or 'string'; or receipt(<earlier step_name>).ok; abort_if may also use "
               "'any step receipt ok=false twice'.")


def check_expr(expr: str, *, allow_twice: bool = False, steps_before: set[str] | None = None) -> str | None:
    if not isinstance(expr, str):
        return f"expression is not a string: {expr!r:.60}"
    m = _CMP.match(expr)
    if m:
        return None if m.group(1) in FIELDS else f"unknown field {m.group(1)!r} in {expr!r}"
    m = _RCPT.match(expr)
    if m:
        if steps_before is not None and m.group(1) not in steps_before:
            return f"receipt({m.group(1)}) does not name an earlier step"
        return None
    if allow_twice and _TWICE.match(expr):
        return None
    return f"unsupported expression {expr!r} (grammar: {GRAMMAR_DOC})"
