"""The packaged skills: one folder each under ``data/skills/<name>/``, the single copy read by editors' sessions, by procedure agents and by the repository.

A skill's ``SKILL.md`` names it and says who it is for in its front matter: ``metadata.audience`` is ``editor`` (an editor's agent loads it over the
``papyrus`` tool or the command line) or ``agent`` (a procedure agent loads it; it is never served to a connector). ``skills list`` and ``skills show`` read
them through the grammar; ``skill_directory`` gives the folder of one skill to the code that loads skills for procedure agents.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

SKILLS_DIRECTORY = Path(__file__).parent / "data" / "skills"
AUDIENCES = ("editor", "agent")
SKILL_FILE = "SKILL.md"
_NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class UnknownSkill(KeyError):
    """No packaged skill has this name."""


def skill_directory(name: str) -> Path:
    """The folder of the packaged skill ``name`` (the folder that holds its ``SKILL.md`` and its supporting files)."""
    folder = SKILLS_DIRECTORY / name
    if not isinstance(name, str) or not _NAME.match(name) or not (folder / SKILL_FILE).is_file():
        raise UnknownSkill(name)
    return folder


def skill_names() -> list[str]:
    return sorted(folder.name for folder in SKILLS_DIRECTORY.iterdir() if (folder / SKILL_FILE).is_file())


def front_matter(name: str) -> dict:
    """The parsed front matter of the skill's ``SKILL.md``."""
    text = (skill_directory(name) / SKILL_FILE).read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"Skill {name} has no front matter.")
    block = text[4:text.index("\n---", 4)]
    loaded = yaml.safe_load(block)
    if not isinstance(loaded, dict):
        raise ValueError(f"Skill {name} has no front matter.")
    return loaded


def skill_summary(name: str) -> dict:
    """``{name, description, audience}`` for one skill, the description on one line."""
    meta = front_matter(name)
    audience = (meta.get("metadata") or {}).get("audience", "")
    return {"name": str(meta.get("name", "")), "description": " ".join(str(meta.get("description", "")).split()), "audience": str(audience)}


def list_skills(audiences: frozenset[str] | set[str] | tuple[str, ...] = AUDIENCES) -> list[dict]:
    """The packaged skills whose audience is in ``audiences``, by name."""
    return [summary for summary in (skill_summary(name) for name in skill_names()) if summary["audience"] in audiences]


def supporting_file(name: str, relative: str) -> Path | None:
    """The file ``relative`` inside the skill's folder, or None when it names nothing there or reaches outside the folder."""
    folder = skill_directory(name).resolve()
    candidate = (folder / relative).resolve()
    if folder not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def _errors():
    from . import command_runner

    return command_runner


class StaffSkillCommands:
    """``skills list`` and ``skills show``, mixed into ``command_runner.StaffReads``. They read the package and no site."""

    #: The audiences this server serves. A connector serves ``editor`` skills only; the command line sets both (``grammar_cli._staff``).
    skill_audiences: frozenset[str] = frozenset({"editor"})

    def skills_list(self, principal) -> dict:
        return {"skills": list_skills(self.skill_audiences)}

    def skills_show(self, principal, *, name: str, file: str | None = None, withDesignSystem: bool | None = None) -> dict:
        tools = _errors()
        try:
            summary = skill_summary(name)
        except UnknownSkill:
            raise tools.NotFound(f"No skill named {name!r}. `skills list` lists the skills.", field="name") from None
        if summary["audience"] not in self.skill_audiences:
            raise tools.NotFound(f"No skill named {name!r}. `skills list` lists the skills.", field="name")
        relative = file or SKILL_FILE
        path = supporting_file(name, relative)
        if path is None:
            raise tools.InvalidArgument(f"Skill {name!r} has no file {relative!r}; give a path inside the skill's folder.", field="file")
        result = {"name": name, "audience": summary["audience"], "file": path.relative_to(skill_directory(name).resolve()).as_posix(), "text": path.read_text(encoding="utf-8")}
        if not withDesignSystem:   # a skill is packaged text and reads no site; only the option reads one
            return result
        from .figures.design_system_bundle import attach

        return attach(result, self._site_client(), True)


_FENCED = re.compile(r"```[^\n]*\n(.*?)```", re.S)


def command_lines(text: str) -> list[str]:
    """The ``papyrus ...`` commands inside the fenced blocks of a skill's text: a command that runs on over several lines is joined, a trailing shell comment dropped."""
    lines = []
    for block in _FENCED.findall(text):
        joined = re.sub(r"\\\n\s*", "", block)
        lines.extend(re.sub(r"\s+#.*$", "", line) for line in joined.splitlines() if line.startswith("papyrus "))
    return lines


def skill_problems(name: str, audience: str, text: str) -> list[str]:
    """What is wrong with the commands a skill teaches, one sentence each, naming the skill and the line: a line that is not a command of the grammar, and, for an
    ``editor`` skill, a command that is not in the editorial lane (an operator command needs AWS credentials, and the papyrus tools never serve it)."""
    from .command_grammar import CommandLineError, Run, parse_command, tokenize
    from .grammar_cli import _strip_cli_flags

    problems = []
    for line in command_lines(text):
        parsed, failure = None, None
        for body in (None, "Text"):   # a command that takes its text in the body parses once a body is given
            try:
                words = _strip_cli_flags(tokenize(line))[0]
                parsed = parse_command(words, body=body, cli=True)
                break
            except CommandLineError as error:
                failure = error
        if parsed is None:
            problems.append(f"Skill {name}: `{line}` is not a papyrus command ({failure.message})")
        elif audience == "editor" and isinstance(parsed, Run) and (parsed.verb.lane != "editorial" or parsed.verb.cli_function):
            problems.append(f"Skill {name}: `{line}` is an operator command, and an editor skill may teach only editorial-lane commands")
    return problems
