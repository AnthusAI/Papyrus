"""Steps for features_backend/stories/story-list-language-groups.feature: `stories list` groups a Story's languages into one row (Ryan, 2026-12-12)."""
from __future__ import annotations

from behave import given, then, when

from features_backend.steps.list_from_indexes_steps import EDITOR, _ask, _site
from papyrus_content.story_reference_list_test import story

GROUP_INDEX = "itemsByLanguageGroup"


def _original(lineage, updated, **fields):
    return story(lineage, updated, language="en", languageGroupId=lineage, **fields)


def _translation(original, language, updated, *, version=1, state="current", status="draft", stage=None):
    lineage = f"{original}--{language}"
    return {"id": f"{lineage}-v{version}", "lineageId": lineage, "versionNumber": version, "versionState": state, "type": "article", "stage": stage, "status": status,
            "title": lineage, "updatedAt": updated, "language": language, "languageGroupId": original, "syncState": "current"}


def _partitions(rows, groups):
    return {("itemsByVersionStateForList", "current"): rows, **{(GROUP_INDEX, group): members for group, members in groups.items()}}


@given("a site with a Story in English with a Spanish translation that is published and a Chinese translation that is a draft")
def _(context):
    harbor, ferry = _original("harbor", "2026-12-05T00:00:00.000Z"), _original("ferry", "2026-12-01T00:00:00.000Z")
    spanish = _translation("harbor", "es-419", "2026-12-04T00:00:00.000Z", status="published", stage="published")
    chinese = _translation("harbor", "zh-Hans", "2026-12-03T00:00:00.000Z")
    # The current rows of the Story and of both translations are in the list's partition, newest first; the group's partition holds every version of every member.
    _site(context, _partitions([harbor, spanish, chinese, ferry], {"harbor": [harbor, spanish, chinese], "ferry": [ferry]}))


@given("a site with 60 original Stories on one page and a translation of every other one")
def _(context):
    originals = [_original(f"s{n:02d}", f"2026-12-{(n // 3) + 1:02d}T{n % 24:02d}:00:00.000Z") for n in range(60)]
    groups = {row["lineageId"]: [row] + ([_translation(row["lineageId"], "es-419", row["updatedAt"])] if index % 2 else []) for index, row in enumerate(originals)}
    _site(context, _partitions(originals, groups))


@given("a site with a Story whose Spanish translation was saved twice and published at its second version")
def _(context):
    harbor = _original("harbor", "2026-12-05T00:00:00.000Z")
    first = _translation("harbor", "es-419", "2026-12-02T00:00:00.000Z", version=1, state="superseded")
    second = _translation("harbor", "es-419", "2026-12-04T00:00:00.000Z", version=2, status="published", stage="published")
    _site(context, _partitions([harbor, second], {"harbor": [harbor, first, second]}))


@given('a site with Stories "a, b" and a Spanish translation of each among them')
def _(context):
    a, b = _original("a", "2026-12-04T00:00:00.000Z"), _original("b", "2026-12-02T00:00:00.000Z")
    a_es, b_es = _translation("a", "es-419", "2026-12-03T00:00:00.000Z"), _translation("b", "es-419", "2026-12-01T00:00:00.000Z")
    _site(context, _partitions([a, a_es, b, b_es], {"a": [a, a_es], "b": [b, b_es]}))


@when("an editor lists the Stories {count:d} at a time through the papyrus tool")
def _(context, count):
    context.answer = _ask(context, f"stories list --limit {count}")["result"]


@when("an editor lists the Stories two at a time through the papyrus tool")
def _(context):
    first = _ask(context, "stories list --limit 2")["result"]
    context.pages = [[row["lineageId"] for row in first["stories"]]]
    context.pages.append([row["lineageId"] for row in _ask(context, f"stories list --limit 2 --next-token {first['nextToken']}")["result"]["stories"]] if first["nextToken"] else [])
    context.answer = first


@when("an editor lists the Stories with every language version through the papyrus tool")
def _(context):
    context.answer = _ask(context, "stories list --include-translations")["result"]


def _languages(row):
    return ", ".join(f"{entry['language']} {entry['status']}" for entry in row.get("translations", []))


@then('the Story "{lineage}" lists the translations "{expected}"')
def _(context, lineage, expected):
    row = next(row for row in context.answer["stories"] if row["lineageId"] == lineage)
    assert _languages(row) == expected, row


@then('the Story "{lineage}" lists no translations')
def _(context, lineage):
    row = next(row for row in context.answer["stories"] if row["lineageId"] == lineage)
    assert not row.get("translations"), row


@then("the translations were read in {count:d} batched requests of the language-group index")
def _(context, count):
    assert context.staff.client.batches == [(GROUP_INDEX, 25), (GROUP_INDEX, 25), (GROUP_INDEX, 10)][:count] and len(context.staff.client.batches) == count, context.staff.client.batches


@then("no Story's translations were read on their own")
def _(context):
    assert context.staff.client.other_calls == [] and all(call[0] != GROUP_INDEX for call in context.staff.client.index_calls), (context.staff.client.index_calls, context.staff.client.other_calls)


@then('the first page holds "{first}" and the next page holds nothing')
def _(context, first):
    assert [", ".join(page) for page in context.pages] == [first, ""], context.pages
