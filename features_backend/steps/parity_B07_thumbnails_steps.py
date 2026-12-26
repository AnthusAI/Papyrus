"""Steps for features_backend/references/parity-b07-thumbnails.feature: the real verb, the real door frame and the real record rules on an in-memory site. No network, login or AWS."""
import os
from unittest import mock

from behave import given, then, when

from papyrus_content.command_runner import Principal
from papyrus_content.images.safe_fetch import HostAnsweredWithStatus
from papyrus_content.parity.B07_thumbnails_test import SiteWithVideosAndAStaffDoor, connect_the_door, run, video
from papyrus_content.reference_thumbnails import SOURCE_PATH
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE


def _replace_until_the_scenario_ends(context):
    def replace_attribute(target, name, value):
        patch = mock.patch.object(target, name, value)
        patch.start()
        context.add_cleanup(patch.stop)

    return replace_attribute


@given("a B07 thumbnail site with {count:d} videos that have no thumbnail")
def step_site(context, count):
    kept = {name: value for name, value in os.environ.items() if name not in ("PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND")}
    environment = mock.patch.dict(os.environ, {**kept, "PAPYRUS_GRAPHQL_AUTH": "user"}, clear=True)
    environment.start()
    context.add_cleanup(environment.stop)
    context.b07_thumbnail_site = SiteWithVideosAndAStaffDoor(*(video(number) for number in range(1, count + 1)))
    connect_the_door(context.b07_thumbnail_site, _replace_until_the_scenario_ends(context))


@given("the B07 thumbnail platform refuses the site's server")
def step_refusing(context):
    platforms = context.b07_thumbnail_site.platforms
    platforms.pictures = {address: HostAnsweredWithStatus(403, "refused") for address in platforms.pictures}


@when("a B07 thumbnail preview is run from the hosted tools")
def step_preview(context):
    context.b07_thumbnail_answer = run(Principal("staff", "ed@example.test"), context.b07_thumbnail_site)


@when('a B07 thumbnail write is run from the hosted tools by an agent of "{someone}"')
def step_write(context, someone):
    context.b07_thumbnail_answer = run(Principal("staff", "agent-1", is_agent=True, delegated_by=someone), context.b07_thumbnail_site, write=True)


@then('the B07 thumbnail answer lists {count:d} videos as "{outcome}"')
def step_lists(context, count, outcome):
    assert context.b07_thumbnail_answer["text"].count(f"\t{outcome}\t") == count, context.b07_thumbnail_answer


@then("the B07 thumbnail door was never asked")
def step_never_asked(context):
    assert context.b07_thumbnail_site.door_calls == [] and context.b07_thumbnail_site.stored == []


@then("every B07 thumbnail video holds the path of a stored copy")
def step_all_hold(context):
    site = context.b07_thumbnail_site
    paths = [row.get("thumbnailPath") or "" for row in site.rows.values()]
    assert all(SOURCE_PATH.match(path) for path in paths) and sorted(site.stored) == sorted(f"media/{path}" for path in paths), (paths, site.stored)


@then('the B07 thumbnail door was told an agent acts for "{someone}"')
def step_told(context, someone):
    calls = context.b07_thumbnail_site.door_calls
    assert calls and {(call["actorKind"], call["onInstructionOf"]) for call in calls} == {("agent", someone)}, calls


@then("the B07 thumbnail run stops after {count:d} refusals with exit code {code:d}")
def step_stops(context, count, code):
    assert (len(context.b07_thumbnail_site.door_calls), context.b07_thumbnail_answer["exitCode"]) == (count, code), context.b07_thumbnail_answer


@then("no B07 thumbnail video holds anything")
def step_none_hold(context):
    site = context.b07_thumbnail_site
    assert not any(row.get("thumbnailPath") for row in site.rows.values()) and site.stored == [] and site.recorded == []
