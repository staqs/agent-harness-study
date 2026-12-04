"""Per-session counts from Claude Code transcripts. Counts only, never text.

Facts verified against real transcripts on 2026-11-13 (see docs/findings/).
- Assistant lines repeat per streamed block: same message.id, identical usage.
  Tokens and tool calls are deduplicated by message.id / tool_use id.
- A compaction writes TWO lines: a system line (subtype compact_boundary) and a
  user line (isCompactSummary). They alternate strictly, so one event = one pair.
- Subagent runs live in <session-id>/subagents/agent-*.jsonl, isSidechain true. Workflow subagents live one level
  deeper: <session-id>/subagents/workflows/wf_<id>/agent-*.jsonl (verified 2026-11-14: 154 files; none are named
  "workflow*"). wf_*/journal.jsonl files are not agent runs and are not read.
"""
from __future__ import annotations

import argparse
import hashlib
import secrets
import json
import os
import random
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

# Requires a dash or dot suffix with digits: T2-2.815, T1-14.33. Bare T0/T2 never match.
TASK_RE = re.compile(r"(?<![A-Za-z0-9])T\d+(?:-\d+(?:\.\d+)*|\.\d+(?:\.\d+)*)")
TOKEN_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
# USD per million tokens: (input, output, cache read, cache write 5m). The 1h write rate is input * CACHE_1H_MULT.
# Source: the claude-api skill (shared/prompt-caching.md: "Cache writes cost 1.25x for 5-minute TTL, 2x for 1-hour TTL";
# shared/models.md and the model sections for input, output and cache-read rates), read 2026-11-14.
# Transcripts split writes in usage.cache_creation (ephemeral_5m_input_tokens, ephemeral_1h_input_tokens). When only the
# flat cache_creation_input_tokens exists it is priced as 5m (lower bound) and counted as "unsplit".
# Longest model id prefix wins. claude-haiku-5-5 is tiered by prompt size; the up-to-100k tier is used (lower bound).
# claude-opus-4 prefix = 4.5 to 4.8 at $5/$25 (cache read 0.50, write 6.25: matches the skill). The retired opus-4-0 / 4-1 ($15/$75)
# never appear in transcripts and have no row. claude-fable-5-2 is not in the skill: its row is kept from the 2026-11-13 pricing-page read, not re-verified.
CACHE_1H_MULT = 2.0
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-fable-5-2": (8.0, 40.0, 0.20, 10.0),
    "claude-fable-5-1": (10.0, 50.0, 0.25, 12.5),
    "claude-fable-5": (10.0, 50.0, 1.0, 12.5),
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-opus-5": (5.0, 25.0, 0.50, 6.25),
    "claude-opus-4": (5.0, 25.0, 0.50, 6.25),
    "claude-sonnet-5-5": (2.0, 10.0, 0.20, 2.5),   # cache read $0.20 per the skill (was 0.10, wrong)
    "claude-sonnet-5": (2.0, 10.0, 0.20, 2.5),
    "claude-sonnet-4": (3.0, 15.0, 0.30, 3.75),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
    "claude-haiku-4-5": (1.0, 5.0, 0.10, 1.25),
}
# One Claude Code project folder (the folder that holds the session *.jsonl files).
# Set HARNESS_STUDY_ROOT or pass --root. The default is the parent of all project folders.
DEFAULT_ROOT = Path(os.environ.get("HARNESS_STUDY_ROOT", str(Path.home() / ".claude/projects")))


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
    workflow_files: int = 0   # part of subagent_files: those under subagents/workflows/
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
    for sp in subagent_paths(path):
        s.subagent_files += 1
        if is_workflow_file(sp):
            s.workflow_files += 1
        t, _, _ = add_tokens(list(read_lines(sp)))
        merge(s.subagent_tokens, t)
    return s


def family(model: str) -> str:
    for f in ("opus", "sonnet", "haiku"):
        if f in model:
            return f
    return "other"


def role_name(is_sub: bool, model: str) -> str:
    return f"sub_{family(model)}" if is_sub else "main"


def blank() -> dict[str, int]:
    return {k: 0 for k in TOKEN_KEYS}


@dataclass
class Msg:
    model: str
    ts: str
    usage: dict[str, int]
    agent_ids: set[str]
    write_1h: int = 0       # cache-write tokens in the 1h bucket (part of cache_creation_input_tokens)
    unsplit: bool = False   # cache writes present but no 5m/1h split in the record


