# Deploy the staged survival fix before anything flies

Type: task
Status: open
Blocked by: 08

## Question

Teammates staged a fix that is not live: the `site_fdir_v4` and `lifter_safe_v1` onboard programs, a controller with a fleet-health gate and spent-stage scrap (image built 20:19 UTC, not running), and a one-launch probe config. The running controller still binds `site_fdir_v1`, and re-enabling relaunch on it would repeat the loss.

Checklist, once "Which NEV engine do we commit to?" says fly:

- [ ] Agree who does this: the teammate who staged it, or this session.
- [ ] Settle the two versions of `site_fdir_v4.py` (knowledge dump, 3,931 bytes; host disk, 4,058 bytes with the 0.7 duty cap) and give the chosen file one autonomy-stand run ($750).
- [ ] Rebuild and restart team-controller from the host-disk source with the probe config merged.
- [ ] Fix the booster-discount receipt match in the same rebuild. It overprices the next lifter by about $45,800 in cost checks.
- [ ] Confirm from the stream that the bus is bound to v4, and that the spent stage is scrapped or bound to `lifter_safe_v1`.
- [ ] Watch the 50-tick and 300-tick gates before any second launch.

Known gaps in v4: no response to cryo boil-off, silica glaze or the slow health wear; no real-server evidence for lunar night, CME storm or the leak at live rates.

## Comments

**1:40 PM.** The launch-chain errors from "Is the staged launch ready to fly?" are fixed in `team-sample/` and live, because a teammate rebuilt and redeployed the controller right after the fixes landed. Details and the remaining steps: `../research/18-launch-chain-fixes.md`.

- Fixed: the flight software that flew is back, the strict linter and local VM rules are restored, the stand check accepts `success`, and a stand `compile_error` now fails the mission before anything is bought.
- Changed by a teammate at the same time: the payload is now a beam bus (2 solar power transmitters, 2 radiators) with `site_beam_v1.py`, which has no stand run and fails the local twin's contract check.
- Still off, on purpose: `[relaunch] enabled = false`, and the six dead buses are uncleared.
- Trap: `playbook/remerge.sh` would silently put the compute probe payload back.
