"""features_backend/announcements/announcement-rule-list.feature, announcement-rules-migration.feature and announcement-rules-cli.feature: the rules are a list, each with its own bar and
its own start; the stored single rule becomes a one-rule list without announcing anything new. The world is the one of ``announcements_steps`` (the real announce worker over the real
records); only the Stories' times and the rules' tables are new here."""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import parse
from behave import given, register_type, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import announcements_steps as base  # noqa: E402
from papyrus_content.announcements import lines, rules_migration  # noqa: E402


def table_rules(table):
    return [{"storyTypes": row["types"].split(","), "sections": [part for part in row["sections"].split(",") if part], "minStars": int(row["min stars"])} for row in table]


def times(context, published, rated):
    row = context.backend.items[f"{context.lineage}-v1"]
    row["versionPublishedAt"], row["starRatedAt"] = published, rated
    context.backend.published[f"published-{context.lineage}"].update(versionPublishedAt=published)


KINDS = {"Article": "article", "Post": "post"}


@parse.with_pattern(r"Article|Post")
def _kind(text):
    return text


register_type(Kind=_kind)


@given("the site announces by these rules, in Dry run:")
def _rules_dry(context):
    base.save(context, mode="dry_run", rules=table_rules(context.table), budget="10.00", billingCycleDay=1, prices=base.PRICES, labelConfirmed=True)


@given('the owner lowers the Article bar to {stars:d} stars at "{when}"')
def _lower(context, stars, when):
    from datetime import datetime

    context.functions.settings.clock = lambda: datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp()   # the settings function's clock: when the change is saved
    base.save(context, changeRules=[{"rule": 1, "minStars": stars}])


@when('a {stars:d}-star {kind:Kind} went live at "{published:L}" and was rated at "{rated:L}" and the announce agent looks at it')
def _timed_story(context, stars, kind, published, rated):
    base.story(context, stars=stars, story_type=KINDS[kind])
    times(context, published, rated)
    base.wake(context)


@when('a {stars:d}-star {kind:Kind} in the "{section}" section went live at "{published:L}" and was rated at "{rated:L}" and the announce agent looks at it')
def _timed_story_in_section(context, stars, kind, section, published, rated):
    base.story(context, stars=stars, story_type=KINDS[kind], section=section)
    times(context, published, rated)
    base.wake(context)


@when('a {kind:Kind} that the machine "{who}" rated {stars:d} stars is published')
@when('an {kind:Kind} that the machine "{who}" rated {stars:d} stars is published')
def _machine_kind(context, kind, who, stars):
    base.story(context, stars=stars, story_type=KINDS[kind], rated_by=f"agent:{who}")
    base.wake(context)


@when('a {kind:Kind} that the person "{who}" rated {stars:d} stars is published')
@when('an {kind:Kind} that the person "{who}" rated {stars:d} stars is published')
def _person_kind(context, kind, who, stars):
    base.story(context, stars=stars, story_type=KINDS[kind], rated_by=who)
    base.wake(context)


@given('a person types "{line}"')
def _person_types(context, line):
    base.run_cli(context, line)


@then("the Story is announced on X")
def _announced(context):
    assert len(base.x_rows(context)) == 1, (base.x_rows(context), context.considered.prepared.held if context.considered and context.considered.prepared else None, context.failure)


@then('the Delivery records that it matched "{words}"')
def _recorded_rule(context, words):
    assert lines.matched_rule(base.x_row(context)) == words, lines.matched_rule(base.x_row(context))


@then('the Announcements list says of the Delivery "{words}"')
def _list_says(context, words):
    assert lines.delivery_line(base.x_row(context), base.NOW_ISO)["rule"] == words, lines.delivery_line(base.x_row(context), base.NOW_ISO)


@then('the reason says "{words}"')
def _reason_says(context, words):
    held = context.considered.prepared.held
    assert held is not None and words in held.reason, held


