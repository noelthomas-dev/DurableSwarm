# team_sdk

Single file `infra/team_sdk.py` (stdlib + httpx). Env: `MC_URL` (http://localhost:8200), `CONTROLLER_URL`
(http://localhost:8410), `CONTROLLER_HTTP_TOKEN`, `PROXY_URL` (http://localhost:8422 on the Azure box).

**Never call the match server's `/v1/company/actions` or test stands directly.** Actions go through the controller
(`enqueue_action`), stand runs go through the proxy (`run_cached_flight_test`).

```python
import sys; sys.path.insert(0, "infra")
from team_sdk import *

state = get_latest_state()                       # mission-control /api/overview
rows = query("select tick, outcome from flights order by tick desc limit 5")   # list[dict]
print(flight_digest(3))                          # outcome, diagnostic, peak_q_pa, peri_km, apo_km, booster_*

r = enqueue_action([{"kind": "repay_credit", "amount": 500000}], plan_id="repay-2")
final = wait_for_plan("repay-2", timeout_s=120)  # status done/failed/rejected, or timed_out=True

res = run_cached_flight_test(body, caller="alice")   # body as in team-sample qualify.py
print(res["_cache"], res["_cost_usd"], res.get("outcome"))   # HIT/MISS, 0 on a hit
```

- `enqueue_action` needs `CONTROLLER_HTTP_TOKEN`; an existing `plan_id` returns `duplicate: true` and sends nothing.
- A 429 from the proxy (`error: window_full`, `retry_after_ticks`) is returned in the dict (`_http` = 429); wait, do not loop.
- Smoke test: `python infra/team_sdk.py` prints the keys of the overview.