def messages_of(rows: list[dict[str, object]]) -> dict[str, Msg]:
    """One Msg per message.id (first timestamp kept; usage from the last line)."""
    out: dict[str, Msg] = {}
    for r in rows:
        if r.get("type") != "assistant":
            continue
        m = as_dict(r.get("message"))
        mid = as_str(m.get("id")) or as_str(r.get("uuid"))
        u = as_dict(m.get("usage"))
        ids = {as_str(as_dict(b).get("id")) for b in as_list(m.get("content"))
               if as_dict(b).get("type") == "tool_use" and as_dict(b).get("name") == "Agent"}
        prev = out.get(mid)
        w1h, unsplit = cache_split(u)
        out[mid] = Msg(as_str(m.get("model")) or "unknown", prev.ts if prev else as_str(r.get("timestamp")),
                       {k: as_int(u.get(k)) for k in TOKEN_KEYS}, ids | (prev.agent_ids if prev else set()), w1h, unsplit)
    return out


def cache_split(usage: dict[str, object]) -> tuple[int, bool]:
    """(1h-bucket tokens, unsplit). Unsplit = cache writes exist but usage.cache_creation has no 5m/1h figures."""
    total = as_int(usage.get("cache_creation_input_tokens"))
    cc = as_dict(usage.get("cache_creation"))
    if "ephemeral_1h_input_tokens" in cc or "ephemeral_5m_input_tokens" in cc:
        return min(as_int(cc.get("ephemeral_1h_input_tokens")), total), False
    return 0, total > 0


def compaction_stamps(rows: list[dict[str, object]]) -> list[str]:
    """Timestamp of each deduplicated compaction event (same rule as count_compactions)."""
    out: list[str] = []
    open_event = False
    for r in rows:
        if is_boundary(r):
            out.append(as_str(r.get("timestamp")))
            open_event = True
        elif is_summary(r):
            if open_event:
                open_event = False
            else:
                out.append(as_str(r.get("timestamp")))
    return out


def subagent_paths(path: Path) -> list[Path]:
    """Every subagent run file of one session: subagents/agent-*.jsonl and subagents/workflows/wf_*/agent-*.jsonl."""
    sub_dir = path.with_suffix("") / "subagents"
    return sorted(sub_dir.rglob("agent-*.jsonl")) if sub_dir.is_dir() else []


def is_workflow_file(p: Path) -> bool:
    return "workflows" in p.parts


def files_of(path: Path) -> list[tuple[bool, Path]]:
    return [(False, path)] + [(True, sp) for sp in subagent_paths(path)]


def files_read(root: Path, paths: list[Path] | None = None) -> dict[str, int]:
    """Count of transcript files the commands read: main, subagent (all) and the workflow ones among them."""
    ps = session_files(root) if paths is None else paths
    subs = [sp for p in ps for sp in subagent_paths(p)]
    return {"main": len(ps), "subagent": len(subs), "of_which_workflow": sum(1 for sp in subs if is_workflow_file(sp))}


Extras = dict[str, dict[str, dict[str, int]]]


def cost_session_ex(path: Path) -> tuple[dict[str, dict[str, dict[str, int]]], Extras]:
    """role -> model -> four token numbers, once per message.id; plus role -> model -> 1h write tokens and unsplit count."""
    out: dict[str, dict[str, dict[str, int]]] = {}
    ex: Extras = {}
    for is_sub, fp in files_of(path):
        for m in messages_of(list(read_lines(fp))).values():
            role = role_name(is_sub, m.model)
            slot = out.setdefault(role, {}).setdefault(m.model, blank())
            for k in TOKEN_KEYS:
                slot[k] += m.usage[k]
            e = ex.setdefault(role, {}).setdefault(m.model, {"cache_write_1h_tokens": 0, "unsplit_messages": 0})
            e["cache_write_1h_tokens"] += m.write_1h
            e["unsplit_messages"] += 1 if m.unsplit else 0
    return out, ex


def cost_session(path: Path) -> dict[str, dict[str, dict[str, int]]]:
    """role -> model -> four token numbers, once per message.id."""
    return cost_session_ex(path)[0]


def merge_extras(into: Extras, src: Extras) -> None:
    for role, models in src.items():
        for model, e in models.items():
            slot = into.setdefault(role, {}).setdefault(model, {"cache_write_1h_tokens": 0, "unsplit_messages": 0})
            for k, v in e.items():
                slot[k] += v


def price_of(model: str) -> tuple[float, float, float, float] | None:
    best = [k for k in PRICES if model.startswith(k)]
    return PRICES[max(best, key=len)] if best else None


