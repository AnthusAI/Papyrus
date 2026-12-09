#!/bin/zsh
cd /Users/home/Projects/Papyrus/.claude/worktrees/agent-a22a60149f2127f83
export PYTHONPATH=src:procedures/newsroom/tests:/Users/home/.local/share/uv/tools/papyrus-newsroom/lib/python3.12/site-packages
exec /Users/home/miniconda3/bin/pytest -q -p no:cacheprovider "$@"
