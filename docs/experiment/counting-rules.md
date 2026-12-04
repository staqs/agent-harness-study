# Counting rules

Rule zero: write the rule, then count. A rule changed after counting starts is logged with the date and the reason, and earlier counts are redone.

## Definitions

- **Wasted dispatch.** An agent run whose output is thrown away or redone, because (a) the brief or plan was wrong against the code at dispatch time, (b) the agent stopped with zero tool calls or declined, or (c) a gate or review found the whole approach wrong. A dispatch that needed small fix rounds is not wasted.
- **Fix round.** One extra commit batch on a pull request after a review or a gate failure.
- **Hallucination event.** A fact used in a brief, plan or review input that failed re-verification against the code or the task ledger. Record the cause. It often overlaps with a wasted dispatch of kind (a). Count both fields.
- **Repeated correction.** The operator corrects something that an earlier correction already covered. Record both dates.
- **Compaction.** One `compact_boundary` system line plus the next `isCompactSummary` user line is one event. Subagent files count too. The script author must first prove the detector on a transcript with a known compaction and on one without.
- **Defect after merge.** A later task or pull request that names this task's pull request as the cause.

## Who counts

Script fields come from transcripts, git and pull-request history and ledger notes. Manual fields are scored blind by a fresh strong-model agent from an evidence pack. The operator samples 10%.

## Change log

- 2026-11-14, operator: (1) the first flip is void and is a baseline record; (2) manual fields are scored blind on 100% of tasks, replacing "the operator samples 10% and 100% of the first 10 tasks"; (3) builder-side steps flip per task, coordinator-side steps per day (INTERPRETATION); (4) stop rule: 2 or more extra wasted dispatches after 10 tasks per arm, or any traced defect; (5) that first task counts as a wasted dispatch under (a), because the task line said "reproduced 4 of 4" and two builders could not reproduce it. Hallucination event now also covers facts in review inputs that the coordinator passed on.
- 2026-11-14, coordinator: the sample-size item is filled from `harness-study sample-size` (see the pre-registration). The run is described as a pilot.
- 2026-11-14, coordinator: the earlier-work check before a flip now means work started, not mentioned. It counts a builder brief naming the task, or a worktree, branch or pull-request command naming it on a real command line outside quotes and heredocs. A search agent listing ids, a ledger note and a status line do not count. `--strict-mentions` keeps the old rule.
