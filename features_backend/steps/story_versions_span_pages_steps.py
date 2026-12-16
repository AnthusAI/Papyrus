from behave import given, when, then

from papyrus_content.command_runner import Principal, StaffReads


class VersionIndexThatEndsPagesEarly:
    """A version index that answers a fixed number of rows to a page, as the store does when long bodies fill a page first."""
    tenant_id = None

    def __init__(self, list_field, rows, rows_per_page, endless=False):
        self.list_field, self.rows, self.rows_per_page, self.endless = list_field, rows, rows_per_page, endless
        self.page_tokens_asked_for = []

    def graphql(self, query, variables):
        if self.list_field not in query:
            return {}
        page_token = variables.get("nextToken")
        self.page_tokens_asked_for.append(page_token)
        start = 0 if self.endless else int(page_token or 0)
        page_rows = self.rows[start:start + self.rows_per_page]
        following_start = start + self.rows_per_page
        has_more_rows = self.endless or following_start < len(self.rows)
        return {self.list_field: {"items": [dict(row) for row in page_rows], "nextToken": ("loop" if self.endless else str(following_start)) if has_more_rows else None}}


def story_version_row(version_number, final_version_number):
    return {"id": f"long-story-v{version_number}", "lineageId": "long-story", "versionNumber": version_number,
            "versionState": "current" if version_number == final_version_number else "superseded", "type": "article",
            "stage": "copywriting", "status": "draft", "title": "A long-worked Story", "bodyMarkus": "Body.",
            "updatedAt": f"2026-12-13T10:{version_number:02d}:00.000Z"}


def reference_version_row(version_number, final_version_number):
    return {"id": f"long-reference-v{version_number}", "lineageId": "long-reference", "versionNumber": version_number,
            "versionState": "current" if version_number == final_version_number else "superseded", "title": "A long-kept Reference",
            "sourceUri": "https://example.org/source", "curationStatus": "accepted", "updatedAt": f"2026-12-13T10:{version_number:02d}:00.000Z"}


def connect_editor(context, site):
    context.site = site
    context.principal = Principal("staff", "editor")
    context.staff = StaffReads(site)
    context.staff.single_publication = True


@given('a Story with forty versions whose index answers twelve versions to a page')
def story_with_forty_versions(context):
    rows = [story_version_row(number, 40) for number in range(1, 41)]
    connect_editor(context, VersionIndexThatEndsPagesEarly("listItemsByLineageAndVersion", rows, 12))


@given('a Story whose version index answers the same page token again')
def story_with_endless_pages(context):
    rows = [story_version_row(1, 1)]
    connect_editor(context, VersionIndexThatEndsPagesEarly("listItemsByLineageAndVersion", rows, 1, endless=True))


@given('a Reference with fifteen versions whose index answers ten versions to a page')
def reference_with_fifteen_versions(context):
    rows = [reference_version_row(number, 15) for number in range(1, 16)]
    connect_editor(context, VersionIndexThatEndsPagesEarly("listReferencesByLineageAndVersion", rows, 10))


@when("an editor's agent reads the Story")
def read_story(context):
    context.error = None
    try:
        context.story_card = context.staff.story_get(context.principal, lineageId="long-story")["story"]
    except ValueError as error:
        context.error = error


@when("an editor's agent reads the Reference")
def read_reference(context):
    context.reference_card = context.staff.reference_get(context.principal, lineageId="long-reference")["reference"]


@then('the Story card shows the fortieth version as current')
def fortieth_version_current(context):
    assert context.error is None, context.error
    assert context.story_card["id"] == "long-story-v40", context.story_card["id"]


@then('every page of the version index was asked for in turn')
def every_page_asked_for(context):
    asked_tokens = context.site.page_tokens_asked_for
    assert asked_tokens[:4] == [None, "12", "24", "36"], asked_tokens


@then('the read is refused because the version index repeated a page token')
def refused_as_too_many(context):
    assert context.error is not None
    assert "repeated a page token" in str(context.error)
    assert context.site.page_tokens_asked_for == [None, "loop"], context.site.page_tokens_asked_for


@then('the Reference card shows the fifteenth version as current')
def fifteenth_version_current(context):
    assert context.reference_card["id"] == "long-reference-v15", context.reference_card["id"]
