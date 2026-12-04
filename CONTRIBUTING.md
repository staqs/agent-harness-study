# Contributing

This is a research notebook with tools, not a product. Issues and corrections are welcome, especially a finding that does not hold.

- Run `python -m pytest -q` before you send a change. Every tool change comes with a test. A new check should be shown red once (plant a fault, see it fail, remove it).
- Findings need a source: a command, a file or a date. A number you cannot source should be deleted, not softened.
- Keep the status words: CHECKED, REPORTED, NOT CHECKED.
- Never add transcript text, tokens, URLs or personal data. The fixtures are synthetic.
- Report every failure. If you cannot say why something failed, write UNATTRIBUTED.

## What goes public, and what stays private

This repo is the public side of a private research workspace. The rule: **what we choose to share goes here; everything else stays private.**

- **Public here:** the method, the setup, the findings in generic words, the tools and tests, the templates, the related-work page.
- **Private, never here:** raw transcripts, real messages and quotes, personal data, product and customer names, internal task and pull-request ids, screenshots of real sessions, keys and tokens.
- **New files are private by default.** Something is public only when it is added here on purpose.
- **Write findings in generic words.** Say "a backend repo", not its name. Give each finding a status (CHECKED, REPORTED, NOT CHECKED) and a source.
- **Every change is scanned.** `python3 scripts/leak_scan.py` checks all files and every commit message for emails, home paths, long secret shapes, pull-request numbers and task ids. It runs in CI on each push and pull request. Run it before you push.
- **Private names are checked on the private side.** The list of names that must never appear is not kept in this public repo, so the private workspace runs a second check before anything is published.
- **Publishing is a human decision.** Nothing is pushed here without the owner's explicit yes, after the scans pass.
- **Keep history honest.** Never backdate a commit. A finding is added with its real date.
