# Operator corrections

The operator is the one person who directs the agents. A "correction" is a message that points at something an agent did and asks for it to be redone or done differently. These findings are the baseline for the study's main outcome: do repeated corrections go down. Status words are explained in [cost](cost.md).

Related reading: [Reflexion](../related-work.md#reflexion) and [ExpeL](../related-work.md#expel), both listed and not read by us, argue for short written lessons that a later attempt reads. Our finding F14 says a sentence alone did not change behaviour.

## F13. The baseline

- **Number.** 813 operator messages in 31 days. A strong model read all of them: 153 corrections (18.8%) and 32 complaints (3.9%). The operator said he was repeating himself in 19 messages on 12 days (a keyword check by the coordinator found 22 on 10 days). Counting only records about the exact same behaviour, 99 messages came after the record. Counting two general rules, about 156 (an upper bound).
- **How measured.** One reading pass by Opus, then the coordinator checked 2 quoted dates and the keyword count.
- **Status.** REPORTED, partly checked.
- **For a harness builder.** This is the number any later change has to beat.

## F14. A memory sentence did not change behaviour

- **Number.** One theme (the agent stops, waits or asks instead of working) has 38 messages on 12 days, all after a memory note about it dated 2026-09-19.
- **How measured.** The same reading pass.
- **Status.** REPORTED.
- **For a harness builder.** Enforce with scripts (hooks, gates), not sentences. See [guards](guards.md).

## F15. Many status questions could be answered from a file

- **Number.** Status questions that the task list or agent list could answer: a hand count of 74 by Opus. The coordinator spot-checked 10: 6 clear, 1 probable, 2 partial, 1 no. Estimate 40 to 55. 3 of 10 followed a scheduled reply that said only "Nothing needs action".
- **How measured.** The same pass, plus the spot check.
- **Status.** REPORTED, spot-checked.
- **For a harness builder.** Print fresh state on every operator message. A scheduled check should say what it found, not only that nothing needs action.

## F16. A limit rewritten in prose six times

- **Number.** The builder-count rule was rewritten six times between 2026-10-01 and 2026-11-08. The operator asked for more builders 16 times and complained about usage 5 times. The instruction file still showed an older table than the operator's latest word.
- **How measured.** An Opus analysis of the message history.
- **Status.** REPORTED.
- **For a harness builder.** Put a number the operator owns in one file that every hook reads. See [guards](guards.md).

## F18. Local models as second readers

- **Number.** Four local models labelled "correction" for 164 (gemma4:26b), 207 (gemma4:31b), 280 (qwen3:32b) and 418 (mistral-small3.2:24b) messages, against 153 from Opus. Pairwise agreement was 58 to 72%, kappa 0.48 to 0.66. 107 messages were flagged by all four and 344 by none. With a short reasoning step, gemma4:26b changed 11.8% of 204 labels (kappa 0.85 against its own direct labels), and its correction share fell from 22.5% to 18.6%.
- **How measured.** `harness-study label` and `harness-study agreement`, 2026-11-14.
- **Status.** CHECKED. There are no gold labels, so nothing here shows a model is more correct.
- **For a harness builder.** A cheap model can triage. It did not replace the strong reader.
