# Context growth and compaction

Compaction is Claude Code's automatic summary of an old conversation when the window fills. These findings are about what grows, what a summary loses, and what we can recover. Status words are explained in [cost](cost.md).

Related reading. [Lost in the Middle](../related-work.md#lost-in-the-middle) (read for this repo) shows that models use the start and end of a long input better than the middle. Two preprints we list but have not read ourselves, [Context as a Tool](../related-work.md#context-as-a-tool) and [LoCoEval](../related-work.md#locoeval), report that very long histories lower accuracy for coding agents. The [harness design study](../related-work.md#harness-design-study) reports that context management matters most at small windows. Our numbers below are about cost and wrong facts, not accuracy.

## F3. One coordinator session grew from 78k to 328k tokens per call

- **Number.** Context per call grew from 77,773 to 328,133 tokens over 174 calls after the last compaction. Those calls read 33.9 M context tokens.
- **How measured.** A script over the live transcript, 2026-11-14.
- **Status.** CHECKED.
- **For a harness builder.** A long session is expensive on every turn and gives the model a middle to lose things in. Start a fresh session for unrelated work. Keep facts in files.

## F4. What fills a long session

- **Number.** By characters: 50% images (6 blocks; overstated, because images cost fewer tokens than their base64), 9.7% the agent's own tool calls (long scripts typed into commands), 9.6% system prompt snapshots, 7.2% tool-result text, 4.6% operator text, 4.4% replies, 3.2% a status block injected by a hook.
- **How measured.** `harness-study log context --session <id>`, 2026-11-14. A first reading ("20% hooks") was a classifier error and was corrected.
- **Status.** CHECKED.
- **For a harness builder.** Turn repeated analysis into a one-line tool. Keep screenshots out of the main thread.

## F7. Compactions are recoverable

- **Number.** 67 compactions in 44 sessions, all automatic. Each is one `compact_boundary` record plus one `isCompactSummary` record. Transcripts keep the records from before a compaction (967 records before the one boundary in the coordinator file).
- **How measured.** `harness-study log compactions`, with a positive and a negative control, a cold review, and a script (2026-11-14).
- **Status.** CHECKED.
- **For a harness builder.** Detail lost to a summary can be searched again with `log recall`. Nothing was deleted.

## F8. A summary carries wrong numbers

- **Number.** After one compaction the coordinator wrote "58 transcript files and 62 compaction markers" into a plan. The real numbers were 44 and 66.
- **How measured.** A builder's report compared with the files (2026-11-13).
- **Status.** CHECKED.
- **For a harness builder.** Re-verify every number after a compaction.

## F9. The post-compaction reminder taught the wrong rule

- **Claim.** A hook that re-injects reminders after a compaction repeated a model-choice rule that was the opposite of the instruction file. Fixed 2026-11-14.
- **Number.** Of the other reminder lines audited the same day, one named a command that no longer exists, one said "no queue library" while the code said to use the task broker, and one ("soft delete only") had no support in the agent docs and was removed. The restored-context block also named a branch and commit from a shared checkout that was 1,129 commits behind the main development branch.
- **How measured.** Diffs of the hook against the instruction file and the code (2026-11-14).
- **Status.** CHECKED.
- **For a harness builder.** Procedural memory can teach the wrong rule. Audit every injected reminder against its authority file.

## F10. Thinking text is mostly not stored

- **Number.** 5,623 of 107,000 thinking blocks hold text (5.2%). The rest hold a signature only.
- **How measured.** A script over all transcripts, 2026-11-14.
- **Status.** CHECKED.
- **For a harness builder.** You cannot audit reasoning from transcripts. Ask for a visible plan in the reply or in a file.

## F39. The thinking-text setting is read at session start

- **Number.** In the running session, 0 of the last 46 thinking blocks held text (124 of 897 before the change). In a fresh session started afterwards, 11 of 11 held text.
- **How measured.** A script over both transcripts, 2026-11-14.
- **Status.** CHECKED.
- **For a harness builder.** Changing the setting mid-session does nothing. Start a new session.

## F11. `/clear` keeps the old transcript, and old transcripts expire

- **Number.** After `/clear` the old file stayed intact (82,364 records) and a new file started. Claude Code deletes transcripts after 30 days by default.
- **How measured.** File listing and first records, 2026-11-14. The 30-day default is from the docs, via an agent.
- **Status.** CHECKED for the file behaviour. The default is REPORTED.
- **For a harness builder.** Back up transcripts, and never use `--delete` on the copy.

## F12. You can tune compaction, but only partly

- **Claim.** The trigger can be tuned (`autoCompactWindow`, 100,000 to 1,000,000) and the summary can be steered (a pre-compaction hook, instructions in the instruction file, or `/compact` with a focus). The model cannot start a compaction.
- **How measured.** Official docs, read by an agent.
- **Status.** REPORTED.
- **For a harness builder.** Do not lower the trigger blindly. Earlier compaction loses detail. Measure first. We did not change it.
