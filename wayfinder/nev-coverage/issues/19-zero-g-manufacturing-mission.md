# Can we fly a zero-g manufacturing mission and sell the product?

Type: research
Status: resolved
Blocked by: none

## Question

The user wants to launch a rocket, manufacture in zero gravity and sell the product. Zero-g goods have had no supply all match, so the price sits at its base ($137,700 to $241,800 per tonne).

1. How does zero-g manufacturing work in this game: which modules and recipes, what inputs, what rate, where it counts as undisturbed microgravity, and how the product must return to Earth to be sold?
2. What is the smallest mission we can fly from Tanegashima with our lifter and about $1.12M: vehicle and factory design, feedstock, number of launches, cost?
3. How many ticks from go to first sale, and what does it earn by tick 10080? What NEV does it leave if a step fails?
4. What can our software already do, and what must be built or approved first (controller support, the site program's recipe, a reentry program, plans)?
5. Go or no-go, and the first three concrete actions.

Findings go in `../research/19-zero-g-manufacturing-mission.md`.

## Answer

Findings: [19-zero-g-manufacturing-mission](../research/19-zero-g-manufacturing-mission.md).

- **Conditional go, staged.** Two launches, about $847K, return 4.45 t of `zero_g_biopharma` for about $1.06M: NEV about $1.49M against $1.19M. Each later cycle adds about $0.31M.
- Factory: `frame_orbital` + `shipyard_core` + `solar_array` + `radiator`, 9.05 t, $99,000, at `leo_freeflyer` (251 m/s plane change). Feedstock costs $12,868 per tonne and yields 0.36 t of product per tonne.
- First sale about 580 ticks after go, most of it people time. The factory needs about 15 ticks alive per batch.
- Failure cases: launch 1 lost or no product, NEV about $0.78M to $0.86M; reentry fails, about $0.43M.
- Four unknowns can each end it: buying `refined_rare` on Earth, what sets `microgravity_disturbed_tick`, how the return transit and capsule are accepted, and the 0.18 return discount.
- Software: launch 1 needs configuration and a site program that sets `recipe`. The return leg has no controller support and must run as approved plans before 3:00 PM.
- First actions: a 0.01 t `refined_rare` test buy, a capsule design with a $2,000 reentry stand run, then the factory blueprint and site program.
