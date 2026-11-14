import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import backfill_phoenix as b  # noqa: E402
import harness_log as h  # noqa: E402

FX = Path(__file__).resolve().parent / "fixtures" / "backfill"
CFG = b.Cfg()


def plan_main(cfg: b.Cfg = CFG) -> tuple[list[b.SpanPlan], b.Stats, dict[str, str]]:
    st = b.Stats()
    tm: dict[str, str] = {}
    job = b.Job(FX / "sess-1.jsonl", "sess-1.jsonl", "sess-1", False)
    return b.build_plan(job, cfg, st, tm), st, tm


def llm_sums(plans: list[b.SpanPlan]) -> dict[str, int]:
    keys = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_creation_tokens")
    out = {k: 0 for k in keys}
    for p in plans:
        if p.name == "llm_request":
            for k in keys:
                v = p.attrs[k]
                assert isinstance(v, int)
                out[k] += v
    return out


def test_span_counts_and_dedupe() -> None:
    plans, st, _ = plan_main()
    names = [p.name for p in plans]
    assert names.count("llm_request") == 3  # msg_A has 5 lines, msg_B 2, msg_C 1
    assert names.count("interaction") == 2
    assert names.count("tool Read") == 1 and names.count("tool Agent") == 1
    assert len(plans) == 7  # no session root: one trace per turn
    assert st.deduped == 5  # 8 assistant lines - 3 messages


def test_tokens_match_harness_log() -> None:
    plans, _, _ = plan_main()
    sums = llm_sums(plans)
    assert sums == {"input_tokens": 22, "output_tokens": 220, "cache_read_tokens": 6000, "cache_creation_tokens": 200}
    ref = h.scan_session(FX / "sess-1.jsonl").tokens["claude-sonnet-5-5"]
    assert sums["input_tokens"] == ref["input_tokens"]
    assert sums["output_tokens"] == ref["output_tokens"]
    assert sums["cache_read_tokens"] == ref["cache_read_input_tokens"]
    assert sums["cache_creation_tokens"] == ref["cache_creation_input_tokens"]


def test_llm_span_openinference_fields() -> None:
    plans, _, _ = plan_main()
    a = next(p for p in plans if p.name == "llm_request").attrs
    assert a["openinference.span.kind"] == "LLM"
    assert a["llm.token_count.prompt"] == 10 + 1000 + 200
    assert a["llm.token_count.completion"] == 100
    assert a["llm.token_count.total"] == 1310
    assert a["llm.token_count.prompt_details.cache_read"] == 1000
    assert a["llm.model_name"] == "claude-sonnet-5-5"
    assert a["context.prior_messages"] == 0
    assert a["llm.output_messages.0.message.tool_calls.0.tool_call.function.name"] == "Read"
    assert a["llm.output_messages.0.message.tool_calls.1.tool_call.function.name"] == "Agent"
    # inputs: typed text plus the two attachments
    assert a["llm.input_messages.0.message.role"] == "user"
    assert a["llm.input_messages.1.message.role"] == "system"  # injected attachment, not conversation
    assert "attachment:skill_listing" in str(a["llm.input_messages.2.message.content"])
    assert a["attachment.count"] == 2 and a["attachment.types"] == "date,skill_listing"
    assert a["thinking.value"] == "I should read the file\n" or a["thinking.value"] == "I should read the file"
    assert a["thinking.blocks"] == 2


def test_empty_thinking_not_stored() -> None:
    plans, _, _ = plan_main()
    llms = [p for p in plans if p.name == "llm_request"]
    assert llms[1].attrs["thinking.value"] == "(not stored by Claude Code)"
    assert llms[1].attrs["context.prior_messages"] == 1
    # tool results are the new input of the next call
    assert "tool_result:toolu_R" in str(llms[1].attrs["input.value"])


def test_tool_spans_result_and_error() -> None:
    plans, _, _ = plan_main()
    read = next(p for p in plans if p.name == "tool Read")
    assert read.attrs["tool_use_id"] == "toolu_R" and read.attrs["output.value"] == "file body"
    assert read.attrs["tool.is_error"] is False and not read.error
    ag = next(p for p in plans if p.name == "tool Agent")
    assert ag.error and ag.attrs["output.value"] == "agent failed"  # list-of-blocks result
    assert read.attrs["openinference.span.kind"] == "TOOL"


