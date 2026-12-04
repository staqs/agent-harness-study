# How we evaluated with Phoenix

Findings are in [instruments](findings/instruments.md). Goal: read every agent conversation as a tree (operator turn, model call, tool call, subagent) with tokens and cost, and check our own counts against it. Tool: Arize Phoenix 21.1.0 in a local container, bound to 127.0.0.1, data on local disk. Nothing left the machine.

## Pipeline
1. **Back up transcripts first.** Claude Code deletes transcripts after 30 days by default. A copy job (rsync, never `--delete`) keeps them (F11).
2. **Backfill**: `harness-study phoenix` reads the transcript files (main sessions plus every subagent and workflow file) and writes OpenInference spans: one trace per operator turn, model calls with token counts, tool calls with results, text, reasoning when stored, pasted images, and the exact request where stored.
3. **Live watch**: `harness-study phoenix` can keep running and send new transcript lines as spans as they appear.
4. **Check against our own counts**: for one small session, spans, input tokens, output tokens and cache reads in Phoenix were compared with `harness-study log sessions`. They matched. A planted bug (broken de-duplication) turned 6 tests red, then green after restore.

## What the check found (and what we got wrong)
- Native Claude Code traces need environment variables set at process start; the same variables in the settings file sent nothing. A `claude -p` call that closed stdin at once made no spans (0 of 3); with a short stdin wait it did (3 of 3) (F19). Interactive sessions and subagents were tested later.
- Claude Code's own spans showed empty input and output and $0 cost. Phoenix shows model, text and images only when spans use OpenInference attribute names, so our writer fills them (F20).
- Phoenix answered 503 to 21% of posts under load. We added batches and back-off (F21).
- **Phoenix silently dropped spans whose ids it already held, even in a new project.** The second load sent 414,682 spans with HTTP 200 and stored none. Fix: an id salt (F35).
- **The sender's "sent" count was only an HTTP 200.** The only reliable completion check is a read-back that compares stored counts with the transcripts (F36).
- Phoenix keeps one session row per session id across projects (F40), and defaults every view to the last 7 days, so old projects looked empty (F41).
- Pasted images were saved but never attached to a span until we opened a real trace and looked (F42).
- A guessed task label was wrong for subagents; labels are now inherited only from an explicit "Task <ID>" line (F43).
- Thinking text is stored only when the setting is on at session start (F39). Only 5.2% of 107,000 thinking blocks held text before that (F10).

## What Phoenix was used to decide
Where the money goes (cache reads 65% of cost, F1), what fills a long context (F4), and whether compaction loses facts we can recover with a search over the pre-compaction text (F7, `harness-study log recall`). It was **not** used to score the experiment. Scoring used blind scorers and an evidence pack per task (see [experiment results](experiment/results.md)).

## Status
Ongoing. Open: automatic evals over traces (task success, wasted dispatches) are not built; today they are counted by hand with a blind scorer.
