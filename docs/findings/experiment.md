# Experiment: what the pilot can and cannot show

Status words are explained on the [cost page](cost.md). The experiment design is in [design](../experiment/design.md) and [pre-registration](../experiment/pre-registration.md). The counts so far are in [results](../experiment/results.md). Data: one operator, one project.

## F28. Twenty tasks per arm is a pilot, not a test

- **Claim.** With 20 tasks in each arm, the experiment can confirm a drop in wasted dispatches only when the baseline rate of waste is high.
- **Number.** An exact two-sided Fisher test (alpha 0.05, 80% power) reaches power only when the baseline is 40% or higher. At baselines of 10%, 20% and 30%, no drop reaches 80% power. Twenty clean tasks bound the rate only below 13.9% (one-sided 95%). The written stop rule fires when nothing differs in 24% of runs at a true rate of 10%, in 39% at 20% and in 46% at 30%.
- **How measured.** `harness-study sample-size`, by enumeration and not by simulation, checked against two known cases. 2026-11-14.
- **Status.** CHECKED. The baseline rate itself is unknown: the first three baseline records hold one wasted dispatch, which is too few to estimate it.
- **For a harness builder.** Treat a first run as a pilot that reports counts, spreads and how often the stop rule fires. Do not claim a significant effect or "no harm". Measure the baseline first, then size the test.

## F37. The first arm shows near-zero waste

- **Claim.** In the arm with the optional steps off, waste was already close to zero, so there is little for the steps to remove.
- **Number.** Five scored records in the "off" arm. Wasted dispatches: 0. Fix rounds: 1 (a valid automatic-review finding). Hallucination events: 3. Review findings valid: 7 of 7. Operator corrections: 0. Plan deviations: 4, three of them because the brief did not ask for a step the plan listed, or because a choice was not logged. Three plans went through the automatic review, and each had real findings caught before dispatch (1, 1 and 4).
- **How measured.** A fresh strong-model agent scored each task from an evidence pack with the arm hidden. 2026-11-14.
- **Status.** CHECKED. The "off" arm was assigned by coin flips that happened to land that way; a check of 400 flips showed the generator is fair.
- **For a harness builder.** A baseline near zero cannot show a drop (see F28). A fixed plan is not re-reviewed, and a plan sentence such as "already fixed" can still be false. A plan should not list steps the builder is not briefed to do. Say who does them.

## F38. One task in the "on" arm shows little

- **Claim.** A 30-line cap on reports and short failure notes changed little in one task.
- **Number.** One task, built in two parts. Dispatches 3, wasted 0. Fix rounds: 1 before push (a self-caught query order) and 1 after a pre-push gate blocked raw test inserts; the results table counts one. Hallucination events: 1 (a plan sentence that was false because a local reference was stale). Plan-review findings valid: 2 of 2. Final report length: 23 lines and 32 lines against a cap of 30; 3,088 and 2,714 characters against 2,640 to 4,279 for the five "off" builders. The second part merged 7 minutes 46 seconds after the first, with no gate block.
- **How measured.** A blind scorer, partly blind: it saw the briefs, so it knew the arm. 2026-11-14.
- **Status.** CHECKED. One task against five shows nothing about the arm.
- **For a harness builder.**
  - A failure note helps only for the mistake it names. The builders did follow the notes (a search for constructors, quoted line text, a diff-empty proof after a plant), but a note did not stop a gate failure that no note mentioned.
  - Take times in notes from timestamps. The coordinator claimed a 31-second gap and the transcript said 49.
  - When a contract change merges first, dispatch the dependent half in the same step.
