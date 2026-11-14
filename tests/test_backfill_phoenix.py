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
    assert len(plans) == 8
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
    assert "attachment:skill_listing" in str(a["llm.input_messages.2.message.content"])
    assert a["thinking.value"] == "I should read the file\n" or a["thinking.value"] == "I should read the file"
    assert a["thinking.blocks"] == 2


def test_empty_thinking_not_stored() -> None:
    plans, _, _ = plan_main()
    llms = [p for p in plans if p.name == "llm_request"]
    assert llms[1].attrs["thinking.value"] == "(not stored)"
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
        assert p.parent is None or p.parent < i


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
    plans, st, _ = plan_main(b.Cfg(max_chars=5))
    read = next(p for p in plans if p.name == "tool Read")
    assert str(read.attrs["output.value"]).startswith("file ") and "…[+" in str(read.attrs["output.value"])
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
