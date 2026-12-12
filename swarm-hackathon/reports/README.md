# reports/

Local HTML reports for the Space Race hackathon. Every page is self-contained and works offline from `file://`. Open them straight from disk, e.g. `xdg-open reports/index.html` (the entry point).

| File | Workstream | What it is |
|---|---|---|
| `api-atlas.html` | C | **Main reference.** Every input and output of the match server: the 22 endpoints, all 48 actions, the 9 stream packet kinds, the WebSocket reconnect state machine, a costs and quotas cheat sheet, 8 worked workflows as sequence diagrams, a **plain-English primer of 155 physics, engineering and materials terms** (all 18 commodities, all 27 modules), a physics quick reference, the onboard VM I/O and a glossary. Includes a filter box (press `/`) and collapsible sections. |
| `strategy.html` | G | Strategy report. Generated from `analysis/` (`analysis/run_all.sh`). |
| `durable-intelligence.html` | B | Background research briefing on Durable Intelligence. |
| `agent-orchestration-spec.md` | G | Agent orchestration spec handed to workstream F (agent-ops). "As built" notes (H) mark where the build differs: real mission-control table names, plan handoff via `POST :8410/v1/plans`, `/api` route prefix. |
| `analysis/` | G | Python models behind `strategy.html`. |
| `index.html` | H | **Start here.** The game in five lines, the seven strategic conclusions, the recommended opening, biggest risks, lessons from the practice runs (bond losses, weather, deadlines), a colour-coded diagram of the team stack, a 4-person match-day runbook (9:30 → 15:00) and links to every report and dashboard. |

## Shared assets

- `assets/palette.css`: the single colour system for all reports and both React dashboards (mission-control and agent-ops). Plane colours: discovery is blue, stream and telemetry teal, actions orange, markets/RFPs/P2P purple, test stands red, MCP/docs gray, monitor agents green, coordinator gold, human decision magenta. It provides CSS variables (`--c-<plane>`, `--c-<plane>-bg`, `--c-<plane>-rgb`) and classes (`.plane-*`, `.tag-*`, `.fg-*`, `.legend`, `.swatch .sw-*`, `.src`, `.inferred`). Usage notes are in the file header.
- `assets/fonts/`: vendored Inter and JetBrains Mono variable fonts (OFL, @fontsource-variable 5.1.1; latin, latin-ext and greek subsets, ~206 KB). `palette.css` imports `fonts/fonts.css`, so the pages get the same typography offline on any machine. `palette.css` also defines a type scale (`--fs-*`) and a 4 px spacing scale (`--s-1`…`--s-8`).
- `assets/contrast_check.py`: WCAG contrast check over the palette (text tokens on every surface, plane colours on their fills, diagram nodes and bands). Run `python3 reports/assets/contrast_check.py` after any colour change; it exits 1 on failure. Currently 96/96 pairs pass, minimum ratio 5.21.
- `assets/mermaid.min.js`: vendored Mermaid 11.4.1 (jsDelivr, sha256 `a43bc1af…6f9e`), so diagrams render with no network. Load it with `<script src="assets/mermaid.min.js">`.

## Conventions

- Hue means a plane. Code, ids, field names and method badges stay neutral. Required vs optional is shown by weight and brightness, not colour.
- A fact from the game docs carries a source tag, e.g. `<span class="src">protocol §4.1</span>`. The tag refers to `docs-mirror/txt/`.
- Anything we inferred or estimated is marked `<span class="inferred">inferred</span>`.
- In `api-atlas.html`, Mermaid sources use `PALx_<plane>`, `PALbg_<plane>` and `PALrgba_<plane>` tokens. The page's script swaps these for the values in `palette.css` before rendering, so colours are defined in one place.
