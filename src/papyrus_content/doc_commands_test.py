"""Every `papyrus <group> <verb>` the documentation shows is a command the registry knows (PPY-8e3e05 audit, 2026-12-10).

The guides and the agent CLI guide have their own drift tests (flags included); this one covers the prose in AGENTS.md and docs/, which named commands that
were renamed or never built (`renderers markus-build`, `references import`, `stories references`). Plans, designs, archives and hand-off notes describe what
was proposed or done at the time, so they are not read.
"""
from __future__ import annotations

import re
from pathlib import Path

from .command_registry import BY_PATH, GROUPS_BY_NAME

ROOT = Path(__file__).resolve().parents[2]
SKIPPED_FOLDERS = {"plans", "design", "archive", "handoffs", "migrations", "architecture", "examples"}
# Dated records of one rollout: they show the commands as they were typed that day.
SKIPPED_FILES = {"distinctive-bump-plan.md", "release-5-130-plan.md"}
# Words that start a command line but are not grammar groups (the CLI's own words).
TOP_LEVEL = {"login", "logout", "whoami", "doctor", "links", "today", "sites", "guide", "help", "mcp", "version", "request", "requests"}   # request(s): the request meter's log prefix
# A `papyrus` followed by words that are prose, not a command.
PROSE_NEXT = {"cli", "command", "commands", "grammar", "tool", "tools", "package", "site", "repo", "repository", "engine", "team", "project", "newsroom", "docs"}
COMMAND = re.compile(r"(?<![\w/.@<-])papyrus((?: --(?:site|auth|backend)[ =]\S+| --(?!site\b|auth\b|backend\b)[\w-]+)*) ([a-z][a-z0-9-]*)((?: [a-z][a-z0-9-]*){0,2})(?![\w-])")


def documented_files() -> list[Path]:
    files = [ROOT / "AGENTS.md", *(path for path in sorted((ROOT / "docs").rglob("*.md"))
                                   if not SKIPPED_FOLDERS & set(path.relative_to(ROOT / "docs").parts[:-1]) and path.name not in SKIPPED_FILES)]
    files += sorted((ROOT / "src/papyrus_content/data").rglob("*.md"))
    return files


def without_old_words(text: str) -> str:
    """The first column of a table headed Old or Was names words that were removed (docs/releasing.md says what replaced them): it is not a list of commands."""
    out, old_table = [], False
    for line in text.splitlines():
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if cells and cells[0].lower() in {"old", "was"}:
                old_table = True
            elif old_table and len(cells) > 1:
                line = "|" + "|".join(["", *cells[1:]]) + "|"
        else:
            old_table = False
        out.append(line)
    return "\n".join(out)


def code_spans(text: str) -> list[str]:
    """The text inside fenced blocks and backticks: a command is only a command there, so prose such as 'papyrus is' is never read."""
    spans = re.findall(r"```[^\n]*\n(.*?)```", text, re.S)
    return [*spans, *re.findall(r"(?<!`)`([^`\n]+)`(?!`)", re.sub(r"```.*?```", "", text, flags=re.S))]


def unknown_commands(text: str) -> list[str]:
    found = []
    for span in code_spans(without_old_words(text)):
        for line in span.splitlines():
            for match in COMMAND.finditer(line):
                words = [match.group(2), *match.group(3).split()]
                group = words[0]
                if group in TOP_LEVEL or (group in PROSE_NEXT and len(words) == 1):
                    continue
                if group in GROUPS_BY_NAME:
                    # a full command, or the start of one (`papyrus system content` prints that sub-noun's commands)
                    if len(words) == 1 or tuple(words[:2]) in BY_PATH or tuple(words[:3]) in BY_PATH:
                        continue
                    sub_noun = any(path[:2] == tuple(words[:2]) for path in BY_PATH)   # `papyrus system content` lists that sub-noun's commands
                    if sub_noun and len(words) == 2:
                        continue
                    found.append(" ".join(words[:3] if sub_noun else words[:2]))
                else:
                    found.append(" ".join(words[:2]))
    return found


def test_every_papyrus_command_the_docs_show_is_in_the_registry():
    problems = {}
    for path in documented_files():
        unknown = sorted(set(unknown_commands(path.read_text(encoding="utf-8"))))
        if unknown:
            problems[path.relative_to(ROOT).as_posix()] = unknown
    assert not problems, "\n".join(f"{name}: {', '.join(words)}" for name, words in problems.items())