def test_times_never_inverted_and_parents_valid() -> None:
    plans, _, _ = plan_main()
    for i, p in enumerate(plans):
        assert p.end >= p.start > 0
        assert p.parent_key is None or p.parent_key in {q.key for q in plans[:i]}


def test_task_named_and_carried() -> None:
    plans, _, tm = plan_main()
    turns = [p for p in plans if p.name == "interaction"]
    assert turns[0].attrs["task.id"] == "task" and turns[0].attrs["task.id.source"] == "named"
    assert turns[1].attrs["task.id"] == "task" and turns[1].attrs["task.id.source"] == "carried"
    assert next(p for p in plans if p.name == "tool Read").attrs["task.id"] == "task"
    assert tm == {"toolu_AG": "task"}


def test_subagent_trace_inherits_task() -> None:
    _, _, tm = plan_main()
    sp = FX / "sess-1/subagents/agent-abc123.jsonl"
    meta = b.as_dict(__import__("json").loads(sp.with_suffix(".meta.json").read_text()))
    job = b.Job(sp, "sess-1/subagents/agent-abc123.jsonl", "sess-1", True, meta)
    plans = b.build_plan(job, CFG, b.Stats(), tm)
    root = plans[0]
    assert root.name == "subagent Explore abc123" and root.attrs["openinference.span.kind"] == "AGENT"
    assert root.attrs["parent.tool_use_id"] == "toolu_AG" and root.attrs["parent.session.id"] == "sess-1"
    assert root.attrs["task.id"] == "task" and root.attrs["task.id.source"] == "inherited"
    assert len(plans) == 3
    turn = plans[1]
    assert turn.attrs["task.id.source"] == "inherited"


def test_truncation_keeps_original_length() -> None:
    plans, st, _ = plan_main(b.Cfg(max_chars=5, text_dir=Path('/nonexistent-not-written')))
    read = next(p for p in plans if p.name == "tool Read")
    assert str(read.attrs["output.value"]).startswith("file ") and "…[+4 chars, full text" in str(read.attrs["output.value"])
    assert read.attrs["output.value.chars"] == len("file body")
    assert st.truncated > 0


def test_masking_shapes_and_counts() -> None:
    st = b.Stats()
    secrets = {
        "sk": "sk-" + "a1b2c3d4" * 3,
        "cfat": "cfat_" + "Zz9" * 6,
        "resend": "re_" + "Ab1" * 8,
        "github": "ghp_" + "x" * 24,
        "jwt": "eyJ" + "a" * 12 + "." + "b" * 12 + "." + "c" * 12,
        "bearer": "Bearer " + "q" * 30,
        "age_key": "AGE-SECRET-KEY-" + "1ABC" * 8,
        "stripe": "sk_" + "live_" + "A" * 12,
    }
    text = " | ".join(secrets.values()) + " | DB_PASSWORD=hunter2hunter2 | -----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----"
    out = b.mask_text(text, st)
    for v in secrets.values():
        assert v not in out
    assert "hunter2hunter2" not in out and "AAAA" not in out
    for shape in [*secrets, "assign", "private_key"]:
        assert st.masked[shape] >= 1, shape
    # a variable reference is not a secret
    st2 = b.Stats()
    assert b.mask_text("API_TOKEN=$API_TOKEN", st2) == "API_TOKEN=$API_TOKEN" and not st2.masked


def test_no_mask_flag() -> None:
    st = b.Stats()
    t = b.clip(b.Cfg(mask=False), st, "DB_PASSWORD=hunter2hunter2")
    assert "hunter2" in t.text and not st.masked


def grown_plan(tmp_path: Path, n_lines: int) -> b.FilePlan:
    lines = (FX / "sess-1.jsonl").read_text().splitlines(keepends=True)[:n_lines]
    f = tmp_path / "sess-1.jsonl"
    f.write_text("".join(lines))
    job = b.Job(f, "sess-1.jsonl", "sess-1", False)
    return b.build_parts(job, CFG, b.Stats(), {})


