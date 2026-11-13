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
