"""The draft editor's doors (PPY-9c6b89): a Delivery's versions and its channel preview through ``announcementsRead``, and the person's save through ``announcementsWrite``.

The catalog, the Story and the Deliveries are made by announcement_records_steps.py; the editing steps are delivery_editing_steps.py. Each call goes through the one service function's
``handle``, as an editor signed in to the console. No network, no AWS.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from delivery_editing_steps import row_of  # noqa: E402
from papyrus_content.announcements import edit_handlers, list_handlers, review_handlers  # noqa: E402
from papyrus_content.image_service import handle  # noqa: E402

READER_IDENTITY = {"claims": {"name": "Rae Reader"}, "groups": [], "username": "rae"}
EDITOR_DOOR_IDENTITY = {"claims": {"name": "ellie"}, "groups": ["editor"], "username": "ellie"}


def _through(context, field, identity, op, payload):
    for module in (edit_handlers, list_handlers, review_handlers):
        module._publication = lambda client: "publication"   # the publication's key is read from the site's own record, which these specs do not build
    context.writes_before = len(context.backend.writes)
    arguments = {"op": op, "input": json.dumps(payload), **({"requestId": "request-1"} if field == "announcementsWrite" else {})}
    context.envelope = handle({"fieldName": field, "identity": identity, "arguments": arguments}, client_factory=lambda: context.backend, files_factory=lambda client: None,
                              delivery_files_factory=lambda client: context.files)
    context.result = context.envelope.get("result") or {}


@when('an editor asks the announcements read door for the versions of the Delivery "{channel:Q}" "{account:Q}"')
def read_versions(context, channel, account):
    _through(context, "announcementsRead", EDITOR_DOOR_IDENTITY, "announcements_versions", {"delivery": row_of(context, channel, account)["id"]})


@when('an editor asks the announcements read door for version {number:d} of the Delivery "{channel:Q}" "{account:Q}"')
def read_version(context, number, channel, account):
    _through(context, "announcementsRead", EDITOR_DOOR_IDENTITY, "announcements_versions", {"delivery": row_of(context, channel, account)["id"], "version": number})


@when('an editor asks the announcements read door to preview the words "{words:Q}" for the Delivery "{channel:Q}" "{account:Q}"')
def read_preview(context, words, channel, account):
    _through(context, "announcementsRead", EDITOR_DOOR_IDENTITY, "announcements_preview", {"delivery": row_of(context, channel, account)["id"], "text": words})


@when('a signed-in reader asks the announcements read door to preview the Delivery "{channel:Q}" "{account:Q}"')
def reader_previews(context, channel, account):
    _through(context, "announcementsRead", READER_IDENTITY, "announcements_preview", {"delivery": row_of(context, channel, account)["id"]})


@when('an editor asks the announcements read door to save the words "{words:Q}" over version {number:d} of the Delivery "{channel:Q}" "{account:Q}"')
def read_door_save(context, words, number, channel, account):
    _through(context, "announcementsRead", EDITOR_DOOR_IDENTITY, "announcements_draft", {"delivery": row_of(context, channel, account)["id"], "replaces": number, "text": words})


@when('an editor asks the announcements write door to save the words "{words:Q}" over version {number:d} of the Delivery "{channel:Q}" "{account:Q}"')
def write_door_save(context, words, number, channel, account):
    _through(context, "announcementsWrite", EDITOR_DOOR_IDENTITY, "announcements_draft", {"delivery": row_of(context, channel, account)["id"], "replaces": number, "text": words})


@then("the read door answered ok")
def read_door_ok(context):
    assert context.envelope["ok"], context.envelope


@then("the read door's listing shows {count:d} versions")
def read_door_versions(context, count):
    assert len(context.result["versions"]) == count, context.result


@then('the read door gave the words "{words:Q}"')
def read_door_words(context, words):
    assert context.envelope["ok"] and context.result["text"] == words, context.envelope


@then('the read door\'s preview is for the channel "{channel:Q}" and says "{words:Q}"')
def read_door_preview(context, channel, words):
    assert context.result["channel"] == channel and context.result["rendering"]["words"] == words, context.result


@then("the read door's preview was not saved")
def read_door_unsaved(context):
    assert context.result["saved"] is False, context.result


@then("the read door wrote nothing")
def read_door_wrote_nothing(context):
    assert len(context.backend.writes) == context.writes_before, context.backend.writes[context.writes_before:]


@then('the read door refused with "{code:Q}"')
def read_door_refused(context, code):
    assert context.envelope["ok"] is False and context.envelope["error"]["code"] == code, context.envelope


@then('the read door\'s refusal says "{text:Q}"')
def read_door_refusal_says(context, text):
    assert text in context.envelope["error"]["message"], context.envelope


@then('the editor\'s write door answered ok with the status "{status:Q}" and version {number:d}')
def write_door_ok(context, status, number):
    assert context.envelope["ok"] and context.result["status"] == status and context.result["version"] == number, context.envelope


@then('the editor\'s write door refused with "{code:Q}" naming version {number:d}')
def write_door_refused(context, code, number):
    error = context.envelope["error"]
    assert context.envelope["ok"] is False and error["code"] == code, context.envelope
    assert error["details"]["replacedBy"]["number"] == number, error


@when('an editor asks the announcements write door to stop the Delivery "{channel:Q}" "{account:Q}"')
def write_door_stop(context, channel, account):
    _through(context, "announcementsWrite", EDITOR_DOOR_IDENTITY, "announcements_withdraw", {"delivery": row_of(context, channel, account)["id"]})


@when('a signed-in reader asks the announcements write door to stop the Delivery "{channel:Q}" "{account:Q}"')
def reader_door_stop(context, channel, account):
    _through(context, "announcementsWrite", READER_IDENTITY, "announcements_withdraw", {"delivery": row_of(context, channel, account)["id"]})


@then('the editor\'s write door answered ok with the Delivery withdrawn by "{who:Q}"')
def write_door_withdrawn(context, who):
    assert context.envelope["ok"] and context.result["state"] == "withdrawn" and context.result["withdrawnBy"] == who, context.envelope


@then('the Delivery "{channel:Q}" "{account:Q}" is not withdrawn')
def delivery_not_withdrawn(context, channel, account):
    assert row_of(context, channel, account)["state"] != "withdrawn"
