# Cost: where the money goes

Status words used on every finding page:

- **CHECKED**: the author read the file or ran the command, and the date is given.
- **REPORTED**: an agent said it and the author checked part of it.
- **NOT CHECKED**: stated, not verified.

Dollar figures are API list price from the public pricing page (read 2026-11-13). They are a lower bound, not the operator's bill. Data: one operator, one project, Claude Code transcripts (see [setup](../setup.md)). Related reading: the [context-engineering survey](../related-work.md#context-engineering-survey) (listed, not read) and [Lost in the Middle](../related-work.md#lost-in-the-middle) for why a longer context is not free of other costs.

## F1. Cache reads are almost all of the token count

- **Claim.** Re-reading a large cached context on every call is the main cost, not the words the model writes.
- **Number.** Cache reads are 97.1% of all tokens (44 sessions). In the last 30 days they were 64.8% of cost ($10,021 of $15,461). Cache writes were 24.3% ($3,758, priced at the 5-minute rate, so understated). Output was 10.9% ($1,680). Fresh input was about 0%.
- **How measured.** `harness-study log cost`, run 2026-11-13 and 2026-11-14. A cold review recomputed the session totals by hand and matched.
- **Status.** CHECKED.
- **For a harness builder.** Money follows context size per call and new content per turn. Visible reasoning text is cheap. Shrink what each call re-reads.

## F2. Subagents write most of the messages, and the main thread costs as much as all builders

- **Number.** Subagents wrote 56,238 messages against 9,155 for the main thread in 30 days (about 6 times). Output tokens were 39.3 M against 6.5 M. Cost by role: builders 42%, main thread 36%, Opus subagents 23%. Four days hold 39% of all messages.
- **How measured.** `harness-study log by-day --days 30` and `log cost --days 30`, 2026-11-14.
- **Status.** CHECKED.
- **For a harness builder.** A long-lived coordinator is a big cost line by itself. Bursts of agent work are where waste hides, so look at per-day counts, not only totals.

## F5. Idle cache expiry is not the main source of cache-write cost

- **Number.** One idle gap of 115 minutes caused one full cache rewrite: 94,063 tokens, about $0.24. Idle expiry is not the main source of the 24% cache-write share in that session.
- **How measured.** A script over the live transcript, 2026-11-14.
- **Status.** CHECKED, one session only.
- **For a harness builder.** Do not chase idle expiry first.

## F6. A short plan before the first tool call is cheap

- **Number.** A 250-token plan line on Sonnet 5.5 costs about a quarter of a cent.
- **How measured.** Arithmetic from the price table. The 250-token length is an assumption.
- **Status.** NOT CHECKED (assumed length).
- **For a harness builder.** Ask for reasoning by task kind and lint that it happened. Do not skip it to save tokens.

## What this page cannot say

One operator, one project, one model family. The list price ignores any discount. The 97.1% figure is a share of tokens, not of dollars; the dollar split is in F1.
