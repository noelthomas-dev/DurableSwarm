#!/usr/bin/env python3
"""ONE paid site-autonomy stand run ($750). Never retries. Refuses unless strict lint + local twin pass.

    python3 onboard/stand_run.py cme_storm --confirm-paid

Token is read from /root/swarm-hackathon/.env (SPACERACE_API_TOKEN) and never printed. Response JSON is saved
under data/stand/. A hard counter in data/stand/RUNS caps this tool at 2 runs total.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import twin  # noqa: E402

OUT = HERE.parent / "data" / "stand"
MAX_RUNS = 2


def env() -> dict:
    d = {}
    for line in Path("/root/swarm-hackathon/.env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def main() -> int:
    if len(sys.argv) < 3 or sys.argv[2] != "--confirm-paid":
        print("usage: stand_run.py <scenario> --confirm-paid")
        return 2
    scen = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)
    counter = OUT / "RUNS"
    n = int(counter.read_text()) if counter.exists() else 0
    if n >= MAX_RUNS:
        print(f"refused: {n} paid runs already made (cap {MAX_RUNS})")
        return 3
    if not twin.selftest():
        print("refused: local twin selftest failed")
        return 4
    prog, src, p = twin.compile_program({"site": "stand-" + scen})
    (OUT / f"program_{scen}.py").write_text(src)
    e = env()
    url = e["SPACERACE_API_URL"].rstrip("/") + "/v1/company/test-stand/autonomy"
    body = json.dumps({"scenario": scen, "ticks": 72, "seed": 42, "code": src}).encode()
    counter.write_text(str(n + 1))          # count BEFORE sending: a transport reset may still have charged us
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": "Bearer " + e["SPACERACE_API_TOKEN"], "content-type": "application/json"})
    t0 = time.time()
    rec = {"scenario": scen, "sent_at": t0, "url_path": "/v1/company/test-stand/autonomy", "src_bytes": len(src)}
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            rec["http"] = r.status
            raw = r.read().decode()
    except urllib.error.HTTPError as ex:
        rec["http"] = ex.code
        raw = ex.read().decode(errors="replace")
    except Exception as ex:  # transport failure: unknown if charged. DO NOT RETRY.
        rec["http"] = None
        raw = ""
        rec["transport_error"] = repr(ex)
    rec["elapsed_s"] = round(time.time() - t0, 2)
    try:
        rec["response"] = json.loads(raw)
    except Exception:
        rec["response_text"] = raw[:4000]
    path = OUT / f"stand_{scen}_{int(t0)}.json"
    path.write_text(json.dumps(rec, indent=1))
    resp = rec.get("response") or {}
    summary = {k: resp.get(k) for k in ("outcome", "min_health", "final_health", "fee_charged_usd", "ticks_run",
                                         "error", "detail", "message") if isinstance(resp, dict)}
    print("saved", path, "http", rec["http"], json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
