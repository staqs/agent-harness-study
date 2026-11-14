# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "opentelemetry-sdk==1.45.2",
#   "opentelemetry-exporter-otlp-proto-http==1.45.2",
# ]
# ///
"""Backfill Claude Code transcripts into local Phoenix as OpenInference spans, with text.

Reads the backup copy of the transcripts (read only). Local only. Counts only on stdout.

LIMIT (read this): a transcript stores only what is NEW at each step (the typed text, tool results,
attachments). For most calls it does NOT store the system prompt or the assembled request, so the input of a
model-call span is the new inputs since the previous assistant message, plus context.prior_messages
(input.source = "rebuilt"). Newer transcripts also hold api-request, api-request-shape and api-request-blob
records: for a call with such a record the span shows the exact request as stored (params, system and tool shape
by path, the tail messages) and input.source = "exact". A request with no reply in the file gets its own span
(request.no_reply). Reasoning: one native OpenInference "reasoning" content part per thinking block, and
"(reasoning not stored: signature only)" when Claude Code stored no text. --reconcile counts all of this against
the raw transcripts (counts only, nothing sent).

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
import base64
import binascii
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable, Iterator, Sequence

DEFAULT_ROOT = Path.home() / "Documents/agent-logs/claude-transcripts"
LIVE_ROOT = Path.home() / ".claude/projects/-YOUR-PROJECT-SLUG"
DEFAULT_ENDPOINT = "http://127.0.0.1:6016/v1/traces"
TEXT_DIR = Path.home() / "Documents/agent-logs/text"
IMAGE_DIR = Path.home() / "Documents/agent-logs/images"
DEFAULT_STATE = Path.home() / "Documents/agent-logs/backfill-state.json"
PROJECT = "claude-backfill"
# Same regex as TASK_RE in tools/harness_log.py (copied, not imported; the plan asks for this form).
TASK_RE = re.compile(r"(?<![A-Za-z0-9])P\d+(?:-\d+(?:\.\d+)*|\.\d+(?:\.\d+)*)")
MAX_CALL_GAP_NS = 600 * 10**9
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
    ("email", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}\b")),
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
    images_inlined: int = 0
    images_path_only: int = 0
    images_bytes: int = 0
    images_bad: int = 0
    largest_cut: int = 0
    shortened: int = 0
    midturn: int = 0  # operator messages sent while the model was working (queued_command prompt), emitted as turns
    notices: int = 0  # background agent results (queued_command task-notification)
    attach: Counter[str] = field(default_factory=Counter)  # attachment records by type (all kept, as system input)
    skipped: Counter[str] = field(default_factory=Counter)  # record or block types we do not turn into spans
    exact_requests: int = 0  # api-request records read
    exact_attached: int = 0  # ... attached to the model call that answered them
    exact_orphans: int = 0  # ... with no reply in the file: emitted as their own model-call span
    exact_tail: Counter[str] = field(default_factory=Counter)  # tail entries by where the body came from
    thinking_total: int = 0  # thinking blocks seen; each becomes one reasoning part in its model-call span
    thinking_text: int = 0  # ... with text
    thinking_empty: int = 0  # ... signature only (Claude Code stored no text)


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
    max_chars: int = 100_000
    text_dir: Path = TEXT_DIR
    mask: bool = True
    image_dir: Path = IMAGE_DIR
    write_images: bool = False  # off in --dry-run: decoding is counted, nothing is written
    inline_kb: int = 300
    final: bool = False  # the file is finished (reconcile, or quiet for 10 min): a trailing request with no reply is a lost call


@dataclass
class Txt:
    text: str
    chars: int  # length of the original (before masking and clipping)


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name)[:120]


def clip(cfg: Cfg, stats: Stats, text: str, where: str = "") -> Txt:
    """Mask, then cut above --max-chars. A cut field keeps its FULL (masked) text in a file under
    text_dir/<where> (where = "<session>/<id>-<field>") and says so in the span text. Nothing is lost."""
    orig = len(text)
    if cfg.mask and text:
        text = mask_text(text, stats)
    if len(text) > cfg.max_chars:
        stats.truncated += 1
        stats.largest_cut = max(stats.largest_cut, len(text))
        path = cfg.text_dir / f"{where}.txt" if where else None
        if path and cfg.write_images:
            try:
                for d in (cfg.text_dir, path.parent):
                    d.mkdir(mode=0o700, parents=True, exist_ok=True)
                    d.chmod(0o700)
                data = text.encode("utf-8")
                if not (path.is_file() and path.stat().st_size == len(data)):
                    path.write_bytes(data)
            except OSError:
                path = None
        where_txt = f"full text in {path}" if path else "full text not saved"
        text = text[: cfg.max_chars] + f"…[+{len(text) - cfg.max_chars} chars, {where_txt}]"
    return Txt(text, orig)


def clip_short(cfg: Cfg, stats: Stats, text: str, where: str) -> Txt:
    """System-injected text: one short line in the span; the rest goes to a file, so nothing is lost."""
    orig = len(text)
    if cfg.mask and text:
        text = mask_text(text, stats)
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    line = first[:SHORT_LINE]
    if len(text) <= len(line):
        return Txt(text, orig)
    path = cfg.text_dir / f"{where}.txt"
    saved = False
    if cfg.write_images:
        try:
            for d in (cfg.text_dir, path.parent):
                d.mkdir(mode=0o700, parents=True, exist_ok=True)
                d.chmod(0o700)
            data = text.encode("utf-8")
            if not (path.is_file() and path.stat().st_size == len(data)):
                path.write_bytes(data)
            saved = True
        except OSError:
            saved = False
    stats.shortened += 1
    return Txt(f"{line}…[+{len(text) - len(line)} chars, full text in {path}]" if saved or not cfg.write_images
               else f"{line}…[+{len(text) - len(line)} chars, full text not saved]", orig)


# ---------------------------------------------------------------- parsing


# Attachment classes (coordinator, 2026-11-14). Conversation: queued_command. System: injected by Claude
# Code. Tool/hook: stays with its tool or turn. Anything not listed is treated as system and counted.
SYSTEM_TYPES = {
    "environment", "session_context", "date", "date_change", "model", "prompt_snapshot", "instructions",
    "skill_listing", "invoked_skills", "nested_memory", "sandbox_instructions", "mcp_instructions_delta",
    "deferred_tools_delta", "deferred_tools_record", "agent_listing_delta", "total_tokens_reminder",
    "task_reminder", "silent_turn_reminder", "task_status", "credential_org", "remote_session_change",
    "compact_file_reference", "thinking_drop", "thinking_stripped", "auto_mode", "command_permissions",
    "plan_mode", "ultra_effort_enter", "session_cron_carry", "directory", "dynamic_skill",
    "read_truncation_notice",
}
TOOL_HOOK_TYPES = {"file", "edited_text_file", "hook_success", "hook_additional_context", "hook_system_message",
                   "hook_non_blocking_error", "async_hook_response"}
SHORT_LINE = 200
NO_REASONING = "(reasoning not stored: signature only)"


def attachment_class(t: str) -> str:
    if t == "queued_command":
        return "conversation"
    if t in TOOL_HOOK_TYPES:
        return "tool_hook"
    return "system_injected" if t in SYSTEM_TYPES else "system_injected(unlisted)"


@dataclass
class Img:
    path: str
    media: str
    size: int
    data_uri: str  # empty when the image is above --image-inline-kb (path only)


@dataclass
class Inp:
    role: str
    label: str
    txt: Txt
    images: list[Img] = field(default_factory=list)
    kind: str = ""  # "system_injected" or "tool_hook" for attachments; empty for conversation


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
    images: list[Img] = field(default_factory=list)


@dataclass
class TailMsg:
    role: str
    source: str  # blob (api-request-blob record), transcript (an earlier record of the file) or unresolved
    hash: str
    txt: Txt


@dataclass
class Exact:
    """The request as the transcript stored it: head = params, shape (system and tools), keep, cache control."""
    ref: str
    query_source: str
    head: Txt
    tail: list[TailMsg]
    shape_hash: str = ""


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
    last_ts: int = 0
    finished: bool = False  # a later record exists in the file
    think_keys: set[str] = field(default_factory=set)  # thinking blocks already taken (text and signature)
    req_ref: str = ""  # requestRef of the assistant record = id of its api-request record
    exact: Exact | None = None
    no_reply: bool = False  # an api-request record whose model call has no assistant message in the file


@dataclass
class Turn:
    start: int
    end: int
    txt: Txt
    ids: list[str]
    key: str = ""
    idle_ms: int = 0  # gap between the end of the previous turn and the start of this one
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


EXT = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif"}


def save_image(cfg: Cfg, stats: Stats, session_id: str, tid: str, n: int, block: dict[str, object]) -> Img | None:
    """Decode one base64 image block to <image_dir>/<session>/<tool_use_id>-<n>.<ext>. Never prints data."""
    src = as_dict(block.get("source"))
    data = as_str(src.get("data"))
    media = as_str(src.get("media_type")) or "image/png"
    if src.get("type") != "base64" or not data:
        stats.images_bad += 1
        return None
    try:
        raw = base64.b64decode(data, validate=False)
    except (binascii.Error, ValueError):
        stats.images_bad += 1
        return None
    path = cfg.image_dir / session_id / f"{tid or 'user'}-{n}.{EXT.get(media, 'bin')}"
    if cfg.write_images:
        try:
            if not (path.is_file() and path.stat().st_size == len(raw)):
                for d in (cfg.image_dir, path.parent):
                    d.mkdir(mode=0o700, parents=True, exist_ok=True)
                    d.chmod(0o700)
                path.write_bytes(raw)
        except OSError:
            stats.images_bad += 1
            return None
    stats.images_bytes += len(raw)
    uri = ""
    if len(raw) <= cfg.inline_kb * 1024:
        uri = f"data:{media};base64,{data}"
        stats.images_inlined += 1
    else:
        stats.images_path_only += 1
    return Img(str(path), media, len(raw), uri)


def image_marker(i: Img) -> str:
    return f"[image: {i.path}, {i.media}, {i.size} bytes]"


def result_content(cfg: Cfg, stats: Stats, session_id: str, tid: str, content: object) -> tuple[str, list[Img]]:
    """A tool_result content is a string or a list of blocks (text and image). Text stays next to the images."""
    if isinstance(content, str):
        return content, []
    parts: list[str] = []
    imgs: list[Img] = []
    for b in as_list(content):
        bd = as_dict(b)
        t = as_str(bd.get("type"))
        if t == "text":
            parts.append(as_str(bd.get("text")))
        elif t == "image":
            img = save_image(cfg, stats, session_id, tid, len(imgs), bd)
            if img:
                imgs.append(img)
                parts.append(image_marker(img))
            else:
                parts.append("[image: not decodable]")
        else:
            parts.append(f"[{t or 'block'}]")
    return "\n".join(parts), imgs


def environment_line(a: dict[str, object]) -> str:
    """Claude Code's 'Environment update' note, as one line: cwd: <path> (was <path>)."""
    snap = as_dict(a.get("snapshot"))
    line = f"cwd: {as_str(snap.get('workingDirectory'))}"
    for ch in as_list(a.get("changes")):
        c = as_dict(ch)
        if c.get("field") == "workingDirectory":
            line += f" (was {as_str(c.get('from'))})"
        elif c.get("field"):
            line += f" [{as_str(c.get('field'))} changed]"
    return line


