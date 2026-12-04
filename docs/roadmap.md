# Roadmap

Everything on this page is **not started** unless it says otherwise. Nothing here is a result.

## Next comparison: a different base harness

Our notes name a second, different base harness (called Pi there) as the next comparison, so that a finding about our current setup can be separated from a finding about the harness underneath it. Status: NOT STARTED. No plan for it is published here, and none was checked for this page.

## Ideas that came out of the findings

Each of these is a candidate, listed with the finding that suggested it. None is built.

- A hook that refuses writes under the main checkout while a worktree for the task exists ([guards](findings/guards.md), F31).
- A lint that flags `file:line` claims in a plan or report when the line does not exist or does not match a quoted snippet (F33).
- A guard that shows when it is off: cap reached, paused, failed open (F44).
- A slot count from a live signal (process, container stack or lock holder) instead of transcript age (F45).
- A check before planning or dispatch that searches the git log for a merged commit naming the task (F29).
- A per-arm report, and a per-task cost command, for the pilot (see [results](experiment/results.md)).
- Automatic evaluation over traces (task success, wasted dispatches). Today these are counted by hand with a blind scorer ([Phoenix](phoenix.md)).

## Open questions

- Does the "reason before you act" line reduce wasted dispatches or wrong facts for Claude agents, and at what output-token cost? No direct evidence yet.
- What is the smallest effect that 20 tasks per arm can show? See the [pre-registration](experiment/pre-registration.md#sample-size): at most a drop from a 40% baseline.
- Do injected reminders other than the one already fixed disagree with the instruction file? NOT CHECKED.
