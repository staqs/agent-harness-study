import sys
from pathlib import Path

from harness_study import log as h  # noqa: E402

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
    assert tm == {"T2-2.815": {"sess1": 2}}


def test_task_regex_requires_dash_or_dot_suffix() -> None:
    good = {"see T2-2.815 now": "T2-2.815", "T1-14.33,": "T1-14.33", "(T3-2.5).": "T3-2.5", "T2-7": "T2-7"}
    for text, want in good.items():
        assert h.TASK_RE.findall(text) == [want], text
    for bad in ["T0", "T2 and T3", "priority T0.", "T2-x", "XT2-3", "T2-"]:
        assert h.TASK_RE.findall(bad) == [], bad


def _line(mid: str, model: str, ts: str, usage: tuple[int, int, int, int], agent: str = "") -> str:
    import json
    i, o, cr, cc = usage
    content = [{"type": "tool_use", "id": "t-" + mid, "name": "Agent"}] if agent else []
    return json.dumps({"type": "assistant", "uuid": "u" + ts, "timestamp": ts, "message": {
        "id": mid, "model": model, "content": content,
        "usage": {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": cr,
                  "cache_creation_input_tokens": cc}}})


def _make_session(root: Path) -> None:
    import json
    main = [
        _line("m1", "claude-opus-5", "2026-11-12T10:00:00Z", (1, 2, 30, 4), agent="y"),
        _line("m1", "claude-opus-5", "2026-11-12T10:00:01Z", (1, 2, 30, 4), agent="y"),
        _line("m2", "claude-sonnet-5-5", "2026-11-13T10:00:00Z", (10, 20, 300, 40)),
        json.dumps({"type": "system", "subtype": "compact_boundary", "timestamp": "2026-11-13T11:00:00Z"}),
        json.dumps({"type": "user", "isCompactSummary": True, "timestamp": "2026-11-13T11:00:01Z"}),
    ]
    (root / "s1.jsonl").write_text("\n".join(main) + "\n")
    sub = root / "s1" / "subagents"
    sub.mkdir(parents=True)
    (sub / "agent-a.jsonl").write_text(
        _line("x1", "claude-sonnet-5", "2026-11-13T12:00:00Z", (100, 200, 3000, 400)) + "\n"
        + _line("x1", "claude-sonnet-5", "2026-11-13T12:00:01Z", (100, 200, 3000, 400)) + "\n")
    (sub / "agent-b.jsonl").write_text(
        _line("x2", "claude-haiku-4-5-20251001", "2026-11-13T12:05:00Z", (5, 6, 7, 8)) + "\n")


def test_family_and_roles() -> None:
    assert h.family("claude-opus-4-8") == "opus"
    assert h.family("claude-haiku-4-5-20251001") == "haiku"
    assert h.family("claude-sonnet-5-5") == "sonnet"
    assert h.family("<synthetic>") == "other"
    assert h.role_name(False, "claude-opus-5") == "main"
    assert h.role_name(True, "claude-sonnet-5") == "sub_sonnet"
    assert h.role_name(True, "weird") == "sub_other"


def test_cost_four_numbers_once_per_message(tmp_path: Path) -> None:
    _make_session(tmp_path)
    c = h.cost_session(tmp_path / "s1.jsonl")
    keys = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    assert c["main"]["claude-opus-5"] == dict(zip(keys, (1, 2, 30, 4)))
    assert c["main"]["claude-sonnet-5-5"]["cache_read_input_tokens"] == 300
    assert c["sub_sonnet"]["claude-sonnet-5"] == dict(zip(keys, (100, 200, 3000, 400)))
    assert c["sub_haiku"]["claude-haiku-4-5-20251001"]["output_tokens"] == 6
    shares = h.cache_read_shares(c)
    assert shares["sub_sonnet"] == 3000 / 3700
    assert shares["main"] == 330 / (37 + 370)
    assert shares["ALL"] == (330 + 3000 + 7) / (37 + 370 + 3700 + 26)


