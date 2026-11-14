# Event log schema (draft v0, 2026-11-13)

One record per board task. Filled by a script from files, never from memory. A field the script cannot read is marked MANUAL and is filled once, at task close, from named evidence.

| Field | Source | Script or manual |
|---|---|---|
| task_id | board line | script |
| risk_class | CLAUDE.md gate 1 (HIGH / MEDIUM / LOW) | manual, at claim time |
| arm | coin flip file (LOW and MEDIUM only; HIGH = full process) | script |
| model_ids per role | transcript | script |
| dispatches | one per Agent call tied to the task | script |
| wasted_dispatches | see counting-rules.md | manual, with evidence line |
| builder_cycles | commits pushed by builders after the first push | script (git) |
| gate_failures | failed pre-push or CI gates on the task's branch | script |
| review_findings | count by severity from the review report | manual, copied from report |
| compactions | compaction events in the transcripts of the task's sessions | script (needs a positive control) |
| owner_corrections | operator messages that correct or redo | manual, operator samples |
| session_start_context | `/context` number at session start | manual |
| tokens_in, tokens_out, cost_usd per role | transcript usage fields | script |
| post_merge_defects | later board lines that name this task as cause | manual, checked monthly |

Tokens: also store the spread (min, median, max) across tasks of the same risk class, not only the mean.
Privacy: the log holds ids, counts and dates only. No transcript text, tokens, URLs, tenant or person data.

## Changes from the first script run (2026-11-13)
- Subagent tokens come from `<session>/subagents/agent-*.jsonl` and `<session>/subagents/workflows/wf_*/agent-*.jsonl` (isSidechain true). The main file has none. `wf_*/journal.jsonl` is not an agent run. Keep them separate from main-session tokens.
- Count tokens and Agent calls once per `message.id`. About 48% of assistant lines are repeats with identical usage.
- Token fields are four numbers per model: input, output, cache read, cache creation. Cache read is the largest by far; report it separately and never add it to output.
- Task id regex must not match bare priority labels (P0, P2). Require a dotted or dashed suffix (for example `task`).

## Real fields (checked 2026-11-14 against `log/tasks.jsonl`, 3 records, and `log/arms.jsonl`, 2 records)
The table above is the plan. Differences with the log as it is today:
- Present in the log, missing from the table: `kind`, `date`, `fix_rounds`, `hallucination_events`, `hallucination_note`, `pr`, `merged_at`, `outcome`, `dispatches_note`, `arm_note`, `cost_note`, `new_findings`, and the evidence notes `builder_cycles_evidence`, `wasted_evidence`, `wasted_note`, `fix_rounds_evidence`.
- `models` is one object (role to model), not `model_ids per role`. `cost_usd` is one number per task, not `tokens_in`, `tokens_out` and `cost_usd` per role. `arm` is a string, such as `none (before start; baseline)`.
- In the table, not in the log yet: `gate_failures`, `session_start_context`, `tokens_in`, `tokens_out`, and the spread across tasks. `dispatches` appears in 1 of 3 records.
- `log/arms.jsonl` records: a flip is `{task_id, risk_class, arm, flipped_at}`; a void is `{task_id, void, voided_at, reason}`; `assign-day --commit` adds `{record: "day_seed", seed, created_at}` once and `{record: "day_arm", day, arm, assigned_at}` per day. A flip made with `--allow-earlier` also holds `earlier_mentions` and `allow_earlier_reason`.
