# Architecture: how the tooling fits together

This page shows the parts of the setup and how they connect. The reasons for each part are in [setup](setup.md). The failures behind each guard are in [findings](findings/).

Four ideas hold the design together:

1. **One coordinator, many short-lived workers.** The coordinator talks to the operator. Workers (planner, builder, reviewer) start with a brief and end with a pull request.
2. **State lives in files, not in the conversation.** Plans, the board, the builder limit and the handoff are files. A new session reads them and continues.
3. **One writer for shared state.** Agents post notes. One script validates the notes and writes the board.
4. **Guards run as hooks.** A guard fires on an event (message, agent start, turn end). It does not depend on the agent remembering a rule.

## 1. The parts

```mermaid
flowchart TB
  OP([Operator])

  subgraph SESSION[Coordinator session]
    CO[Coordinator]
    HK{{Hooks}}
  end

  subgraph FILES[State in files]
    PL[(Plan files)]
    LM[(Limit file: builders)]
    HO[(Handoff file: next, in order)]
    RU[(Instruction file: the rules)]
  end

  subgraph BOARDSYS[Board: one writer]
    IN[(Inbox: one file per note)]
    RC[[Reconcile script]]
    BD[(Task board)]
    WA[Watcher: board vs git and remote]
  end

  subgraph WORKERS[Workers]
    PN[Planner, strongest model, read-only]
    BU[Builder, mid-size model, own worktree and stack]
    RV[Reviewer, strongest model, HIGH only]
    X2[Second reviewer, other vendor, by hook]
    SR[Searcher, cheapest model]
  end

  subgraph REPOS[Code]
    WT[Worktree and branch]
    PR[Pull request into the integration branch]
    GT[Pre-push gates]
  end

  subgraph OBS[Transcript pipeline]
    TR[(Session transcripts)]
    BK[Backup copy]
    PX[Trace viewer]
    CT[Counting tools]
  end

  OP --> CO
  CO --> PN --> PL
  PL --> BU
  RU --> CO
  LM --> HK
  HO --> CO
  CO -->|brief| BU
  CO -->|brief| RV
  CO --> SR
  BU --> WT --> GT --> PR
  PR --> RV
  PR --> X2
  RV --> CO
  BU -->|note| IN
  CO -->|note| IN
  IN --> RC --> BD
  BD --> HK
  WA --> BD
  CO <--> HK
  CO --> TR --> BK
  TR --> PX
  TR --> CT
```

## 2. One turn, with the hooks

```mermaid
sequenceDiagram
  participant O as Operator
  participant H as Hooks
  participant C as Coordinator
  participant B as Builder
  participant W as Board writer

  O->>C: message
  H->>C: board state, read fresh (full only if changed)
  C->>C: classify risk, read limit file, read plan
  C->>H: start an agent?
  H-->>C: slots gate (limit file) and brief lint (required lines)
  C->>B: brief that points at the plan
  B->>B: build in a worktree, test, plant a fault, see red
  B->>W: note: branch pushed
  B->>C: pull request opened
  H->>C: second reviewer comments (by hook)
  C->>C: review the diff against the brief
  C->>W: note: merged, close the line
  W->>W: validate against git and remote, then write the board
  C->>H: end of turn
  H-->>C: idle guard: open work and free slots? keep working
```

## 3. Each part, in one line

| Part | What it is | What it prevents | Where to read more |
|---|---|---|---|
| Coordinator | The main session. Plans, briefs, reviews, merges | Builders working out what to build | [setup, roles](setup.md#1-roles) |
| Plan file | One file per task: operator quote, verified facts, approach, fences, done test, execution log | A builder guessing; a replacement agent starting blind | [setup, the loop](setup.md#2-the-loop) |
| Brief template | Fixed lines every brief carries, with a `Kind:` line | Missing context; two-repo briefs that agents decline | [setup](setup.md#2-the-loop) |
| Board | One file of task lines and their state | Lost tasks; two sessions racing on one list | [setup, the board](setup.md#3-the-board-is-written-by-one-script) |
| Inbox and reconcile script | Agents write notes; one script validates and applies them | Edits that race; a close for a PR that is not merged | [setup, the board](setup.md#3-the-board-is-written-by-one-script) |
| Limit file | The number of builders, with date and the operator's words | A rule that changed six times in prose | [setup, limits](setup.md#4-limits-as-files-not-sentences) |
| Board block hook | Prints board state on every operator message | Status answers from memory | [setup, hooks](setup.md#5-hooks-and-guards) |
| Slots gate | Refuses a builder above the limit | Parallel builders cut off together | [setup, hooks](setup.md#5-hooks-and-guards) |
| Brief lint | Checks the brief has the lines its kind needs | Briefs with no source line or no definition of done | [setup, hooks](setup.md#5-hooks-and-guards) |
| Idle guard | At end of turn, blocks stopping while work is open and slots are free | A quiet "nothing needs action" with a full queue | [not forgetting](not-forgetting.md) |
| Post-compaction reminder | Re-injects key rules after a compaction | Rules lost when context is summarised | [context and compaction](findings/context-and-compaction.md) |
| Stash and reset block | Blocks commands that destroy shared state | One agent destroying another's work | [setup, hooks](setup.md#5-hooks-and-guards) |
| Second reviewer hook | Another vendor's model comments on each plan and pull request | One model's blind spots | [setup, roles](setup.md#1-roles) |
| Pre-push gates | Typecheck, lint, no hand edits to the board, file length | Broken or unreviewed shared state | [setup, hooks](setup.md#5-hooks-and-guards) |
| Handoff file | The queue, "next, in order" | A fresh session with no direction | [setup, continuity](setup.md#7-continuity) |
| Transcript pipeline | Backup, trace viewer, counting tools | Not knowing what happened, or being unable to measure it | [instruments](findings/instruments.md) |

## 4. What is not in the picture

- The picture shows intent, not proof. Whether each guard changes behaviour is measured on a small sample only. See [the experiment](experiment/results.md).
- A hook can check that a line exists. It cannot check that the line is true. The operator still reads.
- Every guard has an off switch and fails open on error. A guard that fails open must say so ([guards](findings/guards.md)).