def test_by_day_counts(tmp_path: Path) -> None:
    _make_session(tmp_path)
    d = h.by_day(tmp_path, 7, today="2026-11-13")
    assert d["2026-11-12"]["main"]["messages"] == 1
    assert d["2026-11-12"]["main"]["agent_calls"] == 1
    assert d["2026-11-13"]["main"]["messages"] == 1
    assert d["2026-11-13"]["main"]["compactions"] == 1
    assert d["2026-11-13"]["main"]["cache_read_input_tokens"] == 300
    assert d["2026-11-13"]["subagents"]["messages"] == 2
    assert d["2026-11-13"]["subagents"]["cache_read_input_tokens"] == 3007
    assert d["2026-11-12"]["subagents"]["messages"] == 0
    assert len(d) == 7
    assert len(h.by_day(tmp_path, 1, today="2026-11-13")) == 1


def test_dollars_hand_computed_and_unpriced_listed() -> None:
    one = {"input_tokens": 1_000_000, "output_tokens": 1_000_000,
           "cache_read_input_tokens": 1_000_000, "cache_creation_input_tokens": 1_000_000}
    d = h.dollars({"main": {"claude-opus-5": dict(one), "claude-mystery-9": dict(one)}})
    assert d["usd_by_role"] == {"ALL": 36.75, "main": 36.75}  # 5 + 25 + 0.5 + 6.25
    assert d["unpriced_models"] == ["claude-mystery-9"]


def test_longest_prefix_wins() -> None:
    assert h.price_of("claude-opus-5-5") == (4.0, 20.0, 0.20, 5.0)
    assert h.price_of("claude-opus-5") == (5.0, 25.0, 0.50, 6.25)


def test_flip_records_once_and_refuses_high(tmp_path: Path) -> None:
    import random
    import pytest
    arms = tmp_path / "arms.jsonl"
    rec = h.flip("T9-1.1", "low", arms, random.Random(1), "2026-01-01T00:00:00Z")
    assert rec["arm"] in ("optional_steps_on", "optional_steps_off")
    assert len(arms.read_text().splitlines()) == 1
    with pytest.raises(SystemExit):
        h.flip("T9-1.1", "LOW", arms, random.Random(2), "x")
    with pytest.raises(SystemExit):
        h.flip("T9-2.2", "HIGH", arms, random.Random(2), "x")
    assert len(arms.read_text().splitlines()) == 1


def test_context_breakdown_counts_kinds_once(tmp_path: Path) -> None:
    import json
    rows = [
        {"type": "user", "message": {"content": "hello"}},
        {"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": "abcd"},
                                                                  {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"c": "ls"}}]}},
        {"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": "abcd"}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1",
                                                  "content": [{"type": "text", "text": "x" * 100},
                                                              {"type": "image", "source": {"data": "y" * 50}}]}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "x" * 100}]}},
    ]
    f = tmp_path / "s.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    out = h.context_breakdown(f)
    by = out["by_kind"]
    assert isinstance(by, dict)
    assert by["assistant_text"]["chars"] == 4          # repeated stream line counted once
    assert by["tool_result_text"]["chars"] == 100      # duplicate tool_result counted once
    assert by["tool_result_image_base64"]["chars"] == 50
    assert by["user_text"]["chars"] == 5
    top = out["top_tools_by_result_chars"]
    assert isinstance(top, list) and top[0] == {"tool": "Bash", "chars": 150, "calls": 1, "largest_single": 150}


def test_context_attachments_are_split_by_type_not_by_the_word_hook(tmp_path: Path) -> None:
    import json
    rows = [
        {"type": "attachment", "attachment": {"type": "hook_success", "hookEvent": "UserPromptSubmit", "stdout": "a" * 40}},
        {"type": "attachment", "attachment": {"type": "prompt_snapshot", "systemPrompt": "mentions a hook here " * 20}},
    ]
    f = tmp_path / "a.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    by = h.context_breakdown(f)["by_kind"]
    assert isinstance(by, dict)
    assert set(by) == {"attachment:hook_success:UserPromptSubmit", "attachment:prompt_snapshot"}


def test_recall_finds_text_before_and_after_a_compaction(tmp_path: Path) -> None:
    import json
    rows = [
        {"type": "user", "timestamp": "t1", "message": {"content": "we have 44 files in the folder"}},
        {"type": "system", "subtype": "compact_boundary"},
        {"type": "user", "isCompactSummary": True, "timestamp": "t2", "message": {"content": "summary: about 58 files"}},
        {"type": "user", "timestamp": "t3", "message": {"content": [{"type": "tool_result", "tool_use_id": "x", "content": "wc says 44 files"}]}},
    ]
    f = tmp_path / "r.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    hits = h.recall(f, "44 files")
    assert [x["phase"] for x in hits] == ["after last compaction", "before a compaction"]   # newest first
    assert hits[1]["time"] == "t1" and "44 files in the folder" in str(hits[1]["snippet"])
    assert h.recall(f, "nothing like this") == []


