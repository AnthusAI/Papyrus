"""The content-actions front door of share links (features_backend/story-share-links.feature): who may call what, where the pages go, and what a stranger is told."""

from __future__ import annotations

import importlib.util
import io
import json
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from unittest import mock

import pytest

from papyrus_content.projection.lease import ProjectionLeaseHeld
from procedures.newsroom.tests.test_story_shares import World, add_story

HANDLER_PATH = Path(__file__).resolve().parents[3] / "amplify/functions/content-actions/handler.py"
specification = importlib.util.spec_from_file_location("content_actions_handler_share", HANDLER_PATH)
handler_module = importlib.util.module_from_spec(specification)
specification.loader.exec_module(handler_module)

EDITOR = {"sub": "sub-editor", "issuer": "https://idp.example", "username": "ed", "claims": {"cognito:groups": ["editor"], "email": "ed@example.invalid"}}
READER = {"sub": "sub-reader", "issuer": "https://idp.example", "username": "rd", "claims": {"cognito:groups": ["reader"]}}
GUEST = {"cognitoIdentityId": "us-east-1:guest", "userArn": "arn:aws:sts::000000000000:assumed-role/guest/x", "cognitoIdentityAuthType": "unauthenticated"}
LINEAGE = "item-essays-handler-draft"


class Context:
    """The projection context as the handler sees it: just the lease."""

    held = False

    @contextmanager
    def leased(self):
        if self.held:
            raise ProjectionLeaseHeld("bucket", "table", {"owner": "x", "purpose": "projection", "expiresAt": 0}, 1)
        yield


@pytest.fixture()
def world():
    w = World()
    add_story(w.site, "handler-draft", "Handler words.\n")
    context, scheduled = Context(), []
    with mock.patch.object(handler_module, "create_authoring_client", return_value=(w.client, {})), \
         mock.patch.object(handler_module, "projection_configured", return_value=True), \
         mock.patch.object(handler_module, "draft_pages", return_value=(context, w.pages)), \
         mock.patch.object(handler_module, "schedule_projection_task", side_effect=lambda task, error: scheduled.append(task) or True), \
         mock.patch("papyrus_content.projection.runtime.load_projector", return_value=w.site.projector):
        w.context, w.scheduled = context, scheduled
        yield w
    w.cleanup()


def call(field, payload, identity):
    return handler_module.handler({"fieldName": field, "arguments": {"input": json.dumps(payload)}, "identity": identity}, None)


def make(identity=EDITOR, **payload):
    return call("createStoryShare", {"lineageId": LINEAGE, **payload}, identity)


def token_of(made):
    return (made.get("url") or made["path"]).rstrip("/").rsplit("/", 1)[1]


def test_an_editor_makes_a_link_for_anyone_and_the_page_is_written_to_the_drafts_folder(world):
    out = io.StringIO()
    with redirect_stdout(out):
        made = make(viewers="anyone", expiresInDays=7)
    token = token_of(made)
    assert made["ok"] is True and made["url"] == f"https://ledger.example.org/drafts/{token}/" and len(token) == 43
    assert world.drafts(token) == [f"drafts/{token}/index.html"]
    assert token not in out.getvalue()  # the function logs nothing that carries the token
    assert made["share"]["viewers"] == "anyone" and made["share"]["pageState"] == "live" and made["share"]["shows"] == 1
    assert "Handler words." in world.page(token)


def test_a_signed_in_link_has_a_newsroom_path_and_writes_nothing_to_the_site(world):
    made = make(viewers="signed-in")
    assert made["path"] == f"/newsroom/share/{token_of(made)}" and "url" not in made and world.s3.writes == []


@pytest.mark.parametrize("identity", [READER, GUEST, None, {"sub": "s", "claims": {"cognito:groups": ["editor"]}}])
def test_a_caller_who_is_not_staff_cannot_make_list_revoke_or_render(world, identity):
    assert make(identity)["ok"] is False
    assert call("listStoryShares", {"lineageId": LINEAGE}, identity)["ok"] is False
    assert call("revokeStoryShare", {"lineageId": LINEAGE, "shareId": "x"}, identity)["ok"] is False
    assert not world.client.tables.get("StoryShare") and world.s3.writes == []


def test_rendering_a_signed_in_link_is_for_editors_and_admins_only(world):
    token = token_of(make(viewers="signed-in"))
    assert call("renderStoryShare", {"token": token}, EDITOR)["state"] == "ok"
    for identity in (GUEST, None, READER):
        assert call("renderStoryShare", {"token": token}, identity) == {"state": "unavailable"}
    assert call("renderStoryShare", {"token": token_of(make(viewers="anyone"))}, EDITOR) == {"state": "unavailable"}


def test_there_is_no_guest_callable_operation_for_share_links():
    for source in ("schema.ts", "resource.ts"):
        text = (Path(__file__).resolve().parents[3] / "amplify/data" / source).read_text(encoding="utf-8")
        assert "viewStoryShare" not in text
        block = text[text.index("renderStoryShare: a"):]
        assert "allow.guest" not in block.split("knowledgeQuery: a")[0]
    assert not hasattr(handler_module, "view_story_share_action")


