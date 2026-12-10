"""Story CLI edges found in a live test: the Story's lineage id on `stories create`, `write` lines printed only after success,
`stories references link` naming the signed-in person, and Messages listed by `stories show`."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

from fake_client import FakeAuthoringClient  # noqa: E402

from papyrus_content import story_commands  # noqa: E402
from papyrus_content.operator_errors import OperatorError  # noqa: E402
from papyrus_content.story_reporting import story_anchor_key, story_thread_id  # noqa: E402

LINEAGE = "item-edge-story"
REFERENCE = "reference-edge"


def fresh_client() -> FakeAuthoringClient:
    client = FakeAuthoringClient({
        "Item": [{"id": f"{LINEAGE}-v1", "lineageId": LINEAGE, "versionNumber": 1, "versionState": "current", "headline": "A story", "title": "A story", "stage": "idea", "slug": "a-story", "type": "untyped", "section": "news"}],
        "Reference": [{"id": REFERENCE, "lineageId": REFERENCE, "versionNumber": 1, "versionState": "current", "title": "A source"}],
    })
    client.endpoint = "https://example.test/graphql"
    return client


def run(command, client, *flags, signed_in: bool = False, label: str | None = "Ada Example"):
    out, err, failure = io.StringIO(), io.StringIO(), None
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            mock.patch.object(story_commands, "create_authoring_client", return_value=(client, {})), \
            mock.patch("papyrus_content.user_auth_mode.user_auth_requested", return_value=signed_in), \
            mock.patch("papyrus_content.cli_user_auth.signed_in_label", return_value=label), \
            mock.patch("papyrus_content.story_triggers.deliver_from_environment"), \
            mock.patch.object(story_commands, "print_reminder"):
        try:
            command(list(flags))
        except BaseException as error:  # noqa: BLE001
            failure = error
    return out.getvalue(), err.getvalue(), failure


def relation_metadata(client) -> dict:
    relation = next(iter(client.tables["SemanticRelation"].values()))
    return json.loads(relation["metadata"])


class CreateTests(unittest.TestCase):
    """`stories create` runs on the site as the ``create`` operation; its answer carries the new Story's lineage id and version-id, and a refusal writes nothing."""

    def run_create(self, client, **arguments):
        from papyrus_content.story_operations import Caller, Services, run_story_operation

        with mock.patch("papyrus_content.story_triggers.deliver_from_environment", return_value={}):
            return run_story_operation("create", arguments, client, Caller("Ada Example via cli", None, "cli-session"), Services(clock=lambda: "2026-11-01T10:00:00Z"))

    def test_create_answers_with_the_lineage_id_and_the_first_version_id(self):
        client = fresh_client()
        answer = self.run_create(client, title="A new story")
        self.assertTrue(answer["ok"])
        self.assertEqual(answer["versionId"], f"{answer['lineageId']}-v1")
        created = client.tables["Item"][answer["versionId"]]
        self.assertEqual((created["versionCreatedBy"], created["stage"]), ("Ada Example via cli", "idea"))

    def test_a_refused_create_writes_nothing(self):
        client = fresh_client()
        before = dict(client.tables["Item"])
        answer = self.run_create(client, title="A new story", type="wiki_page")
        self.assertFalse(answer["ok"])
        self.assertEqual(client.tables["Item"], before)


class ShowMessagesTests(unittest.TestCase):
    def thread_with(self, client, kind="story_reporting", thread_id=None):
        thread_id = thread_id or story_thread_id(LINEAGE)
        client.tables.setdefault("MessageThread", {})[thread_id] = {"id": thread_id, "threadKind": kind, "primaryAnchorKey": story_anchor_key(LINEAGE)}
        return thread_id

    def message(self, client, thread_id, number, **fields):
        row = {"id": f"message-{number}", "threadId": thread_id, "sequenceNumber": number, "messageKind": "note", "status": "active",
               "authorLabel": "Ada Example", "createdAt": f"2026-11-0{number}T10:00:00Z", "summary": f"Summary {number}", "content": f"Body {number}"}
        row.update(fields)
        client.tables.setdefault("Message", {})[row["id"]] = row
    def rows(self, client):
        from papyrus_content.story_commands import operator_story_show, story_show_rows

        return [line.split("\t") for line in story_show_rows(operator_story_show(client, LINEAGE))]

    def test_the_operator_rows_list_a_persons_note_oldest_first_and_skip_deleted_ones(self):
        client = fresh_client()
        thread = self.thread_with(client)
        self.message(client, thread, 2, summary="Second")
        self.message(client, thread, 1, summary="First")
        self.message(client, thread, 3, deletedAt="2026-11-04T00:00:00Z")
        self.message(client, thread, 4, status="removed")
        rows = [row for row in self.rows(client) if row[2:3] == ["message"]]
        self.assertEqual([row[5] for row in rows], ["First", "Second"])
        self.assertEqual(rows[0][:5], ["stories", "show", "message", "2026-11-01T10:00:00Z", "Ada Example (note)"])

    def test_the_operator_rows_ignore_other_threads_and_print_no_message_line_when_there_are_none(self):
        client = fresh_client()
        other = self.thread_with(client, kind="forum", thread_id="thread-other")
        self.message(client, other, 1)
        self.assertFalse([row for row in self.rows(client) if row[2:3] == ["message"]])


if __name__ == "__main__":
    unittest.main()
