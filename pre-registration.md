# Pre-registration (dated 2026-11-14, written BEFORE any counted flip)

Operator decisions, 2026-11-14, "all as recommended". Anything below that goes beyond the operator's words is marked INTERPRETATION; the operator can change it, and a change is logged with its date (counting-rules.md, rule zero).

## Question
In a coordinator-plus-builders agent workflow, do file-based state, checked failure notes and short agent replies reduce wasted work, compactions and cost, without raising defects?

## What is randomized
- Optional steps only: state file, failure notes, short-reply rule. One bundled arm (`optional_steps_on` / `optional_steps_off`). The stop rule below applies to the whole bundle (the cold review noted a bundled arm cannot pin effects on one step).
- Never randomized: gates, Opus review of HIGH work, no deploy without consent, plan check before dispatch, the brief addendum lines 1, 2, 3, 6, 7, the re-verify checklist.
- Risk classes LOW and MEDIUM only. HIGH always gets the full process and is not in either arm.
- Flips are recorded in `log/arms.jsonl` BEFORE the task starts. A task whose id already appears in earlier transcripts cannot be flipped (to build: the `flip` command checks the transcripts).
- The task flip is VOID (see `log/arms.jsonl`). task, task and task are BASELINE records.

## Unit of randomization (operator decision 3)
INTERPRETATION: the arm of an optional step follows who it affects. Builder-side steps (failure notes in the builder's brief, the 30-line report cap) are flipped PER TASK. Coordinator-side steps (state file, short-reply rule for the coordinator) are assigned PER DAY, because one coordinator session holds many tasks and its compactions and cost cannot be split by task. Outcomes are analysed at the matching unit: per task for builder-side results, per day for compactions and cost. A per-day assignment command is not built yet (board task).

## Outcomes
Primary (builder side, per task): wasted dispatches; fix rounds; defects after merge. Secondary: hallucination events (facts that failed re-verification); repeated operator corrections; tokens and API-list-price dollars per day by role (lower bound, not the operator's bill); compactions per day; context tokens per call.
Baseline: the 30-day corrections baseline `reports/2026-11-14-corrections-baseline.md` (153 corrections, 19 self-declared repeats on 12 days).

## Scoring (operator decision 2)
Manual fields (wasted dispatch, hallucination event, repeated correction, review findings) are scored by a FRESH Opus agent from evidence with the arm hidden, on 100% of tasks. The operator spot-checks 10%. The coordinator does not score, because it knows the arm. Earlier records (`log/tasks.jsonl`) were coordinator-scored: they are re-scored this way before they count.

## Wasted dispatch (operator decision 5)
Counts as in counting-rules.md. task is counted as a wasted dispatch under rule (a): the board said "reproduced 4 of 4" and two builders, two weeks apart, could not reproduce it.

## Stop rule (operator decision 4)
Stop an arm if, after 10 tasks in each arm, it shows 2 or more MORE wasted dispatches than the other arm, or if any defect after merge traces to an optional step. Defect-after-merge checks wait at least 14 days after the last merge before a final read; an early traced defect still stops the arm at once.

## Sample size
Computed 2026-11-14 with `tools/sample_size.py` (exact two-sided Fisher test, alpha 0.05, enumeration not simulation; the function was checked against hand-computed cases). Wasted dispatch is counted 0 or 1 per task.
- With 20 tasks per arm, 80% power to confirm a drop is reached only when the baseline rate is 40% or more: 0.40 to 0.03, 0.50 to 0.08. At baselines of 10%, 20% and 30%, no drop reaches 80% power.
- After 0 wasted dispatches in 20 tasks, the one-sided 95% upper bound on the rate is 13.9%. So 20 clean tasks cannot show "no harm" below about 14%.
- The stop rule (a gap of 2 or more wasted dispatches after 10 per arm) fires when nothing differs: 24% at a true rate of 10%, 39% at 20%, 46% at 30%. It fires 63% of the time for 0.30 against 0.10.
- We do not know the baseline rate. The three baseline records hold one wasted dispatch (task), which is too few to estimate it.
INTERPRETATION (the operator can change it): this run is a PILOT. It reports counts, spreads and the stop rule's firings per arm. It does not claim a significant effect, and it does not claim "no harm". The stop rule stays as the operator decided, but a firing is a signal to look at the tasks, not proof. To confirm an effect at a 20% baseline, the sample must be larger (run `python3 tools/sample_size.py 60` and read the table).

## Analysis plan
Compare arms only inside the randomized period and inside a risk class. No before/after claims. Record task size or difficulty at claim time. Report spreads (min, median, max), not only means. Report every stop and every exclusion with its reason.
