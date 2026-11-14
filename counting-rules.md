# Counting rules (draft v0, 2026-11-13; operator reviews BEFORE any counting)

Rule zero: write the rule, then count. A rule changed after counting starts is logged with the date and the reason, and earlier counts are redone.

## Definitions
- **Wasted dispatch.** An agent run whose output is thrown away or redone, for one of these causes: (a) the brief or plan was wrong against the code at dispatch time (example: task, builder ran on a stale plan); (b) the agent stopped with zero tool calls or declined (example: the two multi-repo briefs of 2026-09-27); (c) the work had to be redone because a gate or review found the whole approach wrong. A dispatch that needed small fix rounds is NOT wasted; those are counted as fix rounds.
- **Fix round.** One extra commit batch on a PR after review or a gate failure.
- **Hallucination event.** A fact used in a brief or plan that failed re-verification against the code or board. Record the cause. Often overlaps with wasted dispatch (a). Count both fields.
- **Repeated correction.** The operator corrects something that an earlier operator correction already covered, in the same or another session. The pair is recorded with both dates.
- **Compaction.** One `compact_boundary` system line plus its following `isCompactSummary` user line equals ONE event (they alternate strictly; count boundaries, join the next summary). Subagent files count too; `compactions` and `by-day` use one shared event list. A context summary event in a session transcript. The script author must first prove the detector on a transcript with a known compaction (positive control), and on one without (negative control).
- **Defect after merge.** A later board line or PR that names this task's PR as the cause.

## Who counts
Script fields are read from transcripts (`~/.claude/projects/.../*.jsonl`), git and PR history, and board notes. MANUAL fields are filled by the coordinator with an evidence line (file, commit, or message date). The operator samples at least 10 percent of manual counts, and 100 percent of the first 10 tasks.

## Arms (no counted flip yet)
Optional steps only: state file, failure notes, short-reply rule. LOW and MEDIUM tasks only, by coin flip recorded before the task starts: per task for builder-side steps, per day for coordinator-side steps (`assign-day`). Never randomized: gates, Opus review of HIGH work, no deploy without consent, plan check before dispatch.

## Stop rule
Stop an optional step if harm shows in the first 10 tasks of that arm: more wasted dispatches, or any defect after merge traced to the step.

## Baseline
Counted from files for tasks closed before the start date. Task starts on or after the start date are logged live. task (build, review, merge) and task (plan) on 2026-11-13 are the first two records; they are logged from this session's transcript, not memory.

## Change log (rule zero)
- 2026-11-14, operator "all as recommended": (1) the task flip is void, baseline only; (2) manual fields are scored blind by a fresh Opus agent on 100% of tasks, operator samples 10% (replaces "operator samples 10% and 100% of the first 10 tasks"); (3) builder-side steps flip per task, coordinator-side steps per day (INTERPRETATION, see pre-registration.md); (4) stop rule threshold: 2 or more extra wasted dispatches after 10 tasks per arm, or any traced defect; (5) task counts as a wasted dispatch under (a). Earlier coordinator-scored records are re-scored blind before they count. Hallucination event now covers facts in plans, briefs AND review inputs the coordinator passed on (widened because record 2 already counted a Codex finding).
- 2026-11-14, coordinator: the OPEN sample-size item in pre-registration.md is filled from `tools/sample_size.py`. Result: 20 tasks per arm confirm an effect only at a baseline of 40% or more; the stop rule fires 24 to 46% of the time with no true difference. The run is described as a pilot (INTERPRETATION, operator can change it). No counted flip had happened yet.
- 2026-11-14, coordinator (task): the `flip` earlier-work rule now means work started, not mentioned. It counts a builder brief (`Board task <ID>` to a sonnet or worktree-builder agent), or a worktree, branch or `gh pr create` command naming the id (or its flat branch form) on a real command line outside heredocs and quotes, found before the flip time. A search agent listing ids, a board note and a status line do not count. `--strict-mentions` keeps the old rule.
