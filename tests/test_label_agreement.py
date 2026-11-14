import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import label_agreement as la  # noqa: E402


def test_kappa_identical_opposite_and_chance() -> None:
    a = {0: "x", 1: "y", 2: "x", 3: "y"}
    assert la.kappa(a, dict(a)) == (4, 1.0, 1.0)
    n, agree, kap = la.kappa(a, {0: "y", 1: "x", 2: "y", 3: "x"})
    assert (n, agree) == (4, 0.0) and kap < 0
    n, agree, kap = la.kappa({0: "x", 1: "x", 2: "y", 3: "y"}, {0: "x", 1: "y", 2: "x", 3: "y"})
    assert agree == 0.5 and abs(kap) < 1e-9          # agreement equal to chance gives kappa 0


def test_votes_counts_raters_per_message() -> None:
    r = {"a": {0: "c", 1: "c", 2: "q"}, "b": {0: "c", 1: "q", 2: "q"}, "c": {0: "c", 1: "q", 2: "q"}}
    assert la.votes(r, "c") == {0: 1, 1: 1, 2: 0, 3: 1}