def attachment_text(a: dict[str, object]) -> str:
    if a.get("type") == "environment":
        return environment_line(a)
    for k in ("content", "text", "prompt", "snippet", "context", "systemPrompt"):
        v = a.get(k)
        if isinstance(v, str) and v:
            return v
    return ""


# ---------------------------------------------------------------- the exact request (api-request* records)

EXACT_TYPES = ("api-request", "api-request-shape", "api-request-blob")
REQ_LINE = re.compile(r'\{"type":\s*"api-request')


def message_hash(role: str, content: object) -> str:
    """How Claude Code names a stored message: sha256 of the canonical JSON of {role, content}
    (checked 2026-11-14 against api-request-blob records: a blob's own hash equals this)."""
    raw = json.dumps({"role": role, "content": content}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8", "surrogatepass")).hexdigest()


def content_text(content: object) -> str:
    """A stored message body as plain text: text blocks as they are, other blocks as one labelled line."""
    if isinstance(content, str):
        return content
    out: list[str] = []
    for b in as_list(content):
        bd = as_dict(b)
        bt = as_str(bd.get("type"))
        if bt == "text":
            out.append(as_str(bd.get("text")))
        elif bt == "tool_use":
            out.append(f"[tool_use {as_str(bd.get('name'))} {as_str(bd.get('id'))}] {json.dumps(bd.get('input'), ensure_ascii=False, default=str)}")
        elif bt == "tool_result":
            out.append(f"[tool_result {as_str(bd.get('tool_use_id'))}] {content_text(bd.get('content'))}")
        elif bt == "thinking":
            out.append(f"[thinking] {as_str(bd.get('thinking')) or '(signature only)'}")
        elif bt == "image":
            out.append("[image]")
        else:
            out.append(f"[{bt or 'block'}] {json.dumps(bd, ensure_ascii=False, default=str)}")
    return "\n".join(out)


def write_text(cfg: Cfg, path: Path, text: str) -> bool:
    """Save text (already masked) under text_dir, mode 700 directories; same size means already saved."""
    if not cfg.write_images:
        return False
    try:
        for d in (cfg.text_dir, path.parent):
            d.mkdir(mode=0o700, parents=True, exist_ok=True)
            d.chmod(0o700)
        data = text.encode("utf-8")
        if not (path.is_file() and path.stat().st_size == len(data)):
            path.write_bytes(data)
        return True
    except OSError:
        return False


def shape_summary(cfg: Cfg, stats: Stats, shape_hash: str, shape: dict[str, object]) -> str:
    """One short block for the span; the full system text and the full tool definitions go to files."""
    if not shape:
        return f"shape {shape_hash}: not stored in this file"
    system = [as_dict(x) for x in as_list(shape.get("system"))]
    system_text = "\n\n".join(as_str(x.get("text")) or json.dumps(x, ensure_ascii=False) for x in system)
    tools = as_list(shape.get("tools"))
    names = ", ".join(as_str(as_dict(t).get("name")) or "?" for t in tools)
    tools_json = json.dumps(tools, ensure_ascii=False, indent=1, default=str)
    if cfg.mask:
        system_text, tools_json = mask_text(system_text, stats), mask_text(tools_json, stats)
    sp = cfg.text_dir / "_shapes" / f"{safe(shape_hash)}-system.txt"
    tp = cfg.text_dir / "_shapes" / f"{safe(shape_hash)}-tools.json"
    ok = write_text(cfg, sp, system_text) and write_text(cfg, tp, tools_json)
    where_s = f"full text in {sp}" if ok else "full text not saved"
    where_t = f"full definitions in {tp}" if ok else "full definitions not saved"
    return (f"shape {shape_hash}: system {len(system)} block(s), {len(system_text)} chars, {where_s}; "
            f"tools {len(tools)}: {names}, {where_t}")


def build_exact(cfg: Cfg, stats: Stats, w: Callable[[str], str], row: dict[str, object], shapes: dict[str, dict[str, object]],
                blobs: dict[str, dict[str, object]], hist: dict[str, tuple[str, object]],
                shape_lines: dict[str, str]) -> Exact:
    ref = as_str(row.get("id"))
    sh = as_str(row.get("shapeHash"))
    if sh not in shape_lines:
        shape_lines[sh] = shape_summary(cfg, stats, sh, shapes.get(sh, {}))
    tail_hashes = [as_str(h) for h in as_list(row.get("tail"))]
    head_text = "\n".join([
        f"exact request {ref}",
        f"query source: {as_str(row.get('querySource'))}; model: {as_str(as_dict(row.get('params')).get('model'))}",
        f"params: {json.dumps(row.get('params'), ensure_ascii=False, default=str)}",
        shape_lines[sh],
        f"keep: {as_int(row.get('keep'))} message(s) before the tail (not repeated here)",
        f"cache control: {json.dumps(row.get('cacheControl'), ensure_ascii=False, default=str)}",
        f"request digest: {as_str(row.get('requestDigest'))}",
        f"tail: {len(tail_hashes)} message(s), shown as the messages that follow",
    ])
    tail: list[TailMsg] = []
    for i, h in enumerate(tail_hashes):
        blob = as_dict(blobs.get(h)) if h in blobs else None
        if blob is not None:
            src, role, content = "blob", as_str(as_dict(blob.get("message")).get("role")), as_dict(blob.get("message")).get("content")
        elif h in hist:
            src, (role, content) = "transcript", hist[h]
        else:
            src, role, content = "unresolved", "user", None
        stats.exact_tail[src] += 1
        if src == "unresolved":
            tail.append(TailMsg(role, src, h, Txt(f"(message body not stored anywhere in the transcript; hash {h})", 0)))
        else:
            tail.append(TailMsg(role, src, h, clip(cfg, stats, content_text(content), w(f"{ref}-tail{i}"))))
    return Exact(ref, as_str(row.get("querySource")), clip(cfg, stats, head_text, w(f"{ref}-head")), tail, sh)


def history_index(hist: list[tuple[str, str, object]]) -> dict[str, tuple[str, object]]:
    """hash -> (role, content) for the messages of the transcript itself. An assistant message is written
    as several records (one block each) under one message.id, so each growing state is indexed, with and
    without thinking blocks; a plain string body is also indexed in its one-text-block form."""
    idx: dict[str, tuple[str, object]] = {}
    grown: dict[str, list[object]] = {}
    for role, mid, content in hist:
        idx[message_hash(role, content)] = (role, content)
        if isinstance(content, str):
            blk: list[object] = [{"type": "text", "text": content}]
            idx[message_hash(role, blk)] = (role, blk)
        if role == "assistant" and isinstance(content, list):
            acc = grown.setdefault(mid, [])
            acc.extend(content)
            idx[message_hash(role, acc)] = (role, list(acc))
            plain = [x for x in acc if as_dict(x).get("type") != "thinking"]
            idx[message_hash(role, plain)] = (role, plain)
    return idx


def parse_session(path: Path, session_id: str, cfg: Cfg, stats: Stats) -> Parsed:
    p = Parsed(session_id=session_id)
    stamps: list[int] = []  # one per timestamped record; a message ends at the NEXT record
    turn_starts: set[int] = set()  # stamp positions of typed prompts: the idle gap before one is not work
    msgs: dict[str, Msg] = {}
    pending: list[Inp] = []
    turn: Turn | None = None
    prior = 0
    reqs: dict[str, tuple[dict[str, object], int, int, Turn | None]] = {}  # api-request id -> (row, ts, pos, turn then)
    shapes: dict[str, dict[str, object]] = {}
    blobs: dict[str, dict[str, object]] = {}
    hist: list[tuple[str, str, object]] = []  # (role, message id, content) of every user and assistant record
    last_asst = -1  # position of the newest assistant record

    def w(name: str) -> str:
        return f"{safe(session_id)}/{safe(name)}"

    for r in read_rows(path):
        ts = to_ns(as_str(r.get("timestamp")))
        if ts:
            stamps.append(ts)
            p.first = p.first or ts
            p.last = ts
        pos = len(stamps) - 1
        p.branch = p.branch or as_str(r.get("gitBranch"))
        p.cwd = p.cwd or as_str(r.get("cwd"))
        typ = as_str(r.get("type"))
        if typ not in ("attachment", "user", "assistant") and typ not in EXACT_TYPES:
            stats.skipped[f"record:{typ or 'none'}"] += 1
        if typ == "api-request":
            rid = as_str(r.get("id"))
            if rid:
                stats.exact_requests += 1
                reqs[rid] = (r, ts, pos, turn)
        elif typ == "api-request-shape":
            shapes[as_str(r.get("shapeHash"))] = as_dict(r.get("shape"))
        elif typ == "api-request-blob":
            blobs[as_str(r.get("hash"))] = r
        elif typ == "attachment":
            a = as_dict(r.get("attachment"))
            label = as_str(a.get("type")) or "attachment"
            cls = attachment_class(label)
            stats.attach[f"{label}|{cls}"] += 1
            uid = as_str(r.get("uuid"))
            if label == "queued_command":
                body = as_str(a.get("prompt"))
                if a.get("commandMode") == "prompt":
                    # the operator (or a peer agent) wrote this while the model was working; there is no user
                    # record for it (checked 2026-11-14: 788 records, 0 duplicated as user records)
                    stats.midturn += 1
                    t = clip(cfg, stats, body, w(f"{uid}-prompt"))
                    peer = as_str(as_dict(a.get("origin")).get("kind")) == "peer"
                    turn_starts.add(pos)
                    turn = Turn(ts, ts, t, list(dict.fromkeys(TASK_RE.findall(body))), key=f"turn:{uid or len(p.turns)}")
                    p.turns.append(turn)
                    stats.turns += 1
                    pending.append(Inp("user", "peer message" if peer else "typed (while the model worked)", t))
                else:
                    stats.notices += 1
                    pending.append(Inp("user", "agent_result", clip(cfg, stats, body, w(f"{uid}-agentresult"))))
            elif cls == "tool_hook":
                pending.append(Inp("tool", f"attachment:{label}", clip(cfg, stats, attachment_text(a), w(f"{uid}-attachment")),
                                   kind="tool_hook"))
            else:
                pending.append(Inp("system", f"attachment:{label}",
                                   clip_short(cfg, stats, attachment_text(a), w(f"{uid}-attachment")), kind="system_injected"))
        elif typ == "user":
            content = as_dict(r.get("message")).get("content")
            hist.append((as_str(as_dict(r.get("message")).get("role")) or "user", "", content))
            blocks = as_list(content)
            for b in blocks:
                if as_dict(b).get("type") not in ("text", "tool_result", "image"):
                    stats.skipped[f"user_block:{as_str(as_dict(b).get('type')) or 'none'}"] += 1
            results = [as_dict(b) for b in blocks if as_dict(b).get("type") == "tool_result"]
            texts = [as_str(as_dict(b).get("text")) for b in blocks if as_dict(b).get("type") == "text"]
            for b in results:
                tid = as_str(b.get("tool_use_id"))
                rtext, rimgs = result_content(cfg, stats, session_id, tid, b.get("content"))
                t = clip(cfg, stats, rtext, w(f"{tid}-result"))
                p.results[tid] = ToolRes(t, b.get("is_error") is True, ts, rimgs)
                pending.append(Inp("tool", f"tool_result:{tid}", t, rimgs))
            text = content if isinstance(content, str) else "\n".join(texts)
            uimgs = [save_image(cfg, stats, session_id, "user", n, as_dict(b))
                     for n, b in enumerate(x for x in blocks if as_dict(x).get("type") == "image")]
            user_imgs = [i for i in uimgs if i]
            if r.get("isCompactSummary") is True or r.get("isMeta") is True:
                if text:
                    pending.append(Inp("user", "meta", clip(cfg, stats, text, w(f"{as_str(r.get('uuid'))}-meta"))))
            elif text and not results:
                t = clip(cfg, stats, text, w(f"{as_str(r.get('uuid'))}-prompt"))
                ids = list(dict.fromkeys(TASK_RE.findall(text)))
                turn_starts.add(pos)
                turn = Turn(ts, ts, t, ids, key=f"turn:{as_str(r.get('uuid')) or len(p.turns)}")
                p.turns.append(turn)
                stats.turns += 1
                pending.append(Inp("user", "typed", t))
            elif text:
                pending.append(Inp("user", "typed", clip(cfg, stats, text, w(f"{as_str(r.get('uuid'))}-prompt"))))
            if user_imgs:
                pending.append(Inp("user", "image", Txt("\n".join(image_marker(i) for i in user_imgs), 0), user_imgs))
        elif typ == "assistant":
            m = as_dict(r.get("message"))
            mid = as_str(m.get("id")) or as_str(r.get("uuid"))
            last_asst = pos
            if "content" in m:
                hist.append(("assistant", mid, m.get("content")))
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
                    turn = Turn(ts, ts, Txt("(no typed prompt)", 0), [], key="turn:implicit")
                    p.turns.append(turn)
                    stats.turns += 1
                msg = Msg(mid, as_str(m.get("model")) or "unknown", ts, pos, u, inputs=pending, prior=prior)
                pending = []
                prior += 1
                stats.msgs += 1
                msg.last_ts = ts
                msgs[mid] = msg
                turn.msgs.append(msg)
            else:
                stats.deduped += 1  # DEDUPE RULE (same as harness_log.messages_of): once per message.id
                msg.usage = u  # identical usage on every line; the last line wins
                msg.last_pos = pos
            msg.last_ts = ts or msg.last_ts
            msg.req_ref = msg.req_ref or as_str(r.get("requestRef"))
            for b in as_list(m.get("content")):
                bd = as_dict(b)
                bt = as_str(bd.get("type"))
                if bt == "text":
                    msg.texts.append(clip(cfg, stats, as_str(bd.get("text")), w(f"{mid}-text{len(msg.texts)}")))
                elif bt == "thinking":
                    s = as_str(bd.get("thinking"))
                    tkey = hashlib.sha256(f"{s}\x00{as_str(bd.get('signature'))}".encode("utf-8", "surrogatepass")).hexdigest()
                    if tkey in msg.think_keys:
                        continue  # DEDUPE RULE: the same block written on two lines of one message counts once
                    msg.think_keys.add(tkey)
                    stats.thinking_total += 1
                    stats.thinking_text += 1 if s else 0
                    stats.thinking_empty += 0 if s else 1
                    msg.thinking.append(clip(cfg, stats, s, w(f"{mid}-thinking{len(msg.thinking)}")) if s else None)
                elif bt == "tool_use":
                    tid = as_str(bd.get("id"))
                    if all(t.id != tid for t in msg.tools):
                        args = json.dumps(bd.get("input"), ensure_ascii=False, default=str)
                        msg.tools.append(ToolUse(tid, as_str(bd.get("name")), clip(cfg, stats, args, w(f"{tid}-input"))))
                else:
                    stats.skipped[f"block:{bt or 'none'}"] += 1
    if reqs:
        attach_exact(p, cfg, stats, w, msgs, reqs, shapes, blobs, hist, last_asst)
    prev_end = 0
    for t in p.turns:
        for m in t.msgs:
            nxt = m.last_pos + 1
            # a model call ends at the next record, except when that record is the next typed prompt
            # (the gap before it is the operator's idle time, not model time)
            # and a gap over MAX_CALL_GAP_NS is idle time (a resumed session), not model time
            idle = nxt < len(stamps) and stamps[nxt] - m.last_ts > MAX_CALL_GAP_NS
            m.end = m.last_ts if nxt >= len(stamps) or nxt in turn_starts or idle else stamps[nxt]
            m.end = max(m.end, m.start)
            m.finished = nxt < len(stamps)
        ends = [m.end for m in t.msgs]
        ends += [p.results[tu.id].ts for m in t.msgs for tu in m.tools if tu.id in p.results]
        t.end = max([t.start, *ends])
        t.idle_ms = max(0, (t.start - prev_end) // 1_000_000) if prev_end else 0
        prev_end = t.end
    return assign_tasks(p, "", "")


def attach_exact(p: Parsed, cfg: Cfg, stats: Stats, w: Callable[[str], str], msgs: dict[str, Msg],
                 reqs: dict[str, tuple[dict[str, object], int, int, Turn | None]], shapes: dict[str, dict[str, object]],
                 blobs: dict[str, dict[str, object]], hist: list[tuple[str, str, object]], last_asst: int) -> None:
    """Join api-request records to the model call that answered them (assistant.requestRef == api-request.id).
    A request with no answer in the file becomes its own model-call span (no reply stored): none is dropped.
    While a file is live, a request is only called unanswered once a LATER assistant record exists (the reply
    of a request that was just written comes after a few other records); a trailing one waits until cfg.final."""
    idx = history_index(hist)
    shape_lines: dict[str, str] = {}
    by_ref: dict[str, list[Msg]] = {}
    for m in msgs.values():
        if m.req_ref:
            by_ref.setdefault(m.req_ref, []).append(m)
    for rid, (row, ts, pos, rturn) in reqs.items():
        ex = build_exact(cfg, stats, w, row, shapes, blobs, idx, shape_lines)
        if rid in by_ref:
            for m in by_ref[rid]:
                m.exact = ex
            stats.exact_attached += 1
            continue
        if not (last_asst > pos or cfg.final):
            continue  # the reply may still be coming; it is joined (or emitted) on a later read
        turn = rturn or (p.turns[0] if p.turns else None)
        if turn is None:
            turn = Turn(ts, ts, Txt("(no typed prompt)", 0), [], key="turn:implicit")
            p.turns.append(turn)
            stats.turns += 1
        zero = {"input": 0, "output": 0, "cache_read": 0, "cache_creation": 0, "cc5m": 0, "cc1h": 0}
        model = as_str(as_dict(row.get("params")).get("model")) or "unknown"
        o = Msg(f"req:{rid}", model, ts, pos, zero, last_ts=ts, no_reply=True, exact=ex, req_ref=rid)
        turn.msgs.append(o)
        turn.msgs.sort(key=lambda x: x.start)
        stats.exact_orphans += 1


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
    key: str  # stable inside one file; the span id is derived from (file, key)
    parent_key: str | None
    error: bool = False
    trace_key: str = "root"  # spans with the same trace_key share one trace


@dataclass
class MsgPlan:
    msg: Msg
    spans: list[SpanPlan]  # the model call first, then its tool calls


@dataclass
class TurnPlan:
    turn: Turn
    span: SpanPlan
    msgs: list[MsgPlan]


@dataclass
class FilePlan:
    root: SpanPlan | None  # only subagent files have a root; a main file makes one trace per turn
    turns: list[TurnPlan]

    def flat(self) -> list[SpanPlan]:
        out = [self.root] if self.root else []
        for t in self.turns:
            out.append(t.span)
            for m in t.msgs:
                out.extend(m.spans)
        return out


def put_text(attrs: dict[str, AttrVal], key: str, t: Txt) -> None:
    attrs[key] = t.text
    attrs[f"{key}.chars"] = t.chars


def task_attrs(t: Turn) -> dict[str, AttrVal]:
    a: dict[str, AttrVal] = {"task.id.source": t.source}
    if t.task_id:
        a["task.id"] = t.task_id
    return a


def tag(i: Inp) -> str:
    return f"{i.kind} · {i.label}" if i.kind else i.label


def add_exact_input(a: dict[str, AttrVal], ex: Exact) -> None:
    """Input side of a model call whose request the transcript stored: the head as a system message, then the
    tail messages with their own roles. Each tail message says where its body came from."""
    a["input.exact.ref"] = ex.ref
    a["input.exact.query_source"] = ex.query_source
    a["input.exact.tail_total"] = len(ex.tail)
    a["input.exact.shape_hash"] = ex.shape_hash
    a["input.exact.tail_hashes"] = ",".join(x.hash for x in ex.tail)
    a["input.exact.tail_sources"] = ",".join(x.source for x in ex.tail)
    for src in ("blob", "transcript", "unresolved"):
        a[f"input.exact.tail_{src}"] = sum(1 for x in ex.tail if x.source == src)
    a["llm.input_messages.0.message.role"] = "system"
    a["llm.input_messages.0.message.content"] = ex.head.text
    shown = [f"[exact request]\n{ex.head.text}"]
    for i, tm in enumerate(ex.tail[: MAX_MSGS - 1], start=1):
        label = f"[tail {i} of {len(ex.tail)} · {tm.source}] {tm.txt.text}"
        a[f"llm.input_messages.{i}.message.role"] = tm.role
        a[f"llm.input_messages.{i}.message.content"] = label
        shown.append(f"[{tm.role}] {label}")
    a["input.value"] = "\n\n".join(shown)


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
        "attachment.count": sum(1 for i in m.inputs if i.label.startswith("attachment:")),
        "attachment.types": ",".join(sorted({i.label.split(":", 1)[1] for i in m.inputs if i.label.startswith("attachment:")})),
        "context.system_injected_inputs": sum(1 for i in m.inputs if i.kind == "system_injected"),
    }
    a.update(task_attrs(t))
    if m.exact:
        add_exact_input(a, m.exact)
    a["input.source"] = "exact" if m.exact else "rebuilt"
    for i, inp in enumerate([] if m.exact else m.inputs[:MAX_MSGS]):
        base = f"llm.input_messages.{i}.message"
        a[f"{base}.role"] = inp.role
        if inp.images:
            # OpenInference multi-part message: one text part, then one image part per image
            # (message_content.type "image", message_content.image.image.url = data URI when small).
            a[f"{base}.contents.0.message_content.type"] = "text"
            a[f"{base}.contents.0.message_content.text"] = f"[{tag(inp)}] {inp.txt.text}"
            for n, img in enumerate(inp.images, start=1):
                a[f"{base}.contents.{n}.message_content.type"] = "image"
                a[f"{base}.contents.{n}.message_content.image.image.url"] = img.data_uri or f"file://{img.path}"
        else:
            a[f"{base}.content"] = f"[{tag(inp)}] {inp.txt.text}"
    rebuilt = "\n\n".join(f"[{tag(i)}] {i.txt.text}" for i in m.inputs[:MAX_MSGS]) or "(no new input)"
    if m.exact:
        a["input.rebuilt_value"] = rebuilt  # what the transcript's new records add; kept next to the exact request
    else:
        a["input.value"] = rebuilt
    reply = "\n".join(x.text for x in m.texts)
    if m.no_reply:
        a["request.no_reply"] = True
        reply = "(no reply stored: the transcript has this request and no assistant message for it)"
    o = "llm.output_messages.0.message"
    a[f"{o}.role"] = "assistant"
    # Reasoning is one native OpenInference "reasoning" content part per thinking block (Phoenix draws it as a
    # collapsible "Reasoning" section; checked 2026-11-14, a custom attribute is not drawn). No thinking block:
    # the plain .content form. OpenInference allows one form or the other per message.
    out_parts = [("reasoning", x.text if x else NO_REASONING) for x in m.thinking]
    if out_parts:
        if reply:
            out_parts.append(("text", reply))
        for k, (ptype, ptext) in enumerate(out_parts):
            a[f"{o}.contents.{k}.message_content.type"] = ptype
            a[f"{o}.contents.{k}.message_content.text"] = ptext
    else:
        a[f"{o}.content"] = reply
    for j, tu in enumerate(m.tools[:MAX_MSGS]):
        base = f"llm.output_messages.0.message.tool_calls.{j}.tool_call"
        a[f"{base}.id"] = tu.id
        a[f"{base}.function.name"] = tu.name
        a[f"{base}.function.arguments"] = tu.args.text
    calls = "\n".join(f"{tu.name}({tu.args.text})" for tu in m.tools)
    a["output.value"] = (reply + ("\n" if reply and calls else "") + calls) or "(empty)"
    a["thinking.blocks"] = len(m.thinking)
    a["thinking.with_text"] = sum(1 for x in m.thinking if x)
    a["thinking.empty"] = sum(1 for x in m.thinking if not x)
    a["thinking.value"] = "\n".join(x.text for x in m.thinking if x) if any(m.thinking) else "(not stored by Claude Code)"
    return a


def plan_session(p: Parsed, root_attrs: dict[str, AttrVal], root_name: str, kind: str, per_turn_traces: bool) -> FilePlan:
    """Main file: one trace per turn (root = the interaction), all sharing session.id, so Phoenix shows
    one row per turn in Traces and one conversation in Sessions. Subagent file: one trace, root = the agent."""
    sid = p.session_id
    root: SpanPlan | None = None
    if not per_turn_traces:
        ra: dict[str, AttrVal] = {"openinference.span.kind": kind, "session.id": sid,
                                  "git.branch": p.branch, "cwd": p.cwd, "first_timestamp_ns": p.first,
                                  "last_timestamp_ns": p.last}
        ra.update(root_attrs)
        root = SpanPlan(root_name, kind, ra, p.first, max(p.last, p.first), "root", None)
    fp = FilePlan(root, [])
    for t in p.turns:
        tk = t.key if per_turn_traces else "root"
        ta: dict[str, AttrVal] = {"openinference.span.kind": "CHAIN", "session.id": sid,
                                  "task.ids": ",".join(t.ids), "input.mime_type": "text/plain",
                                  "output.mime_type": "text/plain", "git.branch": p.branch, "cwd": p.cwd,
                                  "idle_before_ms": t.idle_ms}
        ta.update(task_attrs(t))
        put_text(ta, "input.value", t.txt)
        last_reply = next((m for m in reversed(t.msgs) if m.texts), None)
        if last_reply:
            ta["output.value"] = "\n".join(x.text for x in last_reply.texts)
        tp = TurnPlan(t, SpanPlan("interaction", "CHAIN", ta, t.start, max(t.end, t.start), t.key,
                                  None if per_turn_traces else "root", trace_key=tk), [])
        for m in t.msgs:
            lk = f"llm:{m.mid}"
            spans = [SpanPlan("llm_request", "LLM", llm_attrs(m, t, sid), m.start, m.end, lk, t.key, trace_key=tk)]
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
                    xa["output.images"] = len(res.images)
                end = res.ts if res and res.ts >= m.start else m.end
                spans.append(SpanPlan(f"tool {tu.name}", "TOOL", xa, m.start, end, f"tool:{tu.id}", lk,
                                      bool(res and res.is_error), tk))
            tp.msgs.append(MsgPlan(m, spans))
        fp.turns.append(tp)
    return fp


# ---------------------------------------------------------------- incremental selection
# Phoenix keeps the FIRST copy of a span id and drops later copies (tested 2026-11-14 with the same
# span id sent twice: the first end time and attribute stayed). So a span is sent once, when it can
# no longer change, and state records how many model calls and turns are already sent.


@dataclass
class Progress:
    root: bool = False
    msgs: int = 0
    turns: int = 0
    spans: int = 0


def select(fp: FilePlan, prog: Progress, now_ns: int, settle_ns: int, wait_tool_ns: int = 600 * 10**9) -> tuple[list[SpanPlan], Progress]:
    """Spans safe to send now, and the progress after sending them. Order-preserving frontier.

    A model call is sent when a later record shows it finished (or settle seconds passed since its
    last line) AND its tool calls have results (or a later model call exists, or 10 minutes passed).
    A turn span is sent together with its first model call, so no call is ever an orphan; its end time is
    the one known at that moment and is NOT updated later (Phoenix keeps the first copy). A turn with
    no model call is sent once it is closed (a later turn exists) or quiet. The agent root is sent once.
    """
    out: list[SpanPlan] = []
    new = Progress(prog.root, prog.msgs, prog.turns, prog.spans)
    if fp.root and not new.root:
        out.append(fp.root)
    new.root = True
    flat_before = 0  # model calls before the current turn
    stop = False
    for ti, tp in enumerate(fp.turns):
        if stop:
            break
        if not tp.msgs:
            if ti >= new.turns and (ti + 1 < len(fp.turns) or now_ns - tp.turn.end >= settle_ns):
                out.append(tp.span)
                new.turns = ti + 1
            elif ti >= new.turns:
                stop = True
            continue
        for k, mp in enumerate(tp.msgs):
            idx = flat_before + k
            if idx < new.msgs:
                continue
            m = mp.msg
            age = now_ns - m.last_ts
            later_exists = ti + 1 < len(fp.turns) or k + 1 < len(tp.msgs)
            tools_done = all(sp.attrs.get("tool.has_result") is True for sp in mp.spans[1:])
            if (m.finished or age >= settle_ns) and (tools_done or later_exists or age >= wait_tool_ns):
                if ti >= new.turns:
                    out.append(tp.span)
                    new.turns = ti + 1
                out.extend(mp.spans)
                new.msgs = idx + 1
            else:
                stop = True
                break
        flat_before += len(tp.msgs)
    new.spans += len(out)
    return out, new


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
    """Returns (files, task_map). files: rel path -> progress record; task_map: Agent tool_use_id -> task id."""
    if not path.is_file():
        return {}, {}
    d = as_dict(json.loads(path.read_text(encoding="utf-8")))
    tm = {k: v for k, v in as_dict(d.get("task_map")).items() if isinstance(v, str)}
    return as_dict(d.get("files")), tm


def save_state(path: Path, files: dict[str, object], task_map: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"files": files, "task_map": task_map}), encoding="utf-8")
    tmp.replace(path)


