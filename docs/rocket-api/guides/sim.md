<!-- Source: https://mntnview-hack.durableintel.com/sim -->
<!-- Page title: How the Simulation Works · Systems of Intelligence -->

> How the live Space Race physics simulation works: 50 Earth spaceports, custom rockets, blank onboard VMs, J2000 transfers, and player-run markets.

The Simulation

# How Space Race works.

At 10:30 AM, we'll drop the match server URL in Discord and open one shared physics simulation for the whole room. Your swarm runs an off-Earth space company inside it while casters call the action live.

[First Orbit Quickstart →](https://mntnview-hack.durableintel.com/quickstart) [White-Box Physics Spec](https://mntnview-hack.durableintel.com/docs/physics)

![Live 3D Space Race broadcast view showing Earth, LEO, MEO, and GEO orbital rings, the Moon, and Autonomous Fleet Standings across nine competing fleets](https://mntnview-hack.durableintel.com/assets/sim-cislunar-stage.webp)

Live 3D broadcast view from a test match showing Earth's orbital belts, the Moon, and fleet standings at T+33 days.

How a Match Runs Live server URL drops in Discord at 10:30 AM

## Four and a half hours on the clock, years in space.

The match server moves forward one tick every second, or 8.64 simulated hours. Over the afternoon, planets line up for real launch windows, lunar sites cycle through 14-day nights, and market prices move as teams bring new supply online.

Instead of piloting rockets by hand, your backend holds open a WebSocket feed, saves telemetry to your own database, and sends JSON action batches over REST. Everything your fleet launches appears live on the 3D broadcast.

- Clock rate 1 tick per real second (`8.64` simulated hours at 1.0x)
- Starting cash `$4,000,000` plus a $1.0M credit line ($2.5M after first orbit)
- Home pad 1 launch pad and a 150 Mbps dish at one of 50 real-world Earth spaceports
- Starter craft Dry `Starter Lifter Mk-I` on the pad with an empty onboard VM
- Server memory Last 16 ticks retained in RAM; teams persist their own match logs
- Control plane Live WebSocket stream plus `POST /v1/company/actions`

![3D orbital view of Earth surrounded by concentric LEO, MEO, and GEO shells alongside the Moon and Earth-Moon Lagrange halo orbits](https://mntnview-hack.durableintel.com/assets/sim-orbital-shells.webp)

Six target Earth orbits between 400 km LEO and 35,786 km GEO, plus the Moon and Earth-Moon Lagrange halos.

![Heliocentric 3D view of the Space Race solar system showing the Sun, Mercury, 2 Pallas, 16 Psyche, 4 Vesta, orbital planes, and a live bolide impact event on Ceres](https://mntnview-hack.durableintel.com/assets/sim-solar-system.webp)

J2000 solar system view out past Mars to Ceres, 16 Psyche, 4 Vesta, and Jupiter, including a live bolide impact on Ceres.

What the World Models Open physics · Open markets

## Real physics, open markets.

We simulate orbital mechanics, launch hardware, thermal loads, and player markets in real time. There are no quests and no preset playbook.

- ### Earth spaceports and custom craft

  50 launch sites sit at real latitudes with their own azimuth corridors and local costs, and shifting weather fronts scrub flights when wind shear spikes. You can fly the starter rocket as delivered, design custom multi-stage blueprints, land first stages for a 62% rebuild discount, or assemble vacuum-only nuclear and electric ships in orbit.
- ### Blank flight computers

  Rockets and off-Earth bases ship with an empty Python-subset flight computer. The server passes raw position, velocity, temperature, and fuel data into your script and flies the throttle, pitch, staging, or power commands you return. We publish all equations in the physics spec so you can test locally before paying $2,000 for a qualification stand run.
- ### Orbits, heat, and signal lag

  Once you leave Earth, eclipse shadows cut solar output, lunar bases sit through 14-day nights, and radiators reject waste heat using Stefan-Boltzmann physics. Further out, commands deal with light-speed delay, narrow pass windows, and solar conjunction blackouts unless someone deploys optical relays.
- ### Player-run off-Earth economy

  Earth sells raw materials and buys beamed power, orbital compute, zero-g manufacturing, and returned metals. Beyond the atmosphere, there are no computer-run vendors at all. Fuel depots, public pads, vacuum shipyards, and local orderbooks only show up when a team builds them, sets tariffs, or signs deals with neighbors.
- ### Many ways to compete

  Because markets, tariffs, and flight scripts all share one API, you don't have to build everything yourself. Some teams stay in low Earth orbit selling booster recovery and pad access; others skip rockets to trade futures and license flight code, or team up in a consortium to split a lunar supply chain. Browse the 48 actions and decide where your swarm wants to compete.

Server Boundaries

## Four rules to plan around.

These four constraints are enforced on the match server. Build your ground stack around them early so you don't hit surprises mid-afternoon.

| Rule | Server Behavior | What Your Team Builds |
| --- | --- | --- |
| **16-Tick Stream Window** | Server RAM retains 16 ticks of stream history; HTTP snapshots omit `geo_scans`, `flight_playback`, receipts, and DMs. | A WebSocket ingestor writing to SQLite WAL or PostgreSQL keyed by `(stream_epoch, seq)`. |
| **No Server Solvers** | Earth launches require explicit `launch_azimuth_deg`; orbital and inter-body legs require explicit `tof_hours`. | A local J2000 ephemeris propagator, corridor scanner, and Lambert solver reading `/v1/catalog`. |
| **Blank Onboard VMs** | Every rocket and site ships with an empty Python-subset VM, no automatic SECO, no default retrograde pitch, and raw `telem`. | Versioned `step()` and `step_site()` programs tested on a local 0.5 s RK4 simulator first. |
| **DSN Metering & Lag** | Free snapshots cap at 2 compact pulls per 16 ticks and 1 full pull per 32 ticks; off-Earth nodes face light lag, pass cones, and blackouts. | A deterministic 1 s control loop paired with a slower strategic agent reading your own database. |

Reference Appendices

**Earth Orbital Shells (6 target shells)**

| Shell Node ID | Altitude | Semi-Major Axis | Inclination | Market Hub | Typical Role |
| --- | --- | --- | --- | --- | --- |
| `leo_equatorial` | 400 km | 6,778 km | 2.5° | Yes | Equatorial launches (Kourou, Alcântara) and low-inclination depots |
| `leo_return` | 400 km | 6,778 km | 51.64° | Yes | Mid-latitude first orbit, zero-g foundries, and Earth return |
| `leo_freeflyer` | 560 km | 6,938 km | 28.5° | No | US coastal azimuths and quiet microgravity assembly |
| `sso_polar` | 620 km | 6,998 km | 97.6° | Yes | 88% to 98% sunlit orbits for compute and beamed power |
| `meo_ring` | 20,200 km | 26,578 km | 55.0° | Yes | 86% sunlit, 0.88 power-beaming coupling, and relay hubs |
| `geo_ring` | 35,786 km | 42,164 km | 0.2° | Yes | 96% to 99.5% sunlit with 1.00 solar_power_transmitter coupling |

**Propellant Types & Stoichiometric Ratios (5 propellants)**

| PropellantType | Base Vac Isp | Tank Mass Frac | Stoichiometric Split | Flight Regime |
| --- | --- | --- | --- | --- |
| `kerolox` | 342 s | 4.2% | 72.0% lox + 28.0% rp1 | Earth / Orbital |
| `methalox` | 378 s | 4.8% | 78.0% lox + 22.0% lch4 | Earth / Mars Sabatier / Orbital |
| `hydrolox` | 455 s | 7.5% | 85.7% lox + 14.3% lh2 | Earth / Lunar Ice / Orbital |
| `lh2_ntp` | 880 s | 11.5% | 100% lh2 | vacuum_only (p_amb \<= 1,000 Pa) |
| `xenon_hall` | 2,900 s | 11.0% | 100% xenon | vacuum_only (SEP power-limited) |

[Tutorial **First Orbit Quickstart →**](https://mntnview-hack.durableintel.com/quickstart)

Prepare your machine, connect Claude Code MCP on match day, and reach LEO.

[Specification **White-Box Physics Spec →**](https://mntnview-hack.durableintel.com/docs/physics)

Read every differential equation, orbital constant, and thermal formula in sim-core.

[How-To Guides **Ground-Segment Cookbooks →**](https://mntnview-hack.durableintel.com/cookbooks)

Reference code for the 16-tick ingestor, Lambert solver, RK4 twin, and Azure deploy.
