# Pre-registration (dated 2026-11-14, written before any counted flip)

Decisions are the operator's. Anything beyond his words is marked INTERPRETATION. A change is logged with its date in [counting rules](counting-rules.md).

## Question

In a coordinator-plus-builders agent workflow, do file-based state, checked failure notes and short agent replies reduce wasted work, compactions and cost, without raising defects?

## What is randomized

- The optional steps only, as one bundled arm: `optional_steps_on` or `optional_steps_off`. A bundled arm cannot pin an effect on one step.
- Never randomized: gates, strong-model review of high risk work, no deploy without consent, the plan check before a dispatch, the always-on lines of the brief addendum, the re-verify checklist.
- Low and medium risk only. High risk always gets the full process and is in neither arm.
- A flip is recorded before the task starts. A task that was already worked on cannot be flipped.
- The first flip was voided and its task is a baseline record.

## Unit of randomization

INTERPRETATION. The arm follows who a step affects. Builder-side steps (failure notes, the 30-line report cap) are flipped per task. Coordinator-side steps (state file, short-reply rule) are assigned per day, because one coordinator session holds many tasks and its compactions and cost cannot be split by task.

## Outcomes

Primary, per task: wasted dispatches, fix rounds, defects after merge. Secondary: hallucination events, repeated operator corrections, tokens and list-price dollars per day by role, compactions per day, context tokens per call. The baseline is the 30-day corrections count (153 corrections, 19 self-declared repeats on 12 days; [corrections](../findings/corrections.md), F13).

## Scoring

A fresh Opus agent scores the manual fields from evidence with the arm hidden, on 100% of tasks. The operator spot-checks 10%. The coordinator does not score, because it knows the arm. Earlier records, scored by the coordinator, are re-scored this way before they count.

## Stop rule

Stop an arm if, after 10 tasks in each arm, it shows 2 or more MORE wasted dispatches than the other arm, or if any defect after merge traces to an optional step. A final defect read waits at least 14 days after the last merge. An early traced defect stops the arm at once.

## Sample size

Computed 2026-11-14 with `harness-study sample-size` (exact two-sided Fisher test, alpha 0.05, enumeration, not simulation). Wasted dispatch is 0 or 1 per task.

- With 20 tasks per arm, 80% power to confirm a drop is reached only when the baseline rate is 40% or more. At baselines of 10%, 20% and 30%, no drop reaches 80% power.
- After 0 wasted dispatches in 20 tasks, the one-sided 95% upper bound on the rate is 13.9%.
- The stop rule fires when nothing differs: 24% at a true rate of 10%, 39% at 20%, 46% at 30%.
- The baseline rate is unknown. The three baseline records hold one wasted dispatch, too few to estimate it.

INTERPRETATION. This run is a pilot. It reports counts, spreads and the stop rule's firings per arm. It does not claim a significant effect and it does not claim "no harm".

## Analysis plan

Compare arms only inside the randomized period and inside a risk class. No before-and-after claims. Record task size at claim time. Report spreads, not only means. Report every stop and every exclusion with its reason.