def dollars(c: dict[str, dict[str, dict[str, int]]], extras: Extras | None = None) -> dict[str, object]:
    """role -> USD, plus ALL. Models with no price row are listed, never guessed.
    Cache writes: the 1h bucket at input * CACHE_1H_MULT, the rest at the 5m rate."""
    out: dict[str, float] = {}
    unpriced: set[str] = set()
    unsplit = 0
    for role, models in c.items():
        for model, t in models.items():
            pr = price_of(model)
            if pr is None:
                if sum(t.values()):
                    unpriced.add(model)
                continue
            e = (extras or {}).get(role, {}).get(model, {})
            w1h = min(e.get("cache_write_1h_tokens", 0), t["cache_creation_input_tokens"])
            unsplit += e.get("unsplit_messages", 0)
            usd = (t["input_tokens"] * pr[0] + t["output_tokens"] * pr[1]
                   + t["cache_read_input_tokens"] * pr[2]
                   + (t["cache_creation_input_tokens"] - w1h) * pr[3] + w1h * pr[0] * CACHE_1H_MULT) / 1_000_000
            out[role] = out.get(role, 0.0) + usd
    out["ALL"] = sum(out.values())
    return {"usd_by_role": {k: round(v, 2) for k, v in sorted(out.items())},
            "unpriced_models": sorted(unpriced),
            "unsplit_cache_write_messages": unsplit,
            "note": "cache writes priced per bucket (1h at 2x input, 5m at 1.25x); unsplit messages priced as 5m (lower bound); "
                    "haiku-5-5 at the up-to-100k tier"}


def cache_read_shares(c: dict[str, dict[str, dict[str, int]]]) -> dict[str, float]:
    """cache_read / (input + output + cache_read + cache_creation), per role and ALL."""
    sums: dict[str, dict[str, int]] = {"ALL": blank()}
    for role, models in c.items():
        slot = sums.setdefault(role, blank())
        for t in models.values():
            for k in TOKEN_KEYS:
                slot[k] += t[k]
                sums["ALL"][k] += t[k]
    return {r: (t["cache_read_input_tokens"] / sum(t.values()) if sum(t.values()) else 0.0)
            for r, t in sums.items()}


def merge_cost(into: dict[str, dict[str, dict[str, int]]], src: dict[str, dict[str, dict[str, int]]]) -> None:
    for role, models in src.items():
        merge(into.setdefault(role, {}), models)


def window_keys(days: int, today: str | None = None) -> list[str]:
    """UTC dates of the window, oldest first. Shared by by_day and compaction_totals so both use one window."""
    end = datetime.strptime(today, "%Y-%m-%d") if today else datetime.now(timezone.utc).replace(tzinfo=None)
    return [(end - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days - 1, -1, -1)]


def compaction_events(root: Path) -> list[tuple[str, str, str]]:
    """The one compaction dedupe for the whole tool: (side, session id, UTC timestamp) per event, over the same
    file set the token commands read (main files plus every subagent file). by_day and compactions both use it."""
    out: list[tuple[str, str, str]] = []
    for p in session_files(root):
        for is_sub, fp in files_of(p):
            for ts in compaction_stamps(list(read_lines(fp))):
                out.append(("subagents" if is_sub else "main", p.stem, ts))
    return out


def compaction_totals(root: Path, days: int | None, today: str | None = None) -> dict[str, object]:
    """Events in the window (days=None: all time). Same events and same window rule as by_day."""
    keys = set(window_keys(days, today)) if days is not None else None
    ev = [e for e in compaction_events(root) if keys is None or e[2][:10] in keys]
    per: dict[str, int] = {}
    for _, sid, _ in ev:
        per[sid] = per.get(sid, 0) + 1
    return {"deduplicated_events": len(ev),
            "by_side": {side: sum(1 for e in ev if e[0] == side) for side in ("main", "subagents")},
            "per_session": dict(sorted(per.items()))}


def by_day(root: Path, days: int, today: str | None = None) -> dict[str, dict[str, dict[str, int]]]:
    """Per UTC day: main and subagents -> messages, agent_calls, compactions, four token numbers."""
    keys = window_keys(days, today)
    out = {k: {side: {"messages": 0, "agent_calls": 0, "compactions": 0, **blank()}
               for side in ("main", "subagents")} for k in keys}
    for p in session_files(root):
        for is_sub, fp in files_of(p):
            side = "subagents" if is_sub else "main"
            rows = list(read_lines(fp))
            for m in messages_of(rows).values():
                slot = out.get(m.ts[:10], {}).get(side)
                if slot is None:
                    continue
                slot["messages"] += 1
                slot["agent_calls"] += len(m.agent_ids)
                for k in TOKEN_KEYS:
                    slot[k] += m.usage[k]
    for side, _, ts in compaction_events(root):
        slot = out.get(ts[:10], {}).get(side)
        if slot is not None:
            slot["compactions"] += 1
    return out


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
        "subagent_tokens_by_model": s.subagent_tokens, "workflow_files": s.workflow_files, "agent_calls": s.agent_calls,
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


