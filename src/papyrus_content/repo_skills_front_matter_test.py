"""Every skill folder in .agents/skills loads in agent tools: its SKILL.md opens with front matter naming the folder and describing the skill.

Agent tools (Claude Code, Antigravity and others) skip a SKILL.md without it ("invalid frontmatter format"). The packaged editor skills are
links into src/papyrus_content/data/skills and are checked there; this covers the repository's own skill folders too.
"""

from __future__ import annotations

from pathlib import Path

import yaml

SKILLS = Path(__file__).resolve().parents[2] / ".agents" / "skills"


def front_matter(text: str) -> dict:
    assert text.startswith("---\n"), "SKILL.md must open with a --- front matter block"
    end = text.index("\n---", 4)
    data = yaml.safe_load(text[4:end])
    assert isinstance(data, dict), "front matter must be a mapping"
    return data


def test_every_repository_skill_opens_with_a_name_and_a_description():
    folders = sorted(path for path in SKILLS.iterdir() if path.is_dir())
    assert folders, "no skill folders found"
    for folder in folders:
        data = front_matter((folder / "SKILL.md").read_text(encoding="utf-8"))
        assert data.get("name") == folder.name, f"{folder.name}: name must match the folder"
        assert isinstance(data.get("description"), str) and data["description"].strip(), f"{folder.name}: description is required"
