# flight-qa — orbital-survival qualification for step_site() controllers

    python3 campaign.py --calibrate                                   # twin vs real match numbers (must all be OK)
    python3 campaign.py --compare controllers/*.py --designs flown plus_radiator --seeds 10 --parts 15.6
    python3 campaign.py --controller controllers/site_fdir_v4.py      # exit 0 = PASS all gates

Layers: L1 real-VM lint -> L2 strict VM (2,400 ops, 16 KB, copy-on-call helpers, VmError latches actuators at FULL power)
-> L3 orbit_twin: doc physics + 15 fault scenarios x N seeds, zero ground contact -> L4 paid $750 stand (human approval only).
Gates per scenario: 100% survival, end health >= 0.60, peak < 395 K, low > 218 K, 0 VmErrors, ops <= 2400, mem <= 16 KB.
Every twin constant is tagged DOC / REAL / ASSUM in orbit_twin.py. ASSUM items (repair rate, single-loop share,
stowed conduction) must be confirmed by one stand run or a flight before the numbers are trusted for money decisions.
