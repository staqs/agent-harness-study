"""task: reasoning text and the exact request in Phoenix spans, plus the --reconcile counts."""
import json
import sys
from pathlib import Path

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
