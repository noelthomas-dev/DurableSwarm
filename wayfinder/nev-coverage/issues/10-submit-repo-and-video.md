# Submit the repo and video before the lock

Type: task
Status: open
Blocked by: none

## Question

The live server's rules say every competing team must submit a public GitHub repo link and a one-minute demo video link, plus optional architecture notes of 2,000 characters at most, before organizers lock submissions. The schedule puts that at 3:00 PM. At tick 2456 (12:43 PM) `whoami` showed `submission_complete: false` and no submission.

1. Which repo do we submit? `noelthomas-dev/DurableSwarm` has no commits, and the swarm's code is on the VM in `/root/swarm-hackathon`, next to an `.env` with live tokens.
2. Who records the video, and what does it show?
3. Who sends it: the website console, `POST /v1/company/submission`, or the `submit_project` MCP tool?

Checklist for the teammate:

- [ ] Pick the repo and make it public, leaving out `.env`, tokens, `.local/` and databases.
- [ ] Record a video of 60 seconds or less and host it at a public link.
- [ ] Check the draft architecture notes below.
- [ ] Submit, then confirm `submission_complete: true` on `whoami`.

This is off the coverage route. It is on the map because it has a hard deadline. Links can be updated until the lock.

## Draft architecture notes

Check every claim before sending. 2,000 characters at most.

> Two-speed ground segment on one Azure VM. (1) mission-control: a single WebSocket ingestor writes every stream packet to SQLite (WAL), keyed by (stream_epoch, seq), handles epoch resets and gaps, polls the public markets, and raises typed triggers. (2) team-controller: a deterministic one-second loop and the only sender of game actions. Launch campaigns are persisted state machines that advance only on stream evidence (action_receipt, flight_playback), with deterministic idempotency keys so a restart never double-buys. (3) agent-ops: Claude agents (Haiku monitors, Sonnet coordinator) wake on triggers, read game state through read-only SQL, and post opportunity cards and plans. A policy layer auto-approves small moves and holds flight software and large builds for a human. Approved plans go to the controller; agents never send actions. Flight software is Python-subset step(telem, mem) code, linted against the VM grammar and flown on a local 0.5 s RK4 twin before upload.