def progress_of(rec: dict[str, object]) -> Progress:
    return Progress(rec.get("root") is True, as_int(rec.get("msgs")), as_int(rec.get("turns")), as_int(rec.get("spans")))


def build_parts(job: Job, cfg: Cfg, stats: Stats, task_map: dict[str, str]) -> FilePlan:
    p = parse_session(job.path, job.session_id, cfg, stats)
    if not job.is_sub:
        for t in p.turns:
            for m in t.msgs:
                for tu in m.tools:
                    if tu.name == "Agent":
                        task_map[tu.id] = t.task_id
        return plan_session(p, {}, "", "CHAIN", True)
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
    return plan_session(p, ra, f"subagent {atype} {job.path.stem.replace('agent-', '')[:8]}", "AGENT", False)


def build_plan(job: Job, cfg: Cfg, stats: Stats, task_map: dict[str, str]) -> list[SpanPlan]:
    """Every span of the file, in tree order (parents first)."""
    return build_parts(job, cfg, stats, task_map).flat()


ID_SALT = ""  # empty = the original ids. Phoenix drops a span whose ids it already holds, even under another project name,
# so a second project (a re-ingest that keeps the first) needs ids of its own: set a salt with --id-salt (2026-11-14, F35).


def span_id_of(rel: str, key: str) -> int:
    n = int.from_bytes(hashlib.sha256(f"{ID_SALT}|{rel}|{key}".encode() if ID_SALT else f"{rel}|{key}".encode()).digest()[:8], "big")
    return n or 1


