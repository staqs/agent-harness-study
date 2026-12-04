import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location("leak_scan", pathlib.Path(__file__).parent.parent / "scripts" / "leak_scan.py")
leak = importlib.util.module_from_spec(spec)
spec.loader.exec_module(leak)


def test_each_pattern_fires_on_a_planted_value():
    planted = {
        "email": "reach me at jane.doe@corp.example.org",
        "home path": "see /Users/someoneelse/work",
        "secret shape": "k = AGE-SECRET-KEY-1" + "Q" * 40,
        "pull request number": "fixed in #1234",
        "task id": "task P2-2.815 done",
    }
    for name, text in planted.items():
        assert any(name in h for h in leak.scan_text("x", text)), name


def test_clean_text_and_allowed_emails_pass():
    assert leak.scan_text("x", "plain text, see #limits and noreply@anthropic.com") == []


def test_hits_never_print_the_whole_value():
    out = leak.scan_text("x", "AGE-SECRET-KEY-1" + "Q" * 40)
    assert out and all(len(h) < 60 for h in out)
