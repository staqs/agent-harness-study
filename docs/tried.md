# What we tried

Result key: KEPT, DROPPED, PARTIAL, OPEN. Dates 2026-11 unless stated.

| Attempt | Result | Why | Ref |
|---|---|---|---|
| Search code by meaning, no index (Haiku/Explore agents) | KEPT | 6 of 7 meaning questions answered; misses only on one; no vector index justified | search test, 2026-11-13 |
| Adopt a Reflexion-style design as is | DROPPED | Old paper, simulated benchmarks; used for questions only | [design](experiment/design.md) |
| Build a RAG index over the code | DROPPED | Upkeep cost; stale hits look confident | [design](experiment/design.md) |
| Memory sentences to stop repeated corrections | DROPPED as the only fix | 38 repeats after the memory existed | F14 |
| Task ledger printed on every message by a hook | KEPT | Status questions answered from a file, not memory | F15 |
| One file for the builder limit, read by hook and watcher | KEPT | The rule had been rewritten six times in prose | F16 |
| Stop guard against idle turns | PARTIAL | Worked as a nudge; failed open silently at its cap; cannot tell idle from "no eligible task" | F30, F44 |
| Brief lint (required lines per task kind) | PARTIAL | Warns, does not block; checks lines exist, not that they are honest | brief lint |
| Lower the compaction trigger | NOT DONE | Earlier compaction may lose detail; measure first | F12 |
| Local Ollama models as second readers of "correction" | PARTIAL | Triage only: four models gave 164 to 418 labels against Opus 153 | F18 |
| Phoenix backfill and live watch | KEPT | Showed cost and context shape; also lied (see [Phoenix](phoenix.md)) | F19 to F23, F35 to F43 |
| Coin-flip pilot of three optional steps (state file, failure notes, 30-line report cap) | OPEN (pilot) | 5 off, 1 on; baseline waste near zero so no drop can show | F28, F37, F38 |
| Blind scoring from an evidence pack | KEPT | Caught a wrong line number the coordinator had marked verified | F33 |
| Post-compaction reminder hook | FIXED | It re-injected a model rule that contradicted the instruction file | F9 |

## Not tried yet
A different base harness (see the [roadmap](roadmap.md)), enforced "write only in your worktree" guard (F31), a lint for wrong `file:line` claims (F33), a guard that shows when it is off (F44).