def trace_id_of(rel: str, key: str = "root") -> int:
    raw = f"{ID_SALT}|trace|{rel}|{key}" if ID_SALT else f"trace|{rel}|{key}"
    return int.from_bytes(hashlib.sha256(raw.encode()).digest()[:16], "big") or 1


class Count503(logging.Handler):
    """Counts the exporter's own 'Service Unavailable' retry messages (Phoenix answers 503 when its queue is full)."""
    n = 0

    def emit(self, record: logging.LogRecord) -> None:
        if "Service Unavailable" in record.getMessage():
            Count503.n += 1


MIN_FREE_BYTES = 30 * 2**30
SEND_BATCH = 128  # spans per POST; Phoenix queues ingestion and answers 503 when behind
SEND_PAUSE = 0.15  # seconds after each successful POST
BACKOFF = (5, 15, 45)  # seconds after a failed POST (on top of the exporter's own retries)


def send(rel: str, plans: list[SpanPlan], endpoint: str, flush_every: int = 1000, project: str = PROJECT) -> int:
    """Send spans (one trace per file, deterministic ids). Returns spans the exporter reported as sent."""
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import ReadableSpan, SpanLimits, TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExportResult
    from opentelemetry.sdk.trace.id_generator import IdGenerator
    from opentelemetry.trace import NonRecordingSpan, SpanContext, Status, StatusCode, TraceFlags

    sent = [0]

    class Fixed(IdGenerator):
        nxt = 1
        tid = 1

        def generate_span_id(self) -> int:
            return Fixed.nxt

        def generate_trace_id(self) -> int:
            return Fixed.tid

    class Retrying(OTLPSpanExporter):
        def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
            for wait in BACKOFF:
                if super().export(spans) == SpanExportResult.SUCCESS:
                    sent[0] += len(spans)
                    time.sleep(SEND_PAUSE)
                    return SpanExportResult.SUCCESS
                time.sleep(wait)
            return SpanExportResult.FAILURE

    provider = TracerProvider(resource=Resource.create({"openinference.project.name": project, "service.name": project}),
                              span_limits=SpanLimits(max_span_attributes=100_000), id_generator=Fixed())
    provider.add_span_processor(BatchSpanProcessor(Retrying(endpoint=endpoint), max_queue_size=8192, max_export_batch_size=SEND_BATCH))
    tracer = provider.get_tracer("backfill_phoenix")
    for i, sp in enumerate(plans):
        ctx = None
        tid = trace_id_of(rel, sp.trace_key)
        Fixed.tid = tid
        if sp.parent_key is not None:
            parent = NonRecordingSpan(SpanContext(tid, span_id_of(rel, sp.parent_key), False, TraceFlags(TraceFlags.SAMPLED)))
            ctx = trace.set_span_in_context(parent)
        Fixed.nxt = span_id_of(rel, sp.key)
        s = tracer.start_span(sp.name, context=ctx, start_time=sp.start, attributes=dict(sp.attrs))
        if sp.error:
            s.set_status(Status(StatusCode.ERROR))
        s.end(end_time=sp.end)
        if (i + 1) % flush_every == 0:
            provider.force_flush(120_000)
    provider.force_flush(120_000)
    provider.shutdown()
    return sent[0]


