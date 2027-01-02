"""A site's quality rubric (features_backend/stories/quality-rubric.feature). The backend and the guideline files are in-memory fakes."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.command_runner import InvalidArgument, Principal, StaleRevision, StaffReads, ToolForbidden  # noqa: E402
from papyrus_content.guidelines.fakes import FakeBackend, FakeFiles  # noqa: E402
from papyrus_content.guidelines.handlers import with_client  # noqa: E402

PERSON = Principal("staff", "Ada Admin", is_agent=False)


def staff(context, *, admin=True):
    adapter = StaffReads(context.backend)
    adapter.site_admin = admin
    adapter.document_files = context.files
    adapter._bound = lambda: with_client(context.backend, context.files)
    return adapter


def open_site(context):
    context.backend = FakeBackend(publication="ours")
    context.files = FakeFiles(context.backend)
    context.refusal = None


def version_to_quote(context) -> str:
    return staff(context).quality_rubric_show(PERSON)["expectedCurrentVersionId"]


def write(context, text, story_type, *, admin=True, version=None, clear=False):
    adapter = staff(context, admin=admin)
    try:
        context.written = adapter.quality_rubric_set(PERSON, text=None if clear else text, clear=clear, type=story_type, reason="The rubric",
                                                     expectedCurrentVersionId=version or version_to_quote(context))
        context.refusal = None
    except (InvalidArgument, StaleRevision, ToolForbidden) as error:
        context.refusal = error


@given("a site that has written no quality rubric")
def step_no_rubric(context):
    open_site(context)


@given('a site whose quality rubric for the type "{story_type}" is "{text}" and whose site-wide rubric is "{wide}"')
def step_two_rubrics(context, story_type, text, wide):
    open_site(context)
    write(context, wide, None)
    write(context, text, story_type)
    assert context.refusal is None


@when('the quality rubric for the type "{story_type}" is read')
def step_read(context, story_type):
    context.shown = staff(context).quality_rubric_show(PERSON, type=story_type)


@when('an admin writes the quality rubric "{text}" for the type "{story_type}"')
def step_admin_writes(context, text, story_type):
    write(context, text, story_type)


@when('an admin quoting the version "{version}" writes the quality rubric "{text}" for the type "{story_type}"')
def step_admin_writes_stale(context, version, text, story_type):
    write(context, text, story_type, version=version)


@when('an admin clears the quality rubric of the type "{story_type}"')
def step_admin_clears(context, story_type):
    write(context, None, story_type, clear=True)


@when('an editor who is not an admin writes the quality rubric "{text}" for the type "{story_type}"')
def step_editor_writes(context, text, story_type):
    write(context, text, story_type, admin=False)


@then("there is no rubric for it")
def step_none(context):
    assert context.shown["rubric"] is None and context.shown["scope"] is None, context.shown


@then('the version to quote is "{version}"')
def step_version(context, version):
    assert context.shown["expectedCurrentVersionId"] == version, context.shown


@then('the rubric is "{text}" and it is the rubric of that type')
def step_type_rubric(context, text):
    assert (context.shown["rubric"], context.shown["scope"]) == (text, "type"), context.shown


@then('the rubric is "{text}" and it is the site-wide rubric')
def step_site_rubric(context, text):
    assert (context.shown["rubric"], context.shown["scope"]) == (text, "site"), context.shown


@then("the rubric is saved as version {number:d} of the quality-rubric guidelines")
def step_saved_version(context, number):
    assert context.shown["reference"]["versionNumber"] == number and context.shown["reference"]["slug"] == "editorial-doctrine-quality-rubric", context.shown


@then('the site-wide rubric is still "{text}"')
def step_site_still(context, text):
    assert context.shown["siteWide"] == text, context.shown


@then("the write is refused as a stale revision")
def step_stale(context):
    assert isinstance(context.refusal, StaleRevision), context.refusal


@then("the write is refused because only an admin saves")
def step_not_admin(context):
    assert isinstance(context.refusal, ToolForbidden) and "Only an admin may save" in str(context.refusal), context.refusal


@then("the write is refused naming the type")
def step_names_type(context):
    assert isinstance(context.refusal, InvalidArgument) and context.refusal.field == "type", context.refusal


@then('the quality rubric for the type "{story_type}" is still "{text}"')
def step_still(context, story_type, text):
    shown = staff(context).quality_rubric_show(PERSON, type=story_type)
    assert (shown["rubric"], shown["scope"]) == (text, "type"), shown


@then("the site has still written no quality rubric")
def step_still_none(context):
    assert staff(context).quality_rubric_show(PERSON)["reference"] is None
