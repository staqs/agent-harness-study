# State file: <task id>

How to fill: copy this file to `tracker/state/<task>.md` in the product workspace when you claim the task. Fill the header at once. Add a fact only after you check it. Update the file when a decision or failure happens, not at the end.
When to delete: delete the file when the task closes. The event log keeps the counts. Do not keep the file as history.

## Header
- Task:
- Board line (quote the phrase that defines the target):
- Plan file:
- Branch / PR:

## CHECKED facts
One row per fact. A fact with no command, sha and date is not checked. Do not write it here.

| Fact | Command | Sha | Date |
|---|---|---|---|
| | | | |

## Decisions
One line each: what we chose, why, who decided, date.

## Open questions
One line each. Say who can answer. Delete the line when answered and move the answer to Decisions.

## Failure notes (max 3)
Write one when a signal misled us. Each note must name a file, rule or command. If you have 3, replace the least useful one.

### Note 1
- What we did:
- What the signal said:
- Why it was wrong:
- What to do next (name a file, rule or command):

## Re-verify before dispatch
Tick all five before you send any brief.
- [ ] Every path and line number in the brief was opened and matched the code today.
- [ ] Test constraints are named: one test run at a time, and attribute every failure.
- [ ] Scope fences are written: which files the agent may touch, and which it may not.
- [ ] Repo count is 1. One agent works in one repo.
- [ ] The plan file is saved and the brief points at it.