@dataclass
class Totals:
    files: int = 0
    subs: int = 0
    planned: int = 0
    sent: int = 0
    held: int = 0
    skipped: int = 0
    stats: Stats = field(default_factory=Stats)
    biggest: tuple[str, int] = ("", 0)
    by_source: Counter[str] = field(default_factory=Counter)
    task_sessions: dict[str, set[str]] = field(default_factory=dict)
    task_turns: Counter[str] = field(default_factory=Counter)
    task_calls: Counter[str] = field(default_factory=Counter)


def run_round(a: argparse.Namespace, cfg: Cfg, files: dict[str, object], task_map: dict[str, str], tot: Totals) -> None:
    jobs = find_jobs(a.root, a.session, not a.no_subagents, a.subagents_only)
    if a.limit:
        jobs = jobs[: a.limit]
    now_ns = time.time_ns()
    for job in jobs:
        if shutil.disk_usage(Path.home()).free < MIN_FREE_BYTES:  # the only stop rule (operator 2026-11-14)
            print(f"STOP: free disk is below {MIN_FREE_BYTES // 2**30} GiB; rerun later, progress is saved")
            break
        rec = as_dict(files.get(job.rel))
        size = job.path.stat().st_size
        if rec.get("complete") is True and rec.get("size") == size and not a.force:
            tot.skipped += 1
            continue
        prog = Progress() if a.force else progress_of(rec)
        st = Stats()
        fp = build_parts(job, replace(cfg, final=now_ns - job.path.stat().st_mtime_ns >= 600 * 10**9), st, task_map)
        flat = fp.flat()
        chosen, new = select(fp, prog, now_ns, int(a.settle_seconds * 1e9))
        sent = 0
        if not a.dry_run:
            sent = send(job.rel, chosen, a.endpoint, project=a.project) if chosen else 0
            if sent == len(chosen):
                complete = new.msgs == sum(len(t.msgs) for t in fp.turns) and new.turns == len(fp.turns)
                files[job.rel] = {"complete": complete, "size": size, "sha": fingerprint(job.path), "root": new.root,
                                  "msgs": new.msgs, "turns": new.turns, "spans": new.spans}
            else:
                print(f"ERROR {job.rel[:8]}: exporter reported {sent} of {len(chosen)} spans; progress not advanced")
            save_state(a.state, files, task_map)
        tot.files += 1
        tot.planned += len(flat)
        tot.sent += sent
        tot.held += len(flat) - new.spans
        if len(flat) > tot.biggest[1]:
            tot.biggest = (job.rel[:12], len(flat))
        tot.stats.masked.update(st.masked)
        tot.stats.truncated += st.truncated
        tot.stats.deduped += st.deduped
        tot.stats.turns += st.turns
        tot.stats.msgs += st.msgs
        tot.stats.images_inlined += st.images_inlined
        tot.stats.images_path_only += st.images_path_only
        tot.stats.images_bytes += st.images_bytes
        tot.stats.images_bad += st.images_bad
        tot.stats.largest_cut = max(tot.stats.largest_cut, st.largest_cut)
        tot.stats.skipped.update(st.skipped)
        tot.stats.attach.update(st.attach)
        tot.stats.midturn += st.midturn
        tot.stats.notices += st.notices
        tot.stats.shortened += st.shortened
        tot.stats.exact_requests += st.exact_requests
        tot.stats.exact_attached += st.exact_attached
        tot.stats.exact_orphans += st.exact_orphans
        tot.stats.exact_tail.update(st.exact_tail)
        tot.stats.thinking_total += st.thinking_total
        tot.stats.thinking_text += st.thinking_text
        tot.stats.thinking_empty += st.thinking_empty
        if job.is_sub:
            tot.subs += 1
        for tp in fp.turns:
            tot.by_source[tp.turn.source] += 1
            if tp.turn.task_id:
                tot.task_sessions.setdefault(tp.turn.task_id, set()).add(job.session_id)
                tot.task_turns[tp.turn.task_id] += 1
                tot.task_calls[tp.turn.task_id] += len(tp.msgs)
        if not job.is_sub or a.verbose:
            print(f"{'sub' if job.is_sub else 'main'} {job.rel[:8]} planned={len(flat)} sent={sent} "
                  f"held_back={len(flat) - new.spans} "
                  f"deduped={st.deduped} truncated={st.truncated} masked={dict(st.masked)}")


