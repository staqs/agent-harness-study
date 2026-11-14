#!/usr/bin/env bash
# Append one dated line to log/journal.md, commit it and push it. Counts and decisions only, never transcript text.
# usage: tools/journal.sh "what we did or found (add F-numbers if it is a finding)"
set -euo pipefail
cd "$(dirname "$0")/.."
msg="${1:?usage: tools/journal.sh \"one line\"}"
day="$(date +%Y-%m-%d)"
f=log/journal.md
grep -q "^## $day\$" "$f" || printf '## %s\n' "$day" >> "$f"
printf -- '- %s\n' "$msg" >> "$f"
git add "$f"
git commit -q -m "journal: ${msg:0:60}

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
# Never stash. If the tree has other unsaved changes a pull would refuse, so just try the push.
if ! git push -q origin main 2>/dev/null; then
  git pull -q --rebase origin main 2>/dev/null && git push -q origin main || echo "push NOT done: commit or move your other changes, then run git pull --rebase origin main and git push"
fi
echo "journal updated; unpushed: $(git rev-list --count main --not --remotes)"
