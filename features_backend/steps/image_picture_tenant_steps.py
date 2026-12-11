"""Steps for features_backend/stories/image-picture-tenant.feature.

The site is the same ``PictureSite`` as the apply feature's, with its rows stamped with a tenant. The image function builds its client through its real client factory from the
environment the scenario gives it, so the tenant it acts as is the one its environment names. The picture "from an address" is a fetcher that answers one picture without a network.
"""
from __future__ import annotations

import json

from behave import given, then, when

from features_backend.steps.image_apply_signed_in_steps import ALT, ask, front_matter_of, main_world, picture
from papyrus_content.images.safe_fetch import Fetched

ADDRESS = "https://images.example/a.jpg"
CREDIT = "Photo: A. Person"


class OnePicture:
    def __init__(self, data: bytes):
        self.data = data

    def fetch(self, address: str) -> Fetched:
        return Fetched(data=self.data, media_type="image/png", address=address, final_address=address)


def written_rows(world):
    """Every row the image function wrote: what the site holds now that the scenario's own seeded rows did not hold."""
    seeded = world.seeded_row_ids
    return [row for row in (*world.backend.items, *world.backend.media_assets, *world.backend.document_attachments) if row["id"] not in seeded]


@given('a dedicated site whose rows carry the tenant "{tenant}"')
def dedicated_site(context, tenant):
    world = main_world(context)
    world.backend.tenant_id = tenant
    for row in world.backend.items:
        row["tenantId"] = tenant
    world.backend.picture_fetcher = OnePicture(picture(3))


@given('the image function\'s environment names the tenant "{tenant}"')
def names_tenant(context, tenant):
    main_world(context).backend.function_tenant_environment = {"PAPYRUS_TENANT_ID": tenant}


@given("the image function's environment names no tenant")
def names_no_tenant(context):
    main_world(context).backend.function_tenant_environment = {}


@given('a Story "{lineage}" stamped with the tenant "{tenant}"')
def other_tenant_story(context, lineage, tenant):
    main_world(context).backend.seed_story(lineage)["tenantId"] = tenant


@when('an agent brings a picture in from an address for "{lineage}" on the hosted tools')
def bring_in_from_address(context, lineage):
    world = main_world(context)
    if getattr(world, "seeded_row_ids", None) is None:
        world.seeded_row_ids = {row["id"] for row in (*world.backend.items, *world.backend.media_assets, *world.backend.document_attachments)}
    ask(context, world, f"images candidates create --story {lineage} --image-type cover-photo --url {ADDRESS} --credit '{CREDIT}'")


@when('the agent applies that candidate as the cover of "{lineage}" on the hosted tools')
def apply_candidate(context, lineage):
    world = main_world(context)
    candidate = world.candidate_id
    version = world.backend.current(lineage)["id"]
    ask(context, world, f"images apply {candidate} --story {lineage} --use cover --version-id {version} --alt '{ALT}'")


@then("the hosted tools answer with a candidate")
def answer_candidate(context):
    world = main_world(context)
    assert world.answer["ok"], world.answer
    world.candidate_id = world.answer["result"]["candidateId"]


@then("story-1 has a new draft version that names the stored cover")
def new_version_with_cover(context):
    world = main_world(context)
    assert world.answer["ok"], world.answer
    new = world.backend.current("story-1")
    assert new["versionNumber"] == 2, new
    assert front_matter_of(new)["image"].startswith("assets/story-1/"), front_matter_of(new)


@then('every row the image function wrote carries the tenant "{tenant}"')
def rows_carry_tenant(context, tenant):
    world = main_world(context)
    rows = written_rows(world)
    kinds = {"candidate": [row for row in rows if row.get("type") == "image-candidate"],
             "new Story version": [row for row in rows if row.get("lineageId") == "story-1" and row.get("versionNumber") == 2],
             "media": list(world.backend.media_assets)}
    for name, group in kinds.items():
        assert group, f"the function wrote no {name} row: {json.dumps(rows, default=str)[:400]}"
    unstamped = [row["id"] for row in rows if "ownerKind" not in row and row.get("tenantId") != tenant]
    assert not unstamped, f"rows without the tenant: {unstamped}"


@then('the hosted tools answer "{code}" and write nothing')
def answer_and_write_nothing(context, code):
    world = main_world(context)
    assert not world.answer["ok"] and world.answer["error"]["code"] == code, world.answer
    assert not written_rows(world), written_rows(world)