def print_totals(tot: Totals) -> None:
    print(f"TOTAL files={tot.files} (subagent files={tot.subs}, skipped complete={tot.skipped}) "
          f"spans_planned={tot.planned} spans_sent={tot.sent} held_back={tot.held} "
          f"turns={tot.stats.turns} model_calls={tot.stats.msgs} deduped_lines={tot.stats.deduped} "
          f"truncated_fields={tot.stats.truncated} masked={dict(tot.stats.masked)} biggest={tot.biggest}")
    s = tot.stats
    print(f"EXPORT 503 answers seen by the exporter={Count503.n}")
    print(f"IMAGES inlined={s.images_inlined} path_only={s.images_path_only} undecodable={s.images_bad} decoded_bytes={s.images_bytes}")
    print(f"ATTACHMENT type|class counts={dict(s.attach.most_common())}")
    print(f"OWNER mid-turn messages rendered as turns={s.midturn}; agent results rendered={s.notices}; system lines shortened (full text in files)={s.shortened}")
    print(f"EXACT requests={s.exact_requests} attached_to_a_call={s.exact_attached} no_reply_spans={s.exact_orphans} "
          f"tail_entries_by_source={dict(s.exact_tail)}")
    print(f"THINKING blocks total={s.thinking_total} with_text={s.thinking_text} empty_signature_only={s.thinking_empty}")
    print(f"CUT fields={s.truncated} largest={s.largest_cut} chars; SKIPPED types (not turned into spans)={dict(s.skipped)}")
    n = sum(tot.by_source.values())
    if n:
        print("TURNS by task.id.source: " + ", ".join(f"{k}={v} ({v / n:.0%})" for k, v in tot.by_source.most_common()))
        print("TOP TASKS by model calls (task, sessions, turns, calls):")
        for tid, calls in tot.task_calls.most_common(10):
            print(f"  {tid} sessions={len(tot.task_sessions[tid])} turns={tot.task_turns[tid]} calls={calls}")


