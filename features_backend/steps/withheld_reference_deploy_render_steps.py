from behave import given, when, then

from papyrus_content.projection.site_relations import _linked_references

PRIVATE = "https://example.org/people/ss1_Ab3dEf9hJkLm/profile"
PUBLIC = "https://example.org/paper"


def _row(identifier, address):
    return {"id": identifier, "lineageId": identifier, "curationStatus": "accepted", "sourceUri": address, "title": identifier}


@given("a published Story with two linked accepted References, one of them at an address that carries identity")
def _story(context):
    context.withheld_rows = {"r-private": _row("r-private", PRIVATE), "r-public": _row("r-public", PUBLIC)}
    context.withheld_links = [("L1", "r-private", "2026-12-03", "", ""), ("L1", "r-public", "2026-12-02", "", "")]
    context.withheld_error = None


@when("the site reads the Story's linked References for a render")
def _read(context):
    try:
        context.withheld_found = _linked_references({"L1": ("item-1", "2026-12-01")}, context.withheld_links, context.withheld_rows)
    except Exception as error:  # noqa: BLE001 - the scenario asserts there is none
        context.withheld_error = error


@then("the render does not fail")
def _no_failure(context):
    assert context.withheld_error is None, context.withheld_error


@then("the Story shows only the Reference with the public address")
def _only_public(context):
    assert [entry["referenceId"] for entry in context.withheld_found["item-1"]] == ["r-public"]


@then("the identifying address is not in anything the render read")
def _no_identity(context):
    assert PRIVATE not in str(context.withheld_found)