def earlier_mentions(root: Path, task: str, before: str) -> tuple[int, str]:
    """(records, first timestamp) of transcript records before `before` that name `task` exactly (typed user text and
    assistant text). Records holding a flip command are skipped: they are this flip's own invocation."""
    n = 0
    first = ""
    for p in session_files(root):
        for r in read_lines(p):
            ts = as_str(r.get("timestamp"))
            if not ts or ts >= before:
                continue
            texts = user_texts(r)
            if r.get("type") == "assistant":
                texts = [as_str(as_dict(b).get("text")) for b in as_list(as_dict(r.get("message")).get("content"))
                         if as_dict(b).get("type") == "text"]
            if any(task in TASK_RE.findall(t) and "harness_log.py flip" not in t for t in texts):
                n += 1
                first = min(first, ts) if first else ts
    return n, first


BRANCH_MARKERS = ("git worktree add", "git checkout -b", "git switch -c", "wt.sh", "just worktree-up")
HEREDOC_RE = re.compile(r"(?<!<)<<-?\s*(['\"]?)(\w+)\1")
QUOTED_RE = re.compile(r"\"[^\"]*\"|'[^']*'")


def logical_lines(cmd: str) -> list[str]:
    """Shell command lines outside heredoc bodies; backslash continuations joined. The heredoc start line is kept."""
    out: list[str] = []
    ends: list[str] = []
    for line in cmd.replace("\\\n", " ").split("\n"):
        if ends:
            if line.strip() == ends[0]:
                ends.pop(0)
            continue
        out.append(line)
        ends = [m.group(2) for m in HEREDOC_RE.finditer(line)]
    return out


def id_forms_re(task: str) -> re.Pattern[str]:
    """The id as written, with dots as dashes, or with dots and dashes removed (lowercase), not followed by more id digits.
    The short flat form (phase plus item number: t2581 for T2-2.581) is looser, so it must be followed by a branch word."""
    t = task.lower()
    forms = {t, t.replace(".", "-"), t.replace(".", "").replace("-", "")}
    alt = "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))
    parts = re.split(r"[-.]", t)
    short = re.escape(parts[0] + parts[-1])
    return re.compile(rf"(?<![a-z0-9])(?:(?:{alt})(?!\d)(?!\.\d)(?!-\d)|{short}(?=[a-z]))")


def bash_kind(cmd: str, task: str) -> str:
    """Kind of work-start evidence in one Bash command, or "". The command word must sit outside quotes, on the same
    line as the id, and outside any heredoc body."""
    idre = id_forms_re(task)
    for line in logical_lines(cmd):
        if "harness_log.py flip" in line or not idre.search(line.lower()):
            continue
        bare = QUOTED_RE.sub("", line)
        if any(m in bare for m in BRANCH_MARKERS):
            return "worktree or branch"
        if "gh pr create" in bare:
            return "pr create"
    return ""


def agent_is_builder_brief(inp: dict[str, object], task: str) -> bool:
    """A builder brief: model sonnet or builder, AND the anchor `Task <ID>` in the prompt."""
    if as_str(inp.get("model")) != "sonnet" and as_str(inp.get("subagent_type")) != "builder":
        return False
    return re.search(rf"Task {re.escape(task)}(?![\d])(?!\.\d)", as_str(inp.get("prompt"))) is not None


def evidence_kind(name: str, inp: dict[str, object], task: str) -> str:
    """Kind of work-start evidence one tool call is for `task`, or "" if it is none."""
    if name == "Agent":
        return "builder dispatch" if agent_is_builder_brief(inp, task) else ""
    if name == "Bash":
        return bash_kind(as_str(inp.get("command")), task)
    return ""


def work_started_evidence(root: Path, task: str, before: str) -> list[tuple[str, str]]:
    """(kind, timestamp) of tool calls before `before` that show work on `task` started: a builder brief (`Task <ID>`),
    a worktree or branch creation, or a `gh pr create`, each naming the id (or its flat branch form) on a real command line. Main, subagent and workflow files; one entry per
    tool_use id. Kinds and times only, never record text."""
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for p in session_files(root):
        for _, fp in files_of(p):
            for r in read_lines(fp):
                ts = as_str(r.get("timestamp"))
                if r.get("type") != "assistant" or not ts or ts >= before:
                    continue
                for b in as_list(as_dict(r.get("message")).get("content")):
                    bd = as_dict(b)
                    if bd.get("type") != "tool_use":
                        continue
                    tid = as_str(bd.get("id"))
                    if tid in seen:
                        continue
                    inp = as_dict(bd.get("input"))
                    kind = evidence_kind(as_str(bd.get("name")), inp, task)
                    if kind:
                        if tid:
                            seen.add(tid)
                        out.append((kind, ts))
    return sorted(out, key=lambda e: e[1])


