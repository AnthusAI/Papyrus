#!/bin/bash
# usage: many.sh story1 story2 ...   prints a compact view of suggest-links for each
for s in "$@"; do
  echo "=== $s"
  bash /Users/home/Projects/Papyrus/.claude/worktrees/agent-a7448617589e1ed69/.tmp-run/live.sh stories suggest-links --story "$s" --limit 5 --budget 3000 2>&1 | grep -v "^     papyrus" | grep -v "^papyrus request meter" | cut -c1-300
done