def test_growing_file_each_span_sent_once(tmp_path: Path) -> None:
    now = b.to_ns("2026-11-01T10:00:10.000Z")  # 3 s after msg_B... first run sees 11 lines
    settle = 30 * 10**9
    fp1 = grown_plan(tmp_path, 11)  # up to the Agent tool_result: msg_A finished, msg_B not yet written
    out1, prog1 = b.select(fp1, b.Progress(), now, settle)
    keys1 = [s.key for s in out1]
    assert keys1[0].startswith("turn:") and "llm:msg_A" in keys1  # the turn span goes with its first call
    assert prog1.msgs == 1 and prog1.turns == 1  # turn 2 not yet seen
    fp2 = grown_plan(tmp_path, 100)  # whole file
    later = b.to_ns("2026-11-01T11:00:00.000Z")
    out2, prog2 = b.select(fp2, prog1, later, settle)
    keys2 = [s.key for s in out2]
    assert not set(keys1) & set(keys2)  # nothing sent twice
    assert sorted(keys1 + keys2) == sorted(s.key for s in fp2.flat())  # and nothing lost
    assert prog2.msgs == 3 and prog2.turns == 2


def test_streaming_message_waits_for_settle(tmp_path: Path) -> None:
    fp = grown_plan(tmp_path, 9)  # msg_A still streaming: its last line is the last record
    just_after = b.to_ns("2026-11-01T10:00:04.000Z")
    out, prog = b.select(fp, b.Progress(), just_after, 30 * 10**9)
    assert out == [] and prog.msgs == 0
    out, prog = b.select(fp, prog, just_after + 40 * 10**9, 30 * 10**9)  # 30 s passed, but a tool has no result
    assert prog.msgs == 0  # waits for tool results until a later call exists or 10 min pass
    out, prog = b.select(fp, prog, just_after + 700 * 10**9, 30 * 10**9)
    assert prog.msgs == 1


def test_span_ids_are_deterministic() -> None:
    assert b.span_id_of("a.jsonl", "llm:x") == b.span_id_of("a.jsonl", "llm:x")
    assert b.span_id_of("a.jsonl", "llm:x") != b.span_id_of("b.jsonl", "llm:x")
    assert 0 < b.trace_id_of("a.jsonl") < 2**128


def test_one_trace_per_turn_and_no_orphans(tmp_path: Path) -> None:
    plans, _, _ = plan_main()
    turns = [p for p in plans if p.name == "interaction"]
    assert turns[0].trace_key != turns[1].trace_key and all(t.parent_key is None for t in turns)
    by_key = {p.key: p for p in plans}
    for p in plans:  # every span shares its parent's trace
        if p.parent_key:
            assert by_key[p.parent_key].trace_key == p.trace_key
    assert b.trace_id_of("a", "turn:1") != b.trace_id_of("a", "turn:2")
    # no selection ever sends a child whose parent was not sent in the same or an earlier selection
    fp = grown_plan(tmp_path, 100)
    sent_keys: set[str] = set()
    prog = b.Progress()
    for now in ("2026-11-01T10:00:04.000Z", "2026-11-01T10:00:20.000Z", "2026-11-01T10:30:00.000Z", "2026-11-01T12:00:00.000Z"):
        out, prog = b.select(fp, prog, b.to_ns(now), 30 * 10**9)
        sent_keys |= {x.key for x in out}
        for x in out:
            assert x.parent_key is None or x.parent_key in sent_keys


PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="


def image_session(tmp_path: Path) -> Path:
    import json
    rows = [
        {"type": "user", "timestamp": "2026-11-01T10:00:01.000Z", "uuid": "u1", "message": {"role": "user", "content": [
            {"type": "text", "text": "look at this"}, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG_B64}}]}},
        {"type": "assistant", "timestamp": "2026-11-01T10:00:02.000Z", "message": {"id": "m1", "model": "claude-sonnet-5-5", "usage": {}, "content": [
            {"type": "tool_use", "id": "toolu_I", "name": "Read", "input": {}}]}},
        {"type": "user", "timestamp": "2026-11-01T10:00:03.000Z", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "toolu_I", "content": [
                {"type": "text", "text": "caption text"},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG_B64}}]}]}},
        {"type": "assistant", "timestamp": "2026-11-01T10:00:04.000Z", "message": {"id": "m2", "model": "claude-sonnet-5-5", "usage": {}, "content": [{"type": "text", "text": "ok"}]}},
    ]
    f = tmp_path / "img.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return f


