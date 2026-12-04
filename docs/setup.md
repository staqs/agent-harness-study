# The setup under study

Several findings are consequences of how this study was run. This page says how, so a reader can judge which findings would carry over. It describes only what the operator's own files show. Where a file could not be read, the page says NOT CHECKED.

## Who and what

- One operator (a student building a multi-product software service alone) and one codebase (a backend, several web apps, a mobile app, an infrastructure repo).
- One long-lived coordinator agent (Claude Code) that talks to the operator, plans, dispatches and merges.
- Many short-lived agents for planning, building, review and search.
- A task board kept in one Markdown file, with one writer script.
- Rules that live in an instruction file, in memory files, in hooks and in gates.

## 1. Roles

| Role | Model | Does | Does not |
|---|---|---|---|
| Coordinator | The operator's choice per session. The instruction file says a mid-size model is the default main model, and the strongest model is for audit, architecture and high-risk review | Owns the conversation, classifies risk, writes or orders the plan, briefs agents, reviews each diff against its brief, merges | Edit product code in a shared checkout |
| Planner | Strongest model (Opus) | Reads the code read-only, writes a plan file | Build |
| Builder | Mid-size model (Sonnet) | Executes the plan in an isolated worktree, runs the tests, opens a pull request | Spawn agents. Work out what or where to build |
| Reviewer | Strongest model (Opus) | Reviews risky work (security, auth, money, schema, access control) before merge | Build |
| Second reviewer | A different vendor's model (Codex), by hook | Comments on every plan and pull request, when its credits last | Block a merge (NOT CHECKED whether it can) |
| Searcher | Cheapest model (Haiku) | Search and counting | Judge |

Why each model sits where it does. The instruction file states the rule as "the expensive model advises; the cheap model executes". Execution is mostly mechanical: file reads, edits, test runs. Judgement is root-cause analysis, security reasoning and "should we?" calls. The operator's own words, 2026-10-01: use the strongest model to make decisions and the mid-size model for the rest. A builder should never have to work out what or where; it only executes and verifies. Whether this split lowered cost was not measured (see [cost](findings/cost.md)).

A fourth, free role: a local model (Ollama) condenses long logs and drafts summaries. It is never used for code, security or decisions.

## 2. The loop

```mermaid
flowchart LR
  O[Operator] --> C[Coordinator]
  C -->|classify risk| R{LOW / MEDIUM / HIGH}
  R --> P[Planner, strongest model, read-only]
  P -->|writes| F[(Plan file)]
  C -->|brief from template + plan| B[Builder, worktree + own stack]
  F --> B
  B -->|branch pushed on first commit| G[Pull request]
  G --> V[Reviewer, HIGH only]
  G --> X[Second reviewer, automatic]
  V --> M[Merge]
  X --> M
  M --> N[Note to inbox]
  N --> W[(Board writer script)]
  W --> L[(Task board)]
```

In words:

1. **Classify risk.** HIGH is auth, money, schema migrations, per-account data scoping and access control. MEDIUM is API endpoints, queries, jobs and integrations. LOW is UI, seeds, docs and config. HIGH needs a plan, a security review and defensive code.
2. **Match effort to risk.** A tiny change (a style, a copy or an icon change) is done directly: the pre-push gates and a look. A normal change gets one builder and one end-to-end test when a user flow changes. A HIGH change gets the full process: plan, build, tests at four screen widths, strong-model review. This rule came from the operator's complaint that hours went into small changes.
3. **Save the plan as a file** (`plans/<task>.md`) before any agent builds. The plan holds the operator's quote, verified `file:line` facts, the exact approach, the scope fences, known traps, the definition of done and an execution log. Before dispatch, ask the remote whether the work already landed. A plan with an empty log read as "not executed" once, and a builder was briefed on a slice that had merged three weeks earlier.
4. **Brief from a template.** The brief points at the plan. Line 1 is `Kind: <kind>`. It ends with lines that apply to every brief, including: run one test run at a time; report every failure and mark it UNATTRIBUTED if you cannot say why; re-verify every path and line before you use it; push each commit the day you make it; source before claim (any count, path or line comes from a file or command read in this same turn, else write "not checked"); and, for planning, review and builds above LOW, write at most 8 lines of plan before the first tool call.
5. **Build in a worktree** with its own container stack. One repo per agent. A brief that spans two repos made the agent decline with zero tool calls, twice in one day.
6. **Test with a planted failure.** A test that has never been red proves nothing. Mutation tests are done by backing up the file, planting the fault, seeing red, restoring from the backup and seeing green. `git stash` and `git checkout --` are never the recovery.
7. **Review (HIGH only), merge, and close the board line in the same action.**

## 3. The board is written by one script

Agents never edit the board file. They post a note.

- **Inbox.** A note is a new file in an inbox folder. Two writers in the same instant create two files and touch no shared line. A helper reads the note text from standard input, because notes are long prose with quotes and backticks, and passing them as shell arguments failed six times in one session.
- **Reconcile script.** One script reads the inbox, validates each note against reality and applies it. It is the only writer.
- **Refusals.** A note that contradicts reality is refused and left in the inbox with its reason. Examples shown in the tool's own documentation: a close (`x`) whose pull request is not merged; a claim (`~`) whose branch is not on the remote. The helper also refuses a `~` without a branch, and catches the case where an unquoted `~` expands to the home folder.
- **Stale-claim check.** A resume command marks lines `x` where the pull request merged, and releases claims where every probe came back empty. A separate watcher compares the board with git and the remote and alerts on a difference.
- **Hand edits blocked.** A pre-push gate blocks a push that edits the board by hand.
- **Claim before work.** Every task the operator gives gets a board line in the same action as starting it. An agent that runs with no line cannot be resumed by a new session. Seven agents ran with no claim on 2026-10-01.

