# agent-harness-research

Private research repo. Question: in a coordinator-plus-builders agent workflow, do file-based state, short agent replies and checked failure notes reduce wasted work and compactions, without raising defects?

Status: tools built, baseline of two tasks logged, experiment NOT started. The operator says "start".

- `design.md`: experiment design (draft).
- `counting-rules.md`, `log-schema.md`: what we count and how. The operator reads these before any count.
- `papers/`: reader summaries of 14 papers.
- `templates/`: state file, lesson, brief addendum.
- `log/tasks.jsonl`: one record per task. `log/arms.jsonl`: coin flips, empty until "start".
- `reports/`: first run and search test.

## Tools (`tools/harness_log.py`, Python 3.12, standard library)
Run: `python3 tools/harness_log.py <command>`. Tests: `uv run --with pytest python -m pytest -q`.
- `sessions`, `compactions --self-test`, `tasks`: counts from transcripts.
- `cost --all`: tokens and dollars per role. Dollars are API list price from the official pricing page (read 2026-11-13), a lower bound, NOT the operator's bill.
- `by-day --days N`: messages, agent calls, compactions and tokens per day, main versus subagents.
- `flip --task ID --risk LOW|MEDIUM`: one coin flip per task, recorded before the task starts. HIGH is refused.

Rules: no raw transcripts, tokens, URLs, tenant or person data in this repo. Counts stay private until the operator decides to publish.
