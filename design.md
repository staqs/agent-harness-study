# Harness experiment — design (draft v0, 2026-11-13; status updated 2026-11-14)

Status: DRAFT. Tools built and tested (see README). The operator said "start" on 2026-11-13; the first flip (task) was voided on 2026-11-14 and is a baseline record. The dated `pre-registration.md` now governs arms, units, scoring and the stop rule. Findings so far: `findings.md`; the draft design rules they support: `harness-spec.md`.

## Question
In a coordinator-plus-builders workflow, do file-based state, short agent replies and checked failure notes reduce wasted work and compactions, without raising defects?

Narrow claim on purpose. We do not test "reflection works" in general.

## Evidence summary (from `papers/`, 14 items, preprints or older work; numbers from the readers)
- Strong support: state kept outside the context and updated from checked evidence (LongHorizon-Harness 2608.01964: 51.8% to 80.7% on WeaveBench, Qwen, no ablation, 2.3x to 3.6x tokens for the auditor on two of three benchmarks); short failure notes, 1 to 3 (Reflexion); archive instead of delete (MemGPT).
- Context management matters most at small windows (harness study 2609.20804: +35.7 pp at 32k, +2.7 pp at 128k, single runs, open models).
- Simple retrieval beat memory systems (LoCoEval 2603.06358). No paper supports a RAG index for our case.
- Analogy only (untested exact rule): "promote a lesson after it is confirmed again" (ExpeL vote count, start 2, removed at 0); pinned rules; time-based expiry. Prefer evidence-based flags over time-based expiry.
- None of the papers measures Claude Code compaction or long software work.

## Four layers
1. **Event log (the instrument).** One record per task, filled by a script from transcripts, PR history and board notes. Fields: see `log-schema.md` (planned fields) and its "Real fields" section (what `log/tasks.jsonl` holds today).
2. **State file per task** (`tracker/state/<task>.md`, deleted when the task closes; the log keeps the counts). Schema: task, board line, plan file, branch/PR; facts CHECKED (each with the command, sha and date); decisions; open questions; failure notes (max 3: what we did, what the signal said, why wrong, what to do next; must name a file, rule or command).
3. **Lessons with evidence.** Memory files get: `pinned`, `confirmed` (count), `last_confirmed`, `scope: coordinator|builder|both`, evidence link. Never auto-deleted. A lesson contradicted by code or board is flagged for review.
4. **Reports.** `by-day`, `cost` and `compactions` print per-day counts today. A per-week and per-arm report is not built.

## Design
- Baseline first: count past work from transcripts (`~/.claude/projects/.../*.jsonl`), PRs and board notes. Write the counting rules BEFORE counting; the operator checks a sample.
- Coin flip for the optional steps (state file, failure notes, short-reply rule): builder-side steps per task, coordinator-side steps per day (`assign-day`). LOW and MEDIUM tasks only. HIGH tasks always get the full process.
- Never randomized: gates, Opus review for HIGH, no deploy without consent, plan check before dispatch.
- Pre-registration file (dated) fixes: metrics, counting rules, stop rule (stop an arm that shows harm in the first 10 tasks), analysis plan. Commit it before the first treated task.
- Log the model version per task; flag any model change.
- 20 tasks per arm is a pilot: it confirms an effect only at a baseline of 40% or more (`tools/sample_size.py`; see `counting-rules.md` change log, 2026-11-14). Expect several weeks. State the limits.

## Memory types (operator, 2026-11-13: "a very relevant distinction we need to fix in our project")
Source: a lecture slide, "Different Types of Memory", sorted by content only (episodic = experience, semantic = knowledge, procedural = skills). The slide says nothing about when to write, expire or check a memory; our design covers that.

