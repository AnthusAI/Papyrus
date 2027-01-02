"""Steps for features_backend/guidance/hint-table-checks.feature: the checks over the hint table, on made-up entries and on the packaged table."""
from __future__ import annotations

import dataclasses

from behave import given, then, when

from papyrus_content.hints import Entry, packaged_table
from papyrus_content.hints.checks import guidance_features, table_problems

BASE = Entry(id="test.entry", after="figures check", when="figure_check_passed", kind="related", why="A plain reason.", command="papyrus figures rules show")
SHOWN = "\n      | test.entry |\n"


@given('the hint table holds an entry "{hint_id}" whose {field} is "{value}"')
def entry_with(context, hint_id, field, value):
    context.entry = dataclasses.replace(BASE, id=hint_id, **{field: value})
    context.features = guidance_features() + SHOWN


@given('the hint table holds an entry "{hint_id}" for "{words}" with no "{flag}" and no "{same}" in its needs')
def entry_missing_flag(context, hint_id, words, flag, same):
    context.entry = dataclasses.replace(BASE, id=hint_id, command=f"papyrus {words} story-1 --version-id v-1", body=True)
    context.features = guidance_features() + SHOWN


@given('the hint table holds an entry "{hint_id}" that no guidance feature shows')
def unseen(context, hint_id):
    context.entry = dataclasses.replace(BASE, id=hint_id)
    context.features = guidance_features()


@when("the hint checks run")
def run_checks(context):
    context.problems = table_problems((context.entry,), features=context.features)


@when('"{flag}" is listed in the entry\'s needs')
def list_need(context, flag):
    context.entry = dataclasses.replace(context.entry, needs={flag: "why the text changed"})
    context.problems = table_problems((context.entry,), features=context.features)


@then('they fail, naming "{hint_id}" and "{named}"')
def fail_naming(context, hint_id, named):
    assert any(hint_id in problem and named in problem for problem in context.problems), context.problems


@then('the checks find nothing wrong with "{hint_id}"')
def nothing_wrong_with(context, hint_id):
    assert [problem for problem in context.problems if hint_id in problem] == [], context.problems


@when("the hint checks run on the packaged hint table")
def run_packaged(context):
    context.problems = table_problems(packaged_table())

# "they find nothing wrong" is the shared step in skills_one_source_steps.py: it reads context.problems.
