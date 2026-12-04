"""Agreement between several label files made by label_messages.py. Counts only; no message text.

Reports per rater: label counts; per pair: percent agreement and Cohen's kappa (agreement beyond chance;
1 = identical, 0 = no better than chance); per label: how many messages got that label from k raters (votes).
Stdlib only.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections import Counter
from pathlib import Path


def load(path: Path) -> dict[int, str]:
    out: dict[int, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[int(row["index"])] = str(row["label"])
    return out


def kappa(a: dict[int, str], b: dict[int, str]) -> tuple[int, float, float]:
    """Return (items, percent agreement, Cohen's kappa) over the indexes both raters labelled."""
    keys = sorted(set(a) & set(b))
    n = len(keys)
    if n == 0:
        return 0, 0.0, 0.0
    agree = sum(1 for k in keys if a[k] == b[k]) / n
    ca = Counter(a[k] for k in keys)
    cb = Counter(b[k] for k in keys)
    chance = sum((ca[lab] / n) * (cb[lab] / n) for lab in set(ca) | set(cb))
    kap = 1.0 if chance == 1.0 else (agree - chance) / (1 - chance)
    return n, agree, kap


def votes(raters: dict[str, dict[int, str]], label: str) -> dict[int, int]:
    """For one label: how many messages got it from exactly k raters (k = 0..R)."""
    keys = set.intersection(*(set(r) for r in raters.values())) if raters else set()
    tally = Counter(sum(1 for r in raters.values() if r[k] == label) for k in keys)
    return {k: tally.get(k, 0) for k in range(len(raters) + 1)}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", type=Path, help="label files, name = file stem")
    ap.add_argument("--label", default="correction")
    a = ap.parse_args(argv)
    raters = {p.stem.replace("labels-", ""): load(p) for p in a.files}
    report: dict[str, object] = {
        "counts": {n: dict(Counter(r.values()).most_common()) for n, r in raters.items()},
        "pairs": {f"{x} vs {y}": dict(zip(("items", "agreement", "kappa"), (lambda t: (t[0], round(t[1], 3), round(t[2], 3)))(kappa(raters[x], raters[y]))))
                  for x, y in itertools.combinations(raters, 2)},
        f"votes_for_{a.label}": votes(raters, a.label),
    }
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
