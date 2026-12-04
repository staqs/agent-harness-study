# Contributing

This is a research notebook with tools, not a product. Issues and corrections are welcome, especially a finding that does not hold.

- Run `python -m pytest -q` before you send a change. Every tool change comes with a test. A new check should be shown red once (plant a fault, see it fail, remove it).
- Findings need a source: a command, a file or a date. A number you cannot source should be deleted, not softened.
- Keep the status words: CHECKED, REPORTED, NOT CHECKED.
- Never add transcript text, tokens, URLs or personal data. The fixtures are synthetic.
- Report every failure. If you cannot say why something failed, write UNATTRIBUTED.
