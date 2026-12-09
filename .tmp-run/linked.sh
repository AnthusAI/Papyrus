#!/bin/bash
# usage: linked.sh story...   prints the see_also lines of stories show
for s in "$@"; do
  echo "=== $s"
  bash /Users/home/Projects/Papyrus/.claude/worktrees/agent-a7448617589e1ed69/.tmp-run/live.sh stories show --story "$s" 2>&1 | grep -i "see_also\|related" | cut -c1-200
done
