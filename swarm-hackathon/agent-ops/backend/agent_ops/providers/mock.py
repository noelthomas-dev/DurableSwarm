"""Deterministic mock provider for tests and offline UI work.

Default behaviour reads the JSON context in the user prompt and answers like a (very simple) agent:
  market_analyst   one card per market whose price moved <= -5% vs the reference tick (dedupe key per market)
  contracts_scout  one card for the open RFP with the fewest bids and the closest deadline
  coordinator      ranks candidate cards by EV and drafts one plan per idea / focus card (send_comms)
  others           no cards
`script` can override: {agent: [text, text, ...]} returned in order (then falls back to the default).
Token counts are len(text)//4 so the ledger math is checkable.
"""
from __future__ import annotations

import json

from ..models import extract_json
from . import LLMRequest, LLMResult


def _ctx(user: str) -> dict:
    try:
        return extract_json(user)
    except ValueError:
        return {}


class MockProvider:
    name = "mock"

    def __init__(self, script: dict[str, list[str]] | None = None, delay_s: float = 0.0):
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.delay_s = delay_s
        self.calls: list[LLMRequest] = []

    async def complete(self, req: LLMRequest) -> LLMResult:
        import asyncio
        self.calls.append(req)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if self.script.get(req.agent):
            text = self.script[req.agent].pop(0)
        else:
            text = json.dumps(self._default(req))
        prompt = req.system + req.user + "".join(m.get("content", "") for m in req.history)
        return LLMResult(text=text, input_tokens=len(prompt) // 4, output_tokens=len(text) // 4,
                         model=req.model, stop_reason="stop")

    def _default(self, req: LLMRequest) -> dict:
        ctx = _ctx(req.user)
        tick = ctx.get("tick", 0)
        dig = ctx.get("digest", {})
        if req.agent == "market_analyst":
            cards = []
            for m in dig.get("price_moves", []):
                if m.get("change_pct") is not None and m["change_pct"] <= -5:
                    cards.append({
                        "kind": "opportunity", "category": "market",
                        "title": f"{m['market']} price fell {m['change_pct']:.1f}% in {m.get('window_ticks', 30)} ticks",
                        "summary": "Price drop implies new supply; re-check our capacity plan before adding more.",
                        "recommended_action": "Hold new capacity in this market; compare with other markets.",
                        "evidence": [{"source": "GET /v1/market/macro", "db_ref": m.get("_ref", "macro_curves"),
                                      "field": "current_price", "value": m.get("price_now"), "observed_tick": tick}],
                        "proposed_actions": [],
                        "estimate": {"est_nev_delta_usd": 50000, "p_success": 0.6, "cost_usd": 0,
                                     "downside_usd": 0, "time_to_value_ticks": 60},
                        "confidence": 0.6, "urgency": "lt_600_ticks",
                        "dedupe_key": f"market:{m['market']}:price_drop"})
            return {"cards": cards}
        if req.agent == "contracts_scout":
            rfps = [r for r in dig.get("open_rfps", []) if r.get("status") == "open"]
            if not rfps:
                return {"cards": []}
            r = sorted(rfps, key=lambda x: (x.get("bid_count") or 0, x.get("ticks_to_bid_deadline") or 1e9))[0]
            return {"cards": [{
                "kind": "opportunity", "category": "contract",
                "title": f"Low-competition RFP {r['rfp_id']} ({r.get('bid_count', 0)} bids)",
                "summary": f"{r.get('title', '')}; ceiling ${r.get('ceiling_usd', 0):,.0f}.",
                "recommended_action": "Bid at 0.95x ceiling if we can deliver.",
                "evidence": [{"source": "GET /v1/rfps", "db_ref": r.get("_ref", f"rfps:rfp_id={r['rfp_id']}"),
                              "field": "bid_count", "value": r.get("bid_count"), "observed_tick": tick}],
                "proposed_actions": [{"kind": "submit_rfp_bid", "rfp_id": r["rfp_id"],
                                      "ask_payout": round(0.95 * float(r.get("ceiling_usd") or 0), 2)}],
                "estimate": {"est_nev_delta_usd": 0.3 * float(r.get("ceiling_usd") or 0), "p_success": 0.5,
                             "cost_usd": 0, "downside_usd": -0.1 * float(r.get("ceiling_usd") or 0)},
                "confidence": 0.5, "urgency": "lt_60_ticks", "dedupe_key": f"contract:{r['rfp_id']}:bid"}]}
        if req.agent == "coordinator":
            cands = ctx.get("candidate_cards", [])
            ranked = sorted(cands, key=lambda c: -float((c.get("estimate") or {}).get("est_nev_delta_usd") or 0))
            ranking = [{"card_id": c["card_id"], "rank": i + 1, "note": "mock rank by EV"} for i, c in enumerate(ranked)]
            plans = []
            for idea in ctx.get("ideas", []):
                plans.append({"title": f"Plan for idea: {idea['text'][:60]}", "idea_id": idea["idea_id"],
                              "rationale": "mock plan", "steps": [{"step_name": "announce", "preconditions": [],
                              "actions": [{"kind": "send_comms", "topic": "agent-ops", "body": "[ack] " + idea["text"][:80]}]}],
                              "spend_cap_usd": 0, "abort_if": ["cash_usd < 300000"], "expires_in_ticks": 300})
            focus = ctx.get("focus")
            if focus and focus.get("card_id"):
                plans.append({"title": f"Plan for {focus['card_id']}", "card_ids": [focus["card_id"]],
                              "rationale": "mock plan for the card a human asked about",
                              "steps": [{"step_name": "notify", "preconditions": ["cash_usd >= 0"],
                                         "actions": [{"kind": "send_comms", "topic": "agent-ops",
                                                      "body": "agent-ops looking at " + focus["card_id"]}]}],
                              "abort_if": [], "expires_in_ticks": 300})
            return {"ranking": ranking, "plans": plans, "memo": "mock coordinator memo"}
        return {"cards": []}

    async def aclose(self):
        return None