def test_recall_ignores_its_own_invocation(tmp_path: Path) -> None:
    import json
    rows = [{"type": "assistant", "timestamp": "t1", "message": {"id": "m", "content": [
        {"type": "tool_use", "id": "u", "name": "Bash", "input": {"command": "python3 tools/harness_log.py recall --query secretword"}}]}}]
    f = tmp_path / "s.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    assert h.recall(f, "secretword") == []


def _bucket_line(mid: str, ts: str, cc: int, split: tuple[int, int] | None) -> str:
    import json
    usage: dict[str, object] = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                                "cache_creation_input_tokens": cc}
    if split is not None:
        usage["cache_creation"] = {"ephemeral_5m_input_tokens": split[0], "ephemeral_1h_input_tokens": split[1]}
    return json.dumps({"type": "assistant", "uuid": "u" + mid, "timestamp": ts,
                       "message": {"id": mid, "model": "claude-opus-5", "content": [], "usage": usage}})


def test_cache_writes_priced_per_bucket_and_unsplit_counted(tmp_path: Path) -> None:
    # opus-5: input 5.0 -> 5m write 6.25, 1h write 10.0 per million
    rows = [
        _bucket_line("b1", "2026-11-13T10:00:00Z", 2_000_000, (1_000_000, 1_000_000)),   # split: 6.25 + 10.0
        _bucket_line("b1", "2026-11-13T10:00:01Z", 2_000_000, (1_000_000, 1_000_000)),   # stream repeat, counted once
        _bucket_line("b2", "2026-11-13T10:01:00Z", 1_000_000, None),                     # unsplit: 6.25 as 5m
    ]
    (tmp_path / "s.jsonl").write_text("\n".join(rows) + "\n")
    tok, ex = h.cost_session_ex(tmp_path / "s.jsonl")
    assert tok["main"]["claude-opus-5"]["cache_creation_input_tokens"] == 3_000_000
    assert ex["main"]["claude-opus-5"] == {"cache_write_1h_tokens": 1_000_000, "unsplit_messages": 1}
    d = h.dollars(tok, ex)
    assert d["usd_by_role"] == {"ALL": 22.5, "main": 22.5}   # 6.25 + 10.0 + 6.25
    assert d["unsplit_cache_write_messages"] == 1
    assert h.cost_session(tmp_path / "s.jsonl") == tok


def test_workflow_subagent_files_are_read_and_counted(tmp_path: Path) -> None:
    _make_session(tmp_path)
    wf = tmp_path / "s1" / "subagents" / "workflows" / "wf_abc"
    wf.mkdir(parents=True)
    (wf / "agent-w1.jsonl").write_text(_line("w1", "claude-sonnet-5", "2026-11-13T13:00:00Z", (1, 2, 3, 4)) + "\n")
    (wf / "journal.jsonl").write_text(_line("j1", "claude-sonnet-5", "2026-11-13T13:00:00Z", (999, 999, 999, 999)) + "\n")
    c = h.cost_session(tmp_path / "s1.jsonl")
    assert c["sub_sonnet"]["claude-sonnet-5"]["output_tokens"] == 202           # 200 + workflow 2; journal ignored
    s = h.scan_session(tmp_path / "s1.jsonl")
    assert (s.subagent_files, s.workflow_files) == (3, 1)
    assert h.files_read(tmp_path) == {"main": 1, "subagent": 3, "of_which_workflow": 1}
    d = h.by_day(tmp_path, 7, today="2026-11-13")
    assert d["2026-11-13"]["subagents"]["messages"] == 3


