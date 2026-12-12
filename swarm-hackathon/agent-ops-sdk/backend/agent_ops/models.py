"""Pydantic models for what agents return (validated) and what the service stores.

Schemas follow reports/agent-orchestration-spec.md s4 (card) and s5 (plan). LLM output is parsed leniently
(synonyms for enums, numbers given as strings) but anything structurally wrong is a validation error, which
triggers ONE repair call; a second failure marks the run `invalid`.
"""
from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

KINDS = ("opportunity", "risk", "finding", "prediction", "plan_request")
CATEGORIES = ("market", "contract", "flight_ops", "competitor", "survey", "transfer_window", "comms", "finance", "infra")
URGENCIES = ("now", "lt_60_ticks", "lt_600_ticks", "background")
URGENCY_WEIGHT = {"now": 4.0, "lt_60_ticks": 3.0, "lt_600_ticks": 2.0, "background": 1.0}
URGENCY_DEFAULT_TTL = {"now": 30, "lt_60_ticks": 60, "lt_600_ticks": 600, "background": 1800}

CARD_STATUSES = ("new", "ranked", "planned", "awaiting_approval", "approved", "rejected", "executing", "done",
                 "failed", "expired", "invalid")
OPEN_CARD_STATUSES = ("new", "ranked", "planned", "awaiting_approval")
PLAN_STATUSES = ("awaiting_approval", "approved", "rejected", "expired", "invalid", "executing", "done", "failed",
                 "aborted")

_URG_SYN = {"immediate": "now", "urgent": "now", "critical": "now", "high": "lt_60_ticks", "soon": "lt_60_ticks",
            "medium": "lt_600_ticks", "normal": "lt_600_ticks", "low": "background", "none": "background",
            "lt_30_ticks": "now", "lt60": "lt_60_ticks", "lt600": "lt_600_ticks"}
_CAT_SYN = {"markets": "market", "contracts": "contract", "rfp": "contract", "rfps": "contract", "flight": "flight_ops",
            "flightops": "flight_ops", "ops": "flight_ops", "competitors": "competitor", "rivals": "competitor",
            "economy": "finance", "credit": "finance", "transfer": "transfer_window", "infrastructure": "infra",
            "p2p": "contract", "weather": "flight_ops"}


def _num(v: Any) -> Any:
    if isinstance(v, str):
        s = v.strip().replace(",", "").replace("$", "").replace("_", "")
        m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*([kKmM]?)", s)
        if m:
            x = float(m.group(1))
            return x * {"k": 1e3, "K": 1e3, "m": 1e6, "M": 1e6}.get(m.group(2), 1)
    return v


class Lenient(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Evidence(Lenient):
    source: str = Field(min_length=1, max_length=200)            # endpoint / packet kind / table
    db_ref: str = Field(min_length=1, max_length=200)            # e.g. "macro_curves:tick=812,market=orbital_compute"
    field: str | None = None
    value: Any = None
    observed_tick: int | None = None

    @field_validator("observed_tick", mode="before")
    @classmethod
    def _tick(cls, v):
        v = _num(v)
        return int(v) if isinstance(v, (int, float)) else None


class Estimate(Lenient):
    est_nev_delta_usd: float = 0.0
    p_success: float = Field(0.5, ge=0, le=1)
    cost_usd: float = 0.0
    downside_usd: float = 0.0
    time_to_value_ticks: int | None = None

    @field_validator("est_nev_delta_usd", "cost_usd", "downside_usd", mode="before")
    @classmethod
    def _n(cls, v):
        v = _num(v)
        return 0.0 if v is None else v

    @field_validator("p_success", mode="before")
    @classmethod
    def _p(cls, v):
        v = _num(v)
        if v is None:
            return 0.5
        if isinstance(v, (int, float)) and v > 1:
            v = v / 100          # "80" or 80 -> 0.8
        return v

    @field_validator("time_to_value_ticks", mode="before")
    @classmethod
    def _ttv(cls, v):
        v = _num(v)
        return int(v) if isinstance(v, (int, float)) else None

    @model_validator(mode="after")
    def _downside_sign(self):
        if self.downside_usd > 0:
            self.downside_usd = -self.downside_usd
        return self


class CardDraft(Lenient):
    kind: Literal[KINDS] = "opportunity"
    category: Literal[CATEGORIES]
    title: str = Field(min_length=3, max_length=200)
    summary: str = Field(min_length=3, max_length=1200)
    recommended_action: str = Field("", max_length=600)
    evidence: list[Evidence] = Field(min_length=1, max_length=12)
    proposed_actions: list[dict] = Field(default_factory=list, max_length=64)
    estimate: Estimate = Field(default_factory=Estimate)
    confidence: float = Field(0.5, ge=0, le=1)
    urgency: Literal[URGENCIES] = "lt_600_ticks"
    expires_in_ticks: int | None = None
    dedupe_key: str = Field(min_length=3, max_length=160)

    @field_validator("urgency", mode="before")
    @classmethod
    def _u(cls, v):
        if isinstance(v, str):
            v = v.strip().lower()
            return _URG_SYN.get(v, v)
        return v

    @field_validator("category", mode="before")
    @classmethod
    def _c(cls, v):
        if isinstance(v, str):
            v = v.strip().lower()
            return _CAT_SYN.get(v, v)
        return v

    @field_validator("kind", mode="before")
    @classmethod
    def _k(cls, v):
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, v):
        v = _num(v)
        if isinstance(v, (int, float)) and v > 1:
            v = v / 100
        return v

    @field_validator("expires_in_ticks", mode="before")
    @classmethod
    def _exp(cls, v):
        v = _num(v)
        return int(v) if isinstance(v, (int, float)) and v > 0 else None

    @field_validator("proposed_actions", mode="before")
    @classmethod
    def _acts(cls, v):
        if v is None:
            return []
        if isinstance(v, dict):
            return [v]
        return v


