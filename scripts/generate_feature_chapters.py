#!/usr/bin/env python3
"""Add every unlisted .feature to its chapter README (--check lists the features no chapter lists and changes nothing).

A chapter is features_backend/<area>/README.md (and features/README.md for the console suite). A person orders and words the chapter; this script only adds. A feature no chapter
link names is appended, as ``- [<Feature: title>](<file>)``, between ``<!-- generated:chapter-features -->`` and ``<!-- /generated:chapter-features -->`` at the end of the
chapter (the region is created if missing). Existing lines, their order and their wording are never touched: move an entry out of the region into the right group, and reword it,
whenever you like. A link to a file that does not exist is reported, not removed.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = ROOT / "features_backend"
CONSOLE_ROOT = ROOT / "features"
NOT_AN_AREA = {"steps", "fixtures", "__pycache__"}
NOT_CONSOLE_FEATURES = {"step_definitions", "support", "fixtures", "node_modules"}
START = "<!-- generated:chapter-features -->"
END = "<!-- /generated:chapter-features -->"
HEADING = "## Not yet placed in the reading order"
INTRO = "Added by scripts/generate_feature_chapters.py. Move each entry into the group it belongs to, and say in your own words what it specifies."
LINK = re.compile(r"\]\(((?:[a-z0-9-]+/)?[a-z0-9-]+\.feature)\)")


def chapters() -> list[tuple[Path, list[str]]]:
    """Each chapter with the features it must list, as paths relative to the chapter's directory."""
    found = []
    for area in sorted(entry for entry in BACKEND_ROOT.iterdir() if entry.is_dir() and entry.name not in NOT_AN_AREA):
        found.append((area / "README.md", sorted(path.name for path in area.glob("*.feature"))))
    console = sorted(
        str(path.relative_to(CONSOLE_ROOT)) for path in CONSOLE_ROOT.rglob("*.feature") if not NOT_CONSOLE_FEATURES.intersection(path.parts)
    )
    found.append((CONSOLE_ROOT / "README.md", console))
    return found


def title_of(feature: Path) -> str:
    for line in feature.read_text(encoding="utf-8").splitlines():
        if line.startswith("Feature:"):
            return line[len("Feature:"):].strip()
    raise ValueError(f"{feature.relative_to(ROOT)} has no Feature: line")


def updated(chapter: Path, features: list[str]) -> tuple[str, list[str]]:
    text = chapter.read_text(encoding="utf-8")
    listed = set(LINK.findall(text))
    missing = [name for name in features if name not in listed]
    if not missing:
        return text, []
    entries = [f"- [{title_of(chapter.parent / name)}]({name})" for name in missing]
    if START in text and END in text:
        return text.replace(END, "\n".join(entries) + "\n" + END, 1), missing
    region = f"{HEADING}\n\n{INTRO}\n\n{START}\n" + "\n".join(entries) + f"\n{END}\n"
    return text.rstrip("\n") + "\n\n" + region, missing


def main(argv: list[str]) -> int:
    check = "--check" in argv
    problems = []
    for chapter, features in chapters():
        if not chapter.is_file():
            problems.append(f"{chapter.relative_to(ROOT)}: no chapter file; create it with a title, a Documentation: line and the groups")
            continue
        text, missing = updated(chapter, features)
        problems += [f"{chapter.relative_to(ROOT)}: {name}" for name in missing]
        if not check and missing:
            chapter.write_text(text, encoding="utf-8")
    if check and problems:
        print("Features no chapter lists; run scripts/generate_feature_chapters.py:\n  " + "\n  ".join(problems))
    return 1 if check and problems else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