# ---------------------------------------------------------------- --reconcile: prove nothing was dropped
# Counts only. Two independent readings of the same files: a raw scan of the lines (no parse_session) and the
# attributes of the spans the tool would send. Any difference is a failure (exit 1).


@dataclass
class Counts:
    think_total: int = 0
    think_text: int = 0
    think_empty: int = 0
    refs: set[str] = field(default_factory=set)  # api-request ids
    blobs: set[str] = field(default_factory=set)  # api-request-blob hashes
    shapes: set[str] = field(default_factory=set)  # api-request-shape hashes
    sessions: set[str] = field(default_factory=set)  # sessions with any api-request* record
    files: int = 0  # files with any api-request* record
    tail: Counter[str] = field(default_factory=Counter)
    cut_without_pointer: int = 0


def scan_raw(path: Path, c: Counts, session_id: str) -> None:
    """Count straight from the lines. A thinking block repeated on two lines of one message counts once."""
    seen: set[tuple[str, str]] = set()
    any_req = False
    for line in path.open(encoding="utf-8", errors="replace"):
        if '"thinking"' in line:
            try:
                row = as_dict(json.loads(line))
            except json.JSONDecodeError:
                continue
            if row.get("type") == "assistant":
                m = as_dict(row.get("message"))
                for b in as_list(m.get("content")):
                    bd = as_dict(b)
                    if bd.get("type") != "thinking":
                        continue
                    key = (as_str(m.get("id")) or as_str(row.get("uuid")), json.dumps(bd, sort_keys=True))
                    if key in seen:
                        continue
                    seen.add(key)
                    c.think_total += 1
                    c.think_text += 1 if as_str(bd.get("thinking")) else 0
                    c.think_empty += 0 if as_str(bd.get("thinking")) else 1
        if REQ_LINE.match(line):
            try:
                row = as_dict(json.loads(line))
            except json.JSONDecodeError:
                continue
            t = row.get("type")
            any_req = True
            if t == "api-request":
                c.refs.add(as_str(row.get("id")))
            elif t == "api-request-blob":
                c.blobs.add(as_str(row.get("hash")))
            elif t == "api-request-shape":
                c.shapes.add(as_str(row.get("shapeHash")))
    if any_req:
        c.files += 1
        c.sessions.add(session_id)


def count_emitted(c: Counts, attrs: dict[str, AttrVal], session_id: str = "") -> None:
    """Count from one span's attributes (a planned span, or a span read back from Phoenix)."""
    saw_exact = False
    for k, v in attrs.items():
        if k.startswith("llm.output_messages.0.message.contents.") and k.endswith(".message_content.type") and v == "reasoning":
            txt = attrs.get(k.replace(".type", ".text"))
            c.think_total += 1
            if txt == NO_REASONING:
                c.think_empty += 1
            else:
                c.think_text += 1
        if isinstance(v, str) and "…[+" in v and "full text" not in v:
            c.cut_without_pointer += 1
    if attrs.get("input.source") == "exact":
        saw_exact = True
        c.refs.add(str(attrs.get("input.exact.ref", "")))
        c.shapes.add(str(attrs.get("input.exact.shape_hash", "")))
        hashes = str(attrs.get("input.exact.tail_hashes", "")).split(",") if attrs.get("input.exact.tail_hashes") else []
        sources = str(attrs.get("input.exact.tail_sources", "")).split(",") if attrs.get("input.exact.tail_sources") else []
        for h, src in zip(hashes, sources):
            c.tail[src] += 1
            if src == "blob":
                c.blobs.add(h)
    if saw_exact:
        c.sessions.add(session_id or str(attrs.get("session.id", "")))


