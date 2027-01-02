"""What editors read never sends them to AWS (PPY-92351a, epic PPY-83bba1).

Every guide ``papyrus guide`` prints and every skill the package carries is read. A page that names an AWS credential must be listed below with the reason, so a new instruction to use AWS is
a decision and not an accident. Nothing that explains picture work may be listed: an editor brings a picture in and puts it on a Story with their sign-in alone.
"""
from __future__ import annotations

import re
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
NAMES_AWS = re.compile(r"(?<![\w-])aws (?=[a-z])|--auth iam|AWS_PROFILE")
PICTURE_PAGES = ("guides/add-a-picture.md", "guides/check-a-figure.md", "skills/image-work", "skills/figures")

#: The pages that name AWS, and why. A skill is one entry for its folder.
MAY_NAME_AWS = {
    "guides/checks.md": "says which language runs are the operator's",
    "guides/curate-knowledge.md": "says the operator lane also exists",
    "guides/curate-references.md": "says which Reference commands are the operator's",
    "guides/find.md": "says the operator lane reads the search document another way",
    "guides/getting-started.md": "explains the two lanes",
    "guides/inspect-the-system.md": "system maintenance is the operator's",
    "guides/publish.md": "system pages commands are the operator's",
    "guides/ratings.md": "says which rating commands are the operator's",
    "guides/check-a-draft.md": "says what an operator run may save",
    "guides/troubleshooting.md": "explains the sign-in errors of both lanes",
    "skills/category-steering": "sends steering and corpus files with aws s3 until PPY-cdd930",
    "skills/reference-intake": "sends corpus files with aws s3 until PPY-cdd930",
    "skills/editorial-copyedit-cycle": "a whole-publication operator run",
    "skills/knowledge-query": "explains the operator lane and local execution",
    "skills/newsroom-research-workflow": "an operator's research run",
    "skills/newsroom-story-cycle": "a whole-newsroom operator run",
    "skills/page-refresh": "tells the reader never to run the CDN command",
    "skills/reference-curation-signals": "an operator's recompute",
}


def pages() -> dict[str, str]:
    """Each guide by its path and each skill by its folder, with all its text."""
    found: dict[str, str] = {}
    for path in sorted((DATA / "guides").rglob("*.md")):
        found[path.relative_to(DATA).as_posix()] = path.read_text(encoding="utf-8")
    for path in sorted(DATA.glob("skills/*/**/*")):
        if path.is_file() and path.suffix in (".md", ".sh", ".py", ".yml", ".yaml"):
            skill = "/".join(path.relative_to(DATA).parts[:2])
            found[skill] = found.get(skill, "") + path.read_text(encoding="utf-8")
    return found


def test_a_page_that_names_aws_says_why_here():
    naming = {name for name, text in pages().items() if NAMES_AWS.search(text)}
    assert sorted(naming - set(MAY_NAME_AWS)) == [], "these pages tell their reader about AWS: use the signed-in command, or list the page with its reason"
    assert sorted(set(MAY_NAME_AWS) - naming) == [], "these pages no longer name AWS: take them off the list"


def test_picture_work_never_names_aws():
    read = pages()
    for page in PICTURE_PAGES:
        assert page in read, f"{page} moved: name its new place here"
        assert page not in MAY_NAME_AWS and not NAMES_AWS.search(read[page]), page