# --- the migration ---------------------------------------------------------------------------------------------------------------------------------


class Marker:
    """The site store's marker object: ``get`` and ``put`` of one key."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.reads: list[str] = []

    def get(self, key):
        self.reads.append(key)
        return self.objects.get(key)

    def put(self, key, body):
        self.objects[key] = body


def graphql_over(context):
    """The data API's two operations the migration uses, over the document the site's function would serve."""

    def call(query, variables):
        context.graphql_calls.append(query.split("(")[0].split()[-1])
        store = context.functions.settings.store
        if "getAnnouncementSettings" in query:
            return {"getAnnouncementSettings": {"id": "settings", "settings": json.dumps(store.document)} if store.document else None}
        store.put(json.loads(variables["input"]["settings"]))
        return {"updateAnnouncementSettings": {"id": "settings"}}

    return types.SimpleNamespace(graphql=call)


@given("the site's stored settings are still the one rules object with a bar of {stars:d} stars for Articles, reviewed only {review}")
def _old_shape(context, stars, review):
    store = context.functions.settings.store
    current = context.functions.read() if store.document else {}
    store.put({**{key: value for key, value in current.items() if key not in ("rules", "requireReviewedSource")},
               "mode": current.get("mode", "on"), "rules": {"minStars": stars, "storyTypes": ["article"], "sections": [], "requireReviewedSource": review == "on"}})
    context.marker, context.graphql_calls = Marker(), []


@when('the deploy moves the announcement rules to the list at "{when}"')
def _migrate(context, when):
    context.migration = rules_migration.ensure_rules_are_a_list(graphql_over(context), context.marker, now=lambda: when)


@when('the deploy moves the announcement rules to the list again at "{when}"')
def _migrate_again(context, when):
    context.graphql_calls.clear()
    context.marker.reads.clear()
    context.second = rules_migration.ensure_rules_are_a_list(graphql_over(context), context.marker, now=lambda: when)


@when("the settings are read before the deploy has moved them")
def _read_old(context):
    try:
        context.functions.read()
        context.refusal = None
    except Exception as error:   # noqa: BLE001 - the spec asks what the reader said
        context.refusal = error


@then('the settings hold one rule for "{types}" with a bar of {stars:d} stars that took effect at "{when}"')
def _one_rule(context, types, stars, when):
    rules = context.functions.read()["rules"]
    assert rules == [{"storyTypes": types.split(","), "sections": [], "minStars": stars, "effectiveFrom": when}], rules


@then("reviewed Stories are required for the whole site")
def _site_wide_review(context):
    assert context.functions.read()["requireReviewedSource"] is True


@then("the settings no longer hold a rules object")
def _no_object(context):
    assert isinstance(context.functions.read()["rules"], list)


@then('the migration says "{summary}"')
def _says(context, summary):
    assert context.migration["announcementRules"] == summary, context.migration


@then("the second run read only the marker and changed nothing")
def _marker_only(context):
    assert context.second == {"announcementRules": "already moved"} and context.graphql_calls == [], (context.second, context.graphql_calls)
    assert context.marker.reads == [rules_migration.MARKER_KEY], context.marker.reads


@then('the marker is kept under "{key}"')
def _marker(context, key):
    assert key in context.marker.objects and rules_migration.MARKER_KEY == key


@then('the reader refuses in words: "{words}"')
def _refuses(context, words):
    assert context.refusal is not None and words in str(context.refusal), context.refusal


@given("the announce agent already announced the Article before the move")
def _already(context):
    base.story(context)
    base.wake(context)
    assert len(base.x_rows(context)) == 1
    context.announced_lineage = context.lineage


@when("the announce agent looks at the Article it announced before the move")
def _again(context):
    context.lineage = context.announced_lineage
    base.wake(context)


@given('a published {stars:d}-star Article that nobody announced went live at "{published:L}" and was rated at "{rated:L}"')
def _unannounced(context, stars, published, rated):
    base.story(context, stars=stars)
    times(context, published, rated)
    context.unannounced = context.lineage


@when("the announce agent looks at the Article nobody announced")
def _look_unannounced(context):
    context.lineage = context.unannounced
    base.wake(context)


@then("the catalog still holds {count:d} Announcement")
def _still(context, count):
    assert len(context.backend.rows("AnnouncementDecision")) == count, context.backend.rows("AnnouncementDecision")


# --- the command line ------------------------------------------------------------------------------------------------------------------------------


@then('the settings list the rules:')
def _cli_rules(context):
    rules = context.functions.read()["rules"]
    expected = [(row["types"].split(","), [part for part in row["sections"].split(",") if part], int(row["min stars"])) for row in context.table]
    assert [(rule["storyTypes"], rule["sections"], rule["minStars"]) for rule in rules] == expected, rules


@then("the announcement answer lists {count:d} rules")
def _answer_rules(context, count):
    assert len(context.cli_answer["result"]["settings"]["rules"]) == count, context.cli_answer


@then('the announcement answer lists rule {number:d} for "{types}" with a bar of {stars:d} stars')
def _answer_rule(context, number, types, stars):
    rule = context.cli_answer["result"]["settings"]["rules"][number - 1]
    assert rule["storyTypes"] == types.split(",") and rule["minStars"] == stars, rule


@then("the dry run answer carries the same rules")
def _dry_preview(context):
    result = context.cli_answer["result"]
    assert result["dryRun"] is True and result["preview"]["settings"]["rules"], result


@given("the rules file {name} holds")
def _rules_file(context, name):
    import tempfile

    context.directory = getattr(context, "directory", None) or tempfile.mkdtemp()
    (Path(context.directory) / name).write_text(context.text)


@when('a person types "{line}" with the rules file {name}')
def _with_file(context, line, name):
    base.run_cli(context, line.replace(f"{{{name}}}", str(Path(context.directory) / name)))


# --- a review after the move still announces a Story (PPY-ddbda4) -----------------------------------------------------------------------------------------

MOVED_AT = "2026-11-30T12:00:00Z"
BEFORE_THE_MOVE = ("2026-11-20T09:00:00Z", "2026-11-20T09:30:00Z")
REVIEWED_BEFORE_THE_MOVE, REVIEWED_AFTER_THE_MOVE = "2026-11-21T09:00:00Z", "2026-12-01T09:00:00Z"


@given("the site requires a person's review of a Story before it is announced")
def _requires_review(context):
    _old_shape(context, 5, "on")


@given("a {stars:d}-star Article went live and was rated before the rules were moved to the list")
def _before_the_move(context, stars):
    base.story(context, stars=stars)
    times(context, *BEFORE_THE_MOVE)
    context.unannounced = context.lineage


@given("a {stars:d}-star Article went live, was rated and was reviewed before the rules were moved to the list")
def _reviewed_before_the_move(context, stars):
    _before_the_move(context, stars)
    context.reviewed_stories[context.unannounced] = REVIEWED_BEFORE_THE_MOVE


@when("the deploy moves the announcement rules to the list")
def _move(context):
    context.migration = rules_migration.ensure_rules_are_a_list(graphql_over(context), context.marker, now=lambda: MOVED_AT)


@when("a person reviews the Article")
def _person_reviews(context):
    context.reviewed_stories[context.unannounced] = REVIEWED_AFTER_THE_MOVE


@when("the announce agent looks at the Article")
@when("the announce agent looks at the Article again")
def _looks_at_the_article(context):
    context.lineage = context.unannounced
    base.wake(context)


@then("the Story is announced on X once")
def _announced_once(context):
    assert len(base.x_rows(context)) == 1, base.x_rows(context)


@then("the Article is not announced")
def _article_not_announced(context):
    assert not base.x_rows(context), base.x_rows(context)
