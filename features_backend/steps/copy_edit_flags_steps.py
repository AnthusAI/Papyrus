"""The copy-edit flags on the newsroom screen (features_backend/stories/copy-edit-flags.feature). The Story world is story_procedure_steps.py's and the signed-in profile
step is published_reviewer_steps.py's; the content-actions handler is loaded from its file. Nothing calls AWS or a model."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT / "features_backend" / "steps"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))



def _sibling(module_name: str):
    """The other step modules are loaded when a step runs, not when this file is read: importing them here would register their steps before the
    alphabetically earlier step files, and behave refuses a more general pattern registered ahead of a more specific one."""
    import importlib

    return importlib.import_module(module_name)


def lineage_of(context):
    return _sibling("story_checklist_steps").lineage_of(context)


def finished_run(*arguments, **keywords):
    return _sibling("story_procedure_steps").finished_run(*arguments, **keywords)


def _client(context):
    return _sibling("published_reviewer_steps")._client(context)


def _content_actions_handler():
    return _sibling("published_reviewer_steps")._content_actions_handler()


def dedicated_call():
    return _sibling("tenant_support").dedicated_call()


def _signed_in_event() -> dict:
    sub = _sibling("published_reviewer_steps").SIGNED_IN_SUB
    return {"identity": {"sub": sub, "issuer": "https://cognito.example.test", "username": sub}}


def _ids(text: str) -> list[str]:
    return [part.strip().strip('"') for part in text.replace(" and ", ",").split(",") if part.strip()]


def _call(context, field: str, arguments: dict, event: dict | None = None) -> dict:
    handler, client = _content_actions_handler(), _client(context)
    run = context.world.check_run
    with dedicated_call(), patch("papyrus_content.editorial_commands.read_item_check_run", lambda *_args, **_kwargs: run), \
            patch.object(handler, "create_authoring_client", lambda *_args, **_kwargs: (client, None)):
        return getattr(handler, field)(arguments, event or _signed_in_event())


def _flags(context) -> dict:
    answer = _call(context, "copy_edit_flags_action", {"lineageId": lineage_of(context)})
    assert answer["ok"], answer
    return answer


@given('a finished check of the current version with the flags "{ids}"')
def check_with_flags(context, ids):
    flags = _ids(ids.replace('" and "', ", ").replace('"', ""))
    context.world.check_run = finished_run([{"id": identifier, "status": "violation", "severity": "warn", "policyId": identifier, "excerpt": "game-changing", "message": "Say what it does."}
                                            for identifier in flags])


@when("the signed-in editor opens the copy-edit step's flags")
def open_flags(context):
    context.flags = _flags(context)


@when("a caller who is not a signed-in person opens the copy-edit step's flags")
def open_flags_unsigned(context):
    context.answer = _call(context, "copy_edit_flags_action", {"lineageId": lineage_of(context)}, event={"identity": {"username": "iam-role"}})


@when('the signed-in editor dismisses the flag "{flag}" without a reason')
def dismiss_without_reason(context, flag):
    dismiss(context, flag, "")


@when('the signed-in editor dismisses the flag "{flag}" with the reason "{reason}"')
def dismiss(context, flag, reason):
    version = _client(context).tables["Item"]
    item_id = next(row["id"] for row in version.values() if row["lineageId"] == lineage_of(context) and row.get("versionState") == "current")
    context.answer = _call(context, "dismiss_finding_action", {"itemId": item_id, "findingId": flag, "reason": reason})


@then('the open flags are "{ids}"')
def open_flags_are(context, ids):
    assert [flag["id"] for flag in _flags(context)["open"]] == _ids(ids)


@then("no flag is dismissed")
def none_dismissed(context):
    assert _flags(context)["dismissed"] == []


@then("the dismissal succeeded with {count:d} flags still open")
def dismissal_succeeded(context, count):
    assert context.answer["ok"] and context.answer["openFlags"] == count, context.answer


@then('the dismissed flag "{flag}" shows the reason "{reason}" by "{name}"')
def dismissed_shows(context, flag, reason, name):
    shown = next(item for item in _flags(context)["dismissed"] if item["id"] == flag)
    assert (shown["reason"], shown["by"], shown["actorKind"]) == (reason, name, "person"), shown


@then('the dismissal was refused saying "{text}"')
def dismissal_refused(context, text):
    assert context.answer["ok"] is False and text in context.answer["errors"][0]["message"], context.answer


@then('the answer is refused with the code "{code}"')
def refused_with_code(context, code):
    assert context.answer["ok"] is False and context.answer["errors"][0]["code"] == code, context.answer
