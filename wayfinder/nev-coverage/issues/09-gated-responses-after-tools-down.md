# Who approves gated responses after tools-down?

Type: grilling
Status: open
Blocked by: 04

## Question

We keep a human gate on flight and site software and on builds over $250k. After tools-down at 3:00 PM the match still has 43% of its ticks to run (to about 6:00 PM), and nobody may be at the dashboard. The 3:00 PM lock covers only the project submission; no source says game actions stop.

1. What happens to gated responses in that window: do they wait and expire, run under standing orders a teammate approved before 3:00 PM, or does the gate change at 3:00 PM?
2. Which kinds of response get a standing order, and with what limits (spend cap, cash floor, required test results)?
