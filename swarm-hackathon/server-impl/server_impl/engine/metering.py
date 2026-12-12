"""Quotas, fees and rate limits.

Documented (docs_protocol §2–3, docs_flight-vm §4):
* Free snapshots: 2 compact pulls / 16 ticks, 1 full pull / 32 ticks.
* Overage: compact $150–$5,000, full $2,500–$25,000, up to 90% off with active comms_relay bandwidth.
* HITL stands: Semaphore(2) per company, 16 runs / 10 ticks, $2,000 flight / $750 autonomy, 402 if cash < fee.
* 429 body for HTTP rate limiting: {"error": "rate_limited", "retry_after_seconds": 1} + Retry-After: 1.

INVENTED: the exact overage escalation (doubling per extra pull inside the window,
capped at the documented maximum), the relay discount (30% per active comms_relay
module, max 90%), and the token-bucket size (RATE_LIMIT_RPS / RATE_LIMIT_BURST).
"""

from __future__ import annotations

import time

from .state import Company

COMPACT_FREE_PER_16 = 2
FULL_FREE_PER_32 = 1
COMPACT_FEE_MIN, COMPACT_FEE_MAX = 150.0, 5_000.0
FULL_FEE_MIN, FULL_FEE_MAX = 2_500.0, 25_000.0
HITL_MAX_CONCURRENT = 2
HITL_RUNS_PER_WINDOW = 16
HITL_WINDOW_TICKS = 10
FLIGHT_STAND_FEE = 2_000.0
AUTONOMY_STAND_FEE = 750.0


class QuotaError(Exception):
    def __init__(self, status: int, body: dict, headers: dict | None = None):
        super().__init__(body.get("error"))
        self.status = status
        self.body = body
        self.headers = headers or {}


def take_rate_token(co: Company, rps: float, burst: float) -> None:
    now = time.monotonic()
    co.rl_tokens = min(burst, co.rl_tokens + (now - co.rl_last) * rps)
    co.rl_last = now
    if co.rl_tokens < 1.0:
        raise QuotaError(429, {"error": "rate_limited", "retry_after_seconds": 1}, {"Retry-After": "1"})
    co.rl_tokens -= 1.0


def relay_discount(world, co: Company) -> float:
    relays = 0
    for a in co.assemblies.values():
        if a.status == "wreck" or a.in_transit:
            continue
        bp = co.blueprints.get(a.blueprint_id, {})
        for m in bp.get("modules") or []:
            kind = m if isinstance(m, str) else m.get("kind")
            if kind == "comms_relay":
                relays += 1 if isinstance(m, str) else int(m.get("count", 1))
    return min(0.9, 0.3 * relays)


def snapshot_fee(world, co: Company, full: bool) -> float:
    """Fee for the next snapshot pull (0 when inside the free allowance). Does not record."""
    if full:
        window = co.full_pulls
        free, lo, hi = FULL_FREE_PER_32, FULL_FEE_MIN, FULL_FEE_MAX
    else:
        window = co.compact_pulls
        free, lo, hi = COMPACT_FREE_PER_16, COMPACT_FEE_MIN, COMPACT_FEE_MAX
    used = len(window)
    if used < free:
        return 0.0
    over = used - free
    fee = min(hi, lo * (2 ** over))
    return round(fee * (1.0 - relay_discount(world, co)), 2)


def charge_snapshot(world, co: Company, full: bool) -> float:
    fee = snapshot_fee(world, co, full)
    if fee > 0 and co.cash < fee:
        raise QuotaError(402, {"error": "payment_required", "message": f"DSN downlink fee ${fee:,.2f} exceeds cash",
                               "fee_usd": fee})
    co.cash -= fee
    co.dsn_fees_paid_usd += fee
    (co.full_pulls if full else co.compact_pulls).append(world.tick)
    return fee


def hitl_admit(world, co: Company, fee: float) -> None:
    """Admission control for a HITL stand run (does not charge)."""
    if co.hitl_inflight >= HITL_MAX_CONCURRENT:
        raise QuotaError(429, {"error": "hitl_concurrency", "message": "Semaphore(2): two stand runs already in flight",
                               "retry_after_seconds": 1}, {"Retry-After": "1"})
    if len(co.hitl_runs) >= HITL_RUNS_PER_WINDOW:
        oldest = co.hitl_runs[0]
        retry = max(1, oldest + HITL_WINDOW_TICKS - world.tick)
        raise QuotaError(429, {"error": "hitl_quota", "message": "16 runs / 10 ticks quota exhausted",
                               "retry_after_ticks": retry})
    if co.cash < fee:
        raise QuotaError(402, {"error": "payment_required",
                               "message": f"cash ${co.cash:,.2f} below stand fee ${fee:,.2f}", "fee_usd": fee})
