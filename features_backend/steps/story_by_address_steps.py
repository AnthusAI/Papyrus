"""A Story given by its address or public id (features_backend/stories/story-by-address.feature): the real reader behind run_command, over the fake site."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import story_reference_test as helpers  # noqa: E402
from papyrus_content.command_runner import InvalidArgument, NotFound, run_command  # noqa: E402


def _text(context, value: str) -> str:
    named = {"the lineage id": helpers.LINEAGE, "the public id": helpers.ID}
    return named.get(value) or value.replace("{id}", helpers.ID).replace("{other}", helpers.OTHER_ID)


@given('a site "machines.example" with the published article "The sound", its Spanish edition and a second article "Other"')
def _site(context):
    context.client = helpers.site()
    context.staff = helpers.Recorder(context.client)
    context.refusal = None


def _run(context, words, **arguments):
    try:
        context.result = run_command(helpers.PRINCIPAL, words, arguments, staff=context.staff)
    except (InvalidArgument, NotFound) as error:
        context.refusal = error


@when('the command "{words}" is given the Story "{story}"')
def _runs(context, words, story):
    _run(context, words, lineageId=_text(context, story))


@when('the related-link command is given the Story "{story}" and the second Story "{second}"')
def _links(context, story, second):
    _run(context, "stories related link", lineageId=_text(context, story), to=_text(context, second))


@then("the command receives the lineage id and the site was not read")
def _no_read(context):
    assert context.staff.calls[-1][1] == {"lineageId": helpers.LINEAGE} and context.client.calls == []


@then("the command receives the lineage id")
def _lineage(context):
    assert context.staff.calls[-1][1]["lineageId"] == helpers.LINEAGE, context.refusal


@then("the command receives the lineage id and the answer says it was resolved from the public id")
def _resolved(context):
    assert context.staff.calls[-1][1] == {"lineageId": helpers.LINEAGE} and context.result["resolvedFrom"][0]["form"] == "public id"


@then("the command receives the Spanish lineage id")
def _spanish(context):
    assert context.staff.calls[-1][1] == {"lineageId": f"{helpers.LINEAGE}--es-419"}, context.refusal


@then("the command receives the lineage id and version {version:d}")
def _version(context, version):
    assert context.staff.calls[-1][1] == {"lineageId": helpers.LINEAGE, "version": version}


@then("the command receives the lineage id and the second lineage id")
def _second(context):
    assert context.staff.calls[-1][1] == {"lineageId": helpers.LINEAGE, "to": helpers.OTHER}


@then("the command receives the public id unchanged")
def _unchanged(context):
    assert context.staff.calls[-1][1] == {"lineageId": helpers.ID}


@then('the command is refused as not found saying "{text}"')
def _not_found(context, text):
    assert isinstance(context.refusal, NotFound) and text in str(context.refusal)


@then('the command is refused as invalid saying "{text}"')
def _invalid(context, text):
    assert isinstance(context.refusal, InvalidArgument) and text in str(context.refusal)
