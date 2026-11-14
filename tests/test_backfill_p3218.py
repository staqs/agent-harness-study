"""task: reasoning text and the exact request in Phoenix spans, plus the --reconcile counts."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import backfill_phoenix as b  # noqa: E402

FX = Path(__file__).resolve().parent / "fixtures" / "backfill"
USAGE = {"input_tokens": 1, "output_tokens": 1}


def assistant(ts: str, mid: str, blocks: list[dict[str, object]], **extra: object) -> dict[str, object]:
    row: dict[str, object] = {"type": "assistant", "timestamp": ts, "uuid": f"{mid}-{ts}",
                              "message": {"id": mid, "model": "claude-sonnet-5-5", "usage": USAGE, "content": blocks}}
    row.update(extra)
    return row


def user(ts: str, text: str) -> dict[str, object]:
    return {"type": "user", "timestamp": ts, "uuid": f"u-{ts}", "message": {"role": "user", "content": text}}


def write(tmp_path: Path, rows: list[dict[str, object]], name: str = "s1") -> b.Job:
    f = tmp_path / f"{name}.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return b.Job(f, f.name, name, False)


def plans_of(job: b.Job, tmp_path: Path, max_chars: int = 100_000) -> tuple[list[b.SpanPlan], b.Stats]:
    st = b.Stats()
    cfg = b.Cfg(max_chars=max_chars, text_dir=tmp_path / "text", write_images=True)
    return b.build_plan(job, cfg, st, {}), st


def llms(plans: list[b.SpanPlan]) -> list[b.SpanPlan]:
    return [p for p in plans if p.name == "llm_request"]


def parts(a: dict[str, b.AttrVal], prefix: str = "llm.output_messages.0.message.contents") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    i = 0
    while f"{prefix}.{i}.message_content.type" in a:
        out.append((str(a[f"{prefix}.{i}.message_content.type"]), str(a[f"{prefix}.{i}.message_content.text"])))
        i += 1
    return out


def reasoning_rows(tmp_path: Path) -> b.Job:
    return write(tmp_path, [
        user("2026-11-01T10:00:01.000Z", "go"),
        assistant("2026-11-01T10:00:02.000Z", "mA", [{"type": "thinking", "thinking": "think one", "signature": "s"}]),
        assistant("2026-11-01T10:00:02.100Z", "mA", [{"type": "thinking", "thinking": "", "signature": "s"}]),
        assistant("2026-11-01T10:00:02.200Z", "mA", [{"type": "text", "text": "the reply"}]),
        assistant("2026-11-01T10:00:02.300Z", "mA", [{"type": "tool_use", "id": "t1", "name": "Read", "input": {}}]),
        assistant("2026-11-01T10:00:03.000Z", "mB", [{"type": "thinking", "thinking": "", "signature": "s"}]),
        assistant("2026-11-01T10:00:03.100Z", "mB", [{"type": "text", "text": "reply b"}]),
        assistant("2026-11-01T10:00:04.000Z", "mC", [{"type": "text", "text": "no thinking"}]),
    ])


def test_reasoning_is_a_native_reasoning_part_per_block(tmp_path: Path) -> None:
    plans, _ = plans_of(reasoning_rows(tmp_path), tmp_path)
    a, bb, c = [p.attrs for p in llms(plans)]
    assert parts(a) == [("reasoning", "think one"), ("reasoning", b.NO_REASONING), ("text", "the reply")]
    assert a["llm.output_messages.0.message.tool_calls.0.tool_call.function.name"] == "Read"
    assert parts(bb) == [("reasoning", b.NO_REASONING), ("text", "reply b")]
    assert parts(c) == [] and c["llm.output_messages.0.message.content"] == "no thinking"
    assert (a["thinking.with_text"], a["thinking.empty"]) == (1, 1)
    assert (bb["thinking.with_text"], bb["thinking.empty"]) == (0, 1)
    assert a["thinking.value"] == "think one"  # the searchable attribute stays


def test_reasoning_counts_in_stats(tmp_path: Path) -> None:
    _, st = plans_of(reasoning_rows(tmp_path), tmp_path)
    assert (st.thinking_total, st.thinking_text, st.thinking_empty) == (3, 1, 2)


def test_reasoning_text_is_masked_and_long_text_keeps_a_pointer(tmp_path: Path) -> None:
    secret = "sk-" + "a1B2c3D4" * 4
    long_text = "x" * 50
    job = write(tmp_path, [
        user("2026-11-01T10:00:01.000Z", "go"),
        assistant("2026-11-01T10:00:02.000Z", "mA", [{"type": "thinking", "thinking": f"key {secret}", "signature": "s"}]),
        assistant("2026-11-01T10:00:02.100Z", "mA", [{"type": "thinking", "thinking": long_text, "signature": "s"}]),
    ])
    plans, st = plans_of(job, tmp_path, max_chars=20)
    got = parts(llms(plans)[0].attrs)
    assert secret not in got[0][1] and "[masked:sk]" in got[0][1]
    assert got[1][0] == "reasoning" and "full text in" in got[1][1] and st.truncated == 1
    assert any((tmp_path / "text").rglob("*thinking1.txt"))


# ---------------------------------------------------------------- exact request

SECRET = "sk-" + "Zq9Xw3Lm" * 4


def sha(s: str) -> str:
    import hashlib
    return hashlib.sha256(s.encode()).hexdigest()


H_USER = sha('{"content":"first typed prompt","role":"user"}')  # a transcript message, hashed by hand
H_BLOB = sha("blob-body-hash")  # any 64-hex name: a blob record carries its own hash
H_GONE = sha("stored nowhere")


def exact_rows() -> list[dict[str, object]]:
    return [
        {"type": "api-request-shape", "timestamp": "2026-11-01T10:00:00.500Z", "shapeHash": "shp1",
         "shape": {"system": [{"type": "text", "text": f"You are helpful. key {SECRET}"}],
                   "tools": [{"name": "Read", "description": "reads"}, {"name": "Bash", "description": "runs"}]}},
        user("2026-11-01T10:00:01.000Z", "first typed prompt"),
        {"type": "api-request-blob", "sessionId": "s1", "hash": H_BLOB,
         "message": {"role": "user", "content": [{"type": "text", "text": f"reminder with token {SECRET}"}]}},
        {"type": "api-request", "timestamp": "2026-11-01T10:00:01.500Z", "id": "rq1", "querySource": "repl_main_thread",
         "shapeHash": "shp1", "params": {"model": "claude-sonnet-5-5", "max_tokens": 10}, "keep": 2,
         "tail": [H_USER, H_BLOB, H_GONE], "cacheControl": [{"path": ["system", 0], "value": {"type": "ephemeral"}}],
         "requestDigest": "dg1"},
        assistant("2026-11-01T10:00:02.000Z", "mA", [{"type": "text", "text": "answer a"}], requestRef="rq1"),
        {"type": "api-request", "timestamp": "2026-11-01T10:00:03.000Z", "id": "rq2", "querySource": "sdk",
         "shapeHash": "shp1", "params": {"model": "claude-sonnet-5-5"}, "keep": 0, "tail": [], "cacheControl": [],
         "requestDigest": "dg2"},
        assistant("2026-11-01T10:00:04.000Z", "mB", [{"type": "text", "text": "answer b"}]),
    ]


def test_message_hash_matches_a_hand_computed_hash() -> None:
    assert b.message_hash("user", "first typed prompt") == H_USER


def test_exact_request_replaces_the_rebuilt_input(tmp_path: Path) -> None:
    plans, st = plans_of(write(tmp_path, exact_rows()), tmp_path)
    a, orphan, bb = [p.attrs for p in llms(plans)]  # the unanswered request sits between the two replies
    assert a["input.source"] == "exact" and a["input.exact.ref"] == "rq1"
    assert a["llm.input_messages.0.message.role"] == "system"
    head = str(a["llm.input_messages.0.message.content"])
    assert "claude-sonnet-5-5" in head and "keep: 2" in head and "request digest: dg1" in head
    assert "system 1 block(s)" in head and "tools 2: Read, Bash" in head and "shp1" in head
    assert [a[f"llm.input_messages.{i}.message.role"] for i in (1, 2, 3)] == ["user", "user", "user"]
    assert "first typed prompt" in str(a["llm.input_messages.1.message.content"]) and "· transcript]" in str(a["llm.input_messages.1.message.content"])
    assert "· blob]" in str(a["llm.input_messages.2.message.content"])
    assert H_GONE in str(a["llm.input_messages.3.message.content"]) and "· unresolved]" in str(a["llm.input_messages.3.message.content"])
    assert (a["input.exact.tail_total"], a["input.exact.tail_blob"], a["input.exact.tail_transcript"], a["input.exact.tail_unresolved"]) == (3, 1, 1, 1)
    assert "input.rebuilt_value" in a
    assert bb["input.source"] == "rebuilt" and "input.rebuilt_value" not in bb  # a call with no api-request record
    assert orphan["request.no_reply"] is True and orphan["input.source"] == "exact"
    assert orphan["llm.token_count.total"] == 0
    assert (st.exact_requests, st.exact_attached, st.exact_orphans) == (2, 1, 1)
    assert dict(st.exact_tail) == {"transcript": 1, "blob": 1, "unresolved": 1}


def test_exact_request_masks_secrets_and_saves_shape_files(tmp_path: Path) -> None:
    plans, _ = plans_of(write(tmp_path, exact_rows()), tmp_path)
    a = llms(plans)[0].attrs
    blob_line = str(a["llm.input_messages.2.message.content"])
    assert SECRET not in blob_line and "[masked:sk]" in blob_line
    assert SECRET not in str(a["input.value"])
    system = (tmp_path / "text" / "_shapes" / "shp1-system.txt").read_text()
    assert SECRET not in system and "[masked:sk]" in system
    assert "Bash" in (tmp_path / "text" / "_shapes" / "shp1-tools.json").read_text()
    assert str(tmp_path / "text" / "_shapes" / "shp1-system.txt") in str(a["llm.input_messages.0.message.content"])


def test_exact_request_dry_run_writes_nothing(tmp_path: Path) -> None:
    st = b.Stats()
    cfg = b.Cfg(text_dir=tmp_path / "text", write_images=False)
    plans = b.build_plan(write(tmp_path, exact_rows()), cfg, st, {})
    assert "full text not saved" in str(llms(plans)[0].attrs["llm.input_messages.0.message.content"])
    assert not (tmp_path / "text").exists()


def test_a_repeated_thinking_line_counts_once(tmp_path: Path) -> None:
    dup = {"type": "thinking", "thinking": "", "signature": "same-signature"}
    job = write(tmp_path, [
        user("2026-11-01T10:00:01.000Z", "go"),
        assistant("2026-11-01T10:00:02.000Z", "mA", [dup]),
        assistant("2026-11-01T10:00:02.100Z", "mA", [dup]),  # the same line written twice
        assistant("2026-11-01T10:00:02.200Z", "mA", [{"type": "thinking", "thinking": "t", "signature": "other"}]),
    ])
    plans, st = plans_of(job, tmp_path)
    assert (st.thinking_total, st.thinking_text, st.thinking_empty) == (2, 1, 1)
    assert llms(plans)[0].attrs["thinking.blocks"] == 2


# ---------------------------------------------------------------- --reconcile and the live watch


def reconcile_root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / "sess-sub" / "subagents").mkdir(parents=True)
    rows = exact_rows() + [
        assistant("2026-11-01T10:00:05.000Z", "mT", [{"type": "thinking", "thinking": "deep thought", "signature": "k1"}]),
        assistant("2026-11-01T10:00:05.100Z", "mT", [{"type": "thinking", "thinking": "", "signature": "k2"}]),
        assistant("2026-11-01T10:00:05.200Z", "mT", [{"type": "thinking", "thinking": "", "signature": "k2"}]),  # repeated line
    ]
    (root / "main.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (root / "sess-sub" / "subagents" / "agent-x.jsonl").write_text("".join(json.dumps(r) + "\n" for r in exact_rows()))
    return root


def test_reconcile_counts_agree_and_include_subagents(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cap = capsys
    rc = b.main(["--reconcile", "--root", str(reconcile_root(tmp_path)), "--text-dir", str(tmp_path / "t")])
    out = cap.readouterr().out
    assert rc == 0 and "RESULT OK" in out
    assert "thinking blocks total: transcript=2 would_emit=2 OK" in out
    assert "thinking blocks with text: transcript=1 would_emit=1 OK" in out
    assert "api-request records (distinct id): transcript=2 would_emit=2 OK" in out  # same ids in both files: distinct
    assert "api-request-blob records (distinct hash): transcript=1 would_emit=1 OK" in out
    assert "api-request-shape records (distinct hash): transcript=1 would_emit=1 OK" in out
    assert "sessions with api-request* records: transcript=2 would_emit=2 OK" in out  # main + the subagent's parent
    assert not (tmp_path / "t").exists()  # a dry run writes nothing


def test_reconcile_report_names_every_difference() -> None:
    raw, emit = b.Counts(think_total=3, think_text=2, think_empty=1, refs={"a", "b"}), b.Counts(think_total=2, think_text=2, refs={"a"})
    diffs = b.reconcile_report(raw, emit)
    assert "thinking blocks total" in diffs and "thinking blocks empty (signature only)" in diffs
    assert "api-request records (distinct id)" in diffs and "thinking blocks with text" not in diffs


def test_reconcile_fails_when_a_request_would_be_dropped(tmp_path: Path) -> None:
    raw, emit = b.Counts(), b.Counts()
    job = write(tmp_path, exact_rows())
    b.scan_raw(job.path, raw, "s1")
    plans, _ = plans_of(job, tmp_path)
    for sp in plans:
        if sp.kind == "LLM" and sp.attrs.get("input.exact.ref") != "rq2":  # forget the unanswered request
            b.count_emitted(emit, sp.attrs, "s1")
    assert "api-request records (distinct id)" in b.reconcile_report(raw, emit)


def test_trailing_request_waits_until_the_file_is_final(tmp_path: Path) -> None:
    rows = exact_rows()[:5] + [exact_rows()[5]]  # ends with rq2 and no later assistant record
    job = write(tmp_path, rows)
    st = b.Stats()
    live = b.build_plan(job, b.Cfg(text_dir=tmp_path / "t"), st, {})
    assert st.exact_orphans == 0 and len(llms(live)) == 1
    st2 = b.Stats()
    done = b.build_plan(job, b.Cfg(text_dir=tmp_path / "t", final=True), st2, {})
    assert st2.exact_orphans == 1 and len(llms(done)) == 2


def test_watch_new_block_carries_reasoning_and_exact_request(tmp_path: Path) -> None:
    rows = exact_rows()
    f = tmp_path / "w.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows[:5]))
    job = b.Job(f, "w.jsonl", "w", False)
    far = b.to_ns("2026-11-01T12:00:00.000Z")
    settle = 30 * 10**9
    fp1 = b.build_parts(job, b.Cfg(text_dir=tmp_path / "t"), b.Stats(), {})
    out1, prog = b.select(fp1, b.Progress(), far, settle)
    assert sum(1 for s in out1 if s.kind == "LLM") == 1
    grown = rows + [
        {"type": "api-request", "timestamp": "2026-11-01T10:00:06.000Z", "id": "rq3", "querySource": "repl_main_thread",
         "shapeHash": "shp1", "params": {"model": "claude-sonnet-5-5"}, "keep": 3, "tail": [], "cacheControl": [], "requestDigest": "dg3"},
        assistant("2026-11-01T10:00:07.000Z", "mN", [{"type": "thinking", "thinking": "late thought", "signature": "z"},
                                                    {"type": "text", "text": "late reply"}], requestRef="rq3"),
        user("2026-11-01T10:00:09.000Z", "next"),
    ]
    f.write_text("".join(json.dumps(r) + "\n" for r in grown))
    fp2 = b.build_parts(job, b.Cfg(text_dir=tmp_path / "t"), b.Stats(), {})
    out2, _ = b.select(fp2, prog, far, settle)
    new = [s for s in out2 if s.name == "llm_request" and s.attrs.get("message.id") == "mN"]
    assert len(new) == 1
    assert parts(new[0].attrs)[0] == ("reasoning", "late thought")
    assert new[0].attrs["input.source"] == "exact" and new[0].attrs["input.exact.ref"] == "rq3"


def test_phoenix_side_count_reads_the_rest_span_shape(tmp_path: Path) -> None:
    plans, _ = plans_of(write(tmp_path, exact_rows() + [
        assistant("2026-11-01T10:00:05.000Z", "mT", [{"type": "thinking", "thinking": "t1", "signature": "k"}])]), tmp_path)
    # what the REST API returns: flat attributes, and the span kind in its own field (not in attributes)
    rest = [{"span_kind": sp.kind, "attributes": {k: v for k, v in sp.attrs.items() if k != "openinference.span.kind"}}
            for sp in plans]
    ph, n = b.count_phoenix(rest, {"s1"})
    assert n == 4 and ph.think_text == 1 and ph.refs == {"rq1", "rq2"} and len(ph.blobs) == 1
    assert b.count_phoenix(rest, {"other"})[1] == 0
