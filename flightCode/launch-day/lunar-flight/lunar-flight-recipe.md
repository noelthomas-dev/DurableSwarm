# 28: Recipe for a kit-less flight to lunar space

Prepared 01:20 to 01:27 UTC Dec 13 2026 (tick about 9075). Read-only: I changed nothing in `team-sample/`, the controller or its database, and sent nothing to the game. Files I wrote are under `/tmp/research-27/` on the VM. **Inference** marks anything not observed. Nothing here has flown: no one on the team has sent an in-space `launch_transit`.

## At a glance

| Item | Value |
|---|---|
| Money at tick 9075 | cash $37,935, debt $2,408,196, so $91.8k of credit left: $129.7k in all |
| Needed | lifter $133,342 (if a core is stored) + fuel about $108k + stand $2,000 = about $243k |
| Shortfall | about $113k, or about 420 ticks at $268 per tick: tick about 9,500 |
| Last tick a new mission may start | 9,720 (`stop_before_end_ticks = 360`) |
| Stage propellant expected at `leo_return`, no kit | about 16.9 t (fit to real flights; flight 1 had 18.2 t) |
| Δv on board | about 4.1 km/s |
| `lunar_gateway` needs (my numbers) | about 3.7 to 3.8 km/s, 14.6 t of propellant |
| `eml2_halo` needs (my numbers) | about 3.4 (low energy) to 3.95 km/s (direct), 12.7 to 15.8 t |

## 1. Config for the kit-less flight

Proposed file: `/tmp/research-27/cfg/match.toml` (the live file with five lines changed; it loads in a throwaway `:fix4` container).

```toml
[launch]
payload_t = 0.0
[relaunch]
max_missions = 17
scrap_spent_stage = false
[payload]
enabled = false
cash_reserve_usd = 0
```

- `destination_node` is already `leo_return` in the live file (read 01:19:58), and `cash_reserve_usd` there is 400000, not 20000.
- **`[payload] enabled = false` is what makes it kit-less.** The mission starts with `payload = False` (`missions.py:881`), skips the kit steps, and after RECOVERED goes straight to DONE (`missions.py:574-578`). fix4's DEPLOYING code never runs, so nothing is deployed, bound or scrapped. No patch and no dummy kit are needed.
- `scrap_spent_stage = false` is belt and braces; the scrap lives only in DEPLOYING.
- `cash_reserve_usd = 0` matters: the build step waits until cash plus credit covers lifter + fuel + this reserve (`missions.py`, `_ensure_cash`).
- `hitl_enabled = true` stays: payload 0.0 is a new stand key, so one $2,000 run happens at PLANNED before anything is bought. Keep it; `ascent_v2` has never flown without a kit.
- Config is read at start only: restart the controller after copying the file in.

Clear the failed mission and the freeze (after the restart):

```bash
TOKEN=$(docker exec team-controller printenv CONTROLLER_HTTP_TOKEN)
curl -s -X POST -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8410/v1/clear/relaunch-16
docker exec team-controller python -m controller unfreeze
```

## 2. The readiness estimate

- In `mode = "interval"` with `min_cash_usd = 0` the controller marks `relaunch-17` ready at once; readiness is **not** cash-gated (`policy.py:97-103`). The figure in `launch:ready` is `lifter_cost + fuel_cost + payload_cost`.
- The real gate comes after the confirmation: QUALIFIED waits until cash + 98% of credit covers `lifter_cost + fuel_cost` (fuel is estimated at asks × 1.1).
- `lifter_cost` (`missions.py:768-779`) returns the list price because store key `lifter_nodiscount:bp_starter_lifter_mk1` is `true`. Remove it and set the real price:

```bash
docker exec team-controller python -c "
import os
from controller.store import Store
st = Store(os.environ['CONTROLLER_DB'])
st.db.execute(\"DELETE FROM kv WHERE k='lifter_nodiscount:bp_starter_lifter_mk1'\")
st.put('lifter_discounted:bp_starter_lifter_mk1', 133342.0)"
```

- The build receipts ran $120,451, $124,748, $129,045 (relaunch-14 to -16), so the next is $133,342 **if a recovered core is in store**. `relaunch-16` was destroyed at the plane change, but its booster was recovered first (mission-control `flights`, `booster_recovered = 1`), so a core is in store.
- Every build sets `lifter_nodiscount` back to `true` (the receipt says "reused matched landed", the code looks for "recovered booster"). That does not affect this flight.
- If you confirm early, the stand is paid at once and the mission then waits in QUALIFIED for money. That is safe; it never fails for lack of cash.

## 3. Keeping the stage alive

- Depart in the first ticks after the mission reaches DONE. Earlier stages showed their first fault 1 to 20 ticks after arrival and were wrecked after 45 to 124 ticks.
- A fault event on the stage re-arms the launch freeze (`relaunch-10`'s stage did it with `cryo_ullage` two ticks after arrival), and a frozen plan with `launch_transit` only waits (`plans.py:273`). `send_plan.py` therefore runs `unfreeze` immediately before posting a transit plan.
- Bind `site_sw/lifter_safe_v1.py` only if the stage has to wait: template `stage-keepalive.json`. It commands zero cryocooler and evades conjunctions. It has never been bound to a stage on the live server (**inference** that the server accepts a site program on a lifter).

## 4. The in-space leg

Templates in `/tmp/research-27/` on the VM, filled and sent by `send_plan.py <template> <stage asm id> "<approved by>"`. The stage id is `assembly_id` in `GET /v1/missions/relaunch-17`.

| File | Action |
|---|---|
| `lunar-gateway.json` | `launch_transit`, `destination_node: "lunar_gateway"`, `tof_hours: 94.0`, `transfer_mode: "hohmann"` |
| `lunar-eml2.json` | `launch_transit`, `destination_node: "eml2_halo"`, `tof_hours: 150.0`, `transfer_mode: "low_energy"` |
| `stage-keepalive.json` | upload + bind `lifter_safe_v1` |
| `stage-scrap.json` | `scrap_assembly` |

- Try the gateway first: by my two-burn numbers it needs about 3.7 to 3.8 km/s (14.6 t of propellant on an 11.39 t dry stage and bus), against about 4.1 km/s on board.
- `eml2_halo` is cheaper only on a low-energy path (about 3.4 km/s, 12.7 t); direct it is about 3.95 km/s. Whether the server's `low_energy` mode gives that saving is **inference**.
- `tof_hours` are the half-periods of the transfer ellipses: 94 h is 11 ticks, 150 h is 17 to 18 ticks.
- The server's own Δv rule for a leg is unknown. The first receipt will show it.

## 5. Abort rule

- A receipt with `ok = false` that mentions delta-v, `dv`, propellant or "insufficient" means the stage cannot make that leg. The exact live wording is unknown.
- Then send `lunar-eml2.json` once. If that is refused too, send `stage-scrap.json` so the stage does not sit uncontrolled in `leo_return`.
- A refusal that names missing flight software is a different case: stop and read it; do not scrap.
