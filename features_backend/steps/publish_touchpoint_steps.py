"""The review and the rating at the publish request (features_backend/stories/publish-review-and-rating-together.feature). In-memory backend."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from fake_client import FakeAuthoringClient  # noqa: E402
from papyrus_content import publish_touchpoint as touchpoint, story_checklist as checklist  # noqa: E402

LINEAGE = "story-1"
NOW = "2026-12-12T09:00:00Z"


class Backend(FakeAuthoringClient):
    """The Story record carries its suggestion and rating; the two GraphQL calls the touchpoint makes are answered from it."""

    def __init__(self, suggested, rated=None):
        row = {"id": f"{LINEAGE}-v1", "lineageId": LINEAGE, "versionNumber": 1, "versionState": "current", "type": "article", "slug": "b", "section": None,
               "status": "draft", "stage": "copywriting", "headline": "B", "title": "Board refuses", "aliases": [], "metadata": json.dumps({}), "bodyMarkus": "Body.",
               "createdAt": NOW, "updatedAt": NOW, "versionCreatedAt": NOW, "starSuggestion": suggested, "starSuggestedBy": "agent:Ruling analyst" if suggested else None}
        super().__init__({"Item": [row]})
        self.row = row

    def graphql(self, query, variables):
        if "getItem" in query:
            return {"getItem": dict(self.row)}
        if "setItemStars" in query:
            self.row["starRating"], self.row["starRatedBy"] = variables["stars"], "Dana Editor"
            return {"setItemStars": {"ok": True}}
        return super().graphql(query, variables)


def build(context, on, stars, review_state):
    context.backend = Backend(stars)
    context.on = on
    for key, state in (("review_people", review_state),):
        row = checklist._new_row(LINEAGE, key)
        row = checklist._apply(row, state, checklist.TEMPLATE_ACTOR, NOW, story_version=1)
        checklist._write(context.backend, row, supersede=False)
    patcher = patch.object(touchpoint, "enabled", lambda client: on)
    patcher.start()
    context.add_cleanup(patcher.stop)


@given("a site that works this way and a Story with {stars:d} suggested stars and its review of readers open")
def with_stars(context, stars):
    build(context, True, stars, "open")


@given("a site that works this way and a Story with no suggested stars and its review of readers open")
def without_stars(context):
    build(context, True, None, "open")


@given("a site that works this way and a Story with {stars:d} suggested stars and its review of readers done")
def reviewed(context, stars):
    build(context, True, stars, "done")


@given("a site that does not work this way and a Story with {stars:d} suggested stars and its review of readers open")
def off(context, stars):
    build(context, False, stars, "open")


@then('the publish request says "{text}" and that approving confirms the stars and records the review')
def says_stars(context, text):
    addendum = touchpoint.ask_addendum(context.backend, context.backend.row)
    assert text in addendum and "confirms the stars as your rating and records your review" in addendum, addendum


@then('the publish request says "{text}"')
def says(context, text):
    assert text in touchpoint.ask_addendum(context.backend, context.backend.row)


@then("the publish request adds nothing")
def adds_nothing(context):
    assert touchpoint.ask_addendum(context.backend, context.backend.row) == ""


@when('"{person}" approves publishing')
def approves(context, person):
    context.result = touchpoint.settle(context.backend, context.backend.row, person=person)


def review(context):
    return next(row for row in checklist.read_steps(context.backend, LINEAGE) if row["stepKey"] == "review_people")


@then("the Story is rated {stars:d} stars")
def rated(context, stars):
    assert context.backend.row["starRating"] == stars, context.backend.row


@then('the review of readers is done and was closed by the person "{person}"')
def closed_by(context, person):
    row = review(context)
    last = row["history"][-1]
    assert row["state"] == "done" and last["actorKind"] == "person" and last["actorLabel"] == person, row


@then("the review of readers was not closed again")
def not_again(context):
    assert context.result["reviewed"] is False and review(context)["history"][-1]["actorKind"] == "system"


@then("nothing is rated and the review of readers is still open")
def untouched(context):
    assert "starRating" not in context.backend.row and review(context)["state"] == "open" and context.result == {"rated": None, "reviewed": False}
