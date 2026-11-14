# Brief addendum

How to fill: paste the eight lines below at the end of every builder or planner brief. Do not reword them. Change a line only if the task makes it false, and say why.
When to delete: lines 1, 2, 3, 6, 7 and 8 never. They are not randomized. Lines 4 and 5 (report cap, planner short reply) are optional experiment arms: apply them only as the coin-flip log says.

---
1. Test constraints: run one test run at a time. Do not start a second run while one is open.
2. Attribute before you report: for every failure, name the file and line that caused it, and say if our change caused it. Report every failure; mark it UNATTRIBUTED if you cannot name the cause.
3. Re-verify facts: open every path and line in this brief before you use it. If one does not match, stop and say so.
4. Report cap: your final report is 30 lines or fewer. Give results, file paths and numbers. Do not paste logs.
5. Planners: write the plan to a file and reply in about 10 lines. Give the path and the key decisions.
6. Push each commit the day you make it. End the session pushed, and confirm it on the remote.
7. Source before claim: any statement about task state, a count, a path or a line comes from a file or command you read in this same turn. Name the source. If you did not read it, write "not checked". The coordinator follows this too, in every message to the operator. (Added 2026-11-14 after the coordinator wrote a file count, a marker count and a test command from memory; see log/tasks.jsonl.)
8. Reason before you act (planning, review, diagnosis, and any HIGH or MEDIUM build): before your first tool call, write in at most 8 lines the task in your own words, the facts you will re-verify and how, and a numbered plan. If a result surprises you, stop and revise the plan before the next step. SKIP this for search and counting (Haiku), mechanical edits and status reads: no reasoning text there. (Operator 2026-11-14: chain of thought, by task kind, to keep token cost down; never randomized.)
