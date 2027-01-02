#!/usr/bin/env python3
"""Rewrite the agent inventory in docs/automated-processes.md from the core agent definitions (--check says whether it is stale and changes nothing)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT / "src", ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import agent_runbook  # noqa: E402
from papyrus_content.agent_definitions.definition import CORE_DIRECTORY, load_sets, resolve  # noqa: E402

PAGE = ROOT / "docs" / "automated-processes.md"


def main(argv: list[str]) -> int:
    loaded = load_sets(CORE_DIRECTORY, CORE_DIRECTORY)
    if loaded.problems:
        print("The core agent definitions are refused:\n  " + "\n  ".join(f"{p.definition} {p.line}: {p.message}" for p in loaded.problems))
        return 1
    definitions = resolve(loaded)
    page = PAGE.read_text(encoding="utf-8")
    if "--check" in argv:
        problem = agent_runbook.stale_in(page, definitions)
        if problem:
            print(problem)
        return 1 if problem else 0
    updated = agent_runbook.replace_block(page, agent_runbook.inventory(definitions))
    if updated != page:
        PAGE.write_text(updated, encoding="utf-8")
        print(f"wrote {PAGE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
