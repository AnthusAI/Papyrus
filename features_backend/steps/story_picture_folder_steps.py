from __future__ import annotations

from behave import given, then, when

from papyrus_content.story_images import src_path_for
from papyrus_content.story_public_id import computed_public_id, story_asset_folder


@given('a Story with the lineage "{lineage}" and the slug "{slug}"')
def step_story(context, lineage, slug):
    context.stories = [{"lineageId": lineage, "slug": slug}]


@given('another Story with the lineage "{lineage}" and the slug "{slug}"')
def step_other(context, lineage, slug):
    context.stories.append({"lineageId": lineage, "slug": slug})


@when('the Story\'s slug becomes "{slug}"')
def step_rename(context, slug):
    context.before = src_path_for(story_asset_folder(context.stories[0]), "cover.png")
    context.stories[0] = {**context.stories[0], "slug": slug}


@then('a new picture "{name}" is named under the Story\'s id folder both times')
def step_same(context, name):
    after = src_path_for(story_asset_folder(context.stories[0]), name)
    assert context.before == after == f"assets/{computed_public_id('content-item-a-1')}/{name}", (context.before, after)


@then("the two Stories' picture folders differ")
def step_differ(context):
    assert story_asset_folder(context.stories[0]) != story_asset_folder(context.stories[1])
