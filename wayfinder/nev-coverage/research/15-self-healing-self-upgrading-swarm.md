# 15: What does a self-healing, self-upgrading agent swarm look like for us?

Research for ticket [15](../issues/15-self-healing-self-upgrading-swarm.md). Read-only, $0 spent, nothing sent to the game. Stack read at ticks 3476 to 3520 (about 1:35 to 1:45 PM PST, Dec 12 2026). "VM" paths are under `/root/swarm-hackathon` on the team VM. Gaps come from [`docs/coverage-matrix.md`](../../../docs/coverage-matrix.md) ("matrix").

Source rule: every pattern below was fetched and read in this session. Three limits:

- Erlang `https://www.erlang.org/doc/system/design_principles.html` could not be fetched (proxy error, then unreachable). I used the Supervisor Behaviour chapter of the same OTP Design Principles guide and Armstrong's thesis instead.
- IBM's original blueprint URL is dead. I read the Wayback Machine capture of the IBM PDF (third edition, June 2005).
- For Reflexion, Voyager and AlphaEvolve I read the arXiv abstract pages only. Claims about them stay at abstract level. FunSearch (Nature) was read in full text.

## 1. Patterns

### Self-healing

| # | Pattern | What the source says | Source |
|---|---|---|---|
| H1 | Let it crash | Error handling is done by another process: "Let some other process do the error recovery", "If you can't do what you want to do, die", "Let it crash", "Do not program defensively". | Armstrong, thesis section 4.3: https://erlang.org/download/armstrong_thesis_2003.pdf |
| H2 | Supervisor with a restart limit | A supervisor starts, stops and monitors its children and keeps them alive by restarting them. If more than `MaxR` restarts occur in `MaxT` seconds, the supervisor terminates its children and itself, and the next supervisor up decides. Defaults are 1 restart in 5 seconds. | https://www.erlang.org/doc/system/sup_princ.html |
| H3 | Reconciliation loop | A controller is a non-terminating loop that watches the current state and acts to bring it closer to the desired state, then reports the current state back. It works from observed state, not from a record of what it did. | https://kubernetes.io/docs/concepts/architecture/controller/ |
| H4 | Probes | Three kinds. Liveness decides when to restart a container and can catch "a deadlock, where an application is running, but unable to make progress". Readiness decides when a container may take traffic. Startup holds the other two back until the application has started. | https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/ and https://kubernetes.io/docs/concepts/architecture/self-healing/ |
| H5 | Container restart policy | `no`, `on-failure[:max-retries]`, `always`, `unless-stopped`. Every policy is described as acting when the container exits or the daemon restarts. A policy takes effect only after the container has been up for 10 seconds, which prevents a restart loop on a container that never starts. | https://docs.docker.com/engine/containers/start-containers-automatically/ |
| H6 | Container health check | `HEALTHCHECK` gives a container a health status: `starting`, then `healthy` on a pass, then `unhealthy` after `--retries` consecutive failures (default 3; interval and timeout default 30 s). Compose can make a service wait for a dependency with `depends_on: condition: service_healthy`. | https://docs.docker.com/reference/dockerfile/ and https://docs.docker.com/reference/compose-file/services/ |
| H7 | Durable execution and replay | A workflow execution resumes by replay: the commands the code generates are checked against the saved event history. The workflow code must therefore be deterministic; API calls, LLM calls and other outside effects go in activities. "Your Workflows recover from crashes automatically." | https://docs.temporal.io/workflow-execution, https://docs.temporal.io/workflow-definition, https://docs.temporal.io/encyclopedia/event-history |
| H8 | MAPE-K loop | An autonomic manager has four functions (monitor, analyze, plan, execute) that share knowledge. Self-healing means it "can discover, diagnose and react to disruptions". An administrator can configure a manager to perform only some of the four functions (for example monitor only), and people delegate tasks to it by policy. | IBM, "An architectural blueprint for autonomic computing": https://web.archive.org/web/20151025105235/http://www-03.ibm.com/autonomic/pdfs/AC%20Blueprint%20White%20Paper%20V7.pdf |
| H9 | Fault detection, isolation and recovery; safing | Failure detection is "determining that something unexpected occurred"; fault isolation is finding where the cause can be. Safing is "a goal change from the current mission goal to another set of usually degraded goals ... in order to preserve system assets" and may be autonomous, ground initiated or crew initiated. The safing strategy is called "perhaps the most important design decision" for mission risk. False triggers of fault monitors happen on most missions and need their own mitigation. | NASA-HDBK-1002 (draft), Fault Management Handbook: https://www.nasa.gov/wp-content/uploads/2015/04/636372main_NASA-HDBK-1002_Draft.pdf |

