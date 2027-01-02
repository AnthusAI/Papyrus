"""Steps for features_backend/guidance/skill-and-guide-checks.feature: the checks over skills, guides and Story procedure step notes."""
from __future__ import annotations

from pathlib import Path

from behave import given, then, when

from papyrus_content.guidance_checks import note_problems, text_problems
from papyrus_content.skills import SKILLS_DIRECTORY, skill_names, skill_problems, skill_summary

GUIDES = Path(SKILLS_DIRECTORY).parent / "guides"


@given('a packaged skill whose audience is {audience} contains the words "{words}"')
def skill_with_words(context, audience, words):
    context.sample = ("skill", "sample-skill", audience, f"# A skill\n\n{words}\n")
    context.sample_skill = ("sample-skill", audience, context.sample[3], words)   # read by "the skill checks run" in skills_one_source_steps.py


@given('a packaged guide contains the words "{words}"')
def guide_with_words(context, words):
    context.sample = ("guide", "sample-guide", "editor", f"# A guide\n\nOne line.\n\n{words}\n")


@given('a packaged guide holds a section "{heading}" whose text names "{words}"')
def guide_with_section(context, heading, words):
    context.sample = ("guide", "sample-guide", "editor", f"# A guide\n\nOne line.\n\n{heading}\n\nRun {words} first.\n\n## Next\n\nNothing else.\n")


@given('a step\'s note points to "{words}"')
def step_note(context, words):
    context.sample = ("step", "illustration", "editor", f"Done when the records prove it ({words}).")


def _check(context):
    kind, name, audience, text = context.sample
    if kind == "skill":
        context.problems = skill_problems(name, audience, text)
    elif kind == "guide":
        context.problems = text_problems(f"Guide {name}", text, served=True)
    else:
        context.problems = note_problems(f"Step {name}", text)


@when("the guide checks run")
def guide_checks(context):
    _check(context)


@when("the step note checks run")
def note_checks(context):
    _check(context)


@when('the words become "{words}"')
def words_become(context, words):
    kind, name, audience, _text = context.sample
    context.sample = (kind, name, audience, f"# A skill\n\n{words}\n")
    _check(context)


@then('they fail, naming the {kind} and "{named}"')
def fail_naming(context, kind, named):
    name = context.sample[1]
    assert context.problems and any(name in problem and named in problem for problem in context.problems), context.problems


@then("the checks find nothing wrong")
def nothing_wrong(context):
    assert context.problems == [], context.problems


@when("the checks run on every packaged skill, guide and step note")
def every_text(context):
    from papyrus_content.newsroom_process import STEPS

    context.problems = []
    for name in skill_names():
        for path in sorted((SKILLS_DIRECTORY / name).rglob("*.md")):
            context.problems += skill_problems(name, skill_summary(name)["audience"], path.read_text(encoding="utf-8"))
    for path in sorted(GUIDES.glob("*.md")):
        context.problems += text_problems(f"Guide {path.stem}", path.read_text(encoding="utf-8"), served=True)
    for step in STEPS:
        context.problems += note_problems(f"Step {step.key}", step.note)


@given("a packaged skill whose audience is editor has a SKILL.md of {count:d} lines")
def long_skill(context, count):
    text = "---\nname: sample-skill\ndescription: A sample.\nmetadata:\n  audience: editor\n---\n\n# A skill\n" + "One plain line.\n" * count
    context.sample = ("skill", "sample-skill", "editor", text)
    context.sample_skill = ("sample-skill", "editor", text, "references")
