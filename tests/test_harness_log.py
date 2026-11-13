import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import harness_log as h  # noqa: E402

FX = Path(__file__).resolve().parent / "fixtures"


def test_positive_control_counts_one() -> None:
    c = h.count_compactions(h.read_lines(FX / "compaction_positive.jsonl"))
    assert (c.boundaries, c.summaries, c.events) == (1, 1, 1)


def test_negative_control_counts_zero() -> None:
    assert h.count_compactions(h.read_lines(FX / "compaction_negative.jsonl")).events == 0


def test_self_test_passes() -> None:
    assert h.self_test(FX) == {"positive_control": 1, "negative_control": 0}


def test_two_pairs_and_lone_summary() -> None:
    b = {"type": "system", "subtype": "compact_boundary"}
    s = {"type": "user", "isCompactSummary": True}
    assert h.count_compactions(iter([b, s, b, s])).events == 2
    assert h.count_compactions(iter([s])).events == 1


def test_tokens_deduped_by_message_id(tmp_path: Path) -> None:
    (tmp_path / "sess1.jsonl").write_text((FX / "session_tokens.jsonl").read_text())
    s = h.scan_session(tmp_path / "sess1.jsonl")
    assert s.assistant_messages == 2
    assert s.tokens["modelA"]["output_tokens"] == 5
    assert s.tokens["modelB"]["cache_creation_input_tokens"] == 4
    assert s.agent_calls == 1
    assert s.branches == {"b1"}
    assert s.first_ts < s.last_ts


def test_task_map_skips_meta_and_tool_results(tmp_path: Path) -> None:
    (tmp_path / "sess1.jsonl").write_text((FX / "session_tokens.jsonl").read_text())
    tm = h.map_tasks(tmp_path)
    assert tm == {"task": {"sess1": 2}, "P9": {"sess1": 1}}