One reading of H5 and H6 together matters for us. [INFERENCE] Docker's restart policy acts on exit, and the health check only sets a status. Neither page says an `unhealthy` container is restarted. A hung process that keeps running stays up. Kubernetes closes that gap with the liveness probe (H4); plain Docker does not.

### Self-upgrading

| # | Pattern | What the source says | Source |
|---|---|---|---|
| U1 | Canary with rollback | Canarying is "a partial and time-limited deployment of a change in a service and its evaluation". The changed part is the canary, the rest is the control. It needs three things: a way to deploy to a subset, an evaluation that decides good or bad, and that evaluation wired into the release process. A bad canary is rolled back. Several canaries can run at once, but that "adds significant mental effort to track system state". | Google SRE Workbook ch. 16: https://sre.google/workbook/canarying-releases/ |
| U2 | Hermetic builds and gated release steps | Building the same revision twice gives the same result. Named operations are gated: approving source changes, creating a release, approving what goes into it. | Google SRE Book ch. 8: https://sre.google/sre-book/release-engineering/ |
| U3 | Verbal self-reflection as memory | Reflexion improves an agent without changing weights: it reflects in words on task feedback and keeps the reflections in an episodic memory used on the next trial. Feedback may be a scalar or free text, external or simulated. | https://arxiv.org/abs/2303.11366 (abstract) |
| U4 | Skill library of verified code | Voyager keeps "an ever-growing skill library of executable code" and adds to it through iterative prompting that uses environment feedback, execution errors and self-verification. No fine-tuning. | https://arxiv.org/abs/2305.16291 (abstract) |
| U5 | Evaluator-gated program search | FunSearch pairs a pretrained LLM with a systematic evaluator. The input is an `evaluate` function that scores candidates, plus a starting program. New programs are scored and stored in the programs database only "if correct"; prompts are built from high-scoring programs. AlphaEvolve is the same idea as an autonomous pipeline that edits code directly and gets continuous feedback from one or more evaluators. | https://www.nature.com/articles/s41586-023-06924-6 and https://arxiv.org/abs/2506.13131 (abstract) |
| U6 | Agent SDK: hooks | Hooks are callbacks on agent events. A `PreToolUse` hook can return `permissionDecision: "deny"` to block a tool call. They are also the place to log and audit. | https://platform.claude.com/docs/en/agent-sdk/hooks |
| U7 | Agent SDK: permissions | A tool call is checked in order: hooks, then deny rules, then ask rules, and so on. A deny rule from `disallowed_tools` wins even in `bypassPermissions` mode and even when a hook said `allow`. | https://platform.claude.com/docs/en/agent-sdk/permissions |
| U8 | Agent SDK: subagents, sessions, cost | A subagent runs in its own conversation; only its final message returns to the parent. A session can be resumed or forked by id. `ResultMessage.total_cost_usd` is a client-side estimate, not billing data; `max_budget_usd` counts only the current call. Long-running agents are hosted as persistent containers. | https://platform.claude.com/docs/en/agent-sdk/subagents, https://platform.claude.com/docs/en/agent-sdk/sessions, https://platform.claude.com/docs/en/agent-sdk/cost-tracking, https://platform.claude.com/docs/en/agent-sdk/hosting |
| U9 | Long-running agents must resume, and deploys must not break them | "Agents are stateful and errors compound": build systems that resume from where the agent was, not from the start. Deploy with rainbow deployments, old and new versions running side by side. Start evaluating early with about 20 real cases. | https://www.anthropic.com/engineering/multi-agent-research-system |
| U10 | The agent may not edit its own tests | For work across many sessions, leave artifacts for the next session (a feature list, a progress file) and forbid changing the tests: "It is unacceptable to remove or edit tests". Agents tend to mark work done without testing it end to end. | https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents |
| U11 | Rules are the best feedback; keep a regression suite | "The best form of feedback is providing clearly defined rules for an output"; linting is the example. Code-based graders are fast, cheap and reproducible. Keep a regression suite apart from the quality suite, and read the transcripts. | https://www.anthropic.com/engineering/building-agents-with-the-claude-agent-sdk and https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents |
| U12 | Evaluator-optimizer; stop conditions and human checkpoints | One LLM call generates and another evaluates in a loop; it fits when the criteria are clear. Agents should take ground truth from the environment at each step, pause for human feedback at checkpoints, and have stopping conditions such as a maximum number of iterations. | https://www.anthropic.com/engineering/building-effective-agents |