def test_compactions_and_by_day_report_the_same_total(tmp_path: Path) -> None:
    import json
    _make_session(tmp_path)   # main: one event on 2026-11-13
    b = json.dumps({"type": "system", "subtype": "compact_boundary", "timestamp": "2026-11-13T12:10:00Z"})
    s = json.dumps({"type": "user", "isCompactSummary": True, "timestamp": "2026-11-13T12:10:01Z"})
    old = json.dumps({"type": "user", "isCompactSummary": True, "timestamp": "2026-10-01T09:00:00Z"})   # outside window
    (tmp_path / "s1" / "subagents" / "agent-a.jsonl").write_text(
        (tmp_path / "s1" / "subagents" / "agent-a.jsonl").read_text() + b + "\n" + s + "\n" + old + "\n")
    day = h.by_day(tmp_path, 7, today="2026-11-13")
    by_day_total = sum(side["compactions"] for d in day.values() for side in d.values())
    t = h.compaction_totals(tmp_path, 7, today="2026-11-13")
    assert t["deduplicated_events"] == by_day_total == 2          # main 1 + subagent 1 (the old one is outside the window)
    assert t["by_side"] == {"main": 1, "subagents": 1}
    assert h.compaction_totals(tmp_path, None)["deduplicated_events"] == 3   # all time includes the old event


def test_price_rows_match_the_skill_pricing() -> None:
    # claude-api skill: Sonnet 5.5 is "$2 / $10 per MTok, cache reads $0.20"; Opus 4.8 is $5 / $25 (cache read 0.1x, write 1.25x)
    assert h.price_of("claude-sonnet-5-5") == (2.0, 10.0, 0.20, 2.5)
    assert h.price_of("claude-opus-4-8") == (5.0, 25.0, 0.50, 6.25)
    assert h.price_of("claude-sonnet-5-5[1m]") == h.price_of("claude-sonnet-5-5")


def _reason_run(tmp_path: Path, name: str, brief: str, first_text: str | None, tool_after: bool = True) -> None:
    import json
    rows: list[dict[str, object]] = [{"type": "user", "timestamp": "2026-11-13T09:00:00Z", "message": {"content": brief}}]
    if first_text is not None:
        rows.append({"type": "assistant", "timestamp": "2026-11-13T09:00:01Z", "message": {
            "id": "m1", "model": "claude-sonnet-5", "usage": {"output_tokens": 40}, "content": [{"type": "text", "text": first_text}]}})
    if tool_after:
        rows.append({"type": "assistant", "timestamp": "2026-11-13T09:00:02Z", "message": {
            "id": "m2", "model": "claude-sonnet-5", "usage": {"output_tokens": 10},
            "content": [{"type": "tool_use", "id": "t", "name": "Bash", "input": {}}]}})
    d = tmp_path / "s" / "subagents"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"agent-{name}.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    (tmp_path / "s.jsonl").write_text(json.dumps({"type": "user", "message": {"content": "x"}}) + "\n")


def test_reasoning_check_counts_plans_by_kind_and_day(tmp_path: Path) -> None:
    _reason_run(tmp_path, "a", "Kind: build-medium\nDo X", "Task.\n1. read\n2. edit\n3. test")
    _reason_run(tmp_path, "b", "no kind line here", "I will just do it.")
    _reason_run(tmp_path, "c", "Kind: build-medium", None)                       # tool call first, no text
    _reason_run(tmp_path, "d", "Kind: search", "x", tool_after=False)             # no tool call at all
    out = h.reasoning_check(tmp_path, 7, today="2026-11-13")
    allr = out["all"]
    assert isinstance(allr, dict) and allr["runs"] == 4 and allr["with_tool_call"] == 3
    assert allr["numbered_plan_before_first_tool"] == 1 and allr["text_before_first_tool"] == 2
    bk = out["by_kind"]
    assert isinstance(bk, dict)
    assert set(bk) == {"build-medium", "unknown", "search"}
    assert bk["build-medium"]["runs"] == 2 and bk["build-medium"]["numbered_plan_before_first_tool"] == 1
    assert bk["build-medium"]["median_output_tokens_before_first_tool"] == 30.0   # runs a: 40+10=50, c: 10; median of 50 and 10
    bd = out["by_day"]
    assert isinstance(bd, dict) and list(bd) == ["2026-11-13"]                                  
    assert "Task." not in str(out)                                                  # counts only, never text