def flip(task: str, risk: str, arms_path: Path, rng: random.Random, now: str,
         root: Path | None = None, allow_earlier: str | None = None,
         strict_mentions: bool = False) -> dict[str, object]:
    """Record one coin flip per task BEFORE the task starts. HIGH risk never flips. One flip per task.
    With `root`, a task id with earlier evidence that work started (builder dispatch, worktree or branch creation, pr create)
    is refused unless allow_earlier gives a reason. strict_mentions counts any earlier mention instead (the old rule)."""
    risk = risk.upper()
    if risk not in ("LOW", "MEDIUM", "HIGH"):
        raise SystemExit(f"risk must be LOW, MEDIUM or HIGH, got {risk}")
    if risk == "HIGH":
        raise SystemExit("HIGH tasks get the full process; they are never randomized")
    done = arms_path.read_text(encoding="utf-8").splitlines() if arms_path.exists() else []
    if any(json.loads(line).get("task_id") == task for line in done if line.strip()):
        raise SystemExit(f"{task} already flipped; one flip per task")
    earlier = 0
    if root is not None:
        if strict_mentions:
            earlier, first = earlier_mentions(root, task, now)
            if earlier and not allow_earlier:
                raise SystemExit(f"{task} is named in {earlier} transcript record(s) before this flip (first at {first}); "
                                 f"the flip would not be a clean pre-registration. Rerun with --allow-earlier \"<reason>\" "
                                 f"to record it anyway.")
        else:
            found = work_started_evidence(root, task, now)
            earlier = len(found)
            if earlier and not allow_earlier:
                raise SystemExit(f"{task} has {earlier} record(s) showing work started before this flip (first: {found[0][0]} "
                                 f"at {found[0][1]}); the flip would not be a clean pre-registration. Rerun with "
                                 f"--allow-earlier \"<reason>\" to record it anyway.")
    rec: dict[str, object] = {"task_id": task, "risk_class": risk, "arm": rng.choice(["optional_steps_on", "optional_steps_off"]),
                              "flipped_at": now}
    if earlier and allow_earlier:
        rec["earlier_mentions"] = earlier
        rec["allow_earlier_reason"] = allow_earlier
    with arms_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")
    return rec


ARM_NAMES = ("optional_steps_on", "optional_steps_off")


def arms_records(arms_path: Path) -> list[dict[str, object]]:
    lines = arms_path.read_text(encoding="utf-8").splitlines() if arms_path.exists() else []
    out: list[dict[str, object]] = []
    for line in lines:
        if line.strip():
            d = as_dict(json.loads(line))
            if d:
                out.append(d)
    return out


def day_arm(seed: str, day: str) -> str:
    """Fixed seeded rule: first byte of sha256("<seed>:<ISO date>") is even -> on, odd -> off."""
    return ARM_NAMES[hashlib.sha256(f"{seed}:{day}".encode("utf-8")).digest()[0] % 2]


def assign_day(arms_path: Path, day: str, now: str, commit: bool, init_seed: bool = False) -> dict[str, object]:
    """Coordinator-side optional steps are assigned PER DAY (pre-registration.md). The seed lives in a header record
    {"record": "day_seed", "seed": ...} in arms.jsonl. Dry run by default; only commit=True appends, and never twice for a day.
    A missing seed is created only with init_seed and commit (never in a dry run)."""
    datetime.strptime(day, "%Y-%m-%d")
    recs = arms_records(arms_path)
    seeds = [as_str(r.get("seed")) for r in recs if r.get("record") == "day_seed" and as_str(r.get("seed"))]
    appended: list[dict[str, object]] = []
    if not seeds:
        if not (init_seed and commit):
            raise SystemExit("no day_seed record in arms.jsonl; run assign-day --init-seed --commit once to create it")
        appended.append({"record": "day_seed", "seed": secrets.token_hex(16), "created_at": now})
        seeds = [as_str(appended[0]["seed"])]
    done = [r for r in recs if r.get("record") == "day_arm" and r.get("day") == day]
    rec: dict[str, object] = {"record": "day_arm", "day": day, "arm": day_arm(seeds[0], day), "assigned_at": now}
    if done:
        return {**done[0], "committed": False, "already_assigned": True}
    if commit:
        appended.append(rec)
        with arms_path.open("a", encoding="utf-8") as fh:
            for r in appended:
                fh.write(json.dumps(r, sort_keys=True) + "\n")
    return {**rec, "committed": commit, "already_assigned": False}


