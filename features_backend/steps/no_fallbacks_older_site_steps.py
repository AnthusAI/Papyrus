"""Steps for a site that is on an older release than the client: one request, one plain refusal."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from papyrus_content import graphql_authoring  # noqa: E402
from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient, SiteBackendOlderThanClientError  # noqa: E402
from papyrus_content.operator_errors import GraphQLRequestError  # noqa: E402

NAMES_THE_CLIENT_NO_LONGER_HAS = (
    "NEWER_REFERENCE_FIELDS", "MEDIUM_REFERENCE_FIELDS", "_NEWER_FIELD_SELECTION", "_without_medium_fields", "_without_head_stage_key",
    "_HEAD_STAGE_KEY_SUPPORT", "_SCHEDULE_FIELDS_SUPPORT",
)
METHODS_THE_CLIENT_NO_LONGER_HAS = ("has_head_stage_key", "has_schedule_fields", "safe_list_records")


class SiteThatAnswersWithOneError(PapyrusGraphQLAuthoringClient):
    def __init__(self, error_the_site_gives: str) -> None:
        super().__init__(endpoint="https://older-site.example.test/graphql", header_factory=lambda body: {})
        self.error_the_site_gives = error_the_site_gives
        self.requests_the_site_received: list[tuple[str, dict | None]] = []

    def _send_graphql(self, query, variables=None):
        self.requests_the_site_received.append((query, variables))
        raise GraphQLRequestError(f"GraphQL request failed: {self.error_the_site_gives}")


def send_and_keep_the_refusal(context, query: str, variables: dict | None = None) -> None:
    try:
        context.site.graphql(query, variables)
        context.refusal = None
    except GraphQLRequestError as refusal:
        context.refusal = refusal


@given('a site whose data API does not know the field "{field}"')
def step_site_without_a_field(context, field):
    context.field = field
    context.site = SiteThatAnswersWithOneError(
        f"Validation error of type FieldUndefined: Field '{field}' in type 'Item' is undefined" if field == "starRating"
        else f"The variables input contains a field name '{field}' which is not defined for input object type 'CreateReferenceInput'"
    )


@given('a site whose data API answers "{error}"')
def step_site_with_another_error(context, error):
    context.error_the_site_gives = error
    context.site = SiteThatAnswersWithOneError(error)


@when("the client reads Stories with that field")
def step_read_with_the_field(context):
    send_and_keep_the_refusal(context, f"query {{ listItems {{ items {{ id {context.field} }} }} }}")


@when("the client reads Stories")
def step_read_stories(context):
    send_and_keep_the_refusal(context, "query { listItems { items { id } } }")


@when("the client writes a Reference with that field")
def step_write_with_the_field(context):
    send_and_keep_the_refusal(context, "mutation { createReference }", {"input": {"id": "reference-1", "title": "T", context.field: "corpus#video#pending"}})


@then("the request stops and says the site is on an older release than the client")
def step_refused_as_older(context):
    assert isinstance(context.refusal, SiteBackendOlderThanClientError), repr(context.refusal)
    assert "older-site.example.test is on an older Papyrus release than this client" in str(context.refusal), str(context.refusal)


@then('the refusal carries the site\'s own words about "{field}"')
def step_refusal_quotes_the_site(context, field):
    assert f"Field '{field}' in type 'Item' is undefined" in str(context.refusal), str(context.refusal)


@then("the refusal says nothing was read or written")
def step_refusal_says_nothing_ran(context):
    assert "nothing was read or written" in str(context.refusal), str(context.refusal)


@then("the site was asked once")
def step_site_asked_once(context):
    assert len(context.site.requests_the_site_received) == 1, context.site.requests_the_site_received


@then("the request stops with the site's own error and does not call the site older")
def step_other_error_unchanged(context):
    assert context.refusal is not None and not isinstance(context.refusal, SiteBackendOlderThanClientError), repr(context.refusal)
    assert str(context.refusal) == f"GraphQL request failed: {context.error_the_site_gives}", str(context.refusal)
    assert len(context.site.requests_the_site_received) == 1


@then("the authoring client keeps no newer-field list, no field probe before a write and no tolerant list helper")
def step_client_keeps_no_tolerance(context):
    assert [name for name in NAMES_THE_CLIENT_NO_LONGER_HAS if hasattr(graphql_authoring, name)] == []
    assert [name for name in METHODS_THE_CLIENT_NO_LONGER_HAS if hasattr(PapyrusGraphQLAuthoringClient, name)] == []
