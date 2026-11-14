"""--id-salt: a second Phoenix project needs ids of its own (Phoenix drops a span whose ids it already holds,
even under another project name; found 2026-11-14, F35). The default must keep the original ids."""
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import backfill_phoenix as b  # noqa: E402


def _orig_span(rel: str, key: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{rel}|{key}".encode()).digest()[:8], "big") or 1


def _orig_trace(rel: str, key: str) -> int:
    return int.from_bytes(hashlib.sha256(f"trace|{rel}|{key}".encode()).digest()[:16], "big") or 1


def test_default_keeps_the_original_ids(monkeypatch):
    monkeypatch.setattr(b, "ID_SALT", "")
    assert b.span_id_of("s/main.jsonl", "k1") == _orig_span("s/main.jsonl", "k1")
    assert b.trace_id_of("s/main.jsonl", "root") == _orig_trace("s/main.jsonl", "root")


def test_a_salt_changes_every_id_and_is_deterministic(monkeypatch):
    monkeypatch.setattr(b, "ID_SALT", "v2")
    s1, t1 = b.span_id_of("s/main.jsonl", "k1"), b.trace_id_of("s/main.jsonl", "root")
    assert s1 != _orig_span("s/main.jsonl", "k1")
    assert t1 != _orig_trace("s/main.jsonl", "root")
    assert (s1, t1) == (b.span_id_of("s/main.jsonl", "k1"), b.trace_id_of("s/main.jsonl", "root"))
    monkeypatch.setattr(b, "ID_SALT", "v3")
    assert b.span_id_of("s/main.jsonl", "k1") != s1


def test_parent_and_child_use_the_same_salt(monkeypatch):
    monkeypatch.setattr(b, "ID_SALT", "v2")
    parent = b.span_id_of("s/main.jsonl", "turn1")
    # the sender builds the parent id with the same function and the same salt as the parent span's own id
    assert parent == b.span_id_of("s/main.jsonl", "turn1")
    assert parent != b.span_id_of("s/main.jsonl", "turn2")


def test_cli_sets_the_salt_for_the_run(monkeypatch, tmp_path):
    monkeypatch.setattr(b, "ID_SALT", "")
    seen = {}

    def fake_round(a, cfg, files, task_map, tot):
        seen["salt"] = b.ID_SALT
        raise SystemExit(0)

    monkeypatch.setattr(b, "run_round", fake_round)
    monkeypatch.setattr(b, "load_state", lambda p: ({}, {}))
    try:
        b.main(["--id-salt", "v2", "--state", str(tmp_path / "s.json"), "--root", str(tmp_path)])
    except SystemExit:
        pass
    assert seen.get("salt") == "v2"