def context_breakdown(path: Path) -> dict[str, object]:
    """What fills one session file: characters by kind, plus the biggest tool results by tool name.

    Characters, NOT tokens (an image is base64 text but costs far fewer tokens than its characters).
    Assistant blocks are counted once per (message.id, block). Tool results once per tool_use_id.
    Counts only; never returns text.
    """
    kinds: dict[str, list[int]] = {}
    seen: set[str] = set()
    tool_names: dict[str, str] = {}
    per_tool: dict[str, list[int]] = {}

    def add(kind: str, n: int) -> None:
        slot = kinds.setdefault(kind, [0, 0])
        slot[0] += n
        slot[1] += 1

    for r in read_lines(path):
        t = as_str(r.get("type"))
        m = as_dict(r.get("message"))
        content = m.get("content")
        if t == "attachment":
            att = as_dict(r.get("attachment"))
            blob = json.dumps(att)
            ev = as_str(att.get("hookEvent"))
            add(f"attachment:{as_str(att.get('type')) or 'unknown'}" + (f":{ev}" if ev else ""), len(blob))
        elif t == "assistant":
            for b in as_list(content):
                bd = as_dict(b)
                bt = as_str(bd.get("type"))
                key = f"{as_str(m.get('id'))}|{bt}|{as_str(bd.get('id')) or as_str(bd.get('signature'))[:8]}"
                if key in seen:
                    continue
                seen.add(key)
                if bt == "text":
                    add("assistant_text", len(as_str(bd.get("text"))))
                elif bt == "thinking":
                    add("assistant_thinking", len(as_str(bd.get("thinking"))))
                elif bt == "tool_use":
                    tool_names[as_str(bd.get("id"))] = as_str(bd.get("name"))
                    add("assistant_tool_calls", len(json.dumps(bd.get("input"))))
        elif t == "user":
            if isinstance(content, str):
                add("user_text", len(content))
                continue
            for b in as_list(content):
                bd = as_dict(b)
                bt = as_str(bd.get("type"))
                if bt == "text":
                    txt = as_str(bd.get("text"))
                    add("user_text_system_reminder" if "<system-reminder>" in txt else "user_text", len(txt))
                elif bt == "image":
                    add("user_image_base64", len(as_str(as_dict(bd.get("source")).get("data"))))
                elif bt == "tool_result":
                    tid = as_str(bd.get("tool_use_id"))
                    if f"tr|{tid}" in seen:
                        continue
                    seen.add(f"tr|{tid}")
                    chars = 0
                    img = 0
                    rc = bd.get("content")
                    if isinstance(rc, list):
                        for x in rc:
                            xd = as_dict(x)
                            if as_str(xd.get("type")) == "image":
                                img += len(as_str(as_dict(xd.get("source")).get("data")))
                            else:
                                chars += len(as_str(xd.get("text")))
                    else:
                        chars = len(as_str(rc))
                    add("tool_result_text", chars)
                    if img:
                        add("tool_result_image_base64", img)
                    pt = per_tool.setdefault(tool_names.get(tid, "unknown"), [0, 0, 0])
                    pt[0] += chars + img
                    pt[1] += 1
                    pt[2] = max(pt[2], chars + img)
    total = sum(v[0] for v in kinds.values())
    top = sorted(per_tool.items(), key=lambda kv: kv[1][0], reverse=True)[:10]
    return {
        "total_chars": total,
        "by_kind": {k: {"chars": v[0], "blocks": v[1], "share": round(v[0] / total, 4) if total else 0.0}
                    for k, v in sorted(kinds.items(), key=lambda kv: kv[1][0], reverse=True)},
        "top_tools_by_result_chars": [{"tool": k, "chars": v[0], "calls": v[1], "largest_single": v[2]} for k, v in top],
        "note": "characters, not tokens; images are base64 and overstate token cost",
    }


def recall(path: Path, query: str, limit: int = 5, width: int = 90) -> list[dict[str, object]]:
    """Find `query` (case-insensitive) in the text of one session, newest first, with a short snippet.

    Purpose: compaction keeps a summary only; the transcript keeps everything. This lets a later turn
    re-read a detail instead of trusting a summary. `phase` says if the hit is before or after the
    last compaction boundary in the file. Searches user text, assistant text, tool inputs, tool results.
    """
    q = query.lower()
    hits: list[dict[str, object]] = []
    boundaries = 0
    for r in read_lines(path):
        if is_boundary(r):
            boundaries += 1
            continue
        t = as_str(r.get("type"))
        content = as_dict(r.get("message")).get("content")
        texts: list[tuple[str, str]] = []
        if isinstance(content, str):
            texts.append((t, content))
        for b in as_list(content):
            bd = as_dict(b)
            bt = as_str(bd.get("type"))
            if bt == "text":
                texts.append((t, as_str(bd.get("text"))))
            elif bt == "tool_use":
                texts.append(("tool_call:" + as_str(bd.get("name")), json.dumps(bd.get("input"))))
            elif bt == "tool_result":
                rc = bd.get("content")
                if isinstance(rc, list):
                    texts.append(("tool_result", " ".join(as_str(as_dict(x).get("text")) for x in rc)))
                else:
                    texts.append(("tool_result", as_str(rc)))
        for kind, text in texts:
            if "harness_log.py recall" in text:
                continue  # never match our own invocations (the query text sits in them)
            i = text.lower().find(q)
            if i >= 0:
                snip = text[max(0, i - width): i + len(query) + width].replace("\n", " ")
                hits.append({"time": as_str(r.get("timestamp")), "kind": kind, "compactions_before_this": boundaries,
                             "snippet": snip})
    last = boundaries
    for h in hits:
        h["phase"] = "after last compaction" if h["compactions_before_this"] == last else "before a compaction"
    return hits[-limit:][::-1]


