"""The stories commands were renamed (PPY-617c64): nothing still names a removed route, and every removed route points to its new words."""
from __future__ import annotations

import re
from pathlib import Path

from papyrus.operator.command_usage import _ENTRIES
from papyrus.operator.command_usage_generated import GENERATED
from papyrus.operator.group_commands import COMMAND_USAGE as GROUP_USAGE
from papyrus.operator.help_dispatch import route_tree

from . import cli
from .command_registry import BY_PATH, FORMER_BY_WORDS, GENERATED_CLI_ROUTES

REMOVED = ("save-version", "save-draft", "set-stars", "versions", "next", "evidence", "move", "step", "set-slug", "set-type", "schedule", "withdraw",
           "note", "agent-note", "schedule-list", "schedule-suggest", "pull", "check-links", "checklist-backfill", "lens-check", "fact-check", "measure", "outline", "draft",
           "head-index", "languages", "decks")
RETIRED = ("restore",)   # `stories unpublish` puts the version back to draft, so `stories publish` republishes it; the withdrawal library still prints the old word until its removal is decided
STALE = re.compile(r"papyrus (?:--auth \w+ )?stories (%s)(?![\w-])" % "|".join(REMOVED))   # RETIRED words are checked in the Former test only
ROOT = Path(__file__).resolve().parents[2]
SCANNED = ("src", "docs", ".agents/skills", "skills", "lib", "scripts")
SUFFIXES = {".py", ".md", ".ts", ".tsx", ".json", ".yaml", ".yml", ".txt", ".mjs", ".js"}


def is_a_test(path: Path) -> bool:
    return path.name.endswith("_test.py") or path.name.startswith(("test_", "test-")) or ".test." in path.name or "features" in path.parts


def test_no_text_names_a_removed_stories_route():
    found = []
    for folder in SCANNED:
        for path in (ROOT / folder).rglob("*"):
            if not path.is_file() or path.suffix not in SUFFIXES or "node_modules" in path.parts or is_a_test(path):
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if STALE.search(line):
                    found.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()[:100]}")
    assert not found, "\n".join(found[:40])


def test_former_covers_every_removed_route():
    assert {words[1] for words in FORMER_BY_WORDS if words[0] == "stories"} == set(REMOVED) | set(RETIRED) | {"set-stars"}
    for old in ("save-version", "save-draft", "set-stars", "versions", "next", "evidence", "move", "step", "set-slug", "set-type", "schedule", "withdraw"):
        former = FORMER_BY_WORDS[("stories", old)]
        assert former.new and all(tuple(words.split()) in BY_PATH for words in former.new), old


def test_removed_routes_are_gone_from_every_cli_table():
    removed = set(REMOVED) | set(RETIRED) | {"show", "create", "link-reference", "link-concept", "link-story", "localize", "retire"}
    assert not removed & set(route_tree().get("stories", {}))
    assert not {route for route in cli.PORTED_COMMANDS if route.split(":", 1)[0] == "stories" and route.split(":", 1)[1] in removed}
    assert not {route for route in GENERATED_CLI_ROUTES if route.startswith("stories:")}
    assert not [words for words in _ENTRIES if words.split()[0] == "stories" and words.split()[1] in removed]
    assert not [words for words in GENERATED if words.startswith("stories ") and words.split()[1] in removed]
    assert not [key for key in GROUP_USAGE if key[0] == "stories" and key[1] in removed]
