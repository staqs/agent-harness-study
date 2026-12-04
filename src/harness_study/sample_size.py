#!/usr/bin/env python3
"""Sample-size check for the pre-registration (stdlib only, exact enumeration, no simulation).

Questions answered, for n tasks per arm and a wasted-dispatch count per task (0 or 1):
  1. Power of a two-sided Fisher exact test at alpha 0.05 for a true rate pair (p_off, p_on).
  2. The smallest rate drop that reaches 80% power, for several baseline rates.
  3. The one-sided 95% upper bound on the rate after 0 events in n tasks ("no harm" bound).
  4. The stop rule "after 10 per arm, one arm has 2 or more MORE wasted dispatches":
     how often it fires with NO true difference, and with a real one.
Usage: harness-study sample-size [n_per_arm]
"""
from __future__ import annotations

import sys
from math import comb


def pmf(n: int, p: float) -> list[float]:
    return [comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(n + 1)]


def fisher_p(a: int, b: int, n: int) -> float:
    """Two-sided Fisher exact p for a events of n in arm 1 and b of n in arm 2."""
    total = a + b
    denom = comb(2 * n, total)

    def prob(x: int) -> float:
        return comb(n, x) * comb(n, total - x) / denom

    observed = prob(a)
    lo = max(0, total - n)
    hi = min(n, total)
    return min(1.0, sum(prob(x) for x in range(lo, hi + 1) if prob(x) <= observed * (1 + 1e-9)))


def power(n: int, p0: float, p1: float, alpha: float = 0.05) -> float:
    f0, f1 = pmf(n, p0), pmf(n, p1)
    return sum(f0[a] * f1[b] for a in range(n + 1) for b in range(n + 1) if fisher_p(a, b, n) <= alpha)


def smallest_drop(n: int, p0: float, target: float = 0.8) -> float | None:
    steps = int(round(p0 * 1000))
    for i in range(1, steps + 1):
        p1 = p0 - i / 1000
        if p1 < 0:
            return None
        if power(n, p0, p1) >= target:
            return i / 1000
    return None


def upper_bound_zero_events(n: int, conf: float = 0.95) -> float:
    return 1 - (1 - conf) ** (1 / n)


def stop_rule(n: int, p0: float, p1: float, margin: int = 2) -> float:
    """P(|events_a - events_b| >= margin, either direction) after n tasks per arm."""
    f0, f1 = pmf(n, p0), pmf(n, p1)
    return sum(f0[a] * f1[b] for a in range(n + 1) for b in range(n + 1) if abs(a - b) >= margin)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    n = int(args[0]) if args else 20
    print(f"n per arm = {n}; two-sided Fisher exact, alpha 0.05, power target 0.80")
    print("baseline rate -> smallest absolute drop with 80% power (rate in arm ON)")
    for p0 in (0.10, 0.20, 0.30, 0.40, 0.50):
        d = smallest_drop(n, p0)
        txt = "not reachable" if d is None else f"{d:.3f}  (to {p0 - d:.3f})"
        print(f"  {p0:.2f}: {txt}")
    print(f"one-sided 95% upper bound on the rate after 0 events in {n}: {upper_bound_zero_events(n):.3f}")
    print("stop rule at 10 per arm (a gap of 2 or more wasted dispatches either way)")
    for p0, p1 in ((0.2, 0.2), (0.1, 0.1), (0.3, 0.3), (0.3, 0.1), (0.4, 0.2), (0.2, 0.05)):
        print(f"  true rates OFF {p0:.2f} ON {p1:.2f}: fires {stop_rule(10, p0, p1):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