KIND_RE = re.compile(r"(?m)^\s*Kind:\s*(\S+)")
PLAN_1 = re.compile(r"(?m)^\s*1\.")
PLAN_2 = re.compile(r"(?m)^\s*2\.")


@dataclass
class RunReason:
    kind: str                 # brief's "Kind:" line, else "unknown"
    day: str                  # UTC date of the first record
    has_tool_call: bool
    text_before_tool: bool    # an assistant text block came before the first tool call
    numbered_plan: bool       # that first text block has lines starting "1." and "2."
    output_tokens_before_tool: int


def reasoning_of_run(rows: list[dict[str, object]]) -> RunReason | None:
    """One subagent run: did the first assistant text block before the first tool call hold a numbered plan?
    Counts only; the text is matched in memory and never returned. None if the run has no user brief."""
    brief = next((t for r in rows for t in user_texts(r)), None)
    if brief is None:
        return None
    km = KIND_RE.search(brief)
    stamps = [as_str(r.get("timestamp")) for r in rows if r.get("timestamp")]
    first_text: str | None = None
    tool_mid = ""
    order: list[str] = []
    for r in rows:
        if r.get("type") != "assistant":
            continue
        m = as_dict(r.get("message"))
        mid = as_str(m.get("id")) or as_str(r.get("uuid"))
        if mid not in order:
            order.append(mid)
        for b in as_list(m.get("content")):
            bd = as_dict(b)
            if bd.get("type") == "text" and first_text is None and as_str(bd.get("text")).strip():
                first_text = as_str(bd.get("text"))
            elif bd.get("type") == "tool_use":
                tool_mid = mid
                break
        if tool_mid:
            break
    msgs = messages_of(rows)
    before = order[: order.index(tool_mid) + 1] if tool_mid else order
    tokens = sum(msgs[mid].usage["output_tokens"] for mid in before if mid in msgs)
    plan = first_text is not None and bool(PLAN_1.search(first_text)) and bool(PLAN_2.search(first_text))
    return RunReason(km.group(1) if km else "unknown", min(stamps)[:10] if stamps else "", bool(tool_mid),
                     first_text is not None, plan, tokens)


