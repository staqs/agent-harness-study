# Harness spec v0 (draft, 2026-11-14): what a better harness is, from our evidence

Goal (operator, 2026-11-14): "this is going to let us define a better harness". This file turns the findings (findings.md, F-numbers) into design rules. It states what is BUILT, PLANNED (board id) or UNVERIFIED. It changes only with evidence; every change is dated in journal.md.

## Rules, each with its evidence
1. **Facts live in files, not in context.** The board, plans, state files, the handoff and the transcript are the source of truth; the context window is a cache that gets summarized. Evidence: F8, F9, F25. Built: board hook on every message (full block only when the board changed), `recall` over a session's text including before a compaction, handoff file. Planned: state file per task (experiment arm).
2. **Enforce with a script, not a sentence.** A rule only held when a script enforced it. Evidence: F14 (38 repeats after a memory), F16, F17. Built: board hook, post-compact hook (fixed), note/board tools. Planned: Stop guard task, concurrency file and agent-start gate task, brief lint task C, ready-check task, pattern-fix gate task, state line task.
3. **Keep context small and new content out.** Cost is context size times calls plus new content per turn. Evidence: F1 to F5. Built: one-line board hook when nothing changed; `context` command; agents for side work (practice); handoff then fresh session for unrelated work. Unverified: that an earlier compaction trigger lowers cost without raising wrong facts (measure first, F12).
4. **Reason before acting, by task kind.** Planning, review, diagnosis and HIGH or MEDIUM builds write a short plan and the facts to re-verify before the first tool call; mechanical work and Haiku search do not. Evidence: F6 (cheap), F18 (a reasoning step moved a local labeler's corrections share toward Opus's); no direct evidence yet for Claude agents (UNVERIFIED). Built: addendum line 8, template line 8, cue in the board hook. Planned: brief lint with a Kind field (task C) and a `reasoning-check` over subagent transcripts that measures whether the plan was written.
5. **Verify before claiming; name the source.** Evidence: F25, F15. Built: addendum lines 3 and 7, board hook rule line. Measured: hallucination events counted per task (counting-rules.md).
6. **Cheap readers for mechanical judgement, Opus for decisions.** Evidence: F18 (a local model over-labels; 107 messages all four flagged, 344 none flagged). Built: `label_messages.py`, `label_agreement.py`. Unverified: triage by agreement (no gold labels).
7. **Look at the real thing.** Screenshots and the UI are checkable; "I cannot" must be tested. Evidence: F20, F21. Built: `ui_shot.cjs`.
8. **Observe everything locally.** Transcripts backed up without deletion, spans in a local Phoenix, a live watch. Evidence: F11, F19 to F23. Built: backup, backfill, watch (reported). Unverified: interactive sessions and subagents sending live traces (task milestone M4).
9. **Measure with a blind scorer and a pre-registration.** Evidence: F26. Built: `pre-registration.md`, counting-rules change log, void flip. Planned: blind Opus scorer, per-day assignment command, `flip` check against earlier mentions (task).

## What would change this spec
A counted result from the experiment (arms in log/arms.jsonl); a stop-rule trigger; a finding that contradicts a row of findings.md; the operator.

## Open questions
- Does line 8 reduce wasted dispatches or hallucination events for Claude agents, and at what output-token cost? (`reasoning-check` plus the experiment.)
- Which injected reminders other than the models line in post-compact.sh disagree with CLAUDE.md? (not checked)
- Smallest effect that 20 tasks per arm can show (pre-registration, open).
