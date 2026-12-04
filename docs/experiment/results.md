# Results so far (a pilot, not a finding)

Snapshot of the study log on 2026-11-14. The pilot is still running. Nothing here shows that the optional steps help or hurt. Read it as counts.

Source: the study's task log (9 task records) and its flip log (14 lines). Status words are explained in [cost](../findings/cost.md). Scoring is blind, by a fresh strong-model agent, as the [pre-registration](pre-registration.md) says.

## What was flipped

10 live flips were recorded. Two earlier flips were voided (one by the operator's decision, one because the task was date-gated). 5 of the 10 have a scored record: 4 tasks in the `off` arm (one of them split into two records, one per repository) and 1 task in the `on` arm. The other 5 flips (2 `on`, 3 `off`) were made late on 2026-11-14 and have no scored record in this snapshot.

## Counts

| | Baseline (before the start) | `off` arm | `on` arm |
|---|---|---|---|
| Scored records | 3 | 5 | 1 |
| Dispatches | 3 (one record only) | 8 | 3 |
| Wasted dispatches | 1 | 0 | 0 |
| Fix rounds | 3 | 1 | 1 |
| Hallucination events | 2 | 3 | 1 |
| Review findings valid / total | not scored | 7 of 7 | 2 of 2 |
| Plan deviations | not scored | 4 | 4 |
| Operator corrections | not scored | 0 | 0 |

Notes on the table:

- Baseline has 3 records. One of them is counted as a wasted dispatch by the operator's decision (the task line said "reproduced" and two builders could not reproduce it).
- Baseline dispatches were logged for one of the 3 records only.
- The `on` arm applied the builder-side steps only (failure notes and the 30-line report cap). The coordinator-side steps (state file, short-reply rule) were not applied, because the per-day assignment had no seed yet.
- The `on` task also describes one self-caught query-order fix before the push and one fix after a gate (a gate that blocked raw test inserts); the log counts 1 fix round.
- Final report length in the `on` task: 23 and 32 lines for its two parts (cap 30), 3,088 and 2,714 characters, against 2,640 to 4,279 characters for the five `off` reports.

## What it shows

- **The baseline waste is near zero.** With 0 wasted dispatches in the `off` arm, a pilot cannot show a drop from it. This is what the [sample-size table](pre-registration.md#sample-size) predicted.
- **One `on` task against five `off` records shows nothing.** The report cap changed the line count a little and the character count almost not at all.
- **A failure note only helps for the mistake it names.** The `on` builders followed the notes (they searched for constructors, quoted line text and proved the diff was empty after a planted fault). A gate that no note mentioned still blocked them.
- **Selection was the real overhead.** Three tasks were rejected before the first counted one. Count selection apart from wasted dispatches ([guards](../findings/guards.md), F29 and F32).
- **Plans and reviews both made mistakes.** Plans that went through the automatic second review each had real findings caught before dispatch (1, 1 and 4 findings in three plans). A saved plan is not re-reviewed, and a plan sentence such as "already fixed" can still be false.

## What would change this page

New scored records, a stop-rule firing, or a re-score that disagrees with a count above.
