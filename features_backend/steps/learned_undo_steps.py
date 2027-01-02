"""features_backend/guidelines/learned-undo.feature: the list of what the drafter learned, with the health of each, and retiring a rule. The world is the one of ``learned_guidelines_steps``."""
from __future__ import annotations

import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.announcements import learned_overview  # noqa: E402

TENANT = "alpha"
AFTER_ACCEPT = "2999-01-01T00:00:00Z"
BEFORE_ACCEPT = "2000-01-01T00:00:00Z"


class AccountDeliveries:
    def __init__(self):
        self.rows = []
        self.client = type("Client", (), {"iterate_newest_first": lambda _, index, key: iter([])})()
        self.files = type("Files", (), {"get": lambda _, identifier, name: None})()

    def for_account(self, channel, account_id):
        yield from sorted(self.rows, key=lambda row: row["createdAt"], reverse=True)


def draft(context, created_at, version, *, state="sent", changed=False):
    number = len(context.account.rows) + 1
    context.account.rows.append({"id": f"draft-{number}", "createdAt": created_at, "state": state, "attempts": [{"outcome": "sent", "version": 1}] if state == "sent" else [],
                                 "versions": [{"number": 1, "blocks": [{"owner": "human" if changed else "machine"}]}],
                                 "checks": [{"name": "inputs", "guidelineLayers": [{"scope": "publication", "versionNumber": version}], "examples": []}]})


def version_in_force(context):
    return int(context.writing_guidelines.read("writing")["reference"]["versionNumber"])


@given("{total:d} drafts were written under the rule: {unedited:d} sent unedited, {changed:d} sent after a person changed it and {unsent:d} not sent")
def _(context, total, unedited, changed, unsent):
    context.account = getattr(context, "account", None) or AccountDeliveries()
    version = version_in_force(context)
    for _ in range(unedited):
        draft(context, AFTER_ACCEPT, version)
    for _ in range(changed):
        draft(context, AFTER_ACCEPT, version, changed=True)
    for _ in range(unsent):
        draft(context, AFTER_ACCEPT, version, state="ready")
    assert len(context.account.rows) == total


@given("{count:d} draft was written before the rule was accepted")
def _(context, count):
    context.account = getattr(context, "account", None) or AccountDeliveries()
    for _ in range(count):
        draft(context, BEFORE_ACCEPT, 1)


@when("{count:d} draft was written after the rule was retired")
def _(context, count):
    context.account = getattr(context, "account", None) or AccountDeliveries()
    for _ in range(count):
        draft(context, AFTER_ACCEPT, version_in_force(context))


@when("the learned rules are listed")
def _(context):
    context.listed = learned_overview.overview(context.account, context.learned_store.read(TENANT).rules, channel="x", kind="story_published", account_id="mom", reason_of=lambda row: None)


@then("the rule's history names the guideline versions {accepted:d} and {retired:d}")
def _(context, accepted, retired):
    [rule] = context.learned_store.read(TENANT).rules.values()
    assert [entry.get("guidelineVersion") for entry in rule["history"] if entry["state"] in ("accepted", "retired")] == [accepted, retired], rule["history"]


@then("the rule's health is {drafts:d} drafts, {unedited:d} sent unedited, {changed:d} changed by a person and {unsent:d} not sent")
def _(context, drafts, unedited, changed, unsent):
    [rule] = context.listed["rules"]
    assert rule["health"] == {"drafts": drafts, "sentUnedited": unedited, "changedByAPerson": changed, "notSent": unsent}, rule
