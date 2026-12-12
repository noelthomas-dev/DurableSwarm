# Stop the data-fee leak

Type: task
Status: claimed
Blocked by: none

## Question

Data fees (`dsn_downlink_cost`) have cost us $185k and restarted at tick 2361, about 12:38 PM. They are overage charges on compact telemetry pulls: 10 to 12 per 8 ticks against 6 free. Nothing on the VM makes those calls.

Lead: the match server's own website calls `/v1/company/telemetry?compact=1` on timers of 2.5 to 4 seconds whenever a team token is connected in the browser (its bundle is saved at `/tmp/research-04/index.js` on the VM). Firefox on the Mac running this session holds open connections to the match server. Which requests it sends is not visible from here, and other teammates may have the site open too.

- [ ] Close every browser tab on `space-race.durableintel.com` that has our token connected, on every teammate's machine, or use "Forget this device" there.
- [ ] Confirm `dsn_downlink_cost` on our leaderboard row stops rising.
