"""mission-control CLI.

  python -m mission_control serve            API on MC_PORT (8200) and the same app on MC_UI_PORT (8201)
  python -m mission_control register NAME    POST /v1/register with SPACERACE_PASSCODE; saves token to MC_TOKEN_FILE
  python -m mission_control use-token TOKEN  verify a given sr-... token via whoami and save it to MC_TOKEN_FILE
  python -m mission_control whoami           GET /v1/company/whoami with the configured token
  python -m mission_control status           ingestor health from a running service (GET :8200/api/health)

serve with no token and MC_AUTO_REGISTER_NAME set registers that company once (SPACERACE_PASSCODE) and stores
the token in MC_TOKEN_FILE. Practice only: on match day register once by hand and pass SPACERACE_API_TOKEN.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys

import httpx

from .client import GameClient, register
from .config import load_settings


def _save_token(path, token: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token + "\n")
    os.chmod(path, 0o600)


async def _serve() -> None:
    import uvicorn

    from .api import create_app

    s = load_settings()
    auto = os.environ.get("MC_AUTO_REGISTER_NAME", "").strip()
    if not s.token and auto:
        # practice convenience (docker compose): register once, keep the token in MC_TOKEN_FILE (a volume)
        body = await register(s, auto)
        _save_token(s.token_file, body["token"])
        s.token = body["token"]
        logging.getLogger("mission_control").warning("auto-registered %s as %s; token saved to %s", auto, body["company_id"], s.token_file)
    app = create_app(s)
    ui_port = int(os.environ.get("MC_UI_PORT", "8201"))
    servers = [uvicorn.Server(uvicorn.Config(app, host=s.host, port=s.port, log_level="info", lifespan="on"))]
    if ui_port and ui_port != s.port:
        # same app object, second listener: the UI on 8201 calls /api on its own origin; lifespan runs once (8200)
        servers.append(uvicorn.Server(uvicorn.Config(app, host=s.host, port=ui_port, log_level="warning", lifespan="off")))
    await asyncio.gather(*(srv.serve() for srv in servers))


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=os.environ.get("MC_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    ap = argparse.ArgumentParser(prog="mission-control")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve")
    r = sub.add_parser("register")
    r.add_argument("name")
    r.add_argument("--member", action="append", default=[])
    r.add_argument("--passcode", default=None, help="defaults to $SPACERACE_PASSCODE")
    r.add_argument("--force", action="store_true", help="overwrite an existing token file")
    u = sub.add_parser("use-token")
    u.add_argument("token")
    sub.add_parser("whoami")
    st = sub.add_parser("status")
    st.add_argument("--url", default=os.environ.get("MC_API", "http://localhost:8200"))
    args = ap.parse_args(argv)
    s = load_settings()

    if args.cmd == "serve":
        asyncio.run(_serve())
        return 0
    if args.cmd == "register":
        if s.token_file.exists() and not args.force:
            print(f"refusing: {s.token_file} already holds a token (registration is not idempotent; use --force)", file=sys.stderr)
            return 2
        body = asyncio.run(register(s, args.name, args.passcode, args.member))
        _save_token(s.token_file, body["token"])
        print(json.dumps({k: v for k, v in body.items() if k != "token"}, indent=2))
        print(f"token saved to {s.token_file}")
        return 0
    if args.cmd == "use-token":
        s.token = args.token

        async def check():
            c = GameClient(s)
            try:
                return await c.get("/v1/company/whoami")
            finally:
                await c.close()

        who = asyncio.run(check())
        _save_token(s.token_file, args.token)
        print(f"token OK for {who.get('company_id')} ({who.get('name')}); saved to {s.token_file}")
        return 0
    if args.cmd == "whoami":
        async def who():
            c = GameClient(s)
            try:
                return await c.get("/v1/company/whoami")
            finally:
                await c.close()

        print(json.dumps(asyncio.run(who()), indent=2))
        return 0
    if args.cmd == "status":
        h = httpx.get(f"{args.url}/api/health", timeout=5).json()
        ing = h["ingestor"]
        keys = ("state", "stream_epoch", "last_seq", "server_latest_seq", "seq_lag", "last_tick", "packets_per_sec",
                "last_packet_age_s", "inserted", "duplicates", "gaps_detected", "gap_seqs_unrecoverable", "reconnects", "epoch_resets")
        for k in keys:
            print(f"{k:24} {ing.get(k)}")
        print(f"{'dsn':24} {ing.get('dsn')}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