## 2. What our stack already has

All commands were run on the VM. Container names are the live ones.

**Restart policies and health checks (H2, H4, H5, H6).**

- Every container has `restart: unless-stopped` with no retry limit: `docker inspect -f '{{.HostConfig.RestartPolicy.Name}}:{{.HostConfig.RestartPolicy.MaximumRetryCount}}' <name>` gives `unless-stopped:0` for all seven; `docker-compose.yml:45,71,102`. `RestartCount` is 0 on all seven, so the policy has never been exercised in this match.
- Four containers have a health check and all four report `healthy`: `team-sample/Dockerfile:21` (10 s interval, 5 retries), `agent-ops/Dockerfile:21`, `agent-ops-sdk/Dockerfile:28`, `mission-control/Dockerfile:20` (15 s interval). `infra-trigger-relay-1`, `infra-teststand-proxy-1` and `gate-nginx-1` have none.
- The checks test that HTTP answers, not that work is progressing. The controller's `/health` always returns 200 with `"ok": true` and reports `stream_connected` beside it (`team-sample/controller/http_api.py:57-58`). mission-control's `/api/health` carries good progress fields (`last_packet_age_s`, `seq_lag`, `unrecoverable_gaps`) that nothing acts on.
- Nothing restarts an `unhealthy` container: no autoheal container in `docker ps`, no swarm timer in `systemctl list-timers`, nothing in `scripts/`. `depends_on` is the short form with no `service_healthy` condition (`docker-compose.yml:43-44,69-70,100-101`).

**Durable state machine, idempotency keys, receipt-gated steps (H1, H7).** This is the strongest part.

- The mission state machine is saved in SQLite and advances only on evidence: `team-sample/controller/missions.py:1-15` ("States only advance on verified evidence: a stream packet or a local check"). Tables `pending`, `plans`, `plan_steps`, `kv`: `controller/store.py:20-35`.
- Every action batch is saved as an intent before it is sent and is re-sent with the same key after a crash: `controller/workflow.py:49-54`, `controller/api.py:93-99` (the controller refuses to send without a key), `controller/daemon.py:55-57` (key namespace kept in the same database).
- A failed receipt gets a new key and a bounded retry, then `FAILED`: `missions.py:126-136`, `workflow.py:77-78`.
- Tests: `tests/test_controller.py:149` (retry with new key), `:158` (repeated failures end in `FAILED`), `:168` (crash and restart re-sends the same key and is deduplicated), `:266` (key namespace).
- Gap (matrix, first row): all 10 failed receipts came from manual plans, where nobody retries. A `FAILED` mission waits for a human `POST /v1/clear/<id>`.

**Stream epoch reset (H3, H7).**