def test_assign_day_is_seeded_dry_by_default_and_commits_once(tmp_path: Path) -> None:
    import json
    import pytest
    arms = tmp_path / "arms.jsonl"
    arms.write_text(json.dumps({"task_id": "T1-1.1", "arm": "optional_steps_on"}) + "\n")   # pre-existing history
    before = arms.read_text()
    with pytest.raises(SystemExit):                                  # no seed: a dry run never creates one
        h.assign_day(arms, "2026-11-14", "t", commit=False)
    assert arms.read_text() == before
    first = h.assign_day(arms, "2026-11-14", "t1", commit=True, init_seed=True)
    assert first["committed"] is True and first["arm"] in h.ARM_NAMES
    lines = arms.read_text().splitlines()
    assert len(lines) == 3 and lines[0] == before.strip()           # history kept; seed + one day record appended
    dry = h.assign_day(arms, "2026-11-15", "t2", commit=False)      # dry run: same file
    assert dry["committed"] is False and len(arms.read_text().splitlines()) == 3
    assert dry["arm"] == h.assign_day(arms, "2026-11-15", "t3", commit=False)["arm"]   # same date, same arm
    again = h.assign_day(arms, "2026-11-14", "t4", commit=True)     # second --commit for the same day
    assert again["already_assigned"] is True and again["arm"] == first["arm"]
    assert len(arms.read_text().splitlines()) == 3
    seed = json.loads(lines[1])["seed"]
    assert [h.day_arm(seed, f"2026-12-{d:02d}") for d in range(1, 31)].count("optional_steps_on") not in (0, 30)   # rule uses both arms


