# Experiment design

Status: a pilot is running. The dated [pre-registration](pre-registration.md) governs arms, units, scoring and the stop rule. This page is the plain design. Counts so far are in [results](results.md).

## Question

In a coordinator-plus-builders workflow, do file-based state, short agent replies and checked failure notes reduce wasted work and compactions, without raising defects?

The claim is narrow on purpose. We do not test whether "reflection works" in general.

## Four layers

1. **Event log.** One record per task, filled by a script from transcripts, pull-request history and task-ledger notes.
2. **State file per task.** A short file with the task, the plan, facts that were checked (each with a command, a commit and a date), decisions, open questions and at most 3 failure notes. It is deleted when the task closes. The log keeps the counts. See `templates/state-file.md`.
3. **Lessons with evidence.** Memory files get `pinned`, `confirmed` (a count), `last_confirmed`, `scope` and an evidence link. A lesson confirmed twice must be promoted to a skill, a gate or a test, or the log records why not. See `templates/lesson.md`.
4. **Reports.** Per-day counts exist. A per-arm report is not built.

## How tasks are assigned

- Baseline first: count past work from transcripts, pull requests and ledger notes. Write the counting rules before counting.
- A coin flip decides the optional steps (state file, failure notes, short-reply rule). Builder-side steps are flipped per task. Coordinator-side steps are assigned per day.
- Only low and medium risk tasks are flipped. High risk tasks always get the full process.
- Never randomized: gates, strong-model review of high risk work, no deploy without consent, the plan check before a dispatch.
- Log the model version per task and flag any model change.

## Memory types

We sort memory by content, following a lecture slide on memory types (the slide says nothing about when to write, expire or check a memory).

| Type | What we have | In this design |
|---|---|---|
| Episodic (experience) | Transcripts, pull-request history, ledger notes, the event log, failure notes | Tested: the failure-note arm |
| Semantic (knowledge) | The instruction file, memory files, the architecture notes | Partly tested: the lessons layer |
| Procedural (skills) | Skills, gates, commands, scripts | Not tested yet. This is the gap. |

A gate enforces itself. A note can be ignored. A repeated correction that stays only a note is a process failure.

## Metrics

1. Wasted dispatches. 2. Repeated corrections. 3. Fix rounds per pull request. 4. Compactions per day. 5. Context size at session start. 6. Defects found after merge (a guard against harm). 7. The share of repeated corrections promoted to a skill, gate or test. 8. Tokens and dollars per task, by role, with the spread (min, median, max). 9. Hallucination events: a fact in a brief or plan that fails re-verification.

## Scaffold comparison

On one public agent leaderboard, the scaffold changed cost far more than the model did. The page says its costs are overstated (up to 2 times for affected rows), ignore caching, and use older models, and it does not explain the cause. We treat "cost comes from how the agent handles context and unverified facts" as a hypothesis, not a finding. Metric 8 records the spread across tasks of the same size for that reason.

## Threats

One operator, one codebase. The agent under test also fills part of the log (reduced by scripts; the operator's corrections are the outside signal). Counting needs judgement, so a blind scorer reads every task. The treatment changes behaviour and cannot be hidden. Model versions change. The sample is small.

## Related work

The evidence this design leans on is in [related work](../related-work.md). None of those papers measures Claude Code compaction or long software work.
