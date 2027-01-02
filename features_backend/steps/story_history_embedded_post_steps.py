"""The public history of a Story whose earlier version embedded an X post, drawn by the renderer a publish uses."""
import re

from behave import given, then, when

from papyrus_content.markus_renderer.convert import convert_text_in_process
from papyrus_content.projection.spimes import PublicActor, PublicEvent, SpimeVersion
from papyrus_content.projection.standard.spimes import SpimePresentation


@given('a Story history entry whose earlier version embeds the X post "{address}" and whose later version does not')
def history_entry(context, address):
    context.post_address = address
    before = SpimeVersion(None, "Before", f'The lead.\n\n::tweet{{url="{address}"}}\n\nThe rest.')
    after = SpimeVersion(None, "After", "The lead.\n\nThe rest.")
    context.history_entry = PublicEvent("revision_saved", "2026-12-21T16:59:19Z", "development-op", PublicActor("interactive"), before=before, after=after)


@when("the public history entry is drawn")
def draw_entry(context):
    markup = SpimePresentation(lambda: None, convert_text_in_process, {}, "en", "iso", "en").comparison(context.history_entry)
    context.history_sides = dict(re.findall(r'<section class="spime-(before|after)">(.*?)</section>', markup, re.S))


@then('its Before side links to "{address}"')
def before_links(context, address):
    assert f'<a href="{address}">' in context.history_sides["before"], context.history_sides["before"]


@then("its After side does not name the post")
def after_silent(context):
    assert context.post_address not in context.history_sides["after"], context.history_sides["after"]
