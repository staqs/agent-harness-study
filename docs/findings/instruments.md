# Instruments: transcripts and Phoenix

An instrument is anything we used to measure the workflow. This page lists what each one showed, and where it lied to us. Status words are explained in [cost](cost.md). The method is in [Phoenix](../phoenix.md).

Related reading: [Code as Agent Harness](../related-work.md#code-as-agent-harness) (listed, not read) says verification should use deterministic sensors. Findings F35 and F36 are the same point from the other side: a sender's "done" is not a sensor.

## F19. Live traces need the variables at process start

- **Number.** The same environment variables in the settings file sent nothing. A `claude -p` call that started with stdin closed made 0 of 3 spans. With a 3-second stdin wait it made 3 of 3. Interactive sessions and subagents were not tested at that time.
- **How measured.** A written trace test, 2026-11-14.
- **Status.** CHECKED for `-p` only.
- **For a harness builder.** Start interactive sessions from a wrapper script, and test the wrapper.

## F20. Phoenix draws only what the span names say

- **Number.** Phoenix drew model name, text and an inline image (103 KB tested) when spans used OpenInference attribute names. Claude Code's own live spans showed empty input and output and $0.
- **How measured.** Screenshots, 2026-11-14.
- **Status.** CHECKED.
- **For a harness builder.** Write your own span writer if you need text and cost in the view.

## F21. Phoenix sheds load

- **Number.** Phoenix answered 503 to 21% of posts under the backfill load. The UI re-polled about every 4 seconds (123 GraphQL requests in 35 seconds while ingesting). Single calls took at most 1.2 seconds. A page left open while a project was deleted and re-created failed with a null-field error; a fresh load worked.
- **How measured.** Container logs, headless timing and a screenshot, 2026-11-14.
- **Status.** CHECKED. The cause of the UI error is a tested guess.
- **For a harness builder.** Ingest in batches with back-off. Reload after you re-create a project.

## F22. Transcripts hold 40 kinds of attachment

- **Number.** 40 attachment types. A `queued_command` with mode `prompt` is the operator's mid-turn message (788 turns rendered). With mode `task-notification` it is an agent result. The rest are system notes. One record type carries a user email address, so it is masked in spans.
- **How measured.** A script over all transcripts and a builder report, 2026-11-14.
- **Status.** CHECKED for the types, REPORTED for the rendering.
- **For a harness builder.** Classify records before you view them. Mask identity data.

## F23. Backfill size

- **Number.** 2,518 files (44 main, 2,474 subagent) gave 412,907 spans, and all ids were present after ingestion caught up. One trace per operator turn. Images: 2,631 inlined, 270 path-only. A real trace opened with the tree, tokens and cost. One builder's own trace carried a wrong task id, inherited from the nearest earlier mention.
- **How measured.** A builder report and a screenshot by the coordinator, 2026-11-14.
- **Status.** REPORTED, partly CHECKED.
- **For a harness builder.** Inherit a task id only from an explicit line (see F43).

## F35. Phoenix drops a span whose ids it already holds

- **Number.** A re-ingest into a new project name sent 414,682 spans (HTTP 200 on all 4,826 posts) and Phoenix stored none. The data folder stayed at 3.6 GB. A control with one synthetic span sent with the same ids to two project names created only the first project.
- **How measured.** The Phoenix container log, a REST project list and the control run, 2026-11-14.
- **Status.** CHECKED.
- **For a harness builder.** A second project needs ids of its own. We added an id salt (empty by default). Test a re-send across projects, not only inside one.

## F36. "Sent" meant HTTP 200, not "stored"

- **Number.** For 15 minutes the backfill log said `spans_sent=414682, held_back=0` while nothing was stored. A read-back through Phoenix exposed it (a 404 on the missing project).
- **How measured.** The log totals against a REST read-back, 2026-11-14.
- **Status.** CHECKED.
- **For a harness builder.** Never report a load as complete from the sender's count. Read it back and compare with the source. This is the rule "prove the instrument can report a positive before you trust a negative".

## F40 to F43. Four smaller traps

- **F40, sessions.** Phoenix keeps one session row per session id across all projects, and the first project to write an id owns it. A salted reload showed 0 sessions while the old project kept 45. Reproduced on a test Phoenix (1, 0, then 1 for a new id). Fix: the session id carries the salt. Status CHECKED.
- **F41, empty-looking projects.** Phoenix defaults every view to the last 7 days, so old projects show 0 traces. Two such projects held 75 and 47 traces (newest dates 2026-11-07 and 2026-10-28; REST read 2026-11-14). The operator twice read "0" as "missing". Status CHECKED.
- **F42, images.** Images the operator pasted were saved but never attached to any span, because the exact-request rewrite had turned the message into text. Images returned by tools were attached (450 spans). Found by opening the trace with Playwright. Fixed by attaching image parts to the model-call span. Status CHECKED.
- **F43, task labels.** The task-label guess was wrong for a subagent: a subagent was labelled with a task from another session's claim, source `inherited`. The version that followed measures the wrong-label rate and inherits only from an explicit `Task <ID>` line. Status CHECKED.

**For a harness builder.** Open one real item in the real view before you trust the pipeline. The missing images (F42) and the empty-looking projects (F41) were found by looking, not by a count.

## F46. A leak scan said "0" when it had failed

- **Number.** A first scan of a companion project printed "0 files" for every pattern. The list of revisions sat in a shell variable that the shell did not split into words, so every `git grep` call failed, and the errors were hidden. A rerun with the list expanded in place found hits for personal paths and task ids in many files.
- **How measured.** The variable run against the corrected run, 2026-12-03.
- **Status.** CHECKED.
- **For a harness builder.** A zero from a check is a result only after a positive control shows the check can find something. Plant one known value and run the scan on it. This repo's scan script ships with such a test (the same lesson as F36).