def compare(label: str, raw: int, emit: int, diffs: list[str]) -> None:
    ok = raw == emit
    print(f"  {label}: transcript={raw} would_emit={emit} {'OK' if ok else 'DIFF'}")
    if not ok:
        diffs.append(label)


def reconcile_report(raw: Counts, emit: Counts) -> list[str]:
    diffs: list[str] = []
    compare("thinking blocks total", raw.think_total, emit.think_total, diffs)
    compare("thinking blocks with text", raw.think_text, emit.think_text, diffs)
    compare("thinking blocks empty (signature only)", raw.think_empty, emit.think_empty, diffs)
    compare("api-request records (distinct id)", len(raw.refs), len(emit.refs), diffs)
    compare("api-request-shape records (distinct hash)", len(raw.shapes), len(emit.shapes), diffs)
    compare("api-request-blob records (distinct hash)", len(raw.blobs), len(emit.blobs), diffs)
    compare("sessions with api-request* records", len(raw.sessions), len(emit.sessions), diffs)
    if emit.cut_without_pointer:
        print(f"  cut text without a pointer: {emit.cut_without_pointer} DIFF")
        diffs.append("cut text without pointer")
    return diffs


def rest_spans(endpoint: str, project: str) -> Iterator[dict[str, object]]:
    from urllib.error import HTTPError
    from urllib.parse import quote
    from urllib.request import urlopen
    base = endpoint.split("/v1/traces")[0]
    cursor = ""
    while True:
        url = f"{base}/v1/projects/{quote(project)}/spans?limit=500" + (f"&cursor={quote(cursor)}" if cursor else "")
        body = ""
        for wait in (0, *BACKOFF):
            time.sleep(wait)
            try:
                body = urlopen(url, timeout=60).read().decode("utf-8")
                break
            except HTTPError as e:
                if e.code != 503:
                    raise
        d = as_dict(json.loads(body)) if body else {}
        for sp in as_list(d.get("data")):
            yield as_dict(sp)
        cursor = as_str(d.get("next_cursor"))
        if not cursor:
            return


def count_phoenix(spans: Iterable[dict[str, object]], sessions: set[str]) -> tuple[Counts, int]:
    """Count the model-call spans Phoenix holds for these sessions. The REST span has the kind as its own
    field (span_kind), not inside attributes."""
    ph, n = Counts(), 0
    for sp in spans:
        at = {k: v for k, v in as_dict(sp.get("attributes")).items() if isinstance(v, (str, int, float, bool))}
        if as_str(at.get("session.id")) in sessions and as_str(sp.get("span_kind")) == "LLM":
            n += 1
            count_emitted(ph, at)
    return ph, n


def run_reconcile(a: argparse.Namespace, cfg: Cfg) -> int:
    """Dry run over every transcript under --root (subagent files included): sends and writes nothing."""
    jobs = find_jobs(a.root, a.session, not a.no_subagents, a.subagents_only)
    if a.limit:
        jobs = jobs[: a.limit]
    raw, emit = Counts(), Counts()
    st = Stats()
    task_map: dict[str, str] = {}
    sessions: set[str] = set()
    for job in jobs:
        sessions.add(job.session_id)
        scan_raw(job.path, raw, job.session_id)
        fp = build_parts(job, cfg, st, task_map)
        for sp in fp.flat():
            if sp.kind == "LLM":
                count_emitted(emit, sp.attrs, job.session_id)
            else:
                for v in sp.attrs.values():
                    if isinstance(v, str) and "…[+" in v and "full text" not in v:
                        emit.cut_without_pointer += 1
    print(f"RECONCILE files={len(jobs)} sessions={len(sessions)} (dry run, nothing sent or written)")
    diffs = reconcile_report(raw, emit)
    print(f"  exact requests: attached to a call={st.exact_attached} own no-reply span={st.exact_orphans}; "
          f"tail entries by source={dict(emit.tail)}; thinking lines repeated and counted once are not in either number")
    print(f"  files with api-request* records={raw.files}; cut fields={st.truncated}, shortened={st.shortened}")
    if a.verify_phoenix:
        ph, n = count_phoenix(rest_spans(a.endpoint, a.verify_phoenix), sessions)
        print(f"PHOENIX project={a.verify_phoenix} model-call spans of these sessions={n}")
        diffs += ["phoenix:" + d for d in reconcile_report(emit, ph)]
    print("RESULT " + ("OK: every count equal" if not diffs else f"FAIL: {diffs}"))
    return 1 if diffs else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="Keep the backup fresh without deleting: rsync -a <live>/ ~/Documents/agent-logs/claude-transcripts/ "
                                        "(or pass --sync-backup --live-root <live>). --root may be the live folder (read only).")
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--endpoint", default=DEFAULT_ENDPOINT)
    ap.add_argument("--project", default=PROJECT, help="Phoenix project name (use a scratch name for tests)")
    ap.add_argument("--state", type=Path, default=DEFAULT_STATE)
    ap.add_argument("--session", action="append", default=[], help="session id prefix (repeatable)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-subagents", action="store_true")
    ap.add_argument("--subagents-only", action="store_true")
    ap.add_argument("--max-chars", type=int, default=100_000, help="longer text is cut in the span; the full text goes to --text-dir")
    ap.add_argument("--text-dir", type=Path, default=TEXT_DIR)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-mask", action="store_true")
    ap.add_argument("--force", action="store_true", help="redo files from the start (Phoenix keeps the first copy of each span id, so this adds nothing)")
    ap.add_argument("--verbose", action="store_true", help="one line per subagent file too")
    ap.add_argument("--settle-seconds", type=float, default=30.0, help="hold back a model call or turn until this long after its last line")
    ap.add_argument("--watch", action="store_true", help="loop: read new lines, send, sleep")
    ap.add_argument("--interval", type=float, default=20.0)
    ap.add_argument("--sync-backup", action="store_true", help="before each round run rsync -a (no --delete) from --live-root into --root")
    ap.add_argument("--image-inline-kb", type=int, default=300, help="images up to this size go into the span as a data URI; larger ones keep the file path")
    ap.add_argument("--image-dir", type=Path, default=IMAGE_DIR)
    ap.add_argument("--live-root", type=Path, default=LIVE_ROOT)
    ap.add_argument("--reconcile", action="store_true", help="dry run over all transcripts: count what is in them against what would be sent, counts only")
    ap.add_argument("--verify-phoenix", default="", metavar="PROJECT", help="with --reconcile: also read this project back through REST and compare")
    ap.add_argument("--id-salt", default="", help="mix this text into every trace and span id. Needed for a second project that must hold the same data: "
                    "Phoenix drops a span whose ids it already holds, even under another project name. Keep the same salt for that project's watch.")
    a = ap.parse_args(argv)
    sys.modules[__name__].ID_SALT = a.id_salt
    cfg = Cfg(max_chars=a.max_chars, text_dir=a.text_dir, mask=not a.no_mask, image_dir=a.image_dir,
              write_images=not a.dry_run, inline_kb=a.image_inline_kb)
    if a.reconcile:
        return run_reconcile(a, Cfg(max_chars=a.max_chars, text_dir=a.text_dir, mask=not a.no_mask, image_dir=a.image_dir,
                                    write_images=False, inline_kb=a.image_inline_kb, final=True))
    files, task_map = load_state(a.state)
    logging.getLogger("opentelemetry").addHandler(Count503())
    while True:
        if a.sync_backup:
            subprocess.run(["rsync", "-a", f"{a.live_root}/", f"{a.root}/"], check=True)
        tot = Totals()
        run_round(a, cfg, files, task_map, tot)
        print_totals(tot) if not a.watch else print(
            f"round {time.strftime('%H:%M:%S')} files_with_work={tot.files} spans_sent={tot.sent} "
            f"held_back={tot.held} skipped_complete={tot.skipped}", flush=True)
        if not a.watch:
            return 0
        try:
            time.sleep(a.interval)
        except KeyboardInterrupt:
            print("stopped; every file was flushed at the end of its send")
            return 0


if __name__ == "__main__":
    sys.exit(main())
