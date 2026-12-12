<!-- Source: https://mntnview-hack.durableintel.com/cookbooks/hybrid-swarm-architecture -->
<!-- Page title: Hybrid Swarm: 1 s Control Plane + Claude Fable 5.2 + Durable API · Systems of Intelligence -->

> Separate deterministic 1 s actuation from long-horizon Claude Fable 5.2 and Durable Intelligence workflows.

[← All Cookbooks](https://mntnview-hack.durableintel.com/cookbooks) How-To · Control Plane & Durable Swarm

# Hybrid Swarm: 1 s Control Plane + Claude Fable 5.2 + Durable API

Separate deterministic 1 s actuation from long-horizon Claude Fable 5.2 and Durable Intelligence workflows.

[Two-Speed Control Architecture](#two-speed-control-architecture) [Deterministic Idempotent Action Dispatcher](#deterministic-idempotent-action-dispatcher) [Durable Workflow States & Verification](#durable-workflow-states-verification)

Prerequisites

- Running WebSocket ingestor writing into SQLite WAL or PostgreSQL
- Node.js 20+ (or Python `httpx`) for the deterministic action dispatcher
- Anthropic API key and Durable Intelligence API key from check-in

## Two-Speed Control Architecture

Use your ingested database as the shared state plane between two separate processes on Azure. Your deterministic daemon runs every second to read `telemetry_pulse`, `home_weather`, pass schedules, and approved directives, submitting refueling, weather-clear launches, and orderbook quotes with deterministic idempotency keys. Your strategic loop wakes Claude Fable 5.2 through Durable Intelligence triggers every 15 to 60 seconds (or on flight failure, geoscan flush, or RFP open) to diagnose crash traces and update flight software or mission directives. You can also expose a small read-only MCP server over your own database so Claude Code queries full history at $0 DSN cost.

## Deterministic Idempotent Action Dispatcher

Derive every `idempotency_key` deterministically from `(mission_id, step_name, target_tick)` so retries never double-buy propellant or duplicate builds. Confirm execution from incoming `action_receipt` packets.

ground_segment/dispatcher.ts · typescript Copy

```typescript
export interface QueuedBatchResult {
  ok: boolean;
  company_id: string;
  queued: number;
  deduplicated: boolean;
}

export async function dispatchIdempotentActions(
  baseUrl: string,
  token: string,
  idempotencyKey: string,
  actions: Record<string, unknown>[],
): Promise<QueuedBatchResult> {
  const delaysMs = [350, 800, 1600];
  let lastError: unknown;

  for (let attempt = 0; attempt <= delaysMs.length; attempt++) {
    try {
      const res = await fetch(`${baseUrl}/v1/company/actions`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
          'X-Spacerace-Source': 'daemon',
        },
        body: JSON.stringify({ idempotency_key: idempotencyKey, actions }),
      });

      if (res.status === 429 || res.status >= 502) {
        const retryAfter = Number(res.headers.get('Retry-After') ?? '0');
        const waitMs = Math.max(retryAfter * 1000, delaysMs[attempt] ?? 1600);
        if (attempt < delaysMs.length) {
          await new Promise((r) => setTimeout(r, waitMs));
          continue;
        }
      }
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}: ${await res.text()}`);
      }
      return (await res.json()) as QueuedBatchResult;
    } catch (err) {
      lastError = err;
      if (attempt < delaysMs.length) {
        await new Promise((r) => setTimeout(r, delaysMs[attempt]));
      }
    }
  }
  throw lastError;
}
```

## Durable Workflow States & Verification

Model every campaign through explicit states (`PLANNED`, `FUELED`, `AWAITING_WEATHER`, `LAUNCHED`, `IN_TRANSIT`, `ARRIVED`, `DEPLOYED`) advanced only by verified stream packets. Confirm idempotency by replaying a batch with the same `idempotency_key` and checking that `deduplicated` returns `true`.

verify_idempotency.sh · bash

```bash
KEY="smoke-idempotency-01"
BODY='{"idempotency_key":"'"$KEY"'","actions":[{"kind":"set_peering_policy","max_auto_relay_fee":500,"max_auto_pad_fee":25000}]}'
curl -fsSL -X POST -H "Authorization: Bearer $SPACERACE_API_TOKEN" -H "Content-Type: application/json" -d "$BODY" "$SPACERACE_API_URL/v1/company/actions"
curl -fsSL -X POST -H "Authorization: Bearer $SPACERACE_API_TOKEN" -H "Content-Type: application/json" -d "$BODY" "$SPACERACE_API_URL/v1/company/actions"
```

expected output

```
{"ok":true,"company_id":"co_01","queued":1,"deduplicated":false}
{"ok":true,"company_id":"co_01","queued":0,"deduplicated":true}
```

> **Note**
>
> Judges inspect this two-speed boundary during the 3:00 PM floor walkthrough: deterministic fast loop below, durable strategic agents above.
>
> More Cookbooks [16-Tick WebSocket Ingestor & SQLite Store →](https://mntnview-hack.durableintel.com/cookbooks/stream-ingestor)[J2000 Ephemeris, Azimuth Corridor & Lambert TOF Workbench →](https://mntnview-hack.durableintel.com/cookbooks/astrodynamics-workbench)[Local 0.5 s RK4 Physics Twin & Pre-Flight HITL Pipeline →](https://mntnview-hack.durableintel.com/cookbooks/local-rk4-hitl-pipeline)[Off-Earth step_site() FDIR, Thermal & Cryo Survival →](https://mntnview-hack.durableintel.com/cookbooks/site-autonomy-fdir)[Deploying to Azure Container Apps →](https://mntnview-hack.durableintel.com/cookbooks/azure-deployment-runbook)
