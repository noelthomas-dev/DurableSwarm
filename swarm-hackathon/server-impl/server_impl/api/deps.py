"""Request dependencies: world access, team auth, rate limiting, admin/broadcast plane guard.

Team credentials (docs_protocol §1.1): `Authorization: Bearer sr-...`, `X-API-Key: sr-...`, or `?token=sr-...`.
Broadcast & admin plane (§1.3): admin token or Stage Pass (`sr-watch-...`); any team token gets 403.
"""

from __future__ import annotations

from fastapi import Depends, Request

from ..engine.metering import QuotaError, take_rate_token
from ..engine.state import Company
from ..engine.world import World
from .errors import ApiError


async def get_world(request: Request) -> World:
    return request.app.state.world


def extract_token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    key = request.headers.get("x-api-key")
    if key:
        return key.strip()
    tok = request.query_params.get("token")
    return tok.strip() if tok else None


def _rate_limit(world: World, co: Company) -> None:
    try:
        take_rate_token(co, world.settings.rate_limit_rps, world.settings.rate_limit_burst)
    except QuotaError as e:
        raise ApiError(e.status, e.body, e.headers)


async def require_company(request: Request, world: World = Depends(get_world)) -> Company:
    tok = extract_token(request)
    if not tok:
        raise ApiError(401, {"error": "unauthorized", "message": "Missing Bearer sr-... token (Authorization, X-API-Key or ?token=)"})
    co = world.company_by_token(tok)
    if co is None:
        raise ApiError(401, {"error": "unauthorized", "message": "Invalid team token"})
    _rate_limit(world, co)
    return co


async def optional_company(request: Request, world: World = Depends(get_world)) -> Company | None:
    tok = extract_token(request)
    co = world.company_by_token(tok) if tok else None
    if co is not None:
        _rate_limit(world, co)
    return co


def _plane_check(request: Request, world: World, allow_stage_pass: bool) -> str:
    tok = extract_token(request)
    if not tok:
        raise ApiError(401, {"error": "unauthorized", "message": "Admin token or Stage Pass required"})
    if tok == world.settings.admin_token:
        return "admin"
    if allow_stage_pass and tok.startswith("sr-watch-") and tok == world.settings.stage_pass:
        return "stage_pass"
    if tok.startswith("sr-"):
        raise ApiError(403, {"error": "forbidden", "message": "Team tokens cannot access the broadcast/admin plane"})
    raise ApiError(401, {"error": "unauthorized", "message": "Invalid admin token"})


async def require_admin(request: Request, world: World = Depends(get_world)) -> str:
    return _plane_check(request, world, allow_stage_pass=False)


async def require_broadcast(request: Request, world: World = Depends(get_world)) -> str:
    return _plane_check(request, world, allow_stage_pass=True)
