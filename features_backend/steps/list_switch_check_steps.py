"""Switching a weekly list to an issue Story (features_backend/announcements/list-switch-check.feature). The background is list_working_document_steps.py."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from list_working_document_steps import NOW, _delivery  # noqa: E402
from papyrus_content.announcements import records  # noqa: E402
from papyrus_content.images import operations  # noqa: E402
from papyrus_content.list_cadence.settings import validate_document  # noqa: E402
from papyrus_content.list_cadence.store import ListState  # noqa: E402
from papyrus_content.list_cadence.switch_check import switch_check  # noqa: E402


@given('the editor "{who}" removes "{story}" saying "{reason}"')
def removed_in_background(context, who, story, reason):
    """The editor's removal as a Given (list_working_document_steps.py has it as a When)."""
    from papyrus_content.announcements.assembly import Assembly

    row = _delivery(context)
    Assembly(context.deliveries).drop(row["id"], story, replaces=int(row["version"]), by=who, reason=reason, now=NOW)


@given("the period's issue has been sent")
def went(context):
    context.deliveries._change(_delivery(context), {"state": records.SENT, "attempts": json.dumps([{"number": 1, "at": NOW, "outcome": "sent", "closedAt": NOW}])}, by="worker", note="sent", now=NOW)


@when('the switch to an issue Story of type "{issue_type}" is checked')
def check(context, issue_type):
    for name in ("tide-tables", "slow-water"):
        if f"{name}-v1" not in context.backend.items:
            context.backend.add_story(name, stars=4)
    context.backend.tenant_id = "site-one"
    context.writes_before = len(context.backend.writes)
    context.switch = switch_check(context.backend, ListState(1, context.wd_lists), "weekly", issue_type, NOW, context.deliveries)


@when('the list is switched to an issue Story of type "{issue_type}"')
def switched(context, issue_type):
    entry = {**context.wd_lists["lists"]["weekly"], "workingDocument": "story", "issueType": issue_type}
    context.wd_lists = validate_document({"schemaVersion": 1, "lists": {"weekly": entry}})
    context.wd_kind = "story"


@then("the check says nothing stops the switch")
def ok(context):
    assert context.switch["ok"] and not context.switch["blockers"], context.switch


@then("the check says the Story would adopt {entries:d} entry, {pinned:d} block a person pinned and {removed:d} removal by a person")
def adopts(context, entries, pinned, removed):
    adopts = context.switch["adopts"]
    assert (adopts["entries"], adopts["pinnedBlocks"], adopts["removedByPeople"]) == (entries, pinned, removed), adopts


@then("the check wrote nothing")
def wrote_nothing(context):
    assert len(context.backend.writes) == context.writes_before


@then('the check says the switch is blocked because "{code}"')
def blocked(context, code):
    assert not context.switch["ok"] and code in [item["code"] for item in context.switch["blockers"]], context.switch


@then('the operation table has "{name}" as a read from the observe rung')
def table_read(context, name):
    item = operations.BY_NAME[name]
    assert item.effect == "read" and item.agent_rung == "observe" and item.group == "announcements", item
