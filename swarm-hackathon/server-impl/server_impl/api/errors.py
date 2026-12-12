"""JSON error helpers and exception handlers.

* `ApiError(status, body, headers)` -> JSONResponse with that exact body.
* Request validation failures return **400** `{"error": "bad_request", ...}` (the real server uses Rust
  serde with deny_unknown_fields, so FastAPI's default 422 is replaced).
* Unmatched paths return JSON 404 `{"error": "not_found", "path": ..., "hint": ...}` (docs_protocol §1.3).
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(self, status: int, body: dict, headers: dict | None = None):
        super().__init__(body.get("error"))
        self.status = status
        self.body = body
        self.headers = headers or {}


def bad_request(message: str, error: str = "bad_request", **extra) -> ApiError:
    return ApiError(400, {"error": error, "message": message, **extra})


def _clean_errors(errs: list) -> list[dict]:
    out = []
    for e in errs:
        loc = [str(x) for x in e.get("loc", [])]
        out.append({"loc": ".".join(loc), "type": e.get("type"), "msg": e.get("msg")})
    return out


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return JSONResponse(exc.body, status_code=exc.status, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errs = _clean_errors(exc.errors())
        unknown = [e for e in errs if e["type"] == "extra_forbidden"]
        msg = ("unknown field(s): " + ", ".join(e["loc"] for e in unknown)) if unknown else (
            "; ".join(f"{e['loc']}: {e['msg']}" for e in errs[:5]))
        return JSONResponse({"error": "bad_request", "message": msg, "details": errs[:50]}, status_code=400)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404:
            return JSONResponse({"error": "not_found", "path": request.url.path,
                                 "hint": "Check GET /v1/openapi.json or GET /v1/schema for valid routes."}, status_code=404)
        if exc.status_code == 405:
            return JSONResponse({"error": "method_not_allowed", "path": request.url.path,
                                 "message": f"{request.method} not allowed"}, status_code=405)
        body = exc.detail if isinstance(exc.detail, dict) else {"error": "http_error", "message": str(exc.detail)}
        return JSONResponse(body, status_code=exc.status_code, headers=getattr(exc, "headers", None))
