import json

from behave import given, then, when

from features_backend.fixtures.story_preview_site import LINEAGE, StoryPreviewSite
from papyrus_content.public_id_claims import CLAIM_MODEL
from papyrus_content.publishing import published_item_id_for
from papyrus_content.story_operations import STORY_COMMAND_MUTATION


def call(site, args):
    response = site.graphql(STORY_COMMAND_MUTATION, {"input": json.dumps({"operation": "preview_revision", "arguments": args})})
    return json.loads(response["storyCommand"])


@given("an already published Story with an intervening draft and a pending third version")
def site_with_versions(context):
    site = StoryPreviewSite(second_text="Intervening draft not published.", third_text="The pending third version.")
    context.add_cleanup(site.cleanup)
    context.preview_site = site
    site.client._table(CLAIM_MODEL)["deadbeef"] = {"id": "deadbeef", "publicId": "deadbeef", "itemLineageId": LINEAGE}
    live = site.client._table("PublishedItem")[published_item_id_for(LINEAGE)]
    live["bodyMarkus"] = "The live edition, not an intervening draft."
    live["versionNumber"] = 7
    context.public_before = dict(live)
    context.options = {"publicId": "deadbeef", "version": "3"}


@when("the reviewer opens a pinned comparison on the production publication")
def exact_compare(context):
    context.options["revision"] = call(context.preview_site, context.options)["revision"]
    context.draft = call(context.preview_site, {**context.options, "mode": "changes"})


@then("the rendered preview contains the pending third version and compares with the real published revision")
def actual_compare(context):
    draft = context.draft
    assert draft["ok"] and draft["version"] == 3 and draft["publishedVersion"] == 7, draft
    assert "The pending third version." in draft["markup"]
    assert any("The live edition, not an intervening draft." in change["removed"] for change in draft["changes"]), draft["changes"]
    assert "Intervening draft not published." not in str(draft["changes"])


@then("the pinned preview cannot silently select newer text and changes nothing public")
def no_changes_to_public(context):
    site = context.preview_site
    row = site.client._table("Item")[site.versions[3]["id"]]
    row["bodyMarkus"] = "A newer edit to the same draft."
    refused = call(site, context.options)
    assert refused["ok"] is False and refused["errors"][0]["code"] == "stale_version", refused
    assert site.client._table("PublishedItem")[published_item_id_for(LINEAGE)] == context.public_before
    assert not site.store.writes


@when("the published revision belongs to another publication")
def another_publication(context):
    live = context.preview_site.client._table("PublishedItem")[published_item_id_for(LINEAGE)]
    live["tenantId"] = "other-site"


@then("its pending review is unavailable without disclosing either revision")
def no_other_publication_review(context):
    result = call(context.preview_site, context.options)
    assert not result["ok"] and result["errors"][0]["code"] == "not-found", result
    assert not ({"markup", "changes", "revision"} & result.keys()), result
    assert not context.preview_site.store.writes
