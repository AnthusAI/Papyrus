"""Steps for features_backend/stories/story-stars-cli.feature. Every client is an in-memory fake; nothing leaves the process."""

from __future__ import annotations

import contextlib
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import test_story_stars_cli as support  # noqa: E402

from papyrus_content import story_commands  # noqa: E402

# Ranking buckets by rolling week from today, so the dates are days before the run, not calendar dates: "a" and "c" are in the last seven days, "b" the week
# before and "d" long before. Fixed dates would drift out of their buckets as the days pass.
AGES_IN_DAYS = {"a": 1, "b": 8, "c": 2, "d": 38}


def _date(name):
    return (datetime.now(timezone.utc) - timedelta(days=AGES_IN_DAYS[name])).strftime("%Y-%m-%dT10:00:00Z")


def _run(context, function, flags):
    context.failure, out = None, io.StringIO()
    with mock.patch.object(story_commands, "create_authoring_client", return_value=(context.client, {})), \
            mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(context.client, {})), contextlib.redirect_stdout(out):
        try:
            function(flags)
        except ValueError as error:
            context.failure = error
    context.rows = [line.split("\t") for line in out.getvalue().splitlines()]


@given('the signed-in site has rated Stories "a" with 2 stars, "b" with 5 stars, "c" unrated and "d" with 4 stars')
def _stories(context):
    rows = [support.story(name, stars, _date(name)) for name, stars in (("a", 2), ("b", 5), ("c", None), ("d", 4))]
    context.client = support.Client(*rows)
    # `stories list` reads the search document; the stream consumer puts each head row there.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from ranked_discovery_support import SearchSite

    context.search_site = SearchSite()
    context.search_site.built()
    for row in rows:
        context.search_site.stream("Item", None, {**row, "headStageKey": row["stage"]})


def _ask(context, *flags):
    context.status, context.out, context.err = context.search_site.cli("stories", "list", "--json", *flags)
    context.listed = json.loads(context.out)["result"]["stories"] if context.status == 0 else []


@when("an editor lists the Stories")
def _list(context):
    _ask(context)


@when('an editor lists the Stories with "{flags}"')
def _list_with(context, flags):
    _ask(context, *flags.split())


@then('the Story "{lineage}" is listed with {stars:d} stars')
def _listed_with(context, lineage, stars):
    assert next(story for story in context.listed if story["lineageId"] == lineage)["starRating"] == stars, context.listed


@then('the Story "{lineage}" is listed unrated')
def _listed_unrated(context, lineage):
    assert next(story for story in context.listed if story["lineageId"] == lineage)["starRating"] is None, context.listed


@then('only the Stories "{names}" are listed')
def _only(context, names):
    assert sorted(story["lineageId"] for story in context.listed) == sorted(names.split(", ")), context.listed


@then('the Stories are listed in the order "{names}"')
def _order(context, names):
    assert [story["lineageId"] for story in context.listed] == names.split(", "), context.listed


@then('the list is refused saying "{text}"')
def _refused(context, text):
    assert context.status != 0 and text in json.loads(context.out)["error"]["message"], (context.status, context.out)


def _site(context):
    from stories_bridge import SiteOverFake

    if getattr(context, "site", None) is None or context.site.client is not context.client:
        context.site = SiteOverFake(context.client)
        context.site.answers["agentSetItemStars"] = lambda variables: {"ok": True, "itemId": variables["itemId"], "lineageId": variables["lineageId"], "stars": variables.get("stars", 0)}
    return context.site


def _grammar(context, line):
    from stories_bridge import run_stories

    ran = run_stories(_site(context), line)
    context.failure = None if ran.status == 0 else ran.text
    context.rows = [row for row in ran.lines]
    context.ran = ran
    return ran


def _sent(context):
    """What the site was asked to write: the variables of each agentSetItemStars request."""
    return [variables for query, variables in _site(context).requests if "agentSetItemStars(" in query]


@when('an editor shows the Story "{lineage}"')
def _show(context, lineage):
    _grammar(context, f"stories show {lineage} --json")
    context.shown = __import__("json").loads(context.ran.out)["result"] if context.ran.status == 0 else None


@then('the shown signals say {stars:d} stars from the source "{source}" and the rating names "{who}"')
def _shown_rated(context, stars, source, who):
    signals = context.shown["signals"]
    assert (signals["stars"], signals["source"], signals["ratedBy"]) == (stars, source, who), signals


@then('the shown signals say {stars:d} stars from the source "{source}" and there is no rating line')
def _shown_unrated(context, stars, source):
    signals = context.shown["signals"]
    assert (signals["stars"], signals["source"], signals["ratedBy"]) == (stars, source, ""), signals


@when('an editor sets the stars of the Story "{lineage}" to "{stars}"')
def _set(context, lineage, stars):
    from stories_bridge import quote

    word = "clear-rating" if stars == "0" else "set-rating"
    _grammar(context, f"stories {word} {lineage} {quote(_site(context), lineage)}" + ("" if stars == "0" else f" --stars {stars}"))


@when('an editor sets the stars of the Story "{lineage}" to "{stars}" as a dry run')
def _set_dry(context, lineage, stars):
    from stories_bridge import quote

    _grammar(context, f"stories set-rating {lineage} {quote(_site(context), lineage)} --stars {stars} --dry-run")


@then("the output says previous {previous:d} and stars {stars:d} and the newsroom was asked to set the stars to {asked:d}")
def _set_output(context, previous, stars, asked):
    assert context.failure is None, context.failure
    assert f"previous {previous}" in context.rows[0] and f"stars {stars}" in context.rows[0], context.rows
    assert _sent(context)[0]["stars"] == asked


@then("the newsroom was asked to clear the stars")
def _cleared(context):
    assert context.failure is None, context.failure
    assert _sent(context)[0].get("stars") is None and "clear" in context.site.requests[-1][0].lower()


@then("the command fails saying the stars run from 1 to 5 and the newsroom was not asked")
def _refused(context):
    assert context.failure and "stars" in context.failure.lower() and "5" in context.failure, context.failure
    assert _sent(context) == []


@then("the newsroom was not asked")
def _not_asked(context):
    assert _sent(context) == []


@given('the rating agent suggested {stars:d} stars for the Story "{lineage}"')
def _suggested(context, lineage, stars):
    row = next(row for row in context.client.tables["Item"].values() if row.get("lineageId") == lineage)
    suggestion = {"starSuggestion": stars, "starSuggestedBy": "agent:rate", "starSuggestedAt": "2026-11-27T08:30:00.000Z", "starSuggestionRun": "run-7"}
    answer = context.client.graphql

    def graphql(query, variables=None):
        if "StorySuggestion" in query:
            return {"getItem": {"id": variables["id"], "lineageId": lineage, "starRating": None, **suggestion}} if variables["id"] == row["id"] else {"getItem": None}
        return answer(query, variables)

    context.client.graphql = graphql


@then('the shown Story has a suggestion line "{words}" by "{by}" and how to confirm it')
def _shown_suggestion(context, words, by):
    line = next(row for row in context.rows if row[2] == "suggestion")
    assert words in line and f"by {by}" in line and any("papyrus stories confirm-rating" in cell for cell in line), line
