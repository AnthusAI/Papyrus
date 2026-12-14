"""The release readiness page held against the design and the repository (features_backend/agents/release-readiness.feature, PPY-21a2e6)."""
from __future__ import annotations

import re
from pathlib import Path

from behave import given, then

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs" / "always-on-release-readiness.md"
DESIGN = ROOT / "docs" / "design" / "always-on-agents-architecture.md"
PATH_PATTERN = re.compile(r"`((?:features_backend|features|scripts|src|docs|infra)/[^`\s]+?)`")


def _design_lines() -> list[str]:
    section = DESIGN.read_text().split("### 18.1 Checklist", 1)[1].split("### 18.2", 1)[0]
    return [line[len("- [ ] "):].strip() for line in section.splitlines() if line.startswith("- [ ] ")]


def _design_order() -> list[str]:
    section = DESIGN.read_text().split("### 18.2 The order", 1)[1].split("Each step is one site first", 1)[0]
    return [match.group(1) for match in re.finditer(r"^\d+\. (.+)$", section, re.M)]


def _rows(table_title: str) -> list[list[str]]:
    lines = PAGE.read_text().split(table_title, 1)[1].splitlines()
    table = []
    for line in lines[next(index for index, line in enumerate(lines) if line.startswith("|")):]:
        if not line.startswith("|"):
            break
        table.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return table[2:]   # the heading row and the rule under it


@given("the release readiness page and the architecture's checklist")
def page(context):
    context.page_text = PAGE.read_text()
    context.rows = _rows("## The lines")
    context.steps = _rows("## The order")


@then("the page has one row for each of the 15 lines of section 18.1, numbered R1 to R15 in order")
def rows_in_order(context):
    assert len(_design_lines()) == 15, _design_lines()
    assert [row[0] for row in context.rows] == [f"R{number}" for number in range(1, 16)], [row[0] for row in context.rows]


@then("each row repeats its design line")
def repeats(context):
    for row, line in zip(context.rows, _design_lines()):
        assert row[1].rstrip(".") == re.sub(r"\s+", " ", line).rstrip("."), (row[1], line)


@then("every row names at least one spec or check")
def names_proof(context):
    for row in context.rows:
        assert PATH_PATTERN.findall(row[2]), f"{row[0]} names nothing that proves it"


def _exists(path: str) -> bool:
    return (ROOT / path.split(" ")[0]).exists()


@then("every spec or check a row names exists in the repository")
def files_exist(context):
    missing = [(row[0], path) for row in context.rows for path in PATH_PATTERN.findall(row[2]) if not _exists(path)]
    assert not missing, missing


@then("every feature a row names is listed in its chapter")
def features_listed(context):
    for row in context.rows:
        for path in PATH_PATTERN.findall(row[2]):
            if path.startswith("features_backend/") and path.endswith(".feature"):
                chapter = ROOT / Path(path).parent / "README.md"
                assert chapter.exists() and Path(path).name in chapter.read_text(), f"{path} is not in {chapter.relative_to(ROOT)}"


@then("every row that waits on open work names a Kanbus issue that exists")
def open_work_exists(context):
    for row in context.rows:
        ids = re.findall(r"PPY-[0-9a-f]{6}", row[3])
        if row[3].lower().startswith("none"):
            assert not ids or row[3].lower().startswith("none;"), row
            continue
        assert ids, f"{row[0]} waits on something and names no issue"
        for found in ids:   # read the board's own files: the kbs binary is not installed on every test machine
            on_board = list((Path(ROOT) / "project" / "issues").glob(f"{found}*.json"))
            assert on_board, f"{row[0]} names {found}, which is not on the board"


@then("the order has the 15 steps of section 18.2 in order")
def order(context):
    assert len(_design_order()) == 15
    assert [row[0] for row in context.steps] == [str(number) for number in range(1, 16)], [row[0] for row in context.steps]


@then("every line a step needs is one of the lines of the page")
def lines_needed(context):
    known = {row[0] for row in context.rows}
    for step in context.steps:
        named = {f"R{number}" for number in re.findall(r"R(\d+)", step[2])}
        for span in re.finditer(r"R(\d+) to R(\d+)", step[2]):
            named |= {f"R{number}" for number in range(int(span.group(1)), int(span.group(2)) + 1)}
        assert named and named <= known, (step[0], named - known)


@then("the page tells the person to record each pass as a comment on the readiness task and says a failed line is never recorded as passed")
def how_recorded(context):
    assert 'kbs comment PPY-21a2e6 "R5 PASS' in context.page_text
    assert "is never recorded as passed" in context.page_text
