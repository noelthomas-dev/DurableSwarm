"""python -m agent_ops serve [--port 8300] [--ui-port 8301]

`serve` runs the API on --port. With --ui-port it also serves the same app (built UI + API) on a second port,
like mission-control does (8200 API / 8201 UI)."""
from __future__ import annotations

import argparse
import asyncio
import logging
import os

import uvicorn


def main() -> None:
    ap = argparse.ArgumentParser(prog="agent_ops")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("serve")
    sp.add_argument("--host", default=os.environ.get("AGENT_OPS_HOST", "0.0.0.0"))
    sp.add_argument("--port", type=int, default=int(os.environ.get("AGENT_OPS_PORT", "8300")))
    sp.add_argument("--ui-port", type=int, default=int(os.environ.get("AGENT_OPS_UI_PORT", "0")))
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    from .app import create_app
    app = create_app()

    async def run():
        servers = [uvicorn.Server(uvicorn.Config(app, host=a.host, port=a.port, log_level="warning"))]
        if a.ui_port:
            # second listener on the same app object: one engine, one LLM queue (lifespan runs once)
            cfg = uvicorn.Config(app, host=a.host, port=a.ui_port, log_level="warning", lifespan="off")
            servers.append(uvicorn.Server(cfg))
        await asyncio.gather(*(srv.serve() for srv in servers))

    asyncio.run(run())


if __name__ == "__main__":
    main()
