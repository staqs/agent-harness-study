---
name: <short-slug>
description: <one line: the rule and when it applies>
type: <episodic | semantic | procedural>
form: note            # note | skill | gate | test
scope: both           # coordinator | builder | both
pinned: false         # true = always load at session start
confirmed: 1          # count of times this lesson was confirmed by a new event
last_confirmed: YYYY-MM-DD
evidence: <link to the file, commit, ledger line or message that shows it>
---

How to fill: copy this file into the memory folder. Write one lesson per file. State the rule in the first line of the body. Then give the reason in one or two lines. Fill `evidence` with something a person can open. Delete this header block when you copy.
When to delete: never delete a lesson by script. Only a person removes a lesson, and only after review.

## Rule
<one short sentence>

## Why
<the event that taught us this; one or two lines>

## How to apply
<when it matters; what to do>

## Promotion rule
- Each time a new event confirms the lesson, add 1 to `confirmed` and set `last_confirmed`.
- When `confirmed` reaches 2 and `form` is still `note`, promote the lesson to a skill, a gate or a test. Change `form` and link the new item in `evidence`.
- If you do not promote it, write the reason in the log. A note can be ignored. A gate cannot.
- If code or the task ledger contradicts the lesson, flag it for review. Do not delete it. Do not edit it to match without review.
