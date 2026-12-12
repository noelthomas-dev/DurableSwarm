<!-- Source: https://mntnview-hack.durableintel.com/cookbooks/azure-deployment-runbook -->
<!-- Page title: Deploying to Azure Container Apps · Systems of Intelligence -->

> Containerize your ground services, deploy one persistent replica on Azure Container Apps, and keep logs live for 3:00 PM demos.

[← All Cookbooks](https://mntnview-hack.durableintel.com/cookbooks) How-To · Microsoft Azure & Live Ops

# Deploying to Azure Container Apps

Containerize your ground services, deploy one persistent replica on Azure Container Apps, and keep logs live for 3:00 PM demos.

[Minimal Multi-Process Containerfile](#minimal-multi-process-containerfile) [Build in ACR & Deploy to Azure Container Apps](#build-in-acr-deploy-to-azure-container-apps) [Verify Live Status & Prepare for 3:00 PM Floor Judging](#verify-live-status-prepare-for-3-00-pm-floor-judging)

Prerequisites

- Azure CLI (`az`) signed in with your $200 hackathon voucher
- Environment variables `SPACERACE_API_TOKEN`, `ANTHROPIC_API_KEY`, and `DURABLE_API_KEY`
- Working `ground_segment/supervisor.py` exposing `GET /status` on port 8080

## Minimal Multi-Process Containerfile

Package your stream ingestor, 1 s control daemon, and Claude Fable 5.2 + Durable worker into one reproducible image with a lightweight HTTP `/status` handler.

Dockerfile · dockerfile

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ground_segment/ ./ground_segment/
COPY flight_sw/ ./flight_sw/
ENV PYTHONUNBUFFERED=1
ENV DB_PATH=/data/ground_segment.db
VOLUME ["/data"]
EXPOSE 8080
CMD ["python3", "-m", "ground_segment.supervisor"]
```

## Build in ACR & Deploy to Azure Container Apps

Ship a single always-on replica (`--min-replicas 1 --max-replicas 1`) so scale-to-zero never drops your WebSocket connection and two replicas never race on SQLite.

deploy_azure.sh · bash

```bash
RG="rg-team-ground-segment"
LOC="eastus2"
ACR="acrteamspacerace01"
ENV="cae-ground-segment"
APP="ground-segment"

az group create -n "$RG" -l "$LOC"
az acr create -g "$RG" -n "$ACR" --sku Basic --admin-enabled true
az acr build -r "$ACR" -t ground-segment:v1 .

az containerapp env create -g "$RG" -n "$ENV" -l "$LOC"
az containerapp create -g "$RG" -n "$APP" --environment "$ENV" \
  --image "$ACR.azurecr.io/ground-segment:v1" \
  --registry-server "$ACR.azurecr.io" \
  --min-replicas 1 --max-replicas 1 \
  --cpu 1.0 --memory 2.0Gi \
  --ingress external --target-port 8080 \
  --secrets \
    spacerace-token="$SPACERACE_API_TOKEN" \
    anthropic-key="$ANTHROPIC_API_KEY" \
    durable-key="$DURABLE_API_KEY" \
  --env-vars \
    SPACERACE_API_URL="$SPACERACE_API_URL" \
    SPACERACE_API_TOKEN=secretref:spacerace-token \
    ANTHROPIC_API_KEY=secretref:anthropic-key \
    DURABLE_API_KEY=secretref:durable-key
```

## Verify Live Status & Prepare for 3:00 PM Floor Judging

Fetch your Container App FQDN, check `/status`, and keep `az containerapp logs show --follow` open alongside your versioned `flight_sw/` repo and Durable workflow traces when judges walk the floor.

verify_azure.sh · bash

```bash
FQDN=$(az containerapp show -g "$RG" -n "$APP" --query properties.configuration.ingress.fqdn -o tsv)
curl -fsSL "https://$FQDN/status" | jq .
az containerapp logs show -g "$RG" -n "$APP" --follow
```

expected output

```
{
  "healthy": true,
  "stream_epoch": 1,
  "last_seq": 412,
  "active_workflows": 3,
  "last_tick": 188
}
```

> **Note**
>
> Pinning one replica on Microsoft Azure keeps your WebSocket ingestor and stream cursor alive after laptops close.
>
> More Cookbooks [16-Tick WebSocket Ingestor & SQLite Store →](https://mntnview-hack.durableintel.com/cookbooks/stream-ingestor)[J2000 Ephemeris, Azimuth Corridor & Lambert TOF Workbench →](https://mntnview-hack.durableintel.com/cookbooks/astrodynamics-workbench)[Local 0.5 s RK4 Physics Twin & Pre-Flight HITL Pipeline →](https://mntnview-hack.durableintel.com/cookbooks/local-rk4-hitl-pipeline)[Hybrid Swarm: 1 s Control Plane + Claude Fable 5.2 + Durable API →](https://mntnview-hack.durableintel.com/cookbooks/hybrid-swarm-architecture)[Off-Earth step_site() FDIR, Thermal & Cryo Survival →](https://mntnview-hack.durableintel.com/cookbooks/site-autonomy-fdir)
