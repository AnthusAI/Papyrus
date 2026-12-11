"""A rating whose page rewrite fails is rewritten on the retry (features_backend/stories/story-stars-retry.feature)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content import graphql_authoring  # noqa: E402
from papyrus_content.operator_errors import GraphQLRequestError  # noqa: E402
from papyrus_content.projection import story_stars_task  # noqa: E402
from papyrus_content.projection.story_stars import MemoryStarStore  # noqa: E402

TIMEOUT = "GraphQL request failed: Client execution did not complete before the specified timeout configuration: 10000 millis"


class RatedStoryClient:
    def get_record(self, model, record_id):
        return {"id": record_id, "lineageId": "lineage-a", "type": "post", "status": "published"}


def run_task(context, pass_function):
    originals = (story_stars_task.project_stale_listings, story_stars_task.is_projectable, story_stars_task.effective_rating)
    story_stars_task.project_stale_listings = pass_function
    story_stars_task.is_projectable = lambda published, extra: True
    story_stars_task.effective_rating = lambda item: {"stars": 5}
    try:
        return story_stars_task.run_story_stars_task(SimpleNamespace(source=SimpleNamespace(star_store=context.store, extra_types=())), RatedStoryClient(), {"itemId": "item-a-v2"})
    finally:
        story_stars_task.project_stale_listings, story_stars_task.is_projectable, story_stars_task.effective_rating = originals


@given("a published Story stored at 4 stars and now rated 5")
def stored_four(context):
    context.store = MemoryStarStore()
    context.store.record({"lineage-a": 4})


@when("the page rewrite times out")
def rewrite_times_out(context):
    def times_out(_context):
        raise GraphQLRequestError(TIMEOUT)

    try:
        run_task(context, times_out)
    except GraphQLRequestError:
        context.raised = True


@then("the stored rating is still 4")
def still_four(context):
    assert context.raised and context.store.load()["lineage-a"] == 4


@then("the retry rewrites the listing pages and stores 5")
def retry_rewrites(context):
    report = run_task(context, lambda _context: SimpleNamespace(ok=True, written=["posts/index.html"], errors=[]))
    assert report["pagesRewritten"] == 1 and context.store.load()["lineage-a"] == 5, report


@given("the store times out on pages larger than {largest:d} rows")
def store_times_out(context, largest):
    context.asked = []
    field = graphql_authoring.LIST_DEFINITIONS["PublishedItemSummary"]["field"]

    def answer(query, variables):
        context.asked.append((variables["limit"], variables["nextToken"]))
        if variables["limit"] > largest:
            raise GraphQLRequestError(TIMEOUT)
        if variables["nextToken"] is None:
            return {field: {"items": [{"id": "a"}], "nextToken": "t1"}}
        return {field: {"items": [{"id": "b"}], "nextToken": None}}

    client = graphql_authoring.PapyrusGraphQLAuthoringClient.__new__(graphql_authoring.PapyrusGraphQLAuthoringClient)
    client.tenant_id = None
    client.graphql = answer
    client._rows_with_bare_ids = lambda model, rows: rows
    context.client = client


@when("every published summary is listed with pages of {size:d}")
def list_all(context, size):
    context.rows = context.client.list_records("PublishedItemSummary", page_size=size)


@then("every summary is read, from the same token, in pages of 500 and then 250")
def read_in_halves(context):
    assert [row["id"] for row in context.rows] == ["a", "b"]
    assert context.asked == [(1000, None), (500, None), (250, None), (250, "t1")], context.asked
