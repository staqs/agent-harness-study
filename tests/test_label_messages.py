import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import label_messages as lm  # noqa: E402

SAMPLE = """# header line
# another

[2026-11-13 19:00 | abcd1234]
you did it wrong
second line
after: I changed the file

[2026-11-13 19:05 | abcd1234]
ok
after: Done
"""


def test_parse_messages_keeps_text_and_context() -> None:
    ms = lm.parse_messages(SAMPLE)
    assert [m.index for m in ms] == [0, 1]
    assert ms[0].text == "you did it wrong\nsecond line" and ms[0].after == "I changed the file"
    assert (ms[1].date, ms[1].time, ms[1].session) == ("2026-11-13", "19:05", "abcd1234")


def test_normalise_maps_replies_and_flags_garbage() -> None:
    assert lm.normalise("Correction") == "correction"
    assert lm.normalise("  approval or ok ") == "approval_or_ok"
    assert lm.normalise("I think it is a question.") == "question"
    assert lm.normalise("banana") == "unparsed"
