# matchkit — run the Space Race match from the first second

```
matchkit/
├── HANDOFF.md               ← read first in the morning: what is ready, tested, unknown, uncommitted
├── MEGAPROMPT.md            ← paste into Claude Code at T+0 (fill URL, passcode, team name)
├── CLAUDE.md                ← map of the stack + hard rules (auto-loaded by Claude Code in this folder)
├── bin/
│   ├── t0                   ← the whole T+0 opening on the droplet (playbook/t0.sh)
│   ├── dr                   ← run a command on the droplet in ~/swarm-hackathon with .env loaded
│   └── sync                 ← push local code to the droplet (never deletes, never touches .env/data)
├── docs/
│   ├── 00_game_rules_digest.md     every rule/number that drives a decision (DOC)
│   ├── 01_competitive_analysis.md  a field of competent teams: consensus plan, crowding, our edges
│   ├── 02_stack_and_commands.md    services, ports, commands, config/code changes, plans
│   ├── 03_decision_rules.md        branches A/B/C, tripwires R1–R13, checkpoints
│   ├── 04_unknowns.md              U1–U11: what MOCK invented and how to measure it
│   ├── 05_api_cheatsheet.md        endpoints, actions, caps
│   ├── 06_vehicles.md              starter, Lifter-20, Lifter-32, flight code, twin
│   ├── 07_economics.md             NEV, credit math, crowding, Monte Carlo
│   ├── 08_agents_and_budget.md     agent-ops roles, models, budget
│   └── 09_runbook_by_seat.md       what each human does, 09:30 → judging
└── .claude/skills/
    ├── match-start/        t0 and every way it can stop
    ├── triage/             read the catalog triage, measure unknowns, re-run read-only
    ├── controller-ops/     status, plans, clears, config (remerge), code deploys, restarts
    ├── rfp-desk/           RFP market, bidder on/off, asks, awards, deadlines
    ├── crash-diagnosis/    failed flight / stand / silent bus → twin → fix → clear
    ├── market-pivot/       crowding, payback, rivals, best response, one recommendation
    ├── status-report/      the 5-minute status line + tripwire scan
    └── endgame/            last 15 minutes and judging hand-off
```

## Use

1. On the Operator laptop: `~/swarm-tunnel.sh` in one terminal; `cd ~/swarm-hackathon/matchkit && claude` in another.
2. At T+0 either paste `MEGAPROMPT.md` (below its line) with the three blanks filled, or — fastest — type `bin/t0 --url URL --passcode PASS --name TEAM` yourself first then paste the megaprompt with `T0_ALREADY_RAN = yes` filled in (Claude then reads the t0 log instead of re-running it).
3. The other seats follow `docs/09_runbook_by_seat.md`.

Scripts it drives (in the repo, synced to the droplet): `playbook/t0.sh`, `playbook/check.sh`, `playbook/remerge.sh`, `playbook/plan.sh`, `playbook/catalog_triage.py`, `playbook/merge_config.py`, `scripts/bootstrap_team.sh`, `scripts/match_backup.sh`.

Rehearse against a local practice world (never the real server): `DR_LOCAL=1 DR_REPO=<repo copy with its own .env> bin/t0 --url http://172.17.0.1:<port> --passcode spacerace --name Test`.