| Type | What we have | In this design |
|---|---|---|
| Episodic (experience) | Transcripts, PR history, board notes; the event log; failure notes (max 3 per task) | Tested: the failure-note arm |
| Semantic (knowledge) | `CLAUDE.md`, memory files, `backend/agents/context.md` | Partly tested: lessons layer with `confirmed` count and `last_confirmed` |
| Procedural (skills) | `.claude/skills`, gates, `/commands`, `tools/dev/*.sh` | NOT tested yet. This is the gap to fix. |

Why the gap matters: CLAUDE.md rule 18 says a correction goes into a skill, gate or test. A gate enforces itself. A note can be ignored. A repeated correction that stays only a note is a process failure.
Not on the slide: the per-task state file is working memory, a separate category.

Fix to design: every lesson gets a `form` field (note, skill, gate, test). A lesson confirmed twice must be promoted to a skill, gate or test, or the log records why not. Measure how many repeated corrections get promoted (metric 7).

## Metrics (script-readable where possible)
1. Wasted dispatches. 2. Repeated corrections (same lesson twice). 3. Fix rounds per PR. 4. Compactions per day. 5. Session-start `/context` size. 6. Defects found after merge (guard against harm). 7. Share of repeated corrections promoted to a skill, gate or test (procedural memory).
8. Tokens and dollars per task, split by role (coordinator, planner, builder, reviewer). Without this, no step can be said to save tokens. Read from transcripts by script.
9. Hallucination events: a fact used in a brief or plan that failed re-verification against the code (example: the stale task plan). Record the cause and the wasted dispatch it led to.

## Scaffold comparison (operator, 2026-11-13; HAL Online Mind2Web, hal.cs.princeton.edu/online_mind2web)
On that leaderboard the scaffold changes cost far more than the model does. Claude Sonnet 4: Browser-Use 40.00% at $1577 versus SeeAct 36.67% at $246 (about 6.4x the cost for 3.3 points). GPT-5 Medium: Browser-Use 32.00% at $736 versus SeeAct 42.33% at $171. The page says costs are overstated (up to 2x for affected rows), ignore caching, and use older models, and it does not explain the cause. The operator's reading, as a hypothesis not a finding: cost comes from how the agent handles context and from unverified facts. This experiment tests that for code work.
HAL also has a reliability page (hal.cs.princeton.edu/reliability; paper arXiv 2602.16666, "Towards a Science of AI Agent Reliability"). Its dimensions: consistency (same task, repeated runs), predictability (does stated confidence match outcome), robustness (rephrased prompts, tool faults), safety. Findings, paraphrased from the page and not re-checked: reliability improves only slightly while accuracy climbs; outcome and resource (token, cost) consistency are low; calibration improved but discrimination did not; prompt rephrasing is the main weakness. Use: our metric 8 should also record the spread of tokens across tasks of the same size, not only the mean, because run-to-run cost variance is itself a reported problem. The page never mentions hallucination.
Design change: compare scaffolds, not only models. Variables: brief size, plan size, report cap, state file on or off. Keep the model fixed per comparison.

## Threats to state
One operator, one codebase. The agent under test also fills the log (reduced by the script; operator corrections are the external signal). Counting needs judgement (operator samples). Treatment changes behaviour and cannot be hidden. Model versions change. Small n.

## Cheaper-than-RAG search test (separate, read-only)
10 real search questions from recent tasks, mixed exact-name and by-meaning. Run with the current Haiku/Explore agents. Count right, missed, tokens. If misses are by-meaning only: try a generated code map (`backend/agents/context.md` exists) or the LSP tool before any embeddings.

## Release plan (later, operator decides)
Open: templates (state file, lesson file, brief), the log schema, the report script, the pre-registration, anonymised counts. Strip tokens, URLs, tenant and person data first. Counts stay in the workspace until the operator decides to publish.

## Order
1. Write log schema and counting rules (operator reviews). 2. Baseline from past transcripts. 3. Add the cheap steps with random assignment. 4. Run several weeks, then report with limits.

## Context readings
(add `/context` size at the start of each session here)
