# Sample output on fake data

These transcripts are the small synthetic fixtures in `tests/fixtures`. They hold no real conversation. Long outputs are cut to their first lines.

```
$ harness-study log sessions --all --root tests/fixtures
{
  "sessions": [
    {
      "agent_calls": 0,
      "assistant_messages": 1,
      "branches": [],
      "compactions": 0,
      "first_ts": "",
      "last_ts": "",
      "session_id": "compaction_negative",
      "subagent_files": 0,
      "subagent_tokens_by_model": {},
      "tokens_by_model": {
        "m1": {
          "cache_creation_input_tokens": 0,
          "cache_read_input_tokens": 0,
          "input_tokens": 0,
          "output_tokens": 0
        }
      },
      "workflow_files": 0
    },
    {
      "agent_calls": 0,
      "assistant_messages": 0,
      "branches": [],
      "compactions": 1,
      "first_ts": "",
      "last_ts": "",
      "session_id": "compaction_positive",

$ harness-study log compactions --root tests/fixtures
{
  "dedupe_rule": "boundary opens event; next summary joins it; lone summary is its own event; same events as by-day",
  "files_read": {
    "main": 3,
    "of_which_workflow": 0,
    "subagent": 0
  },
  "real": {
    "by_side": {
      "main": 1,
      "subagents": 0
    },
    "deduplicated_events": 1,
    "per_session": {
      "compaction_positive": 1
    }
  },
  "window_days": null
}

$ harness-study log cost --all --root tests/fixtures
{
  "files_read": {
    "main": 3,
    "of_which_workflow": 0,
    "subagent": 0
  },
  "per_session": {
    "compaction_negative": {
      "cache_read_share": {
        "ALL": 0.0,
        "main": 0.0
      },
      "tokens": {
        "main": {
          "m1": {
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
            "input_tokens": 0,
            "output_tokens": 0
          }
        }
      }
    },
    "compaction_positive": {
      "cache_read_share": {
        "ALL": 0.0
      },
      "tokens": {}
    },
    "session_tokens": {

$ harness-study sample-size 20
n per arm = 20; two-sided Fisher exact, alpha 0.05, power target 0.80
baseline rate -> smallest absolute drop with 80% power (rate in arm ON)
  0.10: not reachable
  0.20: not reachable
  0.30: not reachable
  0.40: 0.368  (to 0.032)
  0.50: 0.418  (to 0.082)
one-sided 95% upper bound on the rate after 0 events in 20: 0.139
stop rule at 10 per arm (a gap of 2 or more wasted dispatches either way)
  true rates OFF 0.20 ON 0.20: fires 0.39
  true rates OFF 0.10 ON 0.10: fires 0.24
  true rates OFF 0.30 ON 0.30: fires 0.46
  true rates OFF 0.30 ON 0.10: fires 0.63
  true rates OFF 0.40 ON 0.20: fires 0.64
  true rates OFF 0.20 ON 0.05: fires 0.50

```
