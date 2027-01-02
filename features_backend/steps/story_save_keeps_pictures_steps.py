"""Steps for features_backend/stories/story-save-keeps-pictures.feature.

The site is the in-memory authoring fake behind ``SiteOverFake``. Its ``agentSaveStoryDraft`` answer runs the content-actions function's own save over a
DynamoDB fake that checks the transaction's conditions, and its ``storyCommand`` answer runs ``run_story_operation`` over the same fake, so a save writes the
version and its MediaAsset rows exactly as the site does. The hosted side goes through ``call_unified_tool`` with a staff principal; the command line side
goes through the grammar.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shlex
import sys
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, REPO_ROOT / "procedures" / "newsroom" / "tests", REPO_ROOT / "features_backend" / "steps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from stories_bridge import Ran, SiteOverFake, StaffOverFake, quote, run_stories  # noqa: E402

from features_backend.fixtures.tool_session import AGENT, call_tool as call_unified_tool  # noqa: E402
from papyrus_content.command_runner import Principal, ToolError  # noqa: E402
from papyrus_content.markus_import import media_id_for  # noqa: E402
from papyrus_content.publishing import ItemFields, publish_item, save_item  # noqa: E402
from papyrus_content.story_operations import Services  # noqa: E402
from papyrus_content.story_operations_test import FakeDynamo, Site  # noqa: E402
from papyrus_content.story_reporting import story_versions  # noqa: E402

ISSUER = "https://issuer.test"
CLIENTS = {"web": "web-client", "cli": "cli-client", "mcp": "mcp-client"}
ENVIRONMENT = {
    "PAPYRUS_USER_POOL_ISSUER": ISSUER, "CURATION_WEB_CLIENT_ID": CLIENTS["web"], "CURATION_CLI_CLIENT_ID": CLIENTS["cli"], "CURATION_MCP_CLIENT_ID": CLIENTS["mcp"],
    "PAPYRUS_ITEM_TABLE": "Item", "PAPYRUS_STORY_ACTIVITY_TABLE": "StoryActivity", "PAPYRUS_MEDIA_ASSET_TABLE": "MediaAsset",
}
COVER, COVER_DARK, FIGURE = "assets/budget/cover.png", "assets/budget/cover.dark.png", "assets/budget/figure.png"
FRONT_MATTER = f"title: Budget\ncover: {COVER}\ncoverDark: {COVER_DARK}\n"
FIGURE_LINE = f'::image{{src="{FIGURE}" alt="The budget chart"}}'
FIRST_BODY = f"The council voted.\n\n{FIGURE_LINE}\n"
CHANGED_BODY = f"The council voted on Tuesday.\n\n{FIGURE_LINE}\n"
REASON = "Edit the text"


def _handler():
    path = REPO_ROOT / "amplify/functions/content-actions/handler.py"
    spec = importlib.util.spec_from_file_location("story_pictures_content_handler", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _seed_story(client, lineage: str, *, pictures: bool) -> str:
    version_id = f"{lineage}-v1"
    front = FRONT_MATTER if pictures else "title: Plain\n"
    body = FIRST_BODY if pictures else "The council voted.\n"
    save_item(client, ItemFields(id=version_id, type="article", slug=lineage, section="news", body_markus=body, front_matter_yaml=front, aliases=[]),
              actor="Editor", now="2026-12-01T10:00:00Z")
    client.update_record("Item", {"id": version_id, "lineageId": lineage, "versionState": "current", "updatedAt": "2026-12-01T10:00:00Z", "versionNumber": 1})
    if pictures:
        for order, path in enumerate((COVER, COVER_DARK, FIGURE), start=1):
            client.upsert("MediaAsset", {"id": media_id_for(version_id, path), "itemId": version_id, "type": "image", "role": "cover" if order < 3 else "inline",
                                         "sortKey": str(order), "alt": "Picture", "storagePath": f"media/{path}", "metadata": json.dumps({"srcPath": path})})
    return version_id


def _stored_paths(client, version_id: str) -> dict[str, str]:
    rows = client.list_by_index("mediaAssetsByItemAndSortKey", version_id)
    return {json.loads(row["metadata"])["srcPath"]: row["storagePath"] for row in rows}


def _current(client, lineage: str) -> dict:
    return next(row for row in story_versions(client, lineage) if row.get("versionState") == "current")


def _site_for(context) -> SiteOverFake:
    return context.pictures_site


def _identity(context) -> dict:
    return {"issuer": ISSUER, "sub": "editor-sub", "claims": {"sub": "editor-sub", "aud": CLIENTS[context.pictures_lane], "token_use": "id", "cognito:groups": ["editor"]}}


def _answer_agent_save(context, variables):
    arguments = json.loads(variables["input"])
    with mock.patch.dict(os.environ, ENVIRONMENT), mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", lambda item_id: {"itemId": item_id, "findings": []}):
        answer = context.pictures_handler.agent_save_story_draft_action(arguments, _identity(context), client=context.pictures_site.client, dynamodb=context.pictures_dynamo)
    context.pictures_answers.append(answer)
    return json.dumps(answer)


def _run_hosted(context, line: str, body: str | None = None, *, agent: bool = False) -> Ran:
    context.pictures_lane = "mcp"
    staff = StaffOverFake(_site_for(context))
    staff.site_names = frozenset({"x"})
    arguments = {"command": line, **({"body": body} if body is not None else {})}
    with mock.patch.dict(os.environ, ENVIRONMENT):
        try:
            answer = call_unified_tool(Principal("staff", "editor", is_agent=True), "papyrus_write", arguments, staff=staff)
        except (ToolError, ValueError) as error:
            return Ran(1, "", str(error))
    if answer.get("ok") is False:
        error = answer.get("error") or {}
        return Ran(1, "", f"{error.get('code')}: {error.get('message')}")
    return Ran(0, json.dumps(answer.get("result"), default=str), "")


def _run_cli(context, line: str, body: str | None = None) -> Ran:
    context.pictures_lane = "cli"
    with mock.patch.dict(os.environ, {**ENVIRONMENT, "PAPYRUS_PROVENANCE": json.dumps({"actorKind": "person"})}):
        return run_stories(_site_for(context), line, body=body)


def _save_line(site, lineage: str) -> str:
    return f"stories save-revision {lineage} --version-id {_current(site.client, lineage)['id']} --reason {shlex.quote(REASON)}"


@given('a Story whose current version has a cover "{cover}" with dark twin "{dark}" and an inline figure')
def story_with_three_pictures(context, cover, dark):
    assert (cover, dark) == (COVER, COVER_DARK)
    client = Site()
    context.pictures_dynamo = FakeDynamo(client)
    services = Services(clock=lambda: "2026-12-02T10:00:00.000000Z", dynamodb=context.pictures_dynamo, item_table="Item", activity_table="StoryActivity", media_table="MediaAsset")
    context.pictures_site = SiteOverFake(client, services=services)
    context.pictures_handler = _handler()
    context.pictures_answers = []
    context.pictures_lane = "mcp"
    context.pictures_site.answers["agentSaveStoryDraft"] = lambda variables: _answer_agent_save(context, variables)
    context.pictures_read_version = _seed_story(client, "budget", pictures=True)
    context.pictures_first_media = _stored_paths(client, context.pictures_read_version)
    assert len(context.pictures_first_media) == 3


@given("I am signed in as an editor of the site")
def signed_in_editor(context):
    assert _identity(context)["claims"]["cognito:groups"] == ["editor"]


@when('I run "stories save-revision" on the hosted tools with a changed body that still names the three pictures')
def hosted_text_change(context):
    site = _site_for(context)
    context.ran = _run_hosted(context, _save_line(site, "budget"), CHANGED_BODY)
    assert context.ran.status == 0, context.ran.text


@then("a new version exists")
def a_new_version_exists(context):
    versions = story_versions(_site_for(context).client, "budget")
    assert len(versions) == 2, [row["id"] for row in versions]
    assert _current(_site_for(context).client, "budget")["id"] != context.pictures_read_version


@then("the new version has a MediaAsset row for each of the three pictures pointing at the same stored files")
def rows_point_at_the_same_files(context):
    client = _site_for(context).client
    assert _stored_paths(client, _current(client, "budget")["id"]) == context.pictures_first_media


@then("the Story publishes without an image-missing refusal")
def publishes_with_pictures(context):
    client = _site_for(context).client
    publish_item(client, _current(client, "budget")["id"], actor="Editor")


@when('I run "papyrus stories save-revision" with the same body')
def cli_same_body(context):
    site = _site_for(context)
    twin_version = _seed_story(site.client, "budget-twin", pictures=True)
    context.pictures_twin_read = twin_version
    context.hosted = _run_hosted(context, _save_line(site, "budget"), CHANGED_BODY)
    context.cli = _run_cli(context, _save_line(site, "budget-twin"), CHANGED_BODY)
    assert context.hosted.status == 0 and context.cli.status == 0, (context.hosted.text, context.cli.text)


def _without_ids_and_times(value):
    if isinstance(value, dict):
        return {key: _without_ids_and_times(item) for key, item in value.items() if key not in ("id", "itemId", "lineageId", "createdAt", "updatedAt", "at")}
    if isinstance(value, list):
        return [_without_ids_and_times(item) for item in value]
    return value


@then("the answer equals the hosted answer apart from ids and times")
def cli_answer_equals_hosted(context):
    hosted, cli = context.pictures_answers[-2:]
    assert hosted["ok"] and cli["ok"]
    assert _without_ids_and_times(hosted) == _without_ids_and_times(cli), (hosted, cli)
    client = _site_for(context).client
    assert _stored_paths(client, _current(client, "budget-twin")["id"]) == context.pictures_first_media


@when('I run "stories update" with a new slug')
def update_slug(context):
    site = _site_for(context)
    context.ran = _run_hosted(context, f"stories update budget {quote(site, 'budget')} --slug budget-2027", None)
    assert context.ran.status == 0, context.ran.text


@then("the new version has the slug and the same three pictures")
def new_slug_and_pictures(context):
    client = _site_for(context).client
    current = _current(client, "budget")
    assert current["id"] != context.pictures_read_version and current["slug"] == "budget-2027"
    assert _stored_paths(client, current["id"]) == context.pictures_first_media


@when("I save a body that no longer names the inline figure")
def save_without_figure(context):
    site = _site_for(context)
    context.ran = _run_hosted(context, _save_line(site, "budget"), "The council voted on Tuesday.\n")
    assert context.ran.status == 0, context.ran.text


@then("the new version has rows for the cover and its dark twin only")
def cover_and_dark_only(context):
    client = _site_for(context).client
    assert set(_stored_paths(client, _current(client, "budget")["id"])) == {COVER, COVER_DARK}


@when('I save a body that names "{path}"')
def save_naming_missing(context, path):
    site = _site_for(context)
    body = f'{FIRST_BODY}\n::image{{src="{path}" alt="Gone"}}\n'
    context.ran = _run_hosted(context, _save_line(site, "budget"), body)


@then('the save is refused and the message names "{path}"')
def refused_naming_path(context, path):
    assert context.ran.status != 0 and path in context.ran.text, context.ran.text


@then("no new version and no MediaAsset row exists")
def nothing_written(context):
    client = _site_for(context).client
    assert [row["id"] for row in story_versions(client, "budget")] == [context.pictures_read_version]
    assert {row["itemId"] for row in client.tables["MediaAsset"].values()} == {context.pictures_read_version}
    assert not context.pictures_dynamo.requests


@given("another save has made a newer version")
def another_save(context):
    site = _site_for(context)
    ran = _run_hosted(context, _save_line(site, "budget"), CHANGED_BODY)
    assert ran.status == 0, ran.text
    context.pictures_newer_version = _current(site.client, "budget")["id"]


@when("I save with the version id I read earlier")
def save_with_old_version(context):
    line = f"stories save-revision budget --version-id {context.pictures_read_version} --reason {shlex.quote(REASON)}"
    context.ran = _run_hosted(context, line, f"{CHANGED_BODY}\nLate edit.\n")


@then("the Story save is refused as stale")
def refused_stale(context):
    assert context.ran.status != 0 and "stale" in context.ran.text.lower(), context.ran.text


@then("no MediaAsset row was written for my version")
def no_rows_for_stale(context):
    client = _site_for(context).client
    assert {row["itemId"] for row in client.tables["MediaAsset"].values()} <= {context.pictures_read_version, context.pictures_newer_version}
    assert len(story_versions(client, "budget")) == 2


@when("an agent saves through the hosted tools with its provenance")
def agent_saves(context):
    site = _site_for(context)
    plain_version = _seed_story(site.client, "plain", pictures=False)
    assert plain_version
    with mock.patch.dict(os.environ, {"PAPYRUS_PROVENANCE": json.dumps(AGENT)}):
        illustrated = _run_hosted(context, _save_line(site, "budget"), CHANGED_BODY, agent=True)
        plain = _run_hosted(context, _save_line(site, "plain"), "The council voted on Tuesday.\n", agent=True)
    assert illustrated.status == 0 and plain.status == 0, (illustrated.text, plain.text)


@then("the version's actor and provenance are what a save of a Story without pictures records")
def agent_recorded_like_plain(context):
    client = _site_for(context).client
    illustrated, plain = _current(client, "budget"), _current(client, "plain")
    assert illustrated["versionCreatedBy"] == plain["versionCreatedBy"] == "AI"
    assert illustrated["provenance"] == plain["provenance"] and illustrated["provenance"]["actorKind"] == "agent"
    media = client.list_by_index("mediaAssetsByItemAndSortKey", illustrated["id"])
    assert len(media) == 3 and all(row.get("provenance", {}).get("actorKind") == "agent" for row in media)


# The save of a Story that embeds an X post (features_backend/stories/embedded-posts.feature): the same site, saved through the function's own code.

@when('an agent saves a Story that embeds the post with "stories save-revision" on the hosted tools')
def hosted_save_with_post(context):
    context.execute_steps(f'''
        Given a Story whose current version has a cover "{COVER}" with dark twin "{COVER_DARK}" and an inline figure
        And I am signed in as an editor of the site
    ''')
    with mock.patch("papyrus_content.tweet_snapshot.fetch_syndication", lambda post_id: context.x_answer), \
            mock.patch("papyrus_content.tweet_snapshot.fetch_image", lambda address: (b"\x89PNG", "image/png")):
        context.ran = _run_hosted(context, _save_line(_site_for(context), "budget"), f"{CHANGED_BODY}\n{context.body}\n")
    assert context.ran.status == 0, context.ran.text


@then('the version is saved and the answer\'s warnings hold "{code}"')
def answer_warnings(context, code):
    answer = json.loads(context.ran.out)
    assert answer["item"]["versionNumber"] == 2 and [warning["code"] for warning in answer["warnings"]] == [code], answer


@when('an agent saves a Story that embeds the post with "stories save-revision-from-files" on the command line')
def files_save_with_post(context):
    context.execute_steps(f'''
        Given a Story whose current version has a cover "{COVER}" with dark twin "{COVER_DARK}" and an inline figure
        And I am signed in as an editor of the site
    ''')
    site = _site_for(context)
    line = f"stories save-revision-from-files budget --version-id {_current(site.client, 'budget')['id']} --reason {shlex.quote(REASON)}"
    with mock.patch("papyrus_content.tweet_snapshot.fetch_syndication", lambda post_id: context.x_answer), \
            mock.patch("papyrus_content.tweet_snapshot.fetch_image", lambda address: (b"\x89PNG", "image/png")), \
            mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", lambda item_id: {"itemId": item_id, "findings": []}):
        context.ran = _run_cli(context, line, body=f"{CHANGED_BODY}\n{context.body}\n")


@then('the save is done and prints a warning "{code}"')
def prints_warning(context, code):
    assert context.ran.status == 0 and f"\twarning\t{code}: " in context.ran.out, context.ran.text