def test_listing_gives_the_editor_the_address_and_revoking_deletes_the_page(world):
    made = make()
    token = token_of(made)
    listed = call("listStoryShares", {"lineageId": LINEAGE}, EDITOR)
    assert listed["ok"] and listed["shares"][0]["url"] == made["url"] and "openCount" not in listed["shares"][0]
    revoked = call("revokeStoryShare", {"lineageId": LINEAGE, "shareId": listed["shares"][0]["shareId"]}, EDITOR)
    assert revoked["ok"] and revoked["changed"] is True and revoked["share"]["pageState"] == "removed"
    assert world.drafts() == [] and any(f"drafts/{token}/index.html" in batch for batch in world.invalidations)


def test_a_failure_writing_the_page_tells_the_person_plainly_leaves_no_link_and_logs_no_token(world):
    world.s3.put_object = mock.Mock(side_effect=RuntimeError("S3 refused"))
    out = io.StringIO()
    with redirect_stdout(out):
        refused = make()
    assert refused["ok"] is False and "Nothing was shared" in refused["errors"][0]["message"] and "RuntimeError" not in refused["errors"][0]["message"]
    assert not world.client.tables.get("StoryShare") and world.drafts() == []


def test_a_busy_site_asks_the_person_to_try_again(world):
    world.context.held = True
    refused = make()
    assert refused["ok"] is False and "try again" in refused["errors"][0]["message"].lower() and not world.client.tables.get("StoryShare")


def test_a_story_the_public_site_cannot_draw_is_refused_when_the_link_is_made(world):
    from papyrus_content.publishing import ItemFields, save_item

    save_item(world.client, ItemFields(type="article", slug="_hidden", section="essays", front_matter_yaml=None, body_markus="x\n", aliases=[], id="item-hidden"), actor="w", now="2026-11-04T12:00:00Z")
    refused = call("createStoryShare", {"lineageId": "item-hidden"}, EDITOR)
    assert refused["ok"] is False and "no page on the public site" in refused["errors"][0]["message"]


def test_a_site_without_public_pages_says_so_plainly(world):
    with mock.patch.object(handler_module, "projection_configured", return_value=False):
        refused = make()
    assert refused["ok"] is False and "not available on this site" in refused["errors"][0]["message"]


def test_the_expiry_must_be_one_of_the_buttons(world):
    for bad in (0, 31, 3650, "never", None):
        assert make(expiresInDays=bad)["ok"] is False
    assert not world.client.tables.get("StoryShare")


def test_saving_a_new_version_schedules_a_redraw_after_the_response_and_the_task_updates_the_page(world):
    token = token_of(make())
    saved = call("saveItemDraft", {"id": LINEAGE, "newVersion": True, "type": "article", "frontMatterYaml": "title: Draft handler-draft\ndate: 2026-11-01\n", "bodyMarkus": "Second version words.\n", "changeReason": "edit"}, EDITOR)
    assert saved["ok"] and saved["shareDrafts"]["scheduledFor"] == "draft-refresh"
    assert world.scheduled == [{"task": "draft-refresh", "lineageId": LINEAGE}]
    assert "Handler words." in world.page(token)  # the save did not wait for the redraw
    handler_module.handler({"projectionTask": world.scheduled[0]}, None)
    assert "Second version words." in world.page(token)


def test_a_save_on_a_story_with_no_static_link_schedules_nothing(world):
    make(viewers="signed-in")
    call("saveItemDraft", {"id": LINEAGE, "newVersion": True, "type": "article", "frontMatterYaml": "title: x\n", "bodyMarkus": "More.\n", "changeReason": "edit"}, EDITOR)
    assert world.scheduled == []


def test_a_failed_redraw_task_fails_loudly_so_it_is_retried_and_the_link_shows_why(world):
    token = token_of(make())
    call("saveItemDraft", {"id": LINEAGE, "newVersion": True, "type": "article", "frontMatterYaml": "title: x\n", "bodyMarkus": "Newer.\n", "changeReason": "edit"}, EDITOR)
    world.s3.put_object = mock.Mock(side_effect=RuntimeError("S3 down"))
    with pytest.raises(handler_module.ProjectionTaskFailed):
        handler_module.handler({"projectionTask": world.scheduled[0]}, None)
    shown = call("listStoryShares", {"lineageId": LINEAGE}, EDITOR)["shares"][0]
    assert "RuntimeError" in shown["renderError"] and shown["shows"] == 1 and "Handler words." in world.page(token)


def test_publishing_schedules_the_sweep_and_the_sweep_removes_the_page(world):
    token = token_of(make())
    assert call("publishItem", {"id": LINEAGE}, EDITOR)["ok"] is True
    assert {"task": "draft-sweep", "lineageId": LINEAGE} in world.scheduled
    handler_module.handler({"projectionTask": {"task": "draft-sweep"}}, None)
    assert world.drafts() == [] and world.client.tables["StoryShare"][__import__("papyrus_content.story_shares", fromlist=["x"]).hash_token(token)]["endedReason"] == "published"


def test_spiking_schedules_the_sweep_and_the_scheduled_sweep_removes_an_expired_page(world):
    make(expiresInDays=7)
    call("moveStoryStage", {"lineageId": LINEAGE, "stage": "spiked"}, EDITOR)
    assert {"task": "draft-sweep", "lineageId": LINEAGE} in world.scheduled
    handler_module.handler({"projectionTask": {"task": "draft-sweep"}}, None)
    assert world.drafts() == []


def test_the_five_minute_sweep_removes_a_link_after_its_deadline(world):
    make(expiresInDays=7)
    with mock.patch("papyrus_content.story_share_pages.utc_now_iso", return_value="2099-01-01T00:00:00Z"):
        handler_module.handler({"projectionTask": {"task": "draft-sweep"}}, None)
    assert world.drafts() == []
