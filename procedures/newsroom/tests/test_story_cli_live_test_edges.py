"""Story CLI edges found in a live test: the Story's lineage id on `stories create`, `write` lines printed only after success,
`stories link-reference` naming the signed-in person, and Messages listed by `stories show`."""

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
            mock.patch.object(story_commands, "print_reminder"), \
            mock.patch.object(story_commands, "reminder_assessment", return_value=None):
        try:
            command(list(flags))
        except BaseException as error:  # noqa: BLE001
            failure = error
    return out.getvalue(), err.getvalue(), failure


def relation_metadata(client) -> dict:
    relation = next(iter(client.tables["SemanticRelation"].values()))
    return json.loads(relation["metadata"])


class CreateTests(unittest.TestCase):
    pass
class WriteLineTests(unittest.TestCase):
    pass
class LinkReferenceActorTests(unittest.TestCase):
    pass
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

if __name__ == "__main__":
    unittest.main()
