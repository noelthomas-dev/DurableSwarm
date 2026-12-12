"""CLI for the control daemon.

    python -m controller register --name "Our Team" [--passcode ...]   # ONE call, never retried; writes .local/company.json
    python -m controller run [--config config/controller.toml] [--exit-when first-orbit] [--max-seconds N]
        token: SPACERACE_API_TOKEN, else CONTROLLER_COMPANY_FILE (.local/company.json); practice only:
        CONTROLLER_AUTO_REGISTER_NAME registers one company the first time and saves its token there
    python -m controller status [--url http://127.0.0.1:8410]
    python -m controller submit-plan plan.json [--url http://127.0.0.1:8410]
    python -m controller timeline [--url ...]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

from controller.config import ROOT, load


def _http(url: str, data: bytes | None = None):
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    tok = os.environ.get("CONTROLLER_HTTP_TOKEN")
    if tok:
        req.add_header("Authorization", f"Bearer {tok}")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="controller", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("--name", required=True)
    r.add_argument("--passcode", default=os.environ.get("SPACERACE_PASSCODE", "spacerace"))
    r.add_argument("--url", default=os.environ.get("SPACERACE_API_URL", "http://localhost:8100"))
    r.add_argument("--out", default=os.environ.get("CONTROLLER_COMPANY_FILE", str(ROOT / ".local" / "company.json")))
    run = sub.add_parser("run")
    run.add_argument("--config", default=os.environ.get("CONTROLLER_CONFIG", str(ROOT / "config" / "controller.toml")))
    run.add_argument("--exit-when", help="exit when this mission reaches DONE/FAILED (e.g. first-orbit)")
    run.add_argument("--max-seconds", type=float)
    for name in ("status", "timeline"):
        s = sub.add_parser(name)
        s.add_argument("--url", default="http://127.0.0.1:8410")
    sub.add_parser("unfreeze", help="clear the launch freeze after a human has diagnosed the fault")
    sp = sub.add_parser("submit-plan")
    sp.add_argument("file")
    sp.add_argument("--url", default="http://127.0.0.1:8410")
    a = ap.parse_args(argv)

    if a.cmd == "unfreeze":
        from controller.store import Store
        st = Store(os.environ.get("CONTROLLER_DB", str(ROOT / ".local" / "controller.db")))
        print("cleared launch_freeze:", json.dumps(st.get("launch_freeze")))
        st.db.execute("DELETE FROM kv WHERE k='launch_freeze'")
        return 0
    if a.cmd == "register":
        out = Path(a.out)
        if out.exists():
            print(f"{out} already exists; refusing to register twice", file=sys.stderr)
            return 1
        body = json.dumps({"name": a.name, "members": ["controller"], "passcode": a.passcode}).encode()
        res = _http(f"{a.url.rstrip('/')}/v1/register", body)   # never retried (docs_protocol s2)
        if "token" not in res:
            print(json.dumps(res), file=sys.stderr)
            return 1
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, indent=1))
        print(json.dumps({k: v for k, v in res.items() if k != "token"}))
        print(f"token saved to {out}")
        return 0
    if a.cmd == "run":
        from controller.daemon import Daemon
        cfg = load(a.config if Path(a.config).exists() else None)
        if not cfg.token:
            cf = Path(os.environ.get("CONTROLLER_COMPANY_FILE", str(ROOT / ".local" / "company.json")))
            auto = os.environ.get("CONTROLLER_AUTO_REGISTER_NAME")
            if not cf.exists() and auto:
                # practice only: register ONE company, persist its token, never retry blindly
                rc = main(["register", "--name", auto, "--url", cfg.api_url, "--out", str(cf)])
                if rc:
                    return rc
            if cf.exists():
                cfg.token = json.loads(cf.read_text())["token"]
        return Daemon(cfg).run(exit_when=a.exit_when, max_seconds=a.max_seconds)
    if a.cmd == "status":
        print(json.dumps(_http(f"{a.url}/v1/status"), indent=1))
        return 0
    if a.cmd == "timeline":
        for row in _http(f"{a.url}/v1/timeline")["timeline"]:
            cash = f"${row['cash']:,.0f}" if row["cash"] is not None else "-"
            print(f"tick {row['tick']:>6}  {cash:>14}  {row['kind']:<8} {row['msg']}")
        return 0
    if a.cmd == "submit-plan":
        print(json.dumps(_http(f"{a.url}/v1/plans", Path(a.file).read_bytes()), indent=1))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