Why one writer. The board took 99 commits in 7 days with two sessions live, edits raced, and at one point all three numbers in its counts line were wrong. A duplicate copy of the board once sat in a second repo and nothing wrote it; tools that walked up from that repo found the stale one first and caused six bugs. See [guards](findings/guards.md) for related failures.

## 4. Limits as files, not sentences

The number of builders that may run at once lives in one JSON file: `builders`, the date it was set, who set it and the operator's own words. The slots gate (on agent start) and the idle guard (on turn end) both read it. Planners, search agents and read-only reviews do not count as builders. The board watcher also reads it (CHECKED in its source).

The limit existed as a file because the rule had been rewritten six times in prose ([corrections](findings/corrections.md), F16), and the instruction file kept showing an old table. A file has one owner and one value.

## 5. Hooks and guards

| Hook | When | Enforces | How it failed |
|---|---|---|---|
| Board block | Every operator message | Prints the board state fresh, in full only when it changed, else one line. Status questions are answered from it, with the read time named | Before it, the coordinator answered status questions from memory and a stale snapshot |
| Idle guard (Stop hook) | End of every turn | Does not let a turn end idle while work is open and slots are free | Failed open at a daily cap of 20, then ignored a free slot; counted open lines, not eligible tasks (F30, F44, F45) |
| Slots gate | Before an agent starts | Refuses a builder above the limit file | Counts slots from the transcript, not a live signal (F45) |
| Brief lint | Before an agent starts | Checks the brief carries the lines its kind needs. In report mode it adds a note and allows. A second mode blocks | It checks that lines exist, not that they are true |
| Post-compaction reminder | After each compaction | Re-injects key rules | Re-injected the opposite of the instruction file (F9) |
| Stash and reset block | Before a shell command | Blocks `git stash` and `reset --hard`, because the stash stack is shared by every worktree | The brief template records the incident behind it: an agent stashed to get past a push gate, hit a conflict and recovered with a reset |
| Second review | After a pull request or plan | Asks the second reviewer to comment | Skips when credits are out |
| Pre-push gates | On push | Typecheck, lint, API-type freshness, no hand edits to the board, file length ceiling | The gate on shared state was blocked by its own rule once (F27) |

Every guard has an off switch (a pause file) and fails open on error. Findings F44 and F45 are the lesson: a guard that fails open must say so.

## 6. Isolation and hygiene

- One repo per agent. Backend work, frontend work and workspace work each use the right kind of worktree.
- The coordinator stays on the trunk. It never stages everything in a shared checkout, checks the status before each commit, and does no merge, checkout or delete while agents run.
- Push every commit the day you make it, even broken work in progress. Never use `--no-verify`. An agent session must end pushed, and the check is that no commit exists that no remote has.
- Remove finished worktrees after each merge. Each frontend worktree carries its own dependencies and builds, and they once reached about 380 GB.
- Stop what you started. Builders stop their servers by process id, and bring down any stack they raised.
- Never print a secret value. Never dump an environment. Refer to a secret by name or shape.
- Deploy only with the operator's explicit consent, each time. The branch that deploys is protected: agents open a pull request against a separate integration branch, and moving code to the release branch is a separate, explicit decision. A pull request plus a push is the default stopping point. In this study the protection applied to the one repo that deploys; the other repos were not frozen.
- Never relax production code to make a test pass.

## 7. Continuity

- **Handoff files** summarise the queue ("next, in order") for a fresh session. A fresh session starts by reading the newest one.
- **Plan files** carry an execution log, so a replacement agent starts from the plan plus its log.
- **Recall** (`harness-study log recall`) searches a session's text, including what was before a compaction.
- **A scheduled check** restarts queued work. It is not a status ping. On each tick it resumes stopped builders, merges clean pull requests, starts the next item when no builder runs, and says "nothing needs action" only when the queue is empty or the operator paused work.
- **Fresh session** for unrelated work, or when context passes 40%.

## 8. Why this cost what it cost

| Problem | Setup cause | Finding |
|---|---|---|
| Wrong counts and facts after compaction | One coordinator session ran for days; context reached about 790k tokens per call; summaries are lossy | F3, F8, F25 |
| Same correction repeated | Rules were sentences in memory, not scripts | F14, F16 |
| Cost concentrated in cache reads | Long sessions re-read a large context on every call; many subagents | F1, F2 |
| Stale plans wasted a builder | Plans were saved files; the code moved on; the board line stayed open | F29 |
| Shared state lost or diverged | The board was never committed or pushed; five weeks of divergence | F27 |
| Guards silently off | A daily cap on the idle guard; slot counting by transcript age | F44, F45 |
| Instrument said "done" when it was not | "Sent" meant HTTP 200, not "stored" | F35, F36 |
| Builders wrote in the wrong checkout | Isolation relied on a brief line, not a guard | F31 |

## What this setup cannot say

Whether the results hold for a team, for another language, for another model family, or for an operator who writes briefs differently. The agent under test also filled part of the log. The pilot used a blind scorer and the operator's corrections as outside signals.

## Sources not read

Not checked for this page: the exact text of the file-length gate, the pre-push gate list beyond what the board tool documents. The author's own check of the board watcher's source found it reads the limit file.