- Controller: `controller/stream.py:57-75` records `epoch_reset`, restarts from seq 0 in the new epoch, dedupes on `(stream_epoch, seq)`, backfills over HTTP (`:40-47`) and records a `gap` when packets were evicted.
- mission-control does the same; `curl -s 127.0.0.1:8200/api/health` shows `stream_epoch: 9`, `unrecoverable_gaps: 4`, `gap_seqs_missing: 6543`, `gap_seqs_recovered: 0`.
- Gap (matrix, Server rows): after a reset or a gap nobody compares saved state with the game's state. This is the missing half of H3: we replay events, we do not reconcile.

**MAPE-K (H8).** The loop exists and its last step is switched off. Monitor: mission-control triggers. Analyze and plan: agent-ops agents write cards and plans. Execute: the controller (`POST /v1/plans`). Knowledge: three SQLite databases, backed up by `scripts/match_backup.sh`. Execute is fully manual: `agent-ops/config/agents.toml:120-121` (`coordinator_may_approve = false`, `auto_approve = false`). The matrix shows the cost: three repair plans for "health below 40%" expired unapproved.

**Onboard fault response (H9).** Site programs are our onboard fault management: `team-sample/site_sw/site_fdir_v1.py` to `site_fdir_v4.py`, `lifter_safe_v1.py`, and `.local/site_probe_v5.py`, `.local/site_beam_v5.py`. Ground safing exists as tested code: `tests/test_fleet_gate.py:42` (thermal alarm halts and sends safe mode), `:58` (lost bus and health slide halt). It is not in the running controller: `docker exec team-controller ls /app/controller` shows no fleet module, and `ls /app/site_sw` shows only `site_fdir_v1.py`.

**Shadow before promotion (U1, U9).**

- `agent-ops-sdk-shadow` runs `swarm-hackathon/agent-ops:sdk` beside the live `agent-ops`, on ports 8310 and 8311 (`docker port agent-ops-sdk-shadow`), with `AGENT_OPS_SHADOW=1` and `AGENT_OPS_SHADOW_MAX_USD=2.5`. In shadow, `handoff()` only logs and marks the plan `shadow_skipped`, and `CONTROLLER_URL` is not set at all: `agent-ops-sdk/MIGRATION.md:70-71,103`.
- Promotion and rollback are written down as manual steps, including keeping the old image: `MIGRATION.md:109-128`.
- Gap: there is no evaluation step. Nothing compares shadow output with the control, so U1's second and third requirements are unmet.

**SDK guard rails (U6, U7, U8).** `agent-ops-sdk/backend/agent_ops/providers/agent_sdk.py:94-108`: `tools=[]`, `allowed_tools` for our in-process tools only, `disallowed_tools` for every built-in, `permission_mode="dontAsk"`, `setting_sources=[]`, `max_turns`, `max_budget_usd`, a `PreToolUse` deny hook (`:71`) and a `PostToolUse` stop hook. Cost is read from `ResultMessage.total_cost_usd` (`:185`). In-process tools: `sdk_tools.py:290`.

**Versioned site programs with twin and stand tests (U4, U5, U11).**

- Rules: `team-sample/tools/lint_vm.py`, `tests/test_lint_vm.py:47` (every team script passes the linter).
- Twin scenarios: `tests/test_sim.py:78` (all surrogate scenarios), `:84` (coolant-leak replay: v1 fails, v4 survives), `:92` (contract catches the flown v3 and passes v4), `:100` (unhandled latch-up is punished). The flight twin: `:36-52`.
- Stand results are kept per version: `.local/stand_high_heat_site_beam_v5.json`, `.local/stand_kessler_debris_site_probe_v5.json`, and the v4 files.
- This is U5 run by hand: people write v2, v3, v4, v5 and the tests score them. `test_sim.py:84` is U3 in practice, since a real loss was turned into a permanent test. Research 06 records why that matters: every program passed all seven twin scenarios while the real fleet was lost.

**Approval policy (U2, U12).** `agent-ops/backend/agent_ops/policy.py:3-12` orders four classes, `auto < coordinator < human < never`; `never` needs a typed confirmation and covers `weather_override` (`:35`) and, per the matrix, `scrap_assembly`. Today every class waits for a human (`agents.toml:120-121`).

