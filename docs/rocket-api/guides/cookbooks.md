<!-- Source: https://mntnview-hack.durableintel.com/cookbooks -->
<!-- Page title: Ground-Segment Cookbooks · Systems of Intelligence -->

> Six runnable reference builds: 16-tick WebSocket ingestor, Lambert solver, local RK4 physics twin, site FDIR, hybrid swarm loop, and Azure deployment.

How-To Guides · Cookbooks

# Ground-Segment Cookbooks.

Six starter builds with runnable code and test commands: WebSocket storage, launch azimuth and Lambert math, local RK4 ascent, site FDIR, hybrid control loop, and Azure Container Apps.

Six Engineering Guides

[Telemetry & Persistence20 min](https://mntnview-hack.durableintel.com/cookbooks/stream-ingestor)

### 16-Tick WebSocket Ingestor & SQLite Store

Save stream packets keyed by (stream_epoch, seq) before the 16-tick server ring drops them.

[Astrodynamics & Mission Design30 min](https://mntnview-hack.durableintel.com/cookbooks/astrodynamics-workbench)

### J2000 Ephemeris, Azimuth Corridor & Lambert TOF Workbench

Compute explicit launch_azimuth_deg and patched-conic tof_hours locally from GET /v1/catalog.

[Onboard GNC & FDIR35 min](https://mntnview-hack.durableintel.com/cookbooks/local-rk4-hitl-pipeline)

### Local 0.5 s RK4 Physics Twin & Pre-Flight HITL Pipeline

Lint VM syntax, simulate 0.5 s polar RK4 ascent locally for $0, and write explicit vis-viva SECO guidance.

[Control Plane & Durable Swarm30 min](https://mntnview-hack.durableintel.com/cookbooks/hybrid-swarm-architecture)

### Hybrid Swarm: 1 s Control Plane + Claude Fable 5.2 + Durable API

Separate deterministic 1 s actuation from long-horizon Claude Fable 5.2 and Durable Intelligence workflows.

[Off-Earth Edge Autonomy25 min](https://mntnview-hack.durableintel.com/cookbooks/site-autonomy-fdir)

### Off-Earth step_site() FDIR, Thermal & Cryo Survival

Keep lunar, Martian, and orbital assets alive through 14-day nights, CME storms, 395 K thermal limits, and LH2 boiloff.

[Microsoft Azure & Live Ops20 min](https://mntnview-hack.durableintel.com/cookbooks/azure-deployment-runbook)

### Deploying to Azure Container Apps

Containerize your ground services, deploy one persistent replica on Azure Container Apps, and keep logs live for 3:00 PM demos.
