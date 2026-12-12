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
#: An editor skill's SKILL.md is the short spine; longer parts are supporting files a hint can point to (decision 10 of epic PPY-439a1a).
SPINE_LINES = 150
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


def skill_problems(name: str, audience: str, text: str) -> list[str]:
    """What is wrong with what a skill teaches, one sentence each, naming the skill and the words (``guidance_checks``): a command that does not exist, and, for
    an ``editor`` skill (served over MCP), a command the hosted tools never run without the words "(command line only)", a link to a file an MCP agent cannot
    open, or a tool that does not exist."""
    from .guidance_checks import text_problems
    from .hints.skill_hints import trigger_problems

    problems = text_problems(f"Skill {name}", text, served=audience == "editor")
    if audience == "editor" and text.startswith("---\n") and len(text.splitlines()) > SPINE_LINES:
        problems.append(f"Skill {name}: SKILL.md has {len(text.splitlines())} lines; keep it a spine of at most {SPINE_LINES} and move long parts into references/*.md, "
                        f"read with papyrus skills show {name} --file references/PART.md")
    if text.startswith("---\n") and "\n---" in text[4:]:   # a SKILL.md: its front matter's triggers must name things that exist
        loaded = yaml.safe_load(text[4:text.index("\n---", 4)]) or {}
        problems += trigger_problems(name, (loaded.get("metadata") or {}) if isinstance(loaded, dict) else {})
    return problems
