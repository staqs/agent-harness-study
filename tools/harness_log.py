"""Per-session counts from Claude Code transcripts. Counts only, never text.

Facts verified against real transcripts on 2026-11-13 (see reports/).
- Assistant lines repeat per streamed block: same message.id, identical usage.
  Tokens and tool calls are deduplicated by message.id / tool_use id.
- A compaction writes TWO lines: a system line (subtype compact_boundary) and a
  user line (isCompactSummary). They alternate strictly, so one event = one pair.
- Subagent runs live in <session-id>/subagents/agent-*.jsonl, isSidechain true.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

TASK_RE = re.compile(r"P\d+(?:-\d+(?:\.\d+)*)?")
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
DEFAULT_ROOT = Path.home() / ".claude/projects/-YOUR-PROJECT-SLUG"


def as_dict(v: object) -> dict[str, object]:
    return {k: x for k, x in v.items() if isinstance(k, str)} if isinstance(v, dict) else {}


def as_list(v: object) -> list[object]:
    return list(v) if isinstance(v, list) else []


def as_str(v: object) -> str:
    return v if isinstance(v, str) else ""


def as_int(v: object) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def read_lines(path: Path) -> Iterator[dict[str, object]]:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                obj: object = json.loads(line)
            except json.JSONDecodeError:
                continue
            d = as_dict(obj)
            if d:
                yield d


def is_boundary(r: dict[str, object]) -> bool:
    return r.get("type") == "system" and r.get("subtype") == "compact_boundary"


def is_summary(r: dict[str, object]) -> bool:
    return r.get("isCompactSummary") is True


@dataclass
class Compactions:
    boundaries: int = 0
    summaries: int = 0
    events: int = 0


def count_compactions(rows: Iterator[dict[str, object]]) -> Compactions:
    """Dedupe rule: a boundary opens an event; the next summary with no other
    summary since joins it. A summary with no open boundary is its own event."""
    c = Compactions()
    open_event = False
    for r in rows:
        if is_boundary(r):
            c.boundaries += 1
            c.events += 1
            open_event = True
        elif is_summary(r):
            c.summaries += 1
            if open_event:
                open_event = False
            else:
                c.events += 1
    return c


def user_texts(r: dict[str, object]) -> list[str]:
    """Typed user text only (no tool results, no meta lines)."""
    if r.get("type") != "user" or r.get("isMeta") is True or is_summary(r):
        return []
    content = as_dict(r.get("message")).get("content")
    if isinstance(content, str):
        return [content]
    out: list[str] = []
    for b in as_list(content):
        bd = as_dict(b)
        if bd.get("type") == "text":
            out.append(as_str(bd.get("text")))
    return out


@dataclass
class Session:
    session_id: str
    path: str
    first_ts: str = ""
    last_ts: str = ""
    branches: set[str] = field(default_factory=set)
    assistant_messages: int = 0
    tokens: dict[str, dict[str, int]] = field(default_factory=dict)
    subagent_tokens: dict[str, dict[str, int]] = field(default_factory=dict)
    subagent_files: int = 0
    agent_calls: int = 0
    compactions: Compactions = field(default_factory=Compactions)


def add_tokens(rows: list[dict[str, object]]) -> tuple[dict[str, dict[str, int]], int, set[str]]:
    """Returns tokens by model (deduped by message.id), message count, Agent tool_use ids."""
    seen: dict[str, tuple[str, dict[str, object]]] = {}
    agent_ids: set[str] = set()
    for r in rows:
        if r.get("type") != "assistant":
            continue
        m = as_dict(r.get("message"))
        mid = as_str(m.get("id")) or as_str(r.get("uuid"))
        seen[mid] = (as_str(m.get("model")) or "unknown", as_dict(m.get("usage")))
        for b in as_list(m.get("content")):
            bd = as_dict(b)
            if bd.get("type") == "tool_use" and bd.get("name") == "Agent":
                agent_ids.add(as_str(bd.get("id")))
    by_model: dict[str, dict[str, int]] = {}
    for model, usage in seen.values():
        slot = by_model.setdefault(model, {k: 0 for k in TOKEN_KEYS})
        for k in TOKEN_KEYS:
            slot[k] += as_int(usage.get(k))
    return by_model, len(seen), agent_ids


def merge(into: dict[str, dict[str, int]], src: dict[str, dict[str, int]]) -> None:
    for model, t in src.items():
        slot = into.setdefault(model, {k: 0 for k in TOKEN_KEYS})
        for k in TOKEN_KEYS:
            slot[k] += t[k]


def scan_session(path: Path) -> Session:
    rows = list(read_lines(path))
    s = Session(session_id=path.stem, path=path.name)
    stamps = [as_str(r.get("timestamp")) for r in rows if r.get("timestamp")]
    if stamps:
        s.first_ts, s.last_ts = min(stamps), max(stamps)
    s.branches = {as_str(r.get("gitBranch")) for r in rows if r.get("gitBranch")}
    s.tokens, s.assistant_messages, agent_ids = add_tokens(rows)
    s.agent_calls = len(agent_ids)
    s.compactions = count_compactions(iter(rows))
    sub_dir = path.with_suffix("") / "subagents"
    if sub_dir.is_dir():
        for sp in sorted(sub_dir.glob("agent-*.jsonl")):
            s.subagent_files += 1
            t, _, _ = add_tokens(list(read_lines(sp)))
            merge(s.subagent_tokens, t)
    return s


def session_files(root: Path) -> list[Path]:
    return sorted(root.glob("*.jsonl"))


def select(root: Path, days: int | None) -> list[Session]:
    out = [scan_session(p) for p in session_files(root)]
    if days is not None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
        out = [s for s in out if s.last_ts >= cutoff]
    return out


def session_json(s: Session) -> dict[str, object]:
    return {
        "session_id": s.session_id, "first_ts": s.first_ts, "last_ts": s.last_ts,
        "branches": sorted(s.branches), "assistant_messages": s.assistant_messages,
        "tokens_by_model": s.tokens, "subagent_files": s.subagent_files,
        "subagent_tokens_by_model": s.subagent_tokens, "agent_calls": s.agent_calls,
        "compactions": s.compactions.events,
    }


def map_tasks(root: Path) -> dict[str, dict[str, int]]:
    """task id -> {session id -> user-message mention count}."""
    out: dict[str, dict[str, int]] = {}
    for p in session_files(root):
        for r in read_lines(p):
            for text in user_texts(r):
                for tid in TASK_RE.findall(text):
                    slot = out.setdefault(tid, {})
                    slot[p.stem] = slot.get(p.stem, 0) + 1
    return out


def emit(data: dict[str, object], out: str | None) -> None:
    text = json.dumps(data, indent=2, sort_keys=True)
    print(text)
    if out:
        Path(out).write_text(text + "\n", encoding="utf-8")


def self_test(fixtures: Path) -> dict[str, object]:
    pos = count_compactions(read_lines(fixtures / "compaction_positive.jsonl")).events
    neg = count_compactions(read_lines(fixtures / "compaction_negative.jsonl")).events
    if pos != 1 or neg != 0:
        raise SystemExit(f"self-test FAILED: positive={pos} (want 1) negative={neg} (want 0)")
    return {"positive_control": pos, "negative_control": neg}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="harness_log")
    ap.add_argument("command", choices=["sessions", "compactions", "tasks"])
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--out")
    ap.add_argument("--days", type=int, default=7, help="sessions: last-activity window")
    ap.add_argument("--all", action="store_true", help="sessions: ignore --days")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--fixtures", type=Path, default=Path(__file__).resolve().parent.parent / "tests/fixtures")
    a = ap.parse_args(argv)
    if a.command == "sessions":
        ss = select(a.root, None if a.all else a.days)
        emit({"sessions": [session_json(s) for s in ss]}, a.out)
    elif a.command == "compactions":
        data: dict[str, object] = {}
        if a.self_test:
            data["self_test"] = self_test(a.fixtures)
        per: dict[str, dict[str, int]] = {}
        tot = Compactions()
        for p in session_files(a.root):
            c = count_compactions(read_lines(p))
            per[p.stem] = {"boundaries": c.boundaries, "summaries": c.summaries, "events": c.events}
            tot.boundaries += c.boundaries
            tot.summaries += c.summaries
            tot.events += c.events
        data["real"] = {"boundary_markers": tot.boundaries, "summary_markers": tot.summaries,
                        "deduplicated_events": tot.events,
                        "dedupe_rule": "boundary opens event; next summary joins it; lone summary is its own event"}
        data["per_session"] = per
        emit(data, a.out)
    else:
        tm = map_tasks(a.root)
        emit({"distinct_task_ids": len(tm),
              "regex_hits": sum(sum(v.values()) for v in tm.values()),
              "sample_ids": sorted(tm)[:3],
              "tasks": {k: {"sessions": len(v), "mentions": sum(v.values())} for k, v in sorted(tm.items())}}, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