def test_flip_refuses_a_task_named_earlier_unless_allowed(tmp_path: Path) -> None:
    import json
    import random
    import pytest
    root = tmp_path / "proj"
    root.mkdir()
    rows = [
        {"type": "user", "timestamp": "2026-11-14T08:00:00Z", "message": {"content": "please start T9-3.1 and also T9-3.14"}},
        {"type": "assistant", "timestamp": "2026-11-14T08:01:00Z", "message": {"id": "a", "content": [
            {"type": "text", "text": "claiming T9-4.2 now"},
            {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": "harness_log.py flip --task T9-5.5"}}]}},
        {"type": "user", "timestamp": "2026-11-14T08:01:30Z", "message": {"content": "run harness_log.py flip --task T9-6.6 now"}},
        {"type": "user", "timestamp": "2026-11-14T23:00:00Z", "message": {"content": "later mention of T9-7.7"}},
    ]
    (root / "s.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    arms = tmp_path / "arms.jsonl"
    now = "2026-11-14T12:00:00Z"
    with pytest.raises(SystemExit, match="named in 1 transcript"):
        h.flip("T9-3.1", "LOW", arms, random.Random(1), now, root=root, strict_mentions=True)          # exact id; T9-3.14 is a different id
    assert not arms.exists()
    with pytest.raises(SystemExit):
        h.flip("T9-4.2", "LOW", arms, random.Random(1), now, root=root, strict_mentions=True)          # assistant text counts too
    rec = h.flip("T9-3.1", "LOW", arms, random.Random(1), now, root=root, allow_earlier="owner approved baseline", strict_mentions=True)
    assert rec["allow_earlier_reason"] == "owner approved baseline" and rec["earlier_mentions"] == 1
    assert len(arms.read_text().splitlines()) == 1
    assert "arm" in h.flip("T9-5.5", "LOW", arms, random.Random(1), now, root=root, strict_mentions=True)   # own flip command is not "earlier"
    assert "arm" in h.flip("T9-6.6", "LOW", arms, random.Random(1), now, root=root, strict_mentions=True)   # typed flip request: skipped too
    assert "arm" in h.flip("T9-7.7", "LOW", arms, random.Random(1), now, root=root, strict_mentions=True)   # mentioned only AFTER the flip time
    assert "earlier_mentions" not in json.loads(arms.read_text().splitlines()[-1])


def _tool_row(ts: str, mid: str, name: str, inp: dict[str, object], tid: str = "") -> dict[str, object]:
    return {"type": "assistant", "timestamp": ts, "message": {"id": mid, "content": [
        {"type": "tool_use", "id": tid or mid, "name": name, "input": inp}]}}


def _flip_root(tmp_path: Path, rows: list[dict[str, object]]) -> Path:
    import json
    root = tmp_path / "proj"
    root.mkdir(parents=True)
    (root / "s.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return root


_NOW = "2026-11-14T12:00:00Z"


def test_flip_ignores_text_and_read_mentions(tmp_path: Path) -> None:  # (a)
    import random
    rows = [
        {"type": "user", "timestamp": "2026-11-14T08:00:00Z", "message": {"content": "look at T9-1.1"}},
        {"type": "assistant", "timestamp": "2026-11-14T08:01:00Z", "message": {"id": "a", "content": [{"type": "text", "text": "T9-1.1 is next"}]}},
        _tool_row("2026-11-14T08:02:00Z", "b", "Read", {"file_path": "/x/T9-1.1.md"}),
    ]
    root = _flip_root(tmp_path, rows)
    assert "arm" in h.flip("T9-1.1", "LOW", tmp_path / "arms.jsonl", random.Random(1), _NOW, root=root)


def test_flip_refuses_builder_dispatch(tmp_path: Path) -> None:  # (b)
    import random
    import pytest
    for i, inp in enumerate([{"prompt": "Task T9-2.2 — fix it", "model": "sonnet"},
                             {"prompt": "Task T9-2.2 — fix it", "subagent_type": "builder"}]):
        root = _flip_root(tmp_path / f"r{i}", [_tool_row("2026-11-14T08:00:00Z", "a", "Agent", inp)])
        with pytest.raises(SystemExit, match="builder dispatch"):
            h.flip("T9-2.2", "LOW", tmp_path / "arms.jsonl", random.Random(1), _NOW, root=root)


def test_flip_refuses_worktree_or_branch_creation(tmp_path: Path) -> None:  # (c)
    import random
    import pytest
    cmds = ["git worktree add ../w/t9-3-3 -b t9-3-3 origin/main  # T9-3.3", "bash wt.sh x T9-3.3", "git checkout -b fix/T9-3.3"]
    for i, c in enumerate(cmds):
        root = _flip_root(tmp_path / f"r{i}", [_tool_row("2026-11-14T08:00:00Z", "a", "Bash", {"command": c})])
        with pytest.raises(SystemExit, match="worktree or branch"):
            h.flip("T9-3.3", "LOW", tmp_path / "arms.jsonl", random.Random(1), _NOW, root=root)


def test_flip_refuses_pr_create(tmp_path: Path) -> None:  # (d)
    import random
    import pytest
    root = _flip_root(tmp_path, [_tool_row("2026-11-14T08:00:00Z", "a", "Bash", {"command": "gh pr create --title 'T9-4.4 fix'"})])
    with pytest.raises(SystemExit, match="pr create"):
        h.flip("T9-4.4", "LOW", tmp_path / "arms.jsonl", random.Random(1), _NOW, root=root)


def test_flip_allows_planner_dispatch_and_later_and_other_ids(tmp_path: Path) -> None:  # (e)
    import random
    rows = [
        _tool_row("2026-11-14T08:00:00Z", "a", "Agent", {"prompt": "plan T9-5.5", "model": "opus", "subagent_type": "Plan"}),
        _tool_row("2026-11-14T08:01:00Z", "b", "Agent", {"prompt": "search T9-5.5", "model": "haiku"}),
        _tool_row("2026-11-14T08:02:00Z", "c", "Bash", {"command": "git worktree add ../w -b x  # T9-5.55"}),
        _tool_row("2026-11-14T23:00:00Z", "d", "Agent", {"prompt": "Task T9-5.5 — fix it", "model": "sonnet"}),
    ]
    root = _flip_root(tmp_path, rows)
    assert "arm" in h.flip("T9-5.5", "LOW", tmp_path / "arms.jsonl", random.Random(1), _NOW, root=root)


def test_flip_strict_mentions_restores_old_refusal(tmp_path: Path) -> None:  # (f)
    import random
    import pytest
    rows = [{"type": "user", "timestamp": "2026-11-14T08:00:00Z", "message": {"content": "look at T9-6.6"}}]
    root = _flip_root(tmp_path, rows)
    with pytest.raises(SystemExit, match="named in 1 transcript"):
        h.flip("T9-6.6", "LOW", tmp_path / "arms.jsonl", random.Random(1), _NOW, root=root, strict_mentions=True)


def test_flip_evidence_dedupes_and_reads_subagent_files(tmp_path: Path) -> None:
    import json
    rows = [_tool_row("2026-11-14T08:00:00Z", "m1", "Bash", {"command": "gh pr create T9-7.7"}, tid="t1"),
            _tool_row("2026-11-14T08:00:01Z", "m1", "Bash", {"command": "gh pr create T9-7.7"}, tid="t1")]
    root = _flip_root(tmp_path, rows)
    sub = root / "s" / "subagents"
    sub.mkdir(parents=True)
    (sub / "agent-1.jsonl").write_text(json.dumps(_tool_row("2026-11-14T08:05:00Z", "m2", "Bash", {"command": "git checkout -b T9-7.7"})) + "\n")
    found = h.work_started_evidence(root, "T9-7.7", _NOW)
    assert sorted(k for k, _ in found) == ["pr create", "worktree or branch"]


def _found(tmp_path: Path, name: str, inp: dict[str, object], task: str) -> list[tuple[str, str]]:
    root = _flip_root(tmp_path, [_tool_row("2026-11-14T08:00:00Z", "a", name, inp)])
    return h.work_started_evidence(root, task, _NOW)


def test_evidence_ignores_command_words_inside_a_heredoc(tmp_path: Path) -> None:
    cmd = "tools/dev/note.sh T9-8.1 x <<'TEXT'\nran gh pr create and git worktree add for T9-8.1\nTEXT\n"
    assert _found(tmp_path, "Bash", {"command": cmd}, "T9-8.1") == []
    cmd2 = "cat <<EOF\ngit checkout -b T9-8.1\nEOF\necho done"
    assert _found(tmp_path / "x", "Bash", {"command": cmd2}, "T9-8.1") == []
    cmd3 = "note.sh T9-8.1 --note 'then gh pr create for T9-8.1'"
    assert _found(tmp_path / "y", "Bash", {"command": cmd3}, "T9-8.1") == []


def test_evidence_needs_command_and_id_on_the_same_line(tmp_path: Path) -> None:
    cmd = "echo T9-8.2\ngit worktree add ../x -b other"
    assert _found(tmp_path, "Bash", {"command": cmd}, "T9-8.2") == []
    cmd2 = "echo hi\ncd r && git worktree add ../x -b t9-8-2-fix origin/develop"
    assert [k for k, _ in _found(tmp_path / "x", "Bash", {"command": cmd2}, "T9-8.2")] == ["worktree or branch"]


def test_evidence_search_agent_listing_ids_is_not_a_builder(tmp_path: Path) -> None:
    inp = {"prompt": "check T9-8.3, T9-8.4 and T9-8.5 against code", "model": "sonnet"}
    assert _found(tmp_path, "Agent", inp, "T9-8.3") == []


def test_evidence_status_line_listing_ids_does_not_count(tmp_path: Path) -> None:
    assert _found(tmp_path, "Bash", {"command": "echo 'open: T9-8.6 T9-8.7, then wt.sh later'"}, "T9-8.6") == []


def test_evidence_real_builder_brief_counts(tmp_path: Path) -> None:
    inp = {"prompt": "Task T9-8.8 — fix the thing\nalso see T9-8.9", "model": "sonnet"}
    assert [k for k, _ in _found(tmp_path, "Agent", inp, "T9-8.8")] == ["builder dispatch"]
    assert _found(tmp_path / "x", "Agent", inp, "T9-8.9") == []


def test_evidence_flat_branch_forms_match_without_prefix_collisions(tmp_path: Path) -> None:
    c = "git worktree add ../x -b t2581downloadmodel origin/develop"
    assert [k for k, _ in _found(tmp_path, "Bash", {"command": c}, "T2-2.581")] == ["worktree or branch"]
    c2 = "git checkout -b t3-2-16"
    assert [k for k, _ in _found(tmp_path / "x", "Bash", {"command": c2}, "T3-2.16")] == ["worktree or branch"]
    assert _found(tmp_path / "y", "Bash", {"command": "git checkout -b t3216x"}, "T3-2.160") == []
    assert _found(tmp_path / "z", "Bash", {"command": "git checkout -b t3-2-160"}, "T3-2.16") == []
    assert _found(tmp_path / "w", "Bash", {"command": "git checkout -b t3216"}, "T3-2.160") == []


def test_evidence_short_flat_form_needs_a_branch_word(tmp_path: Path) -> None:
    c = "VAR=$PWD/../t316.json git push\ngh pr create --body-file t316-pr.md --title x"
    assert _found(tmp_path, "Bash", {"command": c}, "T3-2.16") == []