def test_images_decoded_inlined_and_text_kept(tmp_path: Path) -> None:
    f = image_session(tmp_path)
    st = b.Stats()
    cfg = b.Cfg(image_dir=tmp_path / "imgs", write_images=True)
    job = b.Job(f, "img.jsonl", "img", False)
    plans = b.build_plan(job, cfg, st, {})
    assert st.images_inlined == 2 and st.images_path_only == 0
    saved = sorted((tmp_path / "imgs" / "img").iterdir())
    assert [x.name for x in saved] == ["toolu_I-0.png", "user-0.png"]
    assert saved[0].read_bytes()[:4] == b"\x89PNG"
    assert (tmp_path / "imgs" / "img").stat().st_mode & 0o777 == 0o700
    tool = next(p for p in plans if p.name == "tool Read")
    out = str(tool.attrs["output.value"])
    assert out.startswith("caption text\n[image: ") and "toolu_I-0.png" in out and tool.attrs["output.images"] == 1
    llms = [p for p in plans if p.name == "llm_request"]
    a = llms[1].attrs  # second call: its new input is the tool result (text part + image part)
    assert a["llm.input_messages.0.message.contents.0.message_content.type"] == "text"
    assert "caption text" in str(a["llm.input_messages.0.message.contents.0.message_content.text"])
    assert a["llm.input_messages.0.message.contents.1.message_content.type"] == "image"
    assert str(a["llm.input_messages.0.message.contents.1.message_content.image.image.url"]).startswith("data:image/png;base64,")
    first = llms[0].attrs  # the pasted user image
    assert any(k.endswith("message_content.image.image.url") for k in first)
    # idempotent rerun
    mtime = saved[0].stat().st_mtime_ns
    b.build_plan(job, cfg, b.Stats(), {})
    assert saved[0].stat().st_mtime_ns == mtime


def test_large_image_is_path_only_and_dry_run_writes_nothing(tmp_path: Path) -> None:
    f = image_session(tmp_path)
    st = b.Stats()
    job = b.Job(f, "img.jsonl", "img", False)
    cfg = b.Cfg(image_dir=tmp_path / "imgs2", write_images=False, inline_kb=0)
    plans = b.build_plan(job, cfg, st, {})
    assert st.images_inlined == 0 and st.images_path_only == 2 and not (tmp_path / "imgs2").exists()
    llm = [p for p in plans if p.name == "llm_request"][1]
    url = str(llm.attrs["llm.input_messages.0.message.contents.1.message_content.image.image.url"])
    assert url.startswith("file://") and "toolu_I-0.png" in url


def test_cut_text_is_saved_in_full(tmp_path: Path) -> None:
    cfg = b.Cfg(max_chars=5, text_dir=tmp_path / "text", write_images=True)
    st = b.Stats()
    job = b.Job(FX / "sess-1.jsonl", "sess-1.jsonl", "sess-1", False)
    plans = b.build_plan(job, cfg, st, {})
    read = next(p for p in plans if p.name == "tool Read")
    assert read.attrs["output.value.chars"] == 9
    saved = tmp_path / "text" / "sess-1" / "toolu_R-result.txt"
    assert saved.read_text() == "file body" and (tmp_path / "text").stat().st_mode & 0o777 == 0o700
    assert str(saved) in str(read.attrs["output.value"])
    assert st.largest_cut >= 9


def test_skipped_types_are_counted() -> None:
    _, st, _ = plan_main()
    assert st.skipped["record:queue-operation"] == 1  # the fixture has one queue-operation line


def test_turn_ends_at_last_work_not_at_next_prompt() -> None:
    plans, _, _ = plan_main()
    t1, t2 = [p for p in plans if p.name == "interaction"]
    assert t1.end == b.to_ns("2026-11-01T10:00:07.100Z")  # last model call line, not the 10:01:00 prompt
    assert t1.attrs["idle_before_ms"] == 0
    assert t2.attrs["idle_before_ms"] == 52900  # 10:01:00.000 minus 10:00:07.100
    msg_b = [p for p in plans if p.name == "llm_request"][1]
    assert msg_b.end == b.to_ns("2026-11-01T10:00:07.100Z")


def test_environment_attachment_is_one_line() -> None:
    a = {"type": "environment", "snapshot": {"workingDirectory": "/new"},
         "changes": [{"field": "workingDirectory", "from": "/old"}, {"field": "shell", "from": "sh"}]}
    assert b.attachment_text(a) == "cwd: /new (was /old) [shell changed]"
    assert b.attachment_text({"type": "environment", "snapshot": {"workingDirectory": "/x"}}) == "cwd: /x"


