#!/bin/bash
# usage: live.sh <papyrus_content args...>   (read-only live runs against MoM production)
cd /Users/home/Projects/Machines-on-Machines/Machines-on-Machines-worktrees/rebalance || exit 1
export PAPYRUS_SITE=newsroom.machines-on-machines.anth.us AWS_PROFILE=papyrus-production
export PYTHONPATH=/Users/home/Projects/Papyrus/.claude/worktrees/agent-a7448617589e1ed69/src
PY=/private/tmp/claude-502/-Users-home-Projects/f48eecf1-1905-4a55-ae79-973fb25835bd/scratchpad/venv-robots/bin/python
for attempt in 1 2 3; do
  out=$("$PY" -m papyrus_content "$@" 2>&1)
  if echo "$out" | grep -q "nodename nor servname"; then sleep 3; continue; fi
  break
done
echo "$out"
