# Launch forensics: who launched the 7 rockets on 2026-12-12 (times UTC)

Collected 20:14 UTC from the Azure team VM (20.245.219.145). No secrets inside (checked for the team token and API keys).

## Finding
- The launches were started by SSH sessions using the key labelled `claude-code-azure-vm`
  (SHA256:NJKLuuEOcvNKEnUrJnkjYuxmWvsQqAkFb72SUpNzKV4) from 167.220.27.224.
  - 19:53-19:55: many short sessions; `playbook/t0.sh` ran at 19:55:47 (`controller/t0-195547.log`).
  - 20:00:13-20:00:18: sessions; `match.toml` rewritten 20:00:19; `team-controller` container started 20:00:29
    (`controller/container_start.txt`). The controller then launched flight 1 + relaunch 1-6 by itself
    (ticks 1367-1458, `controller/timeline.json`).
- That agent ran on a teammate's machine and reached the VM over SSH. **Its reasoning trace (Claude Code transcript)
  is on that machine, not on the VM, so it is NOT in this archive.** On that machine it is under
  `~/.claude/projects/<project-folder>/*.jsonl` (sessions active 19:50-20:10 UTC).
- Plans `coolant-fix-1` (tick 1505) and `thermal-fix-1` (tick 1537), approved_by "user (via claude)", uploaded
  site programs `site-v2-a30770bf` and `site-v3-4decfe5f` to the buses. Full bodies incl. program source:
  `controller/plan_*.json`. Their origin is the VM's local interface (sent over one of the SSH sessions).

## What IS here
- `onbox_claude_session/`: the only Claude Code session that ran ON the VM (started 19:58:21, user from a Mac,
  prompt: "Space Race economy plan ..."). It is a READ-ONLY competitive monitor: it never sent actions or plans.
  Note: it calls the MCP tools `get_leaderboard` / `poll_company_stream` on a 15-minute loop; the server bills
  leaderboard reads (~$208 each).
- `ssh/`: sshd accepted-login log since boot, key fingerprints with labels, `last`.
- `controller/`: t0 log, triage, merged config that flew, controller timeline and status, the four plans,
  every action receipt / event / flight playback from our stream (launches, faults, losses).

## Keys on the VM
- `swarm-team-azure` = the key created with the VM (used by the owner's Claude Code on `insight`).
- `claude-code-azure-vm` = the launching agent's key.
- `noelsimonthomas31@gmail.com` = a third key.
