# How we try to stop the agent forgetting tasks and rules

A long-running coordinator agent forgets in four ways. A summary drops details. A new session starts blank. A rule written as a sentence fades. A task that nobody wrote down is lost when the session ends. This page lists what we built against each one, how each fails, and what we have not measured.

**Read this first:** these are attempts. We have counted the problem ([findings](findings/context-and-compaction.md), [corrections](findings/corrections.md)). We have **not** yet shown that any of the fixes reduces forgetting. Each row says what is built and what is unverified.

## The four ways an agent forgets, and what we do about each

| Way it forgets | What we built | How it fails (so far) | Status |
|---|---|---|---|
| **A summary loses detail.** After a compaction the agent wrote a wrong count into a plan (F8). | Keep the facts in files, not in the context. The text from before a compaction stays on disk and can be searched (`harness-study log recall`, F7). A hook after each compaction re-injects the board state and a few key rules. | The first version of that hook re-injected a rule that contradicted the instruction file (F9). A restored-context block named a stale checkout. | Built. The recall line is built; its effect on wrong facts is not measured. |
| **A new session starts blank.** | A handoff file with the queue "next, in order", written from the board. A session-start hook prints the board. Plan files carry an execution log, so a replacement agent starts from the plan and its log. | A plan can be stale: one plan described a task already fixed and merged, and a builder stopped at a branch clash (F29). | Built. |
| **A rule written as a sentence fades.** | Move the rule into a script: a limit file read by a start gate (F16), a lint on briefs, a Stop hook, pre-push gates. | A memory note did not stop 38 repeats of the same correction (F14). The Stop hook failed open at a daily cap, and slot counts used transcript age (F44, F45). | Built. Effect on repeated corrections not yet measured. |
| **A task nobody wrote down is lost.** | Every task gets a board line in the same action as starting it. Only one script writes the board, so lines are not lost in a race. A claim needs a branch on the remote, so an agent with no board line cannot hide. A "resume" command finds claims with no live agent. | A stale claim with no live agent blocks its lane until someone releases it. State that nobody committed lived on one machine for weeks (F27). | Built. |

## The loop that keeps work moving

1. **Every message** prints the board fresh: in full when it changed, one line when it did not. Status questions are answered from that block, with the read time named. Before this, status was answered from memory (F15).
2. **At the end of every turn** the idle guard checks: are lines open and builder slots free? If so, the turn may not end idle. It says to start the next task, or to name what it is waiting on. (A guard can be paused by a file, and it fails open on error. F44 is the lesson: a guard that fails open must say so.)
3. **A scheduled check** runs when nothing is happening. It is written to restart queued work, not to report status: resume stopped builders, merge clean pull requests, start the next item when no builder runs, and say "nothing needs action" only when the queue is empty or the operator paused work.
4. **Before any agent starts**, the slots gate refuses a builder above the number in the limit file, and a brief lint checks that the brief carries the lines its kind needs (it runs in report mode: it warns and does not block).
5. **At the end of each task**, the board line is closed in the same action as the merge, by a note to the single writer script.

## Habits that support the tools

- **Source before claim.** Name the file or command behind any number, or say "not checked". Added after five wrong claims from memory (F25).
- **Re-verify a plan against the code before dispatch.** Added after F29.
- **Report every failure and mark UNATTRIBUTED when the cause is unknown.** This replaced a brief line that told agents to hide failures (F17).
- **Push every commit the day it is made,** so a crashed or cut-off agent leaves its work on the remote.
- **A fresh session for unrelated work** instead of a very long one (F3).

## What we do not know

- Whether these layers reduce the operator's repeated corrections. The baseline exists (153 corrections in 31 days, 19 self-declared repeats, [F13](findings/corrections.md)); the after-count does not.
- Whether steering the summary (a "compact instructions" section, a pre-compaction hook) reduces lost facts. NOT TESTED. We did not lower the compaction trigger, because an earlier compaction may lose more detail (F12).
- Whether the model, not the setup, caused any of the forgetting. One operator, one model family.
- No paper we read measures forgetting in a coding agent over weeks. The closest are [MemGPT](related-work.md#memgpt) (keep evicted text readable), [Context as a Tool](related-work.md#context-as-a-tool) (write state to files at natural boundaries) and [LongHorizon-Harness](related-work.md#longhorizon-harness) (state outside the context, updated from checked evidence). All three are listed, not read by the author.

## How we plan to measure it

1. **Repeated corrections per week** against the 30-day baseline ([F13, F14](findings/corrections.md)).
2. **Status questions the board could have answered**, counted the same way as F15.
3. **Wasted dispatches and wrong facts per task** in the pilot ([experiment](experiment/design.md)).
4. **A visible "I am off" signal for every guard,** so a silent failure shows up in the count.

These need more tasks than the pilot has. See the [roadmap](roadmap.md).
