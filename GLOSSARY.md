# Space Race Swarm

The language our team uses for running an autonomous company in the Space Race simulation and for deciding who responds to what.

## Language

**In-game event**:
Anything the simulation does to or around our company that may call for a response: a hazard, a fault, a weather or comms change, a market or contract move, a rival's action, or a server interruption.
_Avoid_: variable, incident

**NEV**:
Net Economic Value, the leaderboard score taken at match end: cash and escrow, plus appraised off-Earth infrastructure, fleets, kits, recovered boosters, pads and stockpiles, minus credit debt.
_Avoid_: money, cash (cash is only one part of NEV)

**Coverage matrix**:
The table with one row per in-game event, naming its signal, owner, response and gate.
_Avoid_: coverage spec, event table

**Owner**:
The one loop, agent or teammate responsible for responding to an in-game event.
_Avoid_: handler

**Human gate**:
A point where a planned response waits for a teammate's approval before it may be carried out.
_Avoid_: approval step, manual review
