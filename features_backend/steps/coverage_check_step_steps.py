"""Steps for features_backend/stories/coverage-check-step.feature (PPY-f6f19d). The checklist machinery is the one the other checklist features drive."""
from __future__ import annotations

from pathlib import Path

import sys

from behave import then, when

sys.path.insert(0, str(Path(__file__).resolve().parent))

DATA = Path(__file__).resolve().parents[2] / "src" / "papyrus_content" / "data"


def _read(*parts: str) -> str:
    return " ".join((DATA.joinpath(*parts)).read_text(encoding="utf-8").split())


@then('the checklist item "{key}" is the first item of the checklist')
def first_item(context, key):
    from papyrus_content.story_checklist import read_steps
    from story_checklist_steps import client_of, lineage_of

    steps = sorted(read_steps(client_of(context), lineage_of(context)), key=lambda row: int(row["stepOrder"]))
    assert steps[0]["stepKey"] == key, [row["stepKey"] for row in steps][:4]


@then('the first step line of the procedure output is for "{key}"')
def first_step_line(context, key):
    lines = [line.split("\t") for line in context.output.splitlines() if line.startswith("step\t")]
    assert lines and lines[0][1] == key, lines[:2]


@then('the reporting skill tells an agent to run "{command}" before it pitches')
def skill_before_pitch(context, command):
    text = _read("skills", "reporting", "SKILL.md")
    section = text[text.index("## Check existing coverage before you pitch"):text.index("## Reporting sequence")]
    assert command in section and "Before you pitch a lead" in section and "pitch only after that" in section.lower(), section[:300]


@then("the reporting skill says a failed lookup is never no prior coverage")
def skill_lookup_fails(context):
    text = _read("skills", "reporting", "SKILL.md")
    assert "NOT CHECKED" not in text and "fails with an error" in text and "you may not conclude there is no prior coverage" in text, text[:200]


@then("the reporting skill keeps the coverage check separate from the trend scan")
def skill_separate(context):
    text = _read("skills", "reporting", "SKILL.md")
    assert "keep it separate from the trend scan" in text and "papyrus ideas generate-from-trends" in text


@then('the guide "{name}" teaches "{command}"')
def guide_teaches(context, name, command):
    assert command in _read("guides", f"{name}.md")


@then('the guide "{name}" tells an agent to check coverage before it pitches')
def guide_before_pitch(context, name):
    text = _read("guides", f"{name}.md")
    assert "Before you pitch a lead" in text and "NOT CHECKED" not in text and "`coverage` checklist step" in text


@when('I run "stories set-stage" for the Story to "{stage}", quoting the version-id and revision it has now')
def set_stage_quoting_now(context, stage):
    import json
    from papyrus_content.story_reporting import latest_story_version
    from story_checklist_steps import client_of, lineage_of
    from story_procedure_steps import run_command

    row = latest_story_version(client_of(context), lineage_of(context))
    revision = json.dumps([row["updatedAt"], row.get("starRevision")], separators=(",", ":"))
    run_command(context, "stories set-stage", f"{lineage_of(context)} --version-id {row['id']} --revision '{revision}' --stage {stage}")