def attach_session(tmp_path: Path) -> Path:
    import json
    def att(ts: str, uid: str, a: dict[str, object]) -> dict[str, object]:
        return {"type": "attachment", "timestamp": ts, "uuid": uid, "attachment": a}
    def asst(ts: str, mid: str) -> dict[str, object]:
        return {"type": "assistant", "timestamp": ts, "message": {"id": mid, "model": "m", "usage": {}, "content": [{"type": "text", "text": "r"}]}}
    rows = [
        {"type": "user", "timestamp": "2026-11-01T10:00:00.000Z", "uuid": "u0", "message": {"role": "user", "content": "first task"}},
        att("2026-11-01T10:00:01.000Z", "a1", {"type": "session_context", "context": "line one\nreach me at someone" + "@example.com\nmore"}),
        att("2026-11-01T10:00:01.500Z", "a2", {"type": "file", "filename": "f", "content": "file content"}),
        asst("2026-11-01T10:00:02.000Z", "m1"),
        att("2026-11-01T10:00:03.000Z", "q1", {"type": "queued_command", "commandMode": "prompt", "prompt": "operator mid-turn task", "origin": {"kind": "human"}}),
        att("2026-11-01T10:00:03.500Z", "q2", {"type": "queued_command", "commandMode": "task-notification", "prompt": "agent finished"}),
        asst("2026-11-01T10:00:04.000Z", "m2"),
    ]
    f = tmp_path / "att.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return f


def test_attachment_classes_midturn_and_email(tmp_path: Path) -> None:
    f = attach_session(tmp_path)
    st = b.Stats()
    cfg = b.Cfg(text_dir=tmp_path / "text", write_images=True)
    plans = b.build_plan(b.Job(f, "att.jsonl", "att", False), cfg, st, {})
    turns = [p for p in plans if p.name == "interaction"]
    assert len(turns) == 2 and st.midturn == 1 and st.notices == 1  # the mid-turn message is its own turn
    assert turns[1].attrs["input.value"] == "operator mid-turn task" and turns[1].attrs["task.id"] == "task"
    llm1, llm2 = [p for p in plans if p.name == "llm_request"]
    ctx = str(llm1.attrs["llm.input_messages.1.message.content"])
    assert llm1.attrs["llm.input_messages.1.message.role"] == "system" and ctx.startswith("[system_injected · attachment:session_context] line one")
    assert "example.com" not in ctx and st.masked["email"] == 1  # email masked, also in the saved full text
    saved = next((tmp_path / "text" / "att").glob("a1-attachment.txt")).read_text()
    assert "[masked:email]" in saved and "more" in saved  # full text kept in the file
    assert llm1.attrs["llm.input_messages.2.message.role"] == "tool" and "tool_hook · attachment:file" in str(llm1.attrs["llm.input_messages.2.message.content"])
    in2 = str(llm2.attrs["input.value"])
    assert "[typed (while the model worked)] operator mid-turn" in in2 and "[agent_result] agent finished" in in2
    assert st.attach["queued_command|conversation"] == 2 and st.attach["session_context|system_injected"] == 1
    assert st.attach["file|tool_hook"] == 1


def test_long_gap_after_a_call_is_idle_not_model_time(tmp_path: Path) -> None:
    import json
    rows = [
        {"type": "user", "timestamp": "2026-11-01T10:00:00.000Z", "uuid": "u0", "message": {"role": "user", "content": "go"}},
        {"type": "assistant", "timestamp": "2026-11-01T10:00:05.000Z", "message": {"id": "m1", "model": "m", "usage": {}, "content": [{"type": "text", "text": "a"}]}},
        {"type": "system", "timestamp": "2026-11-03T10:00:00.000Z"},  # session resumed two days later
        {"type": "assistant", "timestamp": "2026-11-03T10:00:09.000Z", "message": {"id": "m2", "model": "m", "usage": {}, "content": [{"type": "text", "text": "b"}]}},
    ]
    f = tmp_path / "gap.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    plans = b.build_plan(b.Job(f, "gap.jsonl", "gap", False), CFG, b.Stats(), {})
    m1 = [p for p in plans if p.name == "llm_request"][0]
    assert m1.end == b.to_ns("2026-11-01T10:00:05.000Z")  # not 2026-11-03
