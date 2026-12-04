"""Console entry point: `harness-study <command> [options]`.

Each command is one of the study's tools. Options after the command go to that tool unchanged,
so `harness-study log cost --days 30` runs the same code as the module's own `main`.
"""
from __future__ import annotations

import sys
from importlib import import_module

COMMANDS: dict[str, tuple[str, str]] = {
    "log": ("harness_study.log", "counts from Claude Code transcripts: sessions, compactions, cost, tasks, context, recall"),
    "phoenix": ("harness_study.phoenix_backfill", "send transcripts to a local Arize Phoenix as traces, and check by read-back"),
    "sample-size": ("harness_study.sample_size", "power and stop-rule table for a small two-arm pilot"),
    "label": ("harness_study.labeling", "label owner messages with a local Ollama model (second reader)"),
    "agreement": ("harness_study.agreement", "agreement and kappa between label files"),
}


def _help() -> str:
    width = max(len(name) for name in COMMANDS)
    lines = ["usage: harness-study <command> [options]", "", "Tools for the agent-harness study. Run `harness-study <command> --help` for a command's options.", "", "commands:"]
    lines += [f"  {name.ljust(width)}  {text}" for name, (_, text) in COMMANDS.items()]
    lines += ["", "Transcripts are read from --root (default: $HARNESS_STUDY_ROOT, else ~/.claude/projects).",
              "Point --root at ONE project folder, the one that holds the session *.jsonl files."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] in ("-h", "--help", "help"):
        print(_help())
        return 0
    name, rest = args[0], args[1:]
    if name not in COMMANDS:
        print(f"harness-study: unknown command {name!r}\n\n{_help()}", file=sys.stderr)
        return 2
    module = import_module(COMMANDS[name][0])
    result = module.main(rest)
    return 0 if result is None else int(result)


if __name__ == "__main__":
    raise SystemExit(main())
