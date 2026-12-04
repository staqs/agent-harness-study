#!/usr/bin/env python3
"""Scan this repo for things that must never be public.

Checks every tracked file and every commit message (all refs) for: personal
emails, home-folder paths, long secret shapes, pull-request numbers and task
ids. Exit 0 = clean, 1 = hits. Names of private products are NOT listed here
(this file is public); the private side keeps its own list.
"""
from __future__ import annotations

import re
import subprocess
import sys

PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}"),
    "home path": re.compile(r"/Users/[A-Za-z0-9._-]{2,}"),
    "secret shape": re.compile(
        r"AGE-SECRET-KEY-1[A-Z0-9]{30,}|sk_(?:live|test)_[A-Za-z0-9]{20,}|cfat_[A-Za-z0-9]{20,}"
        r"|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{14,}|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}"
    ),
    "pull request number": re.compile(r"(?<![&\w])#[0-9]{3,4}\b"),
    "task id": re.compile(r"\bP[0-9]-[0-9]+(?:\.[0-9]+)?\b"),
}
ALLOWED_EMAILS = {
    "noreply@anthropic.com",
    "botchway44@users.noreply.github.com",
    "someone@example.com",
    "operator@example.com",
    "bob@example.com",
    "jane@example.com",
}
SKIP_PATHS = {"scripts/leak_scan.py", "tests/test_leak_scan.py"}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def scan_text(label: str, text: str) -> list[str]:
    hits: list[str] = []
    for name, rx in PATTERNS.items():
        for m in rx.finditer(text):
            if name == "email" and m.group(0) in ALLOWED_EMAILS:
                continue
            hits.append(f"{label}: {name}: {m.group(0)[:6]}...")  # never print the whole value
    return hits


def main() -> int:
    hits: list[str] = []
    for path in git("ls-files").splitlines():
        if path in SKIP_PATHS:
            continue
        try:
            text = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        hits += scan_text(path, text)
    for line in git("log", "--all", "--format=%H%x1f%an <%ae>%x1f%s %b%x1e").split("\x1e"):
        parts = line.strip().split("\x1f")
        if len(parts) == 3:
            hits += scan_text(f"commit {parts[0][:8]}", parts[1] + " " + parts[2])
    if hits:
        print("LEAK SCAN: %d hit(s)" % len(hits))
        print("\n".join(sorted(set(hits))))
        return 1
    print("LEAK SCAN: clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
