"""Required native covers at a terminal, and command names in help and refusals (native-cover-settings-cli.feature)."""
from __future__ import annotations

import json
import re
from unittest.mock import patch

from behave import given, then, when

from papyrus_content import command_registry
from papyrus_content.announcements import channel
from papyrus_content.announcements.delivery_versions import Versions
from papyrus_content.announcements.records import RecordError

ORDINARY_WORDS = {"signed-in", "most-used"}
HYPHENATED = re.compile(r"(?<![-\w.])[a-z]+(?:-[a-z]+)+(?![-\w])")


@given("the caller's own install has no Caducus")
def step_no_local_caducus(context):
    def asked(*_args, **_kwargs):
        raise AssertionError("the caller's own Caducus was asked; the site's backend X status is the one to read")

    for name in ("native_image_upload_supported", "thread_supported"):
        patcher = patch.object(channel, name, side_effect=asked)
        patcher.start()
        context.add_cleanup(patcher.stop)


def _status(context, *, uploads: bool, media: bool):
    scopes = ["tweet.read", "tweet.write", "users.read", "offline.access"] + (["media"] if media else [])
    context.functions.connected = {"connection": "connected", "accountId": "mom", "handle": "@mom_test", "scopes": scopes,
                                   "capabilities": {"articleThreads": True, "nativeImageUpload": uploads}}


@given("the backend's X status reports native cover uploads for an account with the permission to upload media")
def step_uploads_with_media(context):
    _status(context, uploads=True, media=True)


@given("the backend's X status reports no native cover uploads for an account with the permission to upload media")
def step_no_uploads_with_media(context):
    _status(context, uploads=False, media=True)


@given("the backend's X status reports native cover uploads for an account without the permission to upload media")
def step_uploads_without_media(context):
    _status(context, uploads=True, media=False)


@given("the price list holds a mediaUpload price")
def step_media_price(context):
    settings = context.functions.read()
    context.functions.save({**settings, "prices": {**settings["prices"], "mediaUpload": 0.015}}, "connected")


@then("the checked settings require a native cover")
def step_checked_requires(context):
    result = context.cli_answer["result"]
    checked = result.get("settings", result)
    assert checked["requireNativeImage"] is True, result


@then("the saved settings still do not require a native cover")
def step_saved_does_not_require(context):
    assert context.functions.read()["requireNativeImage"] is False


@then("the saved settings require a native cover")
def step_saved_requires(context):
    assert context.functions.read()["requireNativeImage"] is True


@then('the announcement command is refused with "{words}"')
def step_refused_with(context, words):
    answer = context.cli_answer
    assert context.cli_status == 2 and answer["ok"] is False, answer
    assert words in json.dumps(answer["error"]), answer


class _OneRow:
    def __init__(self, row):
        self._row = row

    def get(self, delivery_id):
        return self._row if delivery_id == self._row["id"] else None


@when("a person asks to show a single-post Delivery as a thread")
def step_show_single_as_thread(context):
    row = {"id": "announcement-1#x#mom#g1", "version": 1, "versions": json.dumps([{"number": 1, "by": "announce", "owner": "machine"}])}
    try:
        Versions(_OneRow(row)).thread_posts(row)
    except RecordError as error:
        context.refusal = str(error)
    else:
        raise AssertionError("a single post was shown as a thread")


@then('the thread refusal says "{words}"')
def step_refusal_says(context, words):
    assert words in context.refusal, context.refusal


@then('every hyphenated word in the help of the announcement commands is one of their command words, or the ordinary words "signed-in" and "most-used"')
def step_help_names_real_commands(context):
    verbs = [verb for verb in command_registry.GRAMMAR if verb.noun == "announcements"]
    assert verbs, "no announcement commands are registered"
    words = {word for verb in verbs for word in (verb.sub_noun.split() + verb.verb.split())}
    unknown = {(f"{verb.sub_noun} {verb.verb}".strip(), token) for verb in verbs
               for token in HYPHENATED.findall(f"{verb.summary} {verb.help}") if token not in words | ORDINARY_WORDS}
    assert not unknown, f"help names commands that do not exist: {sorted(unknown)}"
