# What does a self-healing, self-upgrading agent swarm look like for us?

Type: research
Status: resolved
Blocked by: none

## Question

1. What are the established patterns for a swarm that heals itself (detects a failed or misbehaving part and recovers without a person) and upgrades itself (improves its own code or prompts and promotes the better version safely)? Use primary sources.
2. Which of those patterns does our stack already have, and where?
3. What is the smallest set of additions that would make our swarm self-healing and self-upgrading, in order, and what must stay behind the human gate?

Findings go in `../research/15-self-healing-self-upgrading-swarm.md`.

## Answer

Findings: [../research/15-self-healing-self-upgrading-swarm.md](../research/15-self-healing-self-upgrading-swarm.md). Stack read at ticks 3476 to 3520.

1. Patterns (21 rows, each with a fetched primary source). Healing: let it crash and supervisors with a restart limit (Erlang/OTP), reconciliation loops and liveness probes (Kubernetes), restart policies and health checks (Docker), durable execution by replay (Temporal), the MAPE-K loop (IBM), fault detection, isolation, recovery and safing (NASA-HDBK-1002). Upgrading: canary with evaluation and rollback (Google SRE), evaluator-gated program search (FunSearch, AlphaEvolve), skill library (Voyager), reflection memory (Reflexion), and the Agent SDK's hooks, permissions, budgets and Anthropic's guidance on evals and long-running agents.
2. We have the hard parts: a saved mission state machine with idempotency keys and receipt-gated steps, epoch-reset replay, `restart: unless-stopped` and health checks on the four core containers, an SDK build running in shadow with no path to the controller, a four-class approval policy, and versioned site programs scored by a linter, twins and stand runs.
3. Missing: nothing restarts a hung container (health checks test HTTP only, and the controller's `/health` always says ok); no restart limit; no comparison of saved state with game state after a gap; the execute step is fully manual; the shadow has no evaluation step; the program-improvement loop is run by hand.
4. Additions in order: A1 tag the running images and back up (10 min); A2 a watchdog on tick progress with a limit of 3 restarts in 10 minutes (25 min); A3 delegate a short list of protective actions before tools-down (20 min); A4 reconcile after a gap (20 min); A5 a shadow comparison before promoting the SDK build (15 min); A6 an `evaluate` command plus an agent that proposes site programs (30 min, last).
5. Behind the human gate: build, launch and deploy; scrap, weather override, credit draws, bids and contracts; free-text comms; promoting a controller or agent-ops image; first binding of a new site program and paid stand runs; the tests, twins, policy file and budgets themselves.
6. Found on the way: the running controller is an untagged image older than `:latest`, and the mounted `match.toml` names `site_fdir_v4.py`, which that image does not contain. Do A1 before any restart.