class MonitorOutput(Lenient):
    cards: list[CardDraft] = Field(default_factory=list, max_length=6)
    notes: str | None = None


class StepDraft(Lenient):
    step_name: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,60}$")
    target_tick: int | None = None
    preconditions: list[str] = Field(default_factory=list)
    actions: list[dict] = Field(min_length=1, max_length=64)
    confirm: dict | None = None

    @field_validator("target_tick", mode="before")
    @classmethod
    def _tt(cls, v):
        v = _num(v)
        return int(v) if isinstance(v, (int, float)) else None


class PlanDraft(Lenient):
    title: str = Field(min_length=3, max_length=200)
    card_ids: list[str] = Field(default_factory=list)
    idea_id: str | None = None
    mission_id: str | None = None
    rationale: str = Field("", max_length=4000)
    steps: list[StepDraft] = Field(min_length=1, max_length=12)
    spend_cap_usd: float | None = None
    abort_if: list[str] = Field(default_factory=list)
    expires_in_ticks: int | None = None
    est_nev_delta_usd: float | None = None
    downside_usd: float | None = None

    @field_validator("spend_cap_usd", "est_nev_delta_usd", "downside_usd", mode="before")
    @classmethod
    def _n(cls, v):
        return _num(v)

    @field_validator("expires_in_ticks", mode="before")
    @classmethod
    def _e(cls, v):
        v = _num(v)
        return int(v) if isinstance(v, (int, float)) and v > 0 else None


class RankItem(Lenient):
    card_id: str
    rank: int
    note: str = ""


class CoordinatorOutput(Lenient):
    ranking: list[RankItem] = Field(default_factory=list, max_length=25)
    plans: list[PlanDraft] = Field(default_factory=list, max_length=4)
    memo: str = Field("", max_length=3000)


# ---------------------------------------------------------------- JSON extraction from model text
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> Any:
    """Parse the first JSON object in model output (handles ```json fences and leading prose)."""
    if text is None:
        raise ValueError("empty output")
    t = text.strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    m = _FENCE.search(t)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except json.JSONDecodeError:
            pass
    start = t.find("{")
    if start < 0:
        raise ValueError("no JSON object in output")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(t)):
        ch = t[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(t[start:i + 1])
    raise ValueError("unterminated JSON object in output")


def card_score(estimate: dict, urgency: str) -> float:
    """Board sort key: expected value x urgency weight (EV = est_nev_delta * p_success)."""
    ev = float(estimate.get("est_nev_delta_usd") or 0) * float(estimate.get("p_success") or 0)
    return ev * URGENCY_WEIGHT.get(urgency, 1.0)


def coordinator_key(estimate: dict) -> float:
    """Spec s7 coordinator shortlist key: est_nev_delta * p_success / max(1, cost)."""
    return (float(estimate.get("est_nev_delta_usd") or 0) * float(estimate.get("p_success") or 0)
            / max(1.0, float(estimate.get("cost_usd") or 0)))
