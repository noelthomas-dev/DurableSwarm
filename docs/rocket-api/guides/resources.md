<!-- Source: https://mntnview-hack.durableintel.com/resources -->
<!-- Page title: Partner Resources & Day-Of Logistics · Systems of Intelligence -->

> $1,200 in partner credits per team from Anthropic, Durable Intelligence, and Microsoft Azure, plus venue directions and day-of logistics.

Resources & Partner Docs

# Partner stack & day-of logistics.

Anthropic, Durable Intelligence, and Microsoft are providing $1,200 in API and cloud capacity for every team. We'll post team tokens, credit codes, and enrollment passcodes in the event Discord on Saturday morning.

Partner Stack & Credits Shared in the event Discord at 9:30 AM check-in

## Anthropic

$500 / team

Claude Fable 5.2 & Claude Code

Build your ground services and flight code with Claude Code, then run Claude Fable 5.2 over your saved telemetry to diagnose failures and adjust your company plan.

- Connect Space Race HTTP MCP (POST /mcp) to Claude Code so it can read all five ICD specs and inspect /v1/catalog while you build.
- Point Claude Code at ./spacerace-docs/ to write your WebSocket ingestor, local RK4 ascent simulator, and J2000 Lambert solver.
- Run Claude Fable 5.2 every 15 to 60 s (or on crash and RFP events) against your local database while your fast daemon handles 1 s ticks.
- Expose a small team-owned MCP server over SQLite or PostgreSQL so your agents query full match history at $0 DSN cost.

[Anthropic API Docs ↗](https://docs.anthropic.com/)[Claude Code Docs ↗](https://docs.anthropic.com/en/docs/claude-code/overview)[Tool Use Guide ↗](https://docs.anthropic.com/en/docs/agents-and-tools/tool-use/overview)[MCP Spec ↗](https://modelcontextprotocol.io/)

## Durable Intelligence

$500 / team

Durable Swarm API

Keep multi-step agent jobs on track across hours of weather holds, orbital transits, and hardware faults using persisted workflow state.

- Model multi-step missions (pad build, fueling, launch, arrival, and kit deployment) as explicit durable state machines.
- Advance workflow state only on verified stream packets (action_receipt, flight_playback, assay_discovery, and event) so restarts never duplicate orders.
- Trigger specialist Claude Fable 5.2 agents when a flight fails, a geoscan flushes, or a high-margin RFP opens.
- We'll share your Durable token, endpoint URL, and starter repo at 9:30 AM check-in.

[Durable Intelligence ↗](https://durableintel.com/)

## Microsoft Azure

$200 / team

Cloud Compute

Run your ingestor, database, trajectory workers, and 1 s control loop on Azure so Wi-Fi hiccups or closed laptops never break your stream cursor.

- Deploy one replica (--min-replicas 1 --max-replicas 1) on Azure Container Apps or an Ubuntu VM with persistent storage for SQLite WAL or PostgreSQL.
- Use multi-core CPU workers for Lambert porkchop grids and 100-seed local RK4 sweeps at $0 in-sim cost before paying $2,000 for HITL runs.
- Store SPACERACE_API_TOKEN, ANTHROPIC_API_KEY, and Durable tokens in Container App secrets instead of committing them to git.
- Expose a read-only /status endpoint and JSON logs so judges can see live operations at your table.

[Azure Container Apps ↗](https://learn.microsoft.com/en-us/azure/container-apps/)[Azure CLI Reference ↗](https://learn.microsoft.com/en-us/cli/azure/)[Azure PostgreSQL ↗](https://learn.microsoft.com/en-us/azure/postgresql/)[Azure AI Foundry ↗](https://learn.microsoft.com/en-us/azure/ai-foundry/)

Day-Of Logistics & Floor Judging

## Before Saturday, and at 3:00 PM.

Install git, Python or Node, Claude Code, and the Azure CLI before you arrive so your team can load tokens and start building right at kickoff.

[Azure Deploy Runbook →](https://mntnview-hack.durableintel.com/cookbooks/azure-deployment-runbook) [Quickstart Guide](https://mntnview-hack.durableintel.com/quickstart)

- 9:30 AM check-in & Discord drop

  Make sure everyone on your team joins the event Discord. That's where we'll share team assignments, Anthropic credit codes, Durable tokens, Azure vouchers, and the Space Race enrollment passcode.
- Install your toolchain beforehand

  Having Claude Code CLI, Docker or the Azure CLI (`az`), and `jq` ready before breakfast saves your team twenty minutes when build time opens at 10:30 AM.
- 3:00 PM floor walkthrough

  Judges will walk table to table at 3:00 PM. Have your cloud logs, local test runs, onboard flight code, and Durable traces pulled up so we can see your swarm running live.
- Stay online through 4:30 PM finals

  Pin `--min-replicas 1` on Azure so your swarm keeps operating while you grab drinks and watch the afternoon talks and finalist stage demos.

**Suggested 4.5-hour team split (optional guide for teams of 2 to 5)**

| Track | 10:30 – 11:30 AM | 11:30 AM – 2:00 PM | 2:00 – 3:00 PM |
| --- | --- | --- | --- |
| **1. Infra & Azure** | Deploy WebSocket ingestor and SQLite WAL or Postgres on Azure Container Apps. | Add 1 s control loop, weather holds, and verified receipt ledger. | Check for dropped packets, expose `/status`, and stream JSON logs. |
| **2. Physics & GNC** | Build local RK4 simulator and VM linter; qualify `ascent_v1` to LEO. | Add `booster_landing` (-62% S1 cost), Lambert TOF solver, and `step_site()` FDIR. | Qualify off-Earth or reentry scripts and tune vehicle stages. |
| **3. Durable + Claude** | Connect Durable workflows and Claude Fable 5.2 to your local database. | Trigger Claude on crash traces, geoscan flushes, and open RFPs to iterate code. | Keep decision logs and recovery traces ready for table demos. |
| **4. Economy & Strategy** | Pick your market angle and map out your first supply chain. | Publish public utility tariffs, bid sealed RFPs, or negotiate P2P contracts. | Grow company NEV and keep assets healthy into the 4:30 PM broadcast. |
