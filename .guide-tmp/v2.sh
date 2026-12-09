#!/bin/zsh
cd /Users/home/Projects/Papyrus/.claude/worktrees/agent-a22a60149f2127f83/.guide-tmp
export PAPYRUS_SITE=newsroom.machines-on-machines.anth.us AWS_PROFILE=papyrus-production PAPYRUS_GRAPHQL_TIMEOUT_SECONDS=300
exec papyrus --allow-cross-root "$@"
