# Agent SDK switchover

Type: task
Status: resolved
Blocked by: none

## Question

The Claude Agent SDK build of agent-ops is being built beside the live service in `/root/swarm-hackathon/agent-ops-sdk`. Teammates changed the live agent-ops source at 12:25 PM, after the copy was taken.

1. Finish the build with those upstream changes ported, and run it in shadow (no handoff to the controller).
2. What must the shadow run show before it replaces the live service?
3. When do we switch? The switchover restarts agent-ops, so a teammate says go, and the rollback must be ready.

The work is done when the SDK build is live and verified, or when a teammate decides not to switch.

## Comments

**12:56 PM, build and shadow run done; not switched.**

- Image `swarm-hackathon/agent-ops:sdk`, built from `/root/swarm-hackathon/agent-ops-sdk` with the teammate's 12:25 PM changes ported. The build agent reports 64 tests passing on the final image.
- Shadow container `agent-ops-sdk-shadow` has run monitors and the coordinator through the Agent SDK on Claude Sonnet: 13 calls, $0.26. Handoff to the controller is disabled in shadow, and the shadow has no route to it.
- Each agent now has tools: `mc_sql`, `get_triggers`, `get_action_schema`, `get_card`, `get_plan`, and `submit_cards` / `submit_plan` for its validated output. All built-in Claude Code tools are off.
- The shadow stops starting runs after $2.50 of spend, roughly 1:30 PM.
- Costs about 20 to 25% more per run than the plain API provider (build agent's estimate).
- Switchover and rollback commands: `agent-ops-sdk/MIGRATION.md`. Stop the shadow first, and tag the current `latest` image for rollback, because `docker compose up --build` retags it.

Still open: question 3, whether and when a teammate says go.

## Answer

Switched at 1:42 PM (21:42 UTC) on the user's go. The live `agent-ops` now runs the Agent SDK build, with every agent on `claude-fable-5-2` and effort `auto` (adaptive thinking, no fixed effort level).

- **Before the switch:** 67 tests passed in the final image; in shadow, monitors and the coordinator completed real runs on Fable 5.2 with no errors, at $0.13 to $0.17 per monitor run.
- **How:** the SDK image was retagged as `latest` and the container recreated with `AGENT_OPS_PROVIDER=agent_sdk`. `docker-compose.yml` and `.env` were not edited.
- **Spend:** per-run caps, budget lines and debounces were reset for Fable prices; expected spend is $10 to $17 per hour.
- **Roll back:** `docker tag swarm-hackathon/agent-ops:pre-sdk swarm-hackathon/agent-ops:latest`, then `docker compose up -d --no-deps --no-build agent-ops`.
- **Unchanged:** the human gate. Every plan still waits for a teammate's approval.

Details: `/root/swarm-hackathon/agent-ops-sdk/MIGRATION.md` on the VM.
