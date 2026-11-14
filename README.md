# agent-harness-research

Private research repo. Question: in a coordinator-plus-builders agent workflow, do file-based state, short agent replies and checked failure notes reduce wasted work and compactions, without raising defects?

Status (2026-11-14): tools built and tested; baseline tasks logged; pre-registration written; no counted flip yet (the first flip was voided). Living documents: `findings.md` (what we measured, with evidence and status), `harness-spec.md` (what a better harness is, v0), `log/journal.md` (what we did).

- `findings.md`, `harness-spec.md`, `log/journal.md`: findings index, harness design rules, running journal (kept current).
- `design.md`, `pre-registration.md`: experiment design (draft) and the dated pre-registration.
- `counting-rules.md`, `log-schema.md`: what we count and how. The operator reads these before any count.
- `papers/`: reader summaries of 14 papers.
- `templates/`: state file, lesson, brief addendum.
- `log/tasks.jsonl`: one record per task. `log/arms.jsonl`: coin flips (one flip, voided) plus, once `assign-day --init-seed --commit` runs, a `day_seed` header and one `day_arm` record per day.
- `reports/`: first run, search test, Phoenix trace test, backfill, 30-day corrections baseline.
- `tools/`: `harness_log.py` (sessions, compactions, tasks, cost, by-day, flip, assign-day, reasoning-check, context, recall), `sample_size.py`, `label_messages.py`, `label_agreement.py`, `backfill_phoenix.py` (transcripts into Phoenix with text, reasoning and the exact request where stored; `--reconcile` proves by counts that none is dropped; `--project` picks the Phoenix project), `phoenix_variants_probe.py` (scratch-project probe of how Phoenix draws reasoning), `journal.sh`, `ui_shot.cjs`.

## Tools (`tools/harness_log.py`, Python 3.12, standard library)
Run: `python3 tools/harness_log.py <command>`. Tests: `uv run --with pytest python -m pytest -q`.
- `sessions`, `compactions --self-test`, `tasks`: counts from transcripts. All token and compaction commands read main files plus every subagent file, including `subagents/workflows/wf_*/agent-*.jsonl`, and print the number of files read.
- `cost --all`: tokens and dollars per role. Dollars are API list price (claude-api skill, read 2026-11-14), a lower bound, NOT the operator's bill. Cache writes are priced per 5m and 1h bucket; messages with no split are priced as 5m and counted as `unsplit_cache_write_messages`.
- `by-day --days N`: messages, agent calls, compactions and tokens per day, main versus subagents. `compactions --days N` reports the same events over the same window (default for `compactions` is all time).
- `flip --task ID --risk LOW|MEDIUM`: one coin flip per task, recorded before the task starts. HIGH is refused. A task id with earlier evidence that work started (a builder brief starting `Board task <ID>` sent to a sonnet or worktree-builder agent, or a `git worktree add` / `git checkout -b` / `wt.sh` / `gh pr create` command line naming it, outside heredocs and quotes; flat branch forms like `p3-2-16` match too) is refused unless `--allow-earlier "<reason>"`. Board scans, planner reads and status lines do not count. `--strict-mentions` restores the old rule (any earlier mention).
- `assign-day [--date D] [--commit] [--init-seed]`: the coordinator-side arm for one day from a seeded rule. Dry run by default; `--commit` appends once per day.
- `reasoning-check [--days N] [--agent-type T]`: per brief Kind and per day, how many subagent runs wrote a numbered plan before their first tool call, and the median output tokens before it. Counts only.

Rules: no raw transcripts, tokens, URLs, tenant or person data in this repo. Counts stay private until the operator decides to publish.
