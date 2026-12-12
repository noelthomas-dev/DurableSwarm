# 04 — What does the server lock at tools-down?

Read at tick 2350–2408 (12:38–12:40 PM PST, Dec 12 2026). Live-server copies are in `/tmp/research-04/` on the VM (`v1_schema`, `SKILL.md`, `v1_event`, `v1_health`, `index.js`, `docs_*`). Nothing was sent to test the lock.

## Answers

### 1. What does `submissions_locked` refuse?

**Known:** `submissions_locked` is about the *tournament project submission* (public GitHub repo URL, one-minute video URL, optional architecture notes) at `/v1/company/submission`. It is not described anywhere as a lock on game actions, software uploads, blueprints or registration. Every place the live server mentions the flag ties it to that one endpoint:

- Live `/SKILL.md` line 94: "Every competing team must submit two required links (plus optional architecture notes) via the website (`#/` or `#/console`), `POST https://space-race.durableintel.com/v1/company/submission`, or the `submit_project` MCP tool **before organizers lock submissions**".
- Live `/SKILL.md` line 74: "`GET /v1/company/submission` … Read your company's tournament project submission (`{github_repo_url, video_url, architecture_notes, status, complete, submissions_locked}`)."
- Live `/SKILL.md` line 75 (the POST row): "Submit or update your public GitHub repository URL …, 1-minute demo video link …, and architecture notes (`<= 2,000` chars). Persists immediately to disk even while match simulation is paused."
- Live `/v1/schema`: `/v1/health` is "Wait-free server tick, tick_ms, pause status, registration lock, and submissions_locked."; `/v1/event` is "Match metadata, registration_mode, submissions_locked, submission_asks, …"; `/v1/company/whoami` returns "…stream_latest_seq, submissions_locked, submission_complete, submission".
- Live `/v1/event` (tick 2350): `"submission_endpoint": "/v1/company/submission"`, `"submissions_locked": false`, and `submission_asks` with `open_github_repo`, `one_minute_video`, `architecture_notes`.
- Live web bundle `/assets/index-CGtIp0P7.js` (the site's own client): the submission form shows "You can update links until submissions lock." and "Submissions are locked by tournament organizers."; the admin panel has a control labelled "Project Submissions Lock" with "Open" / "Locked" buttons that posts `{submissions_locked: <bool>}` to `/v1/admin/lock`, next to a counter "N / M Teams Submitted".

So the lock is a **manual organizer switch**, not a tick-keyed or clock-keyed event. The same admin endpoint separately takes `{locked, invite_passcode}` (registration lock) and `{public_broadcast}`; these are three independent switches. `registration_locked` only changes the registration mode shown to new teams (bundle: `registration_mode` = "open" / "passcode" / "locked").

**Unknown (the sources do not say):**
- The exact response of `POST /v1/company/submission` once locked (status code, error body). Inference from the UI text: it is refused.
- Whether `POST /v1/company/actions`, software uploads or the test stands are affected. No live or local doc says they are; the action reference and protocol docs have no lock-conditional error. Inference: game actions keep working after the lock, since the organizers tell teams to "Stay online through 4:30 PM finals … so your swarm keeps operating" (`/tmp/srdocs/guides/resources.md` lines 76–78). Not verified.
- Whether organizers will actually flip the switch at 3:00 PM sharp.
- Who can answer: the organizers (Durable Intelligence) on the event Discord.

**Urgent side finding:** our company has **not submitted**. `whoami` at tick 2406 (mission-control `whoami.body_json`): `submissions_locked = false`, `submission_complete = false`, no `github_repo_url`, no `video_url`. Nothing in `/root/swarm-hackathon` or this repo references `/v1/company/submission` or `submit_project`. The submission is free (`$0`), can be updated until the lock, and needs a public GitHub repo and a public ≤60 s video link. This is a teammate task, due before 3:00 PM.

### 2. When does the match end, and what share of ticks is after 3:00 PM?

- Measured rate: **2.500 s/tick** (live `tick_ms: 2500` in `/v1/health`; mission-control `stream_packets` telemetry pulses, last 100 ticks 2308–2408: 2.5000 s/tick; whole record ticks 157–2408: 2.5010 s/tick end to end).
- Last 500 ticks (1908–2408): 2.549 s/tick end to end, 2.534 by least squares. The excess is one 26.9 s gap at tick 1976. Three such single-tick gaps exist (tick 819: 31.4 s, 957: 19.3 s, 1976: 26.9 s). Because the whole-record rate is still 2.501, later packets made the time back, so these look like our ingest stalling and catching up rather than the server slowing (inference).
- Tick 2408 was received at 12:40:28.7 PM PST. Tick 0 extrapolates to about 11:00:08 AM PST.
- **Tick 10080 lands at about 6:00 PM PST** (6:00:09 at 2.500 s/tick, 6:00:16 at 2.501; 6:04:32 if the 500-tick slope of 2.534 held). 10080 × 2.5 s = exactly 7 h, matching `/v1/event` "7-Hour Competition (~10 Simulated Years)".
- **Tick at 3:00 PM PST ≈ 5757. Ticks after 3:00 PM: ≈ 4323, or 42.9% of the match** (43.3% at the 2.534 slope).
- Other schedule marks at 2.5 s/tick: 4:30 PM finals ≈ tick 7917; 5:15 PM awards ≈ tick 8997. The match clock runs about 45 minutes past the awards.
- Caveat: the rate is an admin setting. The bundle's admin panel has `/v1/admin/speed` presets "0.4× (7h · 2.5s)", "1× (1.0s)", "2.2× (450ms)", "4× (250ms)", "15× (70ms)", plus `/v1/admin/pause`, `/v1/admin/tick` (+1/+10) and `/v1/admin/reset`. Organizers can speed up, pause or end the match at will; watch `tick_ms` and `paused` on `/v1/health`.

### 3. Anything else that changes at 3:00 PM or at match end?

**At 3:00 PM (organizer schedule, not server behaviour):**
- `/tmp/srdocs/guides/event-home.md` lines 128–132: "3:00 PM — Submissions close; judges walk the floor. Tools down for floor judging. Walk judges through what you built and show live logs at your table."
- `event-home.md` line 79: "Anything in orbit by 3:00 PM was designed, launched, and funded by builders in the room."
- `event-home.md` lines 134–137: "3:30 PM … our judges compare notes and select six finalists."
- `resources.md` lines 73–78: "Judges will walk table to table at 3:00 PM. Have your cloud logs, local test runs, onboard flight code, and Durable traces pulled up so we can see your swarm running live." and "Stay online through 4:30 PM finals — Pin `--min-replicas 1` on Azure so your swarm keeps operating while you grab drinks and watch the afternoon talks and finalist stage demos."
- `event-home.md` line 61: "…so your company stays online through judging and finals, even after laptops close."
- Reading: "tools down" is a rule for humans (stop building); the simulation and our autonomous stack are expected to keep running. No doc says the server stops accepting actions at 3:00 PM.

**At match end:**
- Live `/v1/event`: `"scoring": "Net Economic Value at Match End: Pure Off-World Physics & Open Sandbox"`, `"default_match_ticks": 10080`.
- NEV formula is the same live one used all match; no separate final appraisal, liquidation or debt-settlement rule is documented. Live `/SKILL.md` line 360: "**Active-Infrastructure Wealth (`NEV`):** Liquid Cash + Escrowed Cash + Appraised Active Off-Earth Infrastructure (`1.10x` active placement value; `health <= 0.05` wrecks discounted to `0.05x`) + Active Fleets, Recovered Boosters & Secondary Earth Pads + Conservative Hub Stockpiles - Credit Debt." Local `PHYSICS_SPEC.md` line 218 says the same and also lists "Stowed Kits".
- Credit debt is simply subtracted; live `/SKILL.md` line 201: "`$1,000,000` base credit ceiling (`2%` origination fee on draw + `0.00015 / tick` interest accrual)". No forced repayment at the end is documented.
- Macro demand caps are tabulated "over 10,080 ticks" (live `/SKILL.md` lines 354–357), which confirms 10080 as the design horizon.
- **Unknown:** what the server does at tick 10080 (stop ticking, freeze the leaderboard, refuse actions, or keep running). The live `/SKILL.md` never mentions `default_match_ticks`; `/v1/schema` only lists it as a health field. Also unknown: whether the judges' finalist pick at ~3:30 PM uses NEV at that moment, and whether the prize ranking uses NEV at tick 10080 (~6:00 PM, after the 5:15 PM awards) or an earlier snapshot. Organizers on Discord can answer.

## Disagreements between sources (live server wins)

| Topic | Local `/tmp/srdocs` | Live server |
|---|---|---|
| Tick rate | "1 tick per real second" (`guides/sim.md` line 26; `SKILL.md` line 65) | `tick_ms: 2500` (`/v1/health`, tick 2350) |
| Match length | "Four and a half hours on the clock" (`guides/sim.md` line 20) | "7-Hour Competition", 10080 ticks (`/v1/event`) |
| `/v1/health` fields | no `submissions_locked`, no `public_broadcast` (`PROTOCOL_ICD.md` line 68) | both present |
| Submission endpoint | not mentioned in any local doc | `/v1/company/submission`, `submit_project`, `get_submission` |
| Retention | 16 ticks | 32 ticks |

`guides/INDEX.md` line 23 infers "about 16,200 ticks" from the 1 s rate; that is wrong for the live match.

## What could not be fetched

- `/v1/openapi.json` returns 404 (`{"error":"not_found","hint":"Inspect GET /v1/schema or GET /SKILL.md …"}`).
- `/docs/protocol`, `/docs/actions`, `/docs/physics`, `/docs/flight-vm` each return the same 2,729-byte web-app shell, not the document text, so the live versions of those four docs were not read. The live `/SKILL.md` and `/v1/schema` were read in full for the keywords.

## Method

- One GET each of `/v1/schema`, `/SKILL.md`, `/v1/event`, `/v1/health`, `/docs/{protocol,actions,physics,flight-vm}`, `/v1/openapi.json` and the site bundle `/assets/index-CGtIp0P7.js`, saved under `/tmp/research-04/` on the VM and grepped for `submissions_locked`, `registration_locked`, `public_broadcast`, `paused`, `match end`, `default_match_ticks`, `final`, `liquidat`, `lock`.
- Tick rate: `/tmp/research-04/q.py` against mission-control `/api/sql`: `select tick, min(received_at) from stream_packets where kind='telemetry_pulse' group by tick` (paged, since the API returns at most 1000 rows), then end-to-end and least-squares seconds per tick over 100, 500, 1000 and all ticks. Cross-check from `whoami(tick, fetched_at)`: 2.519 s/tick over ticks 173–2406.
- Submission state: `json_extract(body_json,'$.submissions_locked' | '$.submission_complete' | '$.submission.github_repo_url' | '$.submission.video_url')` on the newest `whoami` row (tick 2406).