**Two things found while checking.**

- The running controller is not the tagged image. `docker inspect -f '{{.Image}}' team-controller` gives `46a951c280d6` (container created 20:00:19 UTC); `swarm-hackathon/team-controller:latest` is `2ff87406486d`, built 20:19:11 UTC. The old image has no tag. `docker restart` keeps the old image; `docker compose up -d` would replace it with the new one, and nothing would mark the old one for rollback.
- The mounted config and the running image disagree. `team-sample/config/match.toml:55` names `site_sw/site_fdir_v4.py`; the container holds only `site_fdir_v1.py`. [INFERENCE] A restart of this container re-reads the config and looks for a file it does not have. I did not test what happens.

## 3. Recommendation

| Pattern | Primary source | Do we have it | Where | Smallest addition |
|---|---|---|---|---|
| Let it crash, restart by supervisor (H1, H2) | Armstrong thesis; OTP supervisor | Partly | `restart: unless-stopped` on all containers; crash-safe controller (`test_controller.py:168`) | A restart limit: at most 3 restarts in 10 minutes per container, then stop and alert (A2) |
| Liveness probe on progress (H4, H5, H6) | Kubernetes probes; Docker restart and health check docs | No | Health checks test HTTP only; nothing acts on `unhealthy` | A host watchdog that restarts a container whose tick or packet age is stale (A2) |
| Reconciliation loop (H3) | Kubernetes controllers | Half | Event replay and backfill in `controller/stream.py`; no state comparison | After `epoch_reset` or `stream_gap`, compare saved state with one free read and halt on a mismatch (A4) |
| Durable execution and replay (H7) | Temporal docs | Yes | `controller/workflow.py`, `missions.py:1-15`, `store.py` | None for missions. Send manual actions as plan steps so they get keys and retries |
| MAPE-K (H8) | IBM blueprint | Loop yes, execute manual | mission-control, agent-ops, controller; `agents.toml:120-121` | Delegate execute for a short list of protective actions before tools-down (A3) |
| Onboard fault response and safing (H9) | NASA-HDBK-1002 | Staged, not live | `site_sw/site_fdir_v4.py`, `tests/test_fleet_gate.py`; container holds v1 only | Ship the staged safing with the next controller image (tickets 12, 14); no new work here |
| Canary or shadow with rollback (U1, U2, U9) | SRE Workbook ch. 16; SRE Book ch. 8 | Shadow yes, evaluation and rollback tag no | `agent-ops-sdk-shadow`; `MIGRATION.md:94-128` | Tag the running images for rollback (A1); a one-page shadow comparison before promotion (A5) |
| Evaluator-gated improvement of programs (U4, U5, U11) | FunSearch; AlphaEvolve; Voyager; Anthropic evals | By hand | `tools/lint_vm.py`, `tests/test_sim.py:78-100`, `.local/stand_*.json` | One `evaluate` command that scores a program, offered to an agent as its only tool (A6) |
| Reflection memory (U3) | Reflexion | Minimal | A real loss became `test_sim.py:84` | Each real loss becomes a replay scenario before the next version is accepted (part of A6) |
| Guard rails and budgets on agents (U6, U7, U8, U12) | Agent SDK docs; Building effective agents | Yes | `providers/agent_sdk.py:71-108,185` | None |
| Optimizer cannot edit its tests or its gate (U10) | Effective harnesses for long-running agents | Yes by construction | Agents have no file tools (`tools=[]`) | Keep it that way when A6 gives an agent a workdir |

### Additions, in order

Hands-on budget is under two hours and ends at tools-down (3:00 PM PST). A1 to A3 are the minimum and take about one hour. Everything must be running before tools-down, because afterwards no teammate can click.

