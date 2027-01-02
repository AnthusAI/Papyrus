from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import contextlib
import io
import json
import unittest
from unittest import mock

from papyrus_content import publish_gate
from papyrus_content.publishing import DryRunClient, ItemFields, PublishError, publish_item, save_item
from fake_client import FakeAuthoringClient  # noqa: E402

ITEM = "item-articles-gate"


def draft_client(approval: str | None = None) -> FakeAuthoringClient:
    client = FakeAuthoringClient()
    save_item(client, ItemFields(type="article", slug="gate", section="articles", front_matter_yaml="title: Gate\n", body_markus="Hi.\n", aliases=[], id=ITEM), actor="t")
    if approval:
        publish_gate.set_publish_approval(client, approval, by="t")
    return client


class PublishGateTests(unittest.TestCase):
    def test_default_is_not_required_and_garbage_falls_back(self):
        client = FakeAuthoringClient()
        self.assertEqual(publish_gate.read_settings(client)["approval"], "not_required")
        client.tables["EditorialCheckSettings"] = {"publish-gate": {"id": "publish-gate", "settings": "{not json"}}
        self.assertEqual(publish_gate.publish_approval(client), "not_required")

    def test_setting_round_trips_as_json_text_in_site_data(self):
        client = FakeAuthoringClient()
        publish_gate.set_publish_approval(client, "required", by="op", now="2026-10-31T00:00:00Z")
        row = client.tables["EditorialCheckSettings"]["publish-gate"]
        self.assertEqual(json.loads(row["settings"])["approval"], "required")
        self.assertEqual(publish_gate.read_settings(client)["updatedBy"], "op")

    def test_dry_run_plans_the_request_and_writes_nothing(self):
        client = draft_client("required")
        target = DryRunClient(client)
        with self.assertRaises(PublishError) as raised:
            publish_item(target, ITEM, actor="cli")
        self.assertEqual(raised.exception.code, "approval-required")
        self.assertEqual([entry["model"] for entry in target.planned if entry["model"] != "PublicIdClaim"], ["ReviewRequest"])
        self.assertEqual(client.tables.get("ReviewRequest", {}), {})

    def test_withdrawn_request_is_raised_again_with_a_new_id(self):
        client = draft_client("required")
        with self.assertRaises(PublishError):
            publish_item(client, ITEM, actor="cli")
        (first,) = client.tables["ReviewRequest"]
        from papyrus_content import review_requests

        review_requests.withdraw_review(client, first, by="op")
        with self.assertRaises(PublishError):
            publish_item(client, ITEM, actor="cli")
        self.assertEqual(len(client.tables["ReviewRequest"]), 2)

    def test_cli_show_and_set_with_dry_run(self):
        client = FakeAuthoringClient()
        from papyrus_content.cli import dispatch

        def run(*flags):
            out = io.StringIO()
            with mock.patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(client, {"sub": "me"})), contextlib.redirect_stdout(out):
                dispatch("content", "publish-gate", list(flags))
            return out.getvalue()

        self.assertIn("approval=not_required", run("show"))
        self.assertIn("dry run", run("set", "--approval", "required", "--dry-run"))
        self.assertEqual(publish_gate.publish_approval(client), "not_required")
        self.assertIn("written", run("set", "--approval", "required"))
        self.assertEqual(publish_gate.publish_approval(client), "required")
        self.assertEqual(json.loads(run("show", "--json"))["approval"], "required")
        with self.assertRaises(ValueError):
            run("set", "--approval", "maybe")


AGENT = {"actorKind": "agent", "executionMode": "autonomous", "agentVendor": "V", "agentProduct": "P", "modelName": "M", "modelVersionStatus": "unavailable"}


class AgentFollowsTheSiteSettingTests(unittest.TestCase):
    """An agent's change to a live Story follows the site's setting, as a person's does (the 2026-12-11 agent rule was removed 2026-12-13)."""

    def publish_live_then_save_again(self, approval: str | None):
        client = draft_client()
        publish_item(client, ITEM, actor="editor", approved_by="editor-sub-1")
        save_item(client, ItemFields(type="article", slug="gate", section="articles", front_matter_yaml="title: Gate two\n", body_markus="Hi again.\n", aliases=[], id=ITEM), actor="t")
        if approval:
            publish_gate.set_publish_approval(client, approval, by="t")
        return client

    def test_an_agent_publishes_over_a_live_story_when_the_site_does_not_require_approval(self):
        from papyrus_content.story_provenance import editing_as

        client = self.publish_live_then_save_again(None)
        with editing_as(AGENT):
            publish_item(client, ITEM, actor="P")
        self.assertEqual(client.tables.get("ReviewRequest", {}), {})
        self.assertEqual(client.tables["PublishedItem"]["published-" + ITEM]["title"], "Gate two")

    def test_an_agent_is_held_over_a_live_story_when_the_site_requires_approval(self):
        from papyrus_content.story_provenance import editing_as

        client = self.publish_live_then_save_again("required")
        with editing_as(AGENT), self.assertRaises(PublishError) as raised:
            publish_item(client, ITEM, actor="P")
        self.assertEqual(raised.exception.code, "approval-required")
        self.assertNotIn("live", raised.exception.details)
        self.assertEqual(len(client.tables["ReviewRequest"]), 1)

    def test_an_agent_unpublishes_without_a_request(self):
        from papyrus_content.publishing import unpublish_item
        from papyrus_content.story_provenance import editing_as

        client = self.publish_live_then_save_again("required")
        with editing_as(AGENT):
            unpublish_item(client, ITEM, actor="P")
        self.assertEqual(client.tables.get("ReviewRequest", {}), {})
        self.assertNotIn("published-" + ITEM, client.tables.get("PublishedItem", {}))

    def test_the_grammar_reports_the_gate_as_approval_required_with_the_request(self):
        from papyrus_content import command_runner
        from papyrus_content.mcp_story_commands import StaffStoryCommands

        commands = StaffStoryCommands()
        answer = {"ok": False, "errors": [{"code": "approval-required", "message": "Review request rr-publish-1 was filed."}],
                  "details": {"reviewRequestId": "rr-publish-1", "versionNumber": 3, "action": "publish"}}
        with mock.patch("papyrus_content.story_operations.call_story_operation", return_value=answer):
            commands.client = object()
            with self.assertRaises(command_runner.ApprovalRequired) as raised:
                commands._story_operation(None, "publish", {"lineageId": "s", "expectedCurrentVersionId": "s-v3"})
        self.assertEqual(raised.exception.code, "approval-required")
        self.assertIn("rr-publish-1", raised.exception.usage)
        self.assertIn("Notification Center", raised.exception.usage)


if __name__ == "__main__":
    unittest.main()
