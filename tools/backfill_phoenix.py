# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "opentelemetry-sdk==1.45.2",
#   "opentelemetry-exporter-otlp-proto-http==1.45.2",
# ]
# ///
"""Backfill Claude Code transcripts into local Phoenix as OpenInference spans, with text.

Reads the backup copy of the transcripts (read only). Local only. Counts only on stdout.

LIMIT (read this): a transcript stores only what is NEW at each step (the typed text, tool
results, attachments). It does NOT store the system prompt or the assembled request. So the
input of a model-call span is the new inputs since the previous assistant message, plus the
attribute context.prior_messages (how many model replies came before). Exact request bodies
exist only live, with OTEL_LOG_RAW_API_BODIES, as a log event; Phoenix stores traces only.

TASK IDS ARE A HEURISTIC, NOT A FACT: transcripts record no task per message. Per user turn,
task.ids = ids found by regex in the turn's typed text; if none, the last named id of an earlier
turn is carried; subagents inherit from the Agent call that started them. task.id.source says
which (named, carried, inherited, none). Share of turns per source is printed.

Masking of secrets is best effort (--no-mask turns it off). Treat the Phoenix data as secret.

Attribute names (OpenInference spec, https://arize-ai.github.io/openinference/spec/semantic_conventions.html):
openinference.span.kind, session.id, llm.input_messages.<i>.message.role/.content,
llm.output_messages.<i>.message.role/.content and ...tool_calls.<j>.tool_call.id/.function.name/
.function.arguments, llm.token_count.prompt/.completion/.total, llm.token_count.prompt_details.
cache_read/.cache_write, llm.model_name, llm.provider, llm.system, tool.name, tool.parameters,
input.value, input.mime_type, output.value, output.mime_type, agent.name.
Everything else (task.*, tool_use_id, parent.*, *_tokens, thinking.value ...) is our own.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, Sequence

DEFAULT_ROOT = Path.home() / "Documents/agent-logs/claude-transcripts"
DEFAULT_ENDPOINT = "http://127.0.0.1:6016/v1/traces"
DEFAULT_STATE = Path.home() / "Documents/agent-logs/backfill-state.json"
PROJECT = "claude-backfill"
# Same regex as TASK_RE in tools/harness_log.py (copied, not imported; the plan asks for this form).
TASK_RE = re.compile(r"(?<![A-Za-z0-9])P\d+(?:-\d+(?:\.\d+)*|\.\d+(?:\.\d+)*)")
MAX_MSGS = 40  # cap on flattened input messages and tool calls per span (OTel attribute limits)
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

AttrVal = str | int | float | bool

# ---------------------------------------------------------------- narrowing helpers


def as_dict(v: object) -> dict[str, object]:
    return {k: x for k, x in v.items() if isinstance(k, str)} if isinstance(v, dict) else {}


def as_list(v: object) -> list[object]:
    return list(v) if isinstance(v, list) else []


def as_str(v: object) -> str:
    return v if isinstance(v, str) else ""


def as_int(v: object) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def to_ns(ts: str) -> int:
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return 0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (dt - EPOCH) // timedelta(microseconds=1) * 1000


# ---------------------------------------------------------------- masking and truncation

MASKS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[A-Za-z0-9+/=\s]*(?:-----END [A-Z ]*PRIVATE KEY-----)?")),
    ("age_key", re.compile(r"AGE-SECRET-KEY-[A-Z0-9]+")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}(?:\.[A-Za-z0-9_\-]*)?")),
    ("bearer", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=\-]{20,}")),
    ("sk", re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}")),
    ("stripe", re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}")),
    ("cfat", re.compile(r"\bcfat_[A-Za-z0-9_\-]{8,}")),
    ("resend", re.compile(r"\bre_[A-Za-z0-9_]{16,}")),
    ("github", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}")),
]
ASSIGN = re.compile(r"\b([A-Z][A-Z0-9_]*(?:KEY|SECRET|TOKEN|PASSWORD|PASSWD)[A-Z0-9_]*)=(['\"]?)([^\s'\"]{6,})\2")


@dataclass
class Stats:
    masked: Counter[str] = field(default_factory=Counter)
    truncated: int = 0
    deduped: int = 0  # repeated assistant lines folded into their first line
    turns: int = 0
    msgs: int = 0


def mask_text(text: str, stats: Stats) -> str:
    for name, pat in MASKS:
        text, n = pat.subn(f"[masked:{name}]", text)
        if n:
            stats.masked[name] += n

    def repl(m: re.Match[str]) -> str:
        val = m.group(3)
        if val.startswith(("$", "<", "{", "[masked", "(")):
            return m.group(0)
        stats.masked["assign"] += 1
        return f"{m.group(1)}={m.group(2)}[masked:assign]{m.group(2)}"

    return ASSIGN.sub(repl, text)


@dataclass
class Cfg:
    max_chars: int = 8000
    mask: bool = True


@dataclass
class Txt:
    text: str
    chars: int  # length of the original (before masking and clipping)


def clip(cfg: Cfg, stats: Stats, text: str) -> Txt:
    orig = len(text)
    if cfg.mask and text:
        text = mask_text(text, stats)
    if len(text) > cfg.max_chars:
        stats.truncated += 1
        text = text[: cfg.max_chars] + f"…[+{len(text) - cfg.max_chars} chars]"
    return Txt(text, orig)


# ---------------------------------------------------------------- parsing


@dataclass
class Inp:
    role: str
    label: str
    txt: Txt


@dataclass
class ToolUse:
    id: str
    name: str
    args: Txt


@dataclass
class ToolRes:
    txt: Txt
    is_error: bool
    ts: int


@dataclass
class Msg:
    mid: str
    model: str
    start: int
    last_pos: int
    usage: dict[str, int]
    texts: list[Txt] = field(default_factory=list)
    thinking: list[Txt | None] = field(default_factory=list)
    tools: list[ToolUse] = field(default_factory=list)
    inputs: list[Inp] = field(default_factory=list)
    prior: int = 0
    end: int = 0


@dataclass
class Turn:
    start: int
    end: int
    txt: Txt
    ids: list[str]
    task_id: str = ""
    source: str = "none"
    msgs: list[Msg] = field(default_factory=list)


@dataclass
class Parsed:
    session_id: str
    branch: str = ""
    cwd: str = ""
    first: int = 0
    last: int = 0
    turns: list[Turn] = field(default_factory=list)
    results: dict[str, ToolRes] = field(default_factory=dict)


def read_rows(path: Path) -> Iterator[dict[str, object]]:
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                obj: object = json.loads(line)
            except json.JSONDecodeError:
                continue
            d = as_dict(obj)
            if d:
                yield d


def block_text(content: object) -> str:
    """A tool_result content is a string or a list of blocks."""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for b in as_list(content):
        bd = as_dict(b)
        t = as_str(bd.get("type"))
        parts.append(as_str(bd.get("text")) if t == "text" else f"[{t or 'block'}]")
    return "\n".join(parts)


def attachment_text(a: dict[str, object]) -> str:
    for k in ("content", "text", "prompt", "snippet", "context", "systemPrompt"):
        v = a.get(k)
        if isinstance(v, str) and v:
            return v
    return ""


def parse_session(path: Path, session_id: str, cfg: Cfg, stats: Stats) -> Parsed:
    p = Parsed(session_id=session_id)
    stamps: list[int] = []  # one per timestamped record; a message ends at the NEXT record
    msgs: dict[str, Msg] = {}
    pending: list[Inp] = []
    turn: Turn | None = None
    prior = 0
    for r in read_rows(path):
        ts = to_ns(as_str(r.get("timestamp")))
        if ts:
            stamps.append(ts)
            p.first = p.first or ts
            p.last = ts
            if turn:
                turn.end = ts
        pos = len(stamps) - 1
        p.branch = p.branch or as_str(r.get("gitBranch"))
        p.cwd = p.cwd or as_str(r.get("cwd"))
        typ = as_str(r.get("type"))
        if typ == "attachment":
            a = as_dict(r.get("attachment"))
            label = as_str(a.get("type")) or "attachment"
            pending.append(Inp("user", f"attachment:{label}", clip(cfg, stats, attachment_text(a))))
        elif typ == "user":
            content = as_dict(r.get("message")).get("content")
            blocks = as_list(content)
            results = [as_dict(b) for b in blocks if as_dict(b).get("type") == "tool_result"]
            texts = [as_str(as_dict(b).get("text")) for b in blocks if as_dict(b).get("type") == "text"]
            for b in results:
                tid = as_str(b.get("tool_use_id"))
                t = clip(cfg, stats, block_text(b.get("content")))
                p.results[tid] = ToolRes(t, b.get("is_error") is True, ts)
                pending.append(Inp("tool", f"tool_result:{tid}", t))
            text = content if isinstance(content, str) else "\n".join(texts)
            if r.get("isCompactSummary") is True or r.get("isMeta") is True:
                if text:
                    pending.append(Inp("user", "meta", clip(cfg, stats, text)))
            elif text and not results:
                t = clip(cfg, stats, text)
                ids = list(dict.fromkeys(TASK_RE.findall(text)))
                turn = Turn(ts, ts, t, ids)
                p.turns.append(turn)
                stats.turns += 1
                pending.append(Inp("user", "typed", t))
            elif text:
                pending.append(Inp("user", "typed", clip(cfg, stats, text)))
        elif typ == "assistant":
            m = as_dict(r.get("message"))
            mid = as_str(m.get("id")) or as_str(r.get("uuid"))
            usage = as_dict(m.get("usage"))
            cc = as_dict(usage.get("cache_creation"))
            u = {
                "input": as_int(usage.get("input_tokens")),
                "output": as_int(usage.get("output_tokens")),
                "cache_read": as_int(usage.get("cache_read_input_tokens")),
                "cache_creation": as_int(usage.get("cache_creation_input_tokens")),
                "cc5m": as_int(cc.get("ephemeral_5m_input_tokens")),
                "cc1h": as_int(cc.get("ephemeral_1h_input_tokens")),
            }
            msg = msgs.get(mid)
            if msg is None:
                if turn is None:  # assistant before any typed user line
                    turn = Turn(ts, ts, Txt("(no typed prompt)", 0), [])
                    p.turns.append(turn)
                    stats.turns += 1
                msg = Msg(mid, as_str(m.get("model")) or "unknown", ts, pos, u, inputs=pending, prior=prior)
                pending = []
                prior += 1
                stats.msgs += 1
                msgs[mid] = msg
                turn.msgs.append(msg)
            else:
                stats.deduped += 1  # DEDUPE RULE (same as harness_log.messages_of): once per message.id
                msg.usage = u  # identical usage on every line; the last line wins
                msg.last_pos = pos
            for b in as_list(m.get("content")):
                bd = as_dict(b)
                bt = as_str(bd.get("type"))
                if bt == "text":
                    msg.texts.append(clip(cfg, stats, as_str(bd.get("text"))))
                elif bt == "thinking":
                    s = as_str(bd.get("thinking"))
                    msg.thinking.append(clip(cfg, stats, s) if s else None)
                elif bt == "tool_use":
                    tid = as_str(bd.get("id"))
                    if all(t.id != tid for t in msg.tools):
                        args = json.dumps(bd.get("input"), ensure_ascii=False, default=str)
                        msg.tools.append(ToolUse(tid, as_str(bd.get("name")), clip(cfg, stats, args)))
    for t in p.turns:
        for m in t.msgs:
            m.end = stamps[m.last_pos + 1] if m.last_pos + 1 < len(stamps) else stamps[m.last_pos]
            m.end = max(m.end, m.start)
    return assign_tasks(p, "", "")


def assign_tasks(p: Parsed, seed: str, seed_source: str) -> Parsed:
    """Heuristic: named > carried from an earlier turn > seed (inherited from the Agent call) > none."""
    carried = seed
    carried_src = seed_source
    for t in p.turns:
        if t.ids:
            t.task_id, t.source = t.ids[0], "named"
            carried, carried_src = t.ids[0], "carried"
        elif carried:
            t.task_id, t.source = carried, carried_src
        else:
            t.task_id, t.source = "", "none"
    return p


# ---------------------------------------------------------------- planning


@dataclass
class SpanPlan:
    name: str
    kind: str
    attrs: dict[str, AttrVal]
    start: int
    end: int
    parent: int | None
    error: bool = False


def put_text(attrs: dict[str, AttrVal], key: str, t: Txt) -> None:
    attrs[key] = t.text
    attrs[f"{key}.chars"] = t.chars


def task_attrs(t: Turn) -> dict[str, AttrVal]:
    a: dict[str, AttrVal] = {"task.id.source": t.source}
    if t.task_id:
        a["task.id"] = t.task_id
    return a


def llm_attrs(m: Msg, t: Turn, sid: str) -> dict[str, AttrVal]:
    u = m.usage
    prompt = u["input"] + u["cache_read"] + u["cache_creation"]
    a: dict[str, AttrVal] = {
        "openinference.span.kind": "LLM",
        "session.id": sid,
        "llm.model_name": m.model,
        "llm.provider": "anthropic",
        "llm.system": "anthropic",
        "llm.token_count.prompt": prompt,
        "llm.token_count.completion": u["output"],
        "llm.token_count.total": prompt + u["output"],
        "llm.token_count.prompt_details.cache_read": u["cache_read"],
        "llm.token_count.prompt_details.cache_write": u["cache_creation"],
        "input_tokens": u["input"],
        "output_tokens": u["output"],
        "cache_read_tokens": u["cache_read"],
        "cache_creation_tokens": u["cache_creation"],
        "cache_creation_5m_tokens": u["cc5m"],
        "cache_creation_1h_tokens": u["cc1h"],
        "context.prior_messages": m.prior,
        "message.id": m.mid,
        "input.mime_type": "text/plain",
        "output.mime_type": "text/plain",
        "input.messages.total": len(m.inputs),
    }
    a.update(task_attrs(t))
    for i, inp in enumerate(m.inputs[:MAX_MSGS]):
        a[f"llm.input_messages.{i}.message.role"] = inp.role
        a[f"llm.input_messages.{i}.message.content"] = f"[{inp.label}] {inp.txt.text}"
    in_val = "\n\n".join(f"[{i.label}] {i.txt.text}" for i in m.inputs[:MAX_MSGS]) or "(no new input)"
    a["input.value"] = in_val
    reply = "\n".join(x.text for x in m.texts)
    a["llm.output_messages.0.message.role"] = "assistant"
    a["llm.output_messages.0.message.content"] = reply
    for j, tu in enumerate(m.tools[:MAX_MSGS]):
        base = f"llm.output_messages.0.message.tool_calls.{j}.tool_call"
        a[f"{base}.id"] = tu.id
        a[f"{base}.function.name"] = tu.name
        a[f"{base}.function.arguments"] = tu.args.text
    calls = "\n".join(f"{tu.name}({tu.args.text})" for tu in m.tools)
    a["output.value"] = (reply + ("\n" if reply and calls else "") + calls) or "(empty)"
    shown = [x for x in m.thinking]
    a["thinking.blocks"] = len(shown)
    a["thinking.value"] = "\n".join(x.text for x in shown if x) if any(shown) else "(not stored)"
    return a


def plan_session(p: Parsed, short_prefix: str, root_attrs: dict[str, AttrVal], root_name: str, kind: str) -> list[SpanPlan]:
    sid = p.session_id
    ra: dict[str, AttrVal] = {"openinference.span.kind": kind, "session.id": sid,
                              "git.branch": p.branch, "cwd": p.cwd, "first_timestamp_ns": p.first,
                              "last_timestamp_ns": p.last}
    ra.update(root_attrs)
    plans = [SpanPlan(root_name, kind, ra, p.first, max(p.last, p.first), None)]
    for t in p.turns:
        ta: dict[str, AttrVal] = {"openinference.span.kind": "CHAIN", "session.id": sid,
                                  "task.ids": ",".join(t.ids), "input.mime_type": "text/plain"}
        ta.update(task_attrs(t))
        put_text(ta, "input.value", t.txt)
        last_reply = next((m for m in reversed(t.msgs) if m.texts), None)
        if last_reply:
            ta["output.value"] = "\n".join(x.text for x in last_reply.texts)
        ti = len(plans)
        plans.append(SpanPlan("interaction", "CHAIN", ta, t.start, max(t.end, t.start), 0))
        for m in t.msgs:
            li = len(plans)
            plans.append(SpanPlan("llm_request", "LLM", llm_attrs(m, t, sid), m.start, m.end, ti))
            for tu in m.tools:
                res = p.results.get(tu.id)
                xa: dict[str, AttrVal] = {"openinference.span.kind": "TOOL", "session.id": sid,
                                          "tool.name": tu.name, "tool.parameters": tu.args.text,
                                          "tool_use_id": tu.id, "tool.is_error": bool(res and res.is_error),
                                          "tool.has_result": res is not None}
                xa.update(task_attrs(t))
                put_text(xa, "input.value", tu.args)
                if res:
                    put_text(xa, "output.value", res.txt)
                end = res.ts if res and res.ts >= m.start else m.end
                plans.append(SpanPlan(f"tool {tu.name}", "TOOL", xa, m.start, end, li, bool(res and res.is_error)))
    return plans


# ---------------------------------------------------------------- files, state, sending


@dataclass
class Job:
    path: Path
    rel: str
    session_id: str
    is_sub: bool
    meta: dict[str, object] = field(default_factory=dict)
    workflow: str = ""


def find_jobs(root: Path, prefixes: list[str], subs: bool, subs_only: bool) -> list[Job]:
    jobs: list[Job] = []
    for f in sorted(root.glob("*.jsonl"), key=lambda x: x.stat().st_size):
        if prefixes and not any(f.stem.startswith(x) for x in prefixes):
            continue
        if not subs_only:
            jobs.append(Job(f, f.name, f.stem, False))
    if subs or subs_only:
        for f in sorted(root.glob("*/subagents/**/agent-*.jsonl")):
            sid = f.relative_to(root).parts[0]
            if prefixes and not any(sid.startswith(x) for x in prefixes):
                continue
            meta: dict[str, object] = {}
            mp = f.with_suffix(".meta.json")
            if mp.is_file():
                try:
                    meta = as_dict(json.loads(mp.read_text(encoding="utf-8")))
                except json.JSONDecodeError:
                    meta = {}
            wf = f.parent.name if f.parent.parent.name == "workflows" else ""
            jobs.append(Job(f, str(f.relative_to(root)), sid, True, meta, wf))
    return jobs


def fingerprint(path: Path) -> str:
    with path.open("rb") as fh:
        head = fh.read(1_048_576)
    return f"{hashlib.sha256(head).hexdigest()}:{path.stat().st_size}"


def load_state(path: Path) -> tuple[dict[str, object], dict[str, str]]:
    """Returns (files, task_map). files: rel path -> {done, spans, sha}; task_map: Agent tool_use_id -> task id."""
    if not path.is_file():
        return {}, {}
    d = as_dict(json.loads(path.read_text(encoding="utf-8")))
    tm = {k: v for k, v in as_dict(d.get("task_map")).items() if isinstance(v, str)}
    return as_dict(d.get("files")), tm


def save_state(path: Path, files: dict[str, object], task_map: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"files": files, "task_map": task_map}), encoding="utf-8")


def build_plan(job: Job, cfg: Cfg, stats: Stats, task_map: dict[str, str]) -> list[SpanPlan]:
    p = parse_session(job.path, job.session_id, cfg, stats)
    if not job.is_sub:
        for t in p.turns:
            for m in t.msgs:
                for tu in m.tools:
                    if tu.name == "Agent":
                        task_map[tu.id] = t.task_id
        return plan_session(p, "", {}, f"session {job.session_id[:8]}", "CHAIN")
    ptu = as_str(job.meta.get("toolUseId"))
    inherited = task_map.get(ptu, "")
    assign_tasks(p, inherited, "inherited")
    atype = as_str(job.meta.get("agentType")) or "agent"
    ra: dict[str, AttrVal] = {"parent.session.id": job.session_id, "agent.type": atype, "agent.name": atype,
                              "agent.description": as_str(job.meta.get("description")),
                              "parent.tool_use_id": ptu, "agent.file": job.path.stem,
                              "task.id.source": "inherited" if inherited else "none"}
    if inherited:
        ra["task.id"] = inherited
    if job.workflow:
        ra["workflow"] = job.workflow
    return plan_session(p, "", ra, f"subagent {atype} {job.path.stem.replace('agent-', '')[:8]}", "AGENT")


def send(plans: list[SpanPlan], endpoint: str, flush_every: int = 2000) -> int:
    """Send one file as one trace. Returns the number of spans the exporter reported as sent."""
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import ReadableSpan, SpanLimits, TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
    from opentelemetry.trace import Span, Status, StatusCode

    sent = [0]

    class Retrying(OTLPSpanExporter):
        def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
            for attempt in range(3):
                if super().export(spans) == SpanExportResult.SUCCESS:
                    sent[0] += len(spans)
                    return SpanExportResult.SUCCESS
                time.sleep(1 + attempt)
            return SpanExportResult.FAILURE

    exporter: SpanExporter = Retrying(endpoint=endpoint)
    provider = TracerProvider(resource=Resource.create({"openinference.project.name": PROJECT, "service.name": PROJECT}),
                              span_limits=SpanLimits(max_span_attributes=100_000))
    provider.add_span_processor(BatchSpanProcessor(exporter, max_queue_size=8192, max_export_batch_size=512))
    tracer = provider.get_tracer("backfill_phoenix")
    spans: list[Span] = []
    for i, sp in enumerate(plans):
        ctx = None if sp.parent is None else trace.set_span_in_context(spans[sp.parent])
        s = tracer.start_span(sp.name, context=ctx, start_time=sp.start, attributes=dict(sp.attrs))
        if sp.error:
            s.set_status(Status(StatusCode.ERROR))
        s.end(end_time=sp.end)
        spans.append(s)
        if (i + 1) % flush_every == 0:
            provider.force_flush(120_000)
    provider.force_flush(120_000)
    provider.shutdown()
    return sent[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    ap.add_argument("--state", type=Path, default=DEFAULT_STATE)
    ap.add_argument("--session", action="append", default=[], help="session id prefix (repeatable)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-subagents", action="store_true")
    ap.add_argument("--subagents-only", action="store_true")
    ap.add_argument("--max-chars", type=int, default=8000)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-mask", action="store_true")
    ap.add_argument("--force", action="store_true", help="redo done files (Phoenix will hold duplicates)")
    ap.add_argument("--verbose", action="store_true", help="one line per subagent file too")
    a = ap.parse_args(argv)
    cfg = Cfg(a.max_chars, not a.no_mask)
    if a.force and not a.dry_run:
        print("WARNING: --force re-sends files; Phoenix will hold duplicate traces.", file=sys.stderr)
    files, task_map = load_state(a.state)
    jobs = find_jobs(a.root, a.session, not a.no_subagents, a.subagents_only)
    if a.limit:
        jobs = jobs[: a.limit]
    total = Stats()
    n_files = n_planned = n_sent = n_skipped = 0
    biggest = ("", 0)
    by_source: Counter[str] = Counter()
    task_sessions: dict[str, set[str]] = {}
    task_turns: Counter[str] = Counter()
    task_calls: Counter[str] = Counter()
    sub_planned = sub_files = 0
    for job in jobs:
        fp = fingerprint(job.path)
        done = as_dict(files.get(job.rel))
        if done.get("done") is True and not a.force:
            n_skipped += 1
            if done.get("sha") != fp:
                print(f"note {job.rel[:8]}: changed since it was sent; skipped (use --force)")
            continue
        st = Stats()
        plans = build_plan(job, cfg, st, task_map)
        for sp in plans:
            tid = sp.attrs.get("task.id")
            if sp.name == "interaction":
                by_source[as_str(sp.attrs.get("task.id.source"))] += 1
            if isinstance(tid, str):
                task_sessions.setdefault(tid, set()).add(job.session_id)
                if sp.name == "interaction":
                    task_turns[tid] += 1
                elif sp.name == "llm_request":
                    task_calls[tid] += 1
        sent = 0
        if not a.dry_run:
            sent = send(plans, a.endpoint)
            ok = sent == len(plans)
            files[job.rel] = {"done": ok, "spans": sent, "sha": fp}
            save_state(a.state, files, task_map)
        n_files += 1
        n_planned += len(plans)
        n_sent += sent
        if len(plans) > biggest[1]:
            biggest = (job.rel[:12], len(plans))
        total.masked.update(st.masked)
        total.truncated += st.truncated
        total.deduped += st.deduped
        total.turns += st.turns
        total.msgs += st.msgs
        if job.is_sub:
            sub_files += 1
            sub_planned += len(plans)
        if not job.is_sub or a.verbose:
            kind = "sub" if job.is_sub else "main"
            print(f"{kind} {job.rel[:8]} planned={len(plans)} sent={sent} deduped={st.deduped} "
                  f"truncated={st.truncated} masked={dict(st.masked)}")
    print(f"TOTAL files={n_files} (subagent files={sub_files}, skipped done={n_skipped}) "
          f"spans_planned={n_planned} (subagent spans={sub_planned}) spans_sent={n_sent} "
          f"turns={total.turns} model_calls={total.msgs} deduped_lines={total.deduped} "
          f"truncated_fields={total.truncated} masked={dict(total.masked)} biggest={biggest}")
    n_turns = sum(by_source.values())
    if n_turns:
        print("TURNS by task.id.source: " + ", ".join(f"{k}={v} ({v / n_turns:.0%})" for k, v in by_source.most_common()))
    print("TOP TASKS by model calls (task, sessions, turns, calls):")
    for tid, calls in task_calls.most_common(10):
        print(f"  {tid} sessions={len(task_sessions[tid])} turns={task_turns[tid]} calls={calls}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
