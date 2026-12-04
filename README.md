# agent-harness-study

Measurements and notes from running a coordinator-plus-builders workflow of AI coding agents for several weeks. One operator, one codebase, Claude Code transcripts as the data. It records what cost money, what broke, which guards worked and which failed silently, and it ships the small tools used to count it.

> **Ongoing pilot.** The experiment is running. Findings are counts from one person's setup. They are not results that hold for every team. See [limits](#limits).

## Six numbers

1. **97.1%** of all tokens were cache reads: re-reading a big context on every call, not writing words. [Cost, F1](docs/findings/cost.md)
2. Subagents wrote **56,238** messages against **9,155** for the main thread in 30 days, about 6 times. [Cost, F2](docs/findings/cost.md)
3. One coordinator session's context grew from **77,773** to **328,133** tokens per call. [Context, F3](docs/findings/context-and-compaction.md)
4. **153** of **813** operator messages in 31 days were corrections (18.8%). [Corrections, F13](docs/findings/corrections.md)
5. A memory note did not stop the behaviour: **38** more messages on the same theme came after it. [Corrections, F14](docs/findings/corrections.md)
6. A loader reported **414,682** spans sent with HTTP 200 and the viewer stored **none**. [Instruments, F35](docs/findings/instruments.md)

Also: a guard that fails open without a signal looks like a working guard ([guards](docs/findings/guards.md)). With 20 tasks per arm, the pilot can confirm an effect only if the baseline rate of waste is 40% or higher ([results](docs/experiment/results.md)).

## Read next

- [How the setup works](docs/setup.md): roles, the plan-then-build loop, the one-writer task ledger, limits as files, hooks.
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
