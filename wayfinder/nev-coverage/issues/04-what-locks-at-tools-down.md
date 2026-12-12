# What does the server lock at tools-down?

Type: research
Status: resolved
Blocked by: none

## Question

The schedule says "Submissions close" and "Tools down" at 3:00 PM. The live `/v1/health` reports `submissions_locked: false`, and `/v1/event` calls the match a "7-Hour Competition" scored on "Net Economic Value at Match End" with 10080 ticks.

1. When `submissions_locked` turns true, which requests does the server refuse: all actions, only software and blueprint uploads, registration, or nothing?
2. When does the match end in wall-clock time at the observed tick rate, and what share of its ticks falls after 3:00 PM?
3. Do the docs or the live server say anything else that changes at 3:00 PM or at match end (final appraisal rules, liquidation, debt)?

If the sources do not say, record that and name who can answer.

Findings go in `../research/04-what-locks-at-tools-down.md`.

## Answer

Full findings: [../research/04-what-locks-at-tools-down.md](../research/04-what-locks-at-tools-down.md) (read at ticks 2350–2408).

1. `submissions_locked` is a manual organizer switch on the tournament project submission (`/v1/company/submission`: public GitHub repo, one-minute video, optional notes). No source says it refuses game actions, uploads or registration; registration has its own separate lock. The exact refusal response is undocumented and untested. Organizers on Discord can confirm.
2. Our company has not submitted: `whoami` at tick 2406 shows `submission_complete: false` and no links, and nothing in our stack calls the endpoint. It is free and must be done by a teammate before 3:00 PM.
3. Measured rate is 2.500 s/tick (2.501 over ticks 157–2408). Tick 10080 lands at about 6:00 PM PST. 3:00 PM is about tick 5757, so about 43% of the match's ticks come after tools-down.
4. "Tools down" is a rule for people; the docs tell teams to keep the swarm running through the 4:30 PM finals. NEV at match end uses the same formula as the live one; no final liquidation or debt settlement rule is documented.
5. Unknown: what the server does at tick 10080, and whether judging and prizes use NEV at 3:00–3:30 PM or at tick 10080 (which falls after the 5:15 PM awards). Organizers can change speed, pause or reset the match at any time.
