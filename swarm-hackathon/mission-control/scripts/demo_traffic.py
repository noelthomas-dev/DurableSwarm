"""PRACTICE SERVER ONLY: generate stream traffic for our test company so every dashboard view has data.

Queues (via POST /v1/company/actions, deterministic idempotency keys):
  fuel + refuel -> upload ascent/booster scripts -> bind -> a launch at an illegal azimuth (fails: failed receipt)
  -> a good launch to leo_return (flight_playback, first_orbit, booster_recovered) -> a LOX limit buy at the
  home pad (order_fill against the market-maker bot) -> a sealed RFP bid -> a public comms post.

  SPACERACE_API_URL=http://localhost:8100 uv run python scripts/demo_traffic.py [--scripts-dir DIR] [--tag run1]
Do not run this against the real match server.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scripts-dir", default=str(ROOT.parent / "server-impl/server_impl/data/example_scripts"))
    ap.add_argument("--tag", default=str(int(time.time())))
    ap.add_argument("--azimuth", type=float, default=45.0)
    ap.add_argument("--launch-only", action="store_true", help="skip fuel/upload (already done), just bind + launch")
    args = ap.parse_args()
    url = os.environ.get("SPACERACE_API_URL", "http://localhost:8100").rstrip("/")
    if "localhost" not in url and "127.0.0.1" not in url and "server-impl" not in url:
        print("refusing: demo traffic is for the practice server only", file=sys.stderr)
        return 2
    token = os.environ.get("SPACERACE_API_TOKEN") or (ROOT / "data/token").read_text().strip()
    h = {"Authorization": f"Bearer {token}"}
    sd = Path(args.scripts_dir)
    ascent, booster = (sd / "ascent_leo.py").read_text(), (sd / "booster_asds.py").read_text()
    c = httpx.Client(base_url=url, headers=h, timeout=20)
    who = c.get("/v1/company/whoami").json()
    home = who["home_spaceport_id"]
    t = args.tag

    def act(name: str, actions: list[dict]) -> None:
        r = c.post("/v1/company/actions", json={"actions": actions, "idempotency_key": f"demo:{t}:{name}"})
        print(name, r.status_code, r.text[:200])

    if not args.launch_only:
      act("fuel", [
        {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 415.0},
        {"kind": "spot_trade", "node_id": "earth", "commodity": "lch4", "delta_tonnes": 91.0},
        {"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": 16.0},
        {"kind": "refuel_assembly", "assembly_id": "asm_starter_lifter_1", "lox_tonnes": 414.1, "lch4_tonnes": 90.2, "lh2_tonnes": 15.8},
        {"kind": "upload_flight_software", "name": f"ascent_{t}", "phase": "ascent", "source": ascent},
        {"kind": "upload_flight_software", "name": f"booster_{t}", "phase": "booster_landing", "source": booster},
      ])
      time.sleep(2.5)
    for _ in range(120):  # launches scrub in bad weather: wait for a clear home pad (max ~2 min)
        wx = c.get("/v1/company/whoami").json()["home_spaceport"]["live_weather"]["clearance"]
        if wx == "clear":
            break
        print("waiting for clear weather, now", wx)
        time.sleep(1.0)
    act("launch", [
        {"kind": "bind_flight_software", "assembly_id": "asm_starter_lifter_1", "phase": "ascent", "program_id": f"ascent_{t}"},
        {"kind": "bind_flight_software", "assembly_id": "asm_starter_lifter_1", "phase": "booster_landing", "program_id": f"booster_{t}"},
        {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return", "launch_azimuth_deg": 170.0},
        {"kind": "launch_transit", "assembly_id": "asm_starter_lifter_1", "destination_node": "leo_return", "launch_azimuth_deg": args.azimuth},
    ])
    book = c.get("/v1/market/orderbook", params={"node_id": home, "commodity": "lox"}).json()
    asks = sorted((o for o in book.get("orders", []) if o["side"] == "sell"), key=lambda o: o["limit_price"])
    if asks:
        act("order", [{"kind": "post_market_order", "node_id": home, "commodity": "lox", "side": "buy",
                       "limit_price": round(asks[0]["limit_price"] * 1.02, 2), "quantity": 10.0, "ttl_ticks": 20}])
    rfps = [r for r in c.get("/v1/rfps").json().get("rfps", []) if r["status"] == "open" and not r.get("my_bid")]
    if rfps:
        r = rfps[0]
        act("bid", [{"kind": "submit_rfp_bid", "rfp_id": r["rfp_id"], "ask_payout": round(r["ceiling_usd"] * 0.9, 0)}])
    act("comms", [{"kind": "send_comms", "topic": "hello", "body": f"Mission Control Test online at {home} (practice demo {t})."}])
    return 0


if __name__ == "__main__":
    sys.exit(main())
