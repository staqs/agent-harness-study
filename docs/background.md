# Where we started, why, what we learned, and the papers behind it

This page tells the story in order. Each step names the papers that relate to it. Read [related work](related-work.md) for what each paper says and who read it. Papers marked "listed" were read by an AI reader for us, not by the author.

## 1. Where we started

One person (the operator) builds a multi-product software service alone. The work runs through Claude Code: one long-lived coordinator agent plans and dispatches many short-lived builder agents. [The setup page](setup.md) describes it in detail.

By mid-November 2026 there were about 30 days of transcripts. Four problems kept coming back:

- **Cost grew with session length.** Cache reads were 97.1% of all tokens ([F1](findings/cost.md)).
- **Facts were lost after a session was summarised.** After one compaction the coordinator wrote 58 transcript files into a plan; the real number was 44 ([F8](findings/context-and-compaction.md)).
- **The operator repeated corrections.** 153 of 813 messages in 31 days were corrections ([F13](findings/corrections.md)).
- **Rules written as sentences were forgotten.** The builder-limit rule was rewritten six times in prose ([F16](findings/corrections.md)).

## 2. Why we started

These were opinions, not measurements. The operator wanted to know which problems were real, what they cost, and which fixes work, before changing the setup again. The aim is two things at once: a better setup for this workflow, and a method and set of tools that others can reuse. The study began on 13 November 2026.

## 3. What we read first, and what each paper changed

We read before we built. The papers did not give answers for Claude Code. None of them measures it. They gave us ideas to test and ideas to leave alone.

| Decision | Paper | Status of the paper |
|---|---|---|
| Keep task state in files, outside the context, updated only from checked evidence | [LongHorizon-Harness](related-work.md#longhorizon-harness), [Code as Agent Harness](related-work.md#code-as-agent-harness) | listed; the first reports one gain with one model and no ablation, the second is a survey |
| Write short failure notes, capped at 3, tied to an outside check | [Reflexion](related-work.md#reflexion) | listed; we did not adopt its design as is, because its benchmarks reset cleanly |
| Do not build a retrieval index over the code | [LoCoEval](related-work.md#locoeval), plus our own search test (6 of 7 questions answered without an index) | listed |
| Archive, never delete: keep the text from before a compaction searchable | [MemGPT](related-work.md#memgpt) | listed |
| Hand off at a natural boundary, not when the window is full | [Context as a Tool](related-work.md#context-as-a-tool), [harness design study](related-work.md#harness-design-study) | listed |
| Be careful with facts that sit in the middle of a long context | [Lost in the Middle](related-work.md#lost-in-the-middle) | **read for this repo** |
| Promote a lesson only after a check, by analogy | [Voyager](related-work.md#voyager), [ExpeL](related-work.md#expel) | listed; no paper tests our rule |

## 4. What we did, in order

- **13 November:** wrote the design and the counting rules, summarised the papers, and ran the search test.
- **14 November:** counted the baseline from transcripts, built the measurement tools, loaded the transcripts into a local trace viewer, built the first guards, wrote the pre-registration, and started the pilot.
- **Since then:** the data in this repo is a snapshot from 14 November. Later weeks are not written up yet. The repo was restructured on 3 December.

## 5. What we learned so far, and the papers each result touches

| What we found | Where | Related paper |
|---|---|---|
| Money goes to context size on every call, not to words written | [cost](findings/cost.md), F1 to F3 | [Lost in the Middle](related-work.md#lost-in-the-middle) warns about long contexts; [the harness design study](related-work.md#harness-design-study) says context management matters most at small windows. Neither measures Claude Code. |
| A summary loses numbers | [context](findings/context-and-compaction.md), F8 | [LoCoEval](related-work.md#locoeval): fine detail is lost first. |
| Memory sentences did not stop repeated corrections | [corrections](findings/corrections.md), F14 | No paper tests this. [Code as Agent Harness](related-work.md#code-as-agent-harness) argues for checks by deterministic sensors. |
| A failure note only helps for the mistake it names | [results](experiment/results.md), F38 | [Reflexion](related-work.md#reflexion) |
| Guards can fail open without a signal | [guards](findings/guards.md), F44, F45 | No paper found. |
| A cheap local model can triage but not replace a strong model | [corrections](findings/corrections.md), F18 | No paper found. |
| A sender's "sent" count is not proof of storage | [instruments](findings/instruments.md), F35, F36 | No paper found. |
| A stale plan wastes a builder | [results](experiment/results.md), F29, F32 | No paper found. |

Where the table says "No paper found", we found none that measures it. That is a gap in what we read, not proof that nothing exists.

## 6. What is next

See the plan in the [README](../README.md#the-plan) and the [roadmap](roadmap.md). The next experiment step is a usable baseline. The Pi comparison is not started.
