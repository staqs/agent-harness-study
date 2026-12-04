# agent-harness-study

**An ongoing study of what makes an AI coding-agent workflow expensive, forgetful and repetitive, and of which fixes help.** One operator, one codebase, Claude Code transcripts as the data. Started 13 November 2026.

> **Ongoing pilot.** Findings are counts from one person's setup. They are not results that hold for every team. See [limits](#limits).

## The problem

A coordinator agent plans and dispatches many builder agents. In 30 days of real use the same things kept going wrong: costs grew with long sessions, facts were lost when a session was summarised, the operator had to repeat corrections, and rules written as sentences were forgotten. We wanted to know why, and what actually fixes it.

**The full story:** [where we started, why, what we learned, and the papers behind each step](docs/background.md).

## What we are trying to find out

| # | Question | How we test it | Status |
|---|---|---|---|
| 1 | Where does the money go, and what fills the context? | Count tokens, cost and context size from transcripts | Done: [cost](docs/findings/cost.md), [context](docs/findings/context-and-compaction.md) |
| 2 | Do rules held in scripts (hooks, gates, files) hold better than rules held in sentences? | Count repeated corrections before and after; log how each guard fails | Partly: the baseline is counted, guards are built and live, no effect is claimed ([corrections](docs/findings/corrections.md), [guards](docs/findings/guards.md)) |
| 3 | Do three optional steps (a per-task state file, short failure notes, short agent replies) reduce wasted work without raising defects? | A pre-registered coin-flip pilot with a blind scorer | Running as a pilot: 6 scored records (5 tasks), too few to show an effect ([experiment](docs/experiment/design.md), [findings](docs/findings/experiment.md)) |
| 4 | Can cheap local models act as a second reader for judgement calls? | Four local models labelled the same messages and were compared with a strong model | Done for one task: they triage, they do not replace it ([F18](docs/findings/corrections.md)) |
| 5 | Can the traces be checked by reading them back, not by trusting the sender? | A local trace viewer (Phoenix) loaded from transcripts and compared with our own counts | Done, and it caught our own mistakes ([Phoenix](docs/phoenix.md)) |
| 6 | Do the findings still hold on a different base harness? | Rebuild the enforced rules as extensions of the Pi coding agent and rerun the measurements | **Not started** ([roadmap](docs/roadmap.md)) |

## The plan

1. **Measure** what the workflow costs and where it fails. *Done.*
2. **Fix with scripts**, not sentences: a limit file, an idle guard, a brief lint, a ready check. *Built; each one has a recorded failure.*
3. **Pilot the optional steps** with random assignment, blind scoring and a written stop rule. *Running. At 20 tasks per arm it can only confirm an effect if the baseline waste rate is 40% or higher, so it is a pilot, not a proof.*
4. **Get a usable baseline.** Count more tasks to learn how often work is wasted. Needed before any larger test makes sense. *Next.*
5. **Rebuild the guards on Pi** and rerun the same counts. *Not started. No dates are set.*

## What we have found so far

1. **97.1%** of all tokens were cache reads: re-reading a big context on every call, not writing words. [Cost, F1](docs/findings/cost.md)
2. Subagents wrote **56,238** messages against **9,155** for the main thread in 30 days, about 6 times. [Cost, F2](docs/findings/cost.md)
3. One coordinator session's context grew from **77,773** to **328,133** tokens per call. [Context, F3](docs/findings/context-and-compaction.md)
4. **153** of **813** operator messages in 31 days were corrections (18.8%). [Corrections, F13](docs/findings/corrections.md)
5. A memory note did not stop the behaviour: **38** more messages on the same theme came after it. [Corrections, F14](docs/findings/corrections.md)
6. A loader reported **414,682** spans sent with HTTP 200 and the viewer stored **none**. [Instruments, F35](docs/findings/instruments.md)

Also: a guard that fails open without a signal looks like a working guard ([guards](docs/findings/guards.md)).

## Read next

- [How we try to stop the agent forgetting tasks and rules](docs/not-forgetting.md)
- [How the setup works](docs/setup.md) (the orchestrator pattern): roles, the plan-then-build loop, the one-writer task board, limits as files, hooks.
- [Architecture](docs/architecture.md): a diagram of the parts (coordinator, workers, board, hooks, limit files, transcript pipeline) and one turn with its hooks.
- [Related work](docs/related-work.md): which papers we read and which we only list, including Lost in the Middle.
- [Experiment](docs/experiment/design.md): design, pre-registration, counting rules, counts so far.
- [What we tried](docs/tried.md), [Phoenix trace review](docs/phoenix.md), [roadmap](docs/roadmap.md).
- [Templates](templates/): a per-task state file, a lesson file, a brief addendum.
- [Sample output](examples/README.md) on fake data.

Every finding has a status: CHECKED (we ran the command), REPORTED (an agent said it, we checked part) or NOT CHECKED. Every failure is reported, and a failure with no known cause is marked UNATTRIBUTED.

## Quick start

Python 3.12, standard library only.

```
uv run harness-study --help
uv run harness-study log sessions --all --root tests/fixtures
uv run harness-study sample-size 20
uv run --with pytest python -m pytest -q
```

Commands: `log` (counts from transcripts), `phoenix` (send transcripts to a local trace viewer and check by read-back), `sample-size`, `label` and `agreement` (a local model as a second reader of operator messages). `--root` must be one folder holding the session `*.jsonl` files; set `HARNESS_STUDY_ROOT` to make it the default. The tools read counts and, for `recall`, local text. Nothing is sent anywhere except by `phoenix`, to a viewer you run yourself.

## Limits

- One operator, one codebase, one model family. The results may not carry over.
- The agent under test also filled part of the log. A blind scorer and the operator's own corrections are the outside checks.
- Costs are API list prices: a lower bound, not a bill.
- The papers on the related-work page are mostly preprints. Most were read by an AI reader, not by the author.

MIT license. See [CONTRIBUTING](CONTRIBUTING.md) and [CITATION.cff](CITATION.cff).