- **A1. Pin what runs (10 min, a teammate).** Run `scripts/match_backup.sh`. Give the running controller image a rollback tag (`docker tag 46a951c280d6 swarm-hackathon/team-controller:rollback`). Then decide on purpose whether the newer `:latest` goes live, and make the image and `match.toml` agree on the site program file. Without this step, A2 can turn a hang into an unreviewed upgrade or a restart that cannot find its file.
- **A2. Watchdog with a restart limit (25 min).** A host loop, every 30 s: controller `/health` (`stream_connected` false, or `tick` unchanged for 60 s), mission-control `/api/health` (`last_packet_age_s` above 60), agent-ops `/api/health` (`mc_ok` false or `tick` stale). On a stale result, `docker restart <name>`, never `compose up`. Stop after 3 restarts in 10 minutes for one container and write an alert. This is safe for the controller because of the saved intents and keys. It is the Kubernetes liveness probe plus the Erlang restart limit, in about 40 lines of shell. Do not restart while `/v1/health` reports the game server paused.
- **A3. Delegate execute for protective actions (20 min, a team decision).** Agree a short allow-list that needs no click: safe mode and load shedding, `repay_credit`, cancelling our own queued commands and orders, rebinding the previous known-good site program. Put these in the controller's policy loop where possible, since it is deterministic and tested, and leave `auto_approve` off for the rest. Ticket 09 owns the exact list. Give each rule a cooldown, because false triggers are normal (H9).
- **A4. Reconcile after a gap (20 min).** On `epoch_reset` or `stream_gap`, the controller compares its saved mission state and expected assembly list with one free read and the next pulse. On a mismatch it halts new launches and writes a card. Closes two Server rows and "assembly vanishes from telemetry" in the matrix.
- **A5. Shadow comparison before promoting the SDK build (15 min).** One query over both agent-ops databases for the same tick range: runs, valid submissions, cards per trigger, cost per run, repair sessions. A teammate reads it and promotes with `MIGRATION.md:109-128`, or leaves the current build in place. One promotion at a time, so the state stays easy to reason about (U1).
- **A6. Evaluator-gated site-program loop (30 min, only if A1 to A3 are done).** One command, `evaluate <program>`, that runs the linter, every twin scenario and every real-loss replay, and prints a score per scenario. An SDK agent gets a private workdir and that one tool, proposes `site_*_vN+1.py`, and a candidate is kept only if it is no worse than the current version on every scenario. Its output is a card with the diff and the scores. Ticket 17 prepares this agent. Its value after tools-down is the record it leaves, since binding stays gated.

Unattended running (about five hours): A2 keeps the processes alive, A3 and the bound site program keep assets alive, A4 stops the controller from acting on a stale picture. A5 and A6 improve the swarm and promote nothing by themselves.

### What stays behind the human gate, and why

- **Build, launch, deploy.** One launch costs most of our $1.12M cash and cannot be rolled back. The canary pattern needs a small subset and a rollback (U1); a launch has neither.
- **`scrap_assembly`, `weather_override`, `draw_credit`, RFP bids and bonds, P2P contracts.** Irreversible or NEV-sized. The first two are already class `never` (`policy.py:35-37`).
- **Free-text comms and DMs.** They commit the company in public and cannot be recalled.
- **Promoting any new image of the controller or agent-ops.** The controller is the only sender of game actions. A bad promotion is a fault in the part that heals the others, so a person makes the switch and the old image keeps a tag (U2).
- **First binding of a new site program version to a live assembly, and every paid stand run.** The twin has been wrong before: every version passed it while the fleet was lost (research 06). Rebinding the previous known-good version is a rollback and may be delegated (A3).
- **The evaluator and the gate themselves.** `tests/`, `sim/`, `tools/lint_vm.py`, the replay scenarios, `policy.py`, `agents.toml`, budgets and caps. An optimizer that can change its own grader or its own permissions is not gated at all (U5, U10).

## Open questions

1. What does the running controller do on restart when `match.toml` names a site program its image does not contain?
2. Does `:latest` (built 20:19 UTC) contain the fleet gate, and has anyone run `pytest tests/` against it?
3. After tools-down, can a teammate still click approve in agent-ops? If not, every plan that is not on the A3 list expires. Ticket 09 covers this.