def median_int(xs: list[int]) -> float:
    ys = sorted(xs)
    n = len(ys)
    return 0.0 if n == 0 else float(ys[n // 2]) if n % 2 else (ys[n // 2 - 1] + ys[n // 2]) / 2


def meta_agent_type(fp: Path) -> str:
    mp = fp.with_name(fp.stem + ".meta.json")
    if not mp.exists():
        return "unknown"
    try:
        return as_str(as_dict(json.loads(mp.read_text(encoding="utf-8"))).get("agentType")) or "unknown"
    except json.JSONDecodeError:
        return "unknown"


def reasoning_check(root: Path, days: int | None, today: str | None = None,
                    agent_type: str | None = None) -> dict[str, object]:
    """Counts per brief Kind and per day over subagent runs."""
    keys = set(window_keys(days, today)) if days is not None else None
    runs: list[RunReason] = []
    for p in session_files(root):
        for sp in subagent_paths(p):
            if agent_type and meta_agent_type(sp) != agent_type:
                continue
            r = reasoning_of_run(list(read_lines(sp)))
            if r is not None and (keys is None or r.day in keys):
                runs.append(r)

    def summarize(rs: list[RunReason]) -> dict[str, object]:
        with_tool = [x for x in rs if x.has_tool_call]
        return {"runs": len(rs), "with_tool_call": len(with_tool),
                "text_before_first_tool": sum(1 for x in with_tool if x.text_before_tool),
                "numbered_plan_before_first_tool": sum(1 for x in with_tool if x.numbered_plan),
                "median_output_tokens_before_first_tool": median_int([x.output_tokens_before_tool for x in with_tool])}

    kinds = sorted({x.kind for x in runs})
    dates = sorted({x.day for x in runs})
    return {"window_days": days, "agent_type": agent_type, "all": summarize(runs),
            "by_kind": {k: summarize([x for x in runs if x.kind == k]) for k in kinds},
            "by_day": {d: summarize([x for x in runs if x.day == d]) for d in dates},
            "note": "counts only; plan = first text block before the first tool call has lines starting 1. and 2."}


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
    ap = argparse.ArgumentParser(prog="harness-study log")
    ap.add_argument("command", choices=["sessions", "compactions", "tasks", "cost", "by-day", "flip", "context", "recall", "reasoning-check", "assign-day"])
    ap.add_argument("--query", help="recall: text to find")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--session", help="context: session id prefix")
    ap.add_argument("--agent-type", help="reasoning-check: only runs whose meta agentType matches")
    ap.add_argument("--date", help="assign-day: ISO date (default today, UTC)")
    ap.add_argument("--commit", action="store_true", help="assign-day: append the record (default is a dry run)")
    ap.add_argument("--init-seed", action="store_true", help="assign-day: create the seed record if missing (needs --commit)")
    ap.add_argument("--allow-earlier", help="flip: record the flip even if the task id was named earlier; give the reason")
    ap.add_argument("--strict-mentions", action="store_true", help="flip: count ANY earlier transcript mention, not only evidence that work started")
    ap.add_argument("--task")
    ap.add_argument("--risk")
    ap.add_argument("--arms", type=Path, default=Path(__file__).resolve().parent.parent / "log/arms.jsonl")
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--out")
    ap.add_argument("--days", type=int, default=None,
                    help="window in days: sessions/cost by last activity, by-day and compactions by event date (default 7; compactions: all time)")
    ap.add_argument("--all", action="store_true", help="sessions: ignore --days")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--fixtures", type=Path, default=Path(__file__).resolve().parent.parent / "tests/fixtures")
    a = ap.parse_args(argv)
    days7 = a.days if a.days is not None else 7   # window default for every command except compactions
    if a.command == "sessions":
        ss = select(a.root, None if a.all else days7)
        emit({"sessions": [session_json(s) for s in ss]}, a.out)
    elif a.command == "compactions":
        data: dict[str, object] = {}
        if a.self_test:
            data["self_test"] = self_test(a.fixtures)
        data["window_days"] = None if a.all else a.days
        data["files_read"] = files_read(a.root)
        data["real"] = compaction_totals(a.root, None if a.all else a.days)
        data["dedupe_rule"] = "boundary opens event; next summary joins it; lone summary is its own event; same events as by-day"
        emit(data, a.out)
    elif a.command == "cost":
        per_session: dict[str, object] = {}
        total: dict[str, dict[str, dict[str, int]]] = {}
        total_ex: Extras = {}
        sel = select(a.root, None if a.all else days7)
        for sess in sel:
            c, ex = cost_session_ex(a.root / sess.path)
            per_session[sess.session_id] = {"tokens": c, "cache_read_share": cache_read_shares(c)}
            merge_cost(total, c)
            merge_extras(total_ex, ex)
        emit({"window_days": None if a.all else days7, "files_read": files_read(a.root, [a.root / x.path for x in sel]),
              "per_session": per_session,
              "total_tokens": total, "total_cache_read_share": cache_read_shares(total),
              "total_dollars": dollars(total, total_ex)}, a.out)
    elif a.command == "context":
        if not a.session:
            raise SystemExit("context needs --session <id prefix>")
        hits = [p for p in session_files(a.root) if p.stem.startswith(a.session)]
        if len(hits) != 1:
            raise SystemExit(f"--session must match exactly one file, matched {len(hits)}")
        emit({"session": hits[0].stem, **context_breakdown(hits[0])}, a.out)
    elif a.command == "recall":
        if not a.session or not a.query:
            raise SystemExit("recall needs --session <id prefix> and --query <text>")
        hits_f = [p for p in session_files(a.root) if p.stem.startswith(a.session)]
        if len(hits_f) != 1:
            raise SystemExit(f"--session must match exactly one file, matched {len(hits_f)}")
        emit({"session": hits_f[0].stem, "query": a.query, "hits": recall(hits_f[0], a.query, a.limit)}, a.out)
    elif a.command == "flip":
        if not a.task or not a.risk:
            raise SystemExit("flip needs --task and --risk")
        emit(flip(a.task, a.risk, a.arms, random.Random(), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                  a.root, a.allow_earlier, a.strict_mentions), None)
    elif a.command == "assign-day":
        now_utc = datetime.now(timezone.utc)
        emit(assign_day(a.arms, a.date or now_utc.strftime("%Y-%m-%d"), now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        a.commit, a.init_seed), None)
    elif a.command == "reasoning-check":
        emit(reasoning_check(a.root, None if a.all else days7, None, a.agent_type), a.out)
    elif a.command == "by-day":
        emit({"files_read": files_read(a.root), "days": by_day(a.root, days7)}, a.out)
    else:
        tm = map_tasks(a.root)
        emit({"distinct_task_ids": len(tm),
              "regex_hits": sum(sum(v.values()) for v in tm.values()),
              "sample_ids": sorted(tm)[:3],
              "tasks": {k: {"sessions": len(v), "mentions": sum(v.values())} for k, v in sorted(tm.items())}}, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
