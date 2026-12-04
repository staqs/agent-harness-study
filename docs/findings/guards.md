# Guards, claims and shared state

A guard is a script that enforces a rule: a hook, a gate or a check. A rule that lives only in a sentence was ignored (see [corrections](corrections.md), F14). This page is what happened when we built guards and when we trusted claims. Status words are explained in [cost](cost.md).

Related reading: [Code as Agent Harness](../related-work.md#code-as-agent-harness) (listed, not read) argues that checks should come from deterministic sensors such as tests and types, and that a model's critique should interpret them rather than replace them. [LongHorizon-Harness](../related-work.md#longhorizon-harness) (listed, not read) keeps verified state outside the model's context.

## F17. The brief template told agents to hide failures

- **Claim.** Line 2 of the template pasted into every brief said "do not report a failure you did not attribute". That tells an agent to hide failures it cannot explain. Fixed 2026-11-14 to "report every failure; mark it UNATTRIBUTED".
- **How measured.** A cold review by Opus (its finding 3) and a diff of the template.
- **Status.** CHECKED.
- **For a harness builder.** Audit the lines you paste into every brief. A bad line is repeated in every task.

## F24. A "reproduced" flaky test that nobody could reproduce

- **Number.** Two builders, two weeks apart, could not reproduce a test-order flake: 12,193 passed, 0 failed, 149 errors (all from one unset environment variable in the worktree stack; the CI sets it). Two real bugs were found on the way: a random id inside a test parameter id that breaks parallel collection, and a fast-test command that asks for more Redis databases than exist (16). The main branch's CI showed only cancelled runs since 2026-09-03.
- **How measured.** Builder report; the coordinator checked the three claims on the main branch.
- **Status.** CHECKED.
- **For a harness builder.** A task line that says "reproduced" needs a command and a date. A CI that never finishes is not a safety net.

## F25 and F33. Wrong claims from memory, and a number that spread

- **Number.** The coordinator made at least five wrong claims from memory or summaries (plan counts, a label, a builder result, a code comment, a classifier share). Each was caught by a tool, a builder, the second reviewer or the operator. In a separate case a plan said a line was 21 (it was 25). The builder wrote "line 21 (27 after my edit)", both wrong, and 27 was invented. Neither was caught until the blind scorer. Tests and diff were right; only prose line numbers were wrong.
- **How measured.** The study's own log, and the blind scorer's report.
- **Status.** CHECKED.
- **For a harness builder.** "Source before claim" was in the brief and the number still spread. A plan should quote the line text, not only the number. A lint for `file:line` claims that do not match is a candidate. Not built.

## F26. An outside review found 17 problems

- **Number.** An Opus cold review of this study found 17 problems. The coordinator confirmed 5 directly: cache writes carry a 5-minute and a 1-hour split; some subagent files were unread; compaction counts did not match the per-day totals; there was no pre-registration; line 2 was backwards.
- **Status.** REPORTED, 5 CHECKED.
- **For a harness builder.** Keep an outside review in the loop before you count anything.

## F27. Shared state that nobody committed

- **Number.** The workspace repo's `main` and its remote had diverged for five weeks (since 2026-10-09): 36 local commits against 162 remote-only. The real task list (284 of 400 done) was in no commit. Local HEAD held the end of the previous phase (372 of 489) and the remote an early snapshot of the new one (6 of 120). 5,614 tracking files existed only on one machine. A pre-push gate blocked the task-list commit as a hand edit until its sanctioned override was used.
- **How measured.** `git rev-list` counts, a `git merge-tree` dry run (3 conflicts), the merge commit and the gate output, 2026-11-14.
- **Status.** CHECKED.
- **For a harness builder.** State that nobody commits is neither durable nor shared. The harness must enforce a commit-and-push step. A habit is not enough.

## F29 and F32. Stale plans and selection cost

- **Number.** A saved plan said "cause undecided" for a task whose fix had been merged two weeks earlier; the line stayed open because the 20-run proof was never run. The builder caught it from a branch-name clash and stopped (about 60k tokens, 5 tool calls). The first counted task cost nothing in the arm (0 wasted dispatches, 0 fix rounds, 0 wrong facts, 1 of 1 review finding valid). The cost was in selection: three tasks were rejected before it (date-gated, stale plan, drifted).
- **How measured.** `git log --grep` on the main branch; the builder's report; the blind scorer.
- **Status.** CHECKED.
- **For a harness builder.** Before a plan or a dispatch, search the git log for a merged commit that names the task. Picking a clean task needs a checked list: open, low or medium risk, no commit, not stale, no date or decision gate, plan verified. Count selection overhead apart from wasted dispatches.

## F30, F44 and F45. The idle guard

The idle guard is a Stop hook that blocks a turn from ending while work is open and builder slots are free.

- **Number.** On 2026-11-14 it fired 3 times in about 6 minutes (103, 102, 102 open lines; 1 to 2 free slots). It worked as a nudge. But only 1 open line was a clean low or medium task with a plan, so it could not tell "idle" from "no eligible task" (F30). Later that day it failed open: a cap of 20 blocks per day was reached by about 17:00 local time, and then every idle stop passed while 2 slots were free. It also exempted any turn whose last operator message was a question. The fix was a daily cap of 300, an hourly cap of 12 and no question exemption, with 3 tests (36 pass; 2 red with the old code) (F44). Slot counting by transcript age and a `finished` flag undercounted builders that wait for a long job: a builder waiting 17 minutes for a build looked finished and quiet, while two builders held the machine (load average 19). One builder worked 31 minutes with 0 commits and 0 pushes (F45).
- **How measured.** The guard's own counts (no text), the transcripts, and system load.
- **Status.** CHECKED. One day of data. No claim about the guard's effect on corrections.
- **For a harness builder.** Every guard needs a visible "I am off" signal: cap reached, paused, failed open. A silent allow looks like a working guard. Count eligible tasks, not open lines. Count slots from a live signal (the builder's process, its container stack or a lock holder), not transcript age.

## F31. Builders wrote in the wrong checkout

- **Number.** Two builders ran a command in the main checkout instead of their worktree on 2026-11-14 (one by a path typo; one edited a helper there, then reversed it by hand). Neither left a change. Both were caught by the builder itself.
- **How measured.** Builder reports; the coordinator's `git diff` on the main checkout (empty for the file).
- **Status.** CHECKED.
- **For a harness builder.** The brief names the worktree but nothing stops a write elsewhere. A pre-tool hook that refuses writes under the main path while a worktree exists is a candidate. Not built.

## F34. A two-repo task left a failing gate

- **Number.** Splitting one task across two repos (backend type change, then frontend types) left the frontend's type gate failing for every push for about 30 minutes, until the second half merged.
- **How measured.** A builder report and the study log.
- **Status.** CHECKED.
- **For a harness builder.** When a contract change merges first, dispatch the dependent regeneration in the same step. A cross-repo plan should list both halves and the order.

## F47. A scrub must keep identity

- **Number.** A scrub that replaced every task id with one word broke 8 of 232 tests, because different ids became the same string and tests such as "a new id resets the carry" failed. A scrub that maps each distinct id to its own fake id of the same shape kept 231 of 232 passing. The last failure was a test tied to a personal workspace mapping.
- **How measured.** Test runs on the original, the first scrub and the second scrub, 2026-12-03.
- **Status.** CHECKED.
- **For a harness builder.** A scrub must keep identity (same input gives the same output, different input gives different output) and shape, or it changes the behaviour it hides. Run the original tests on the scrubbed copy and attribute each failure to the scrub or to the original.
