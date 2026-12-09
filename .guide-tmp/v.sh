#!/bin/zsh
cd /Users/home/Projects/Machines-on-Machines/Machines-on-Machines-worktrees/rebalance
export PAPYRUS_SITE=newsroom.machines-on-machines.anth.us AWS_PROFILE=papyrus-production PAPYRUS_GRAPHQL_TIMEOUT_SECONDS=300
exec "$@"
