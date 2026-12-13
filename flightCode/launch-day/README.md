# Launch day, 12 Dec 2026

What ran against the real game server on the afternoon of the match, kept as flown.

- `site-programs/`: `site_fdir_v6.py` is `site_fdir_v4` with a steady duty target for two-cluster buses. It was bound to `asm-92338` at tick 7974 and to `asm-103858` at tick 8137 and took company income from about $105 to $260 per tick. `site_fdir_v5.py` (single-loop cap for the one-cluster repair bus) was never bound. The `twin_*` files are the simulator runs behind both.
- `lunar-flight/`: the recipe, config and plans for a kit-less Starter flight to `leo_return` and on to `lunar_gateway`. Confirmed at tick 9284; never funded, so it did not fly. `watch.log` is the watcher's record.
- `ops-scripts/`: the scripts used on the VM to confirm launches, bind programs, repair, restock and read state. They read the controller token at run time and contain no secrets. Not a tool: a record.

Facts and outcomes are in `wayfinder/nev-coverage/map.md`.
