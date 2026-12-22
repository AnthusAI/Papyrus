"""The issue Story's operations through the announcements doors (features_backend/announcements/issue-story-operations.feature). A person is an editor or admin signed in to the console; an
MCP-only agent is the same door declared as an agent (``actorKind``), which is how the MCP tools arrive. The background is list_working_document_steps.py. No network, no AWS."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT, Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from list_working_document_steps import KEY, LOCK, _delivery  # noqa: E402
from papyrus_content.announcements import edit_handlers, issue_story, list_handlers, review_handlers  # noqa: E402
from papyrus_content.announcements import issue_ops  # noqa: E402
from papyrus_content.announcements.fakes import memory_story_persist  # noqa: E402
from papyrus_content.image_service import handle  # noqa: E402
from papyrus_content.images import operations  # noqa: E402

EDITOR = {"claims": {"name": "ellie"}, "groups": ["editor"], "username": "ellie"}
ADMIN = {"claims": {"name": "ryan"}, "groups": ["admin"], "username": "ryan"}
MCP_AGENT = {"claims": {"name": "ellie"}, "groups": ["editor"], "username": "ellie"}


def _issue(context):
    """What the operations name: the issue Story, or the Delivery of a list that keeps its issue there."""
    return issue_story.issue_lineage(KEY) if context.wd_kind == "story" else _delivery(context)["id"]


def _call(context, field, op, payload, identity=EDITOR, agent=False):
    for module in (edit_handlers, list_handlers, review_handlers, issue_ops):
        module._publication = lambda client: "publication"   # the publication's key is read from the site's own record, which these specs do not build
    arguments = {"op": op, "input": json.dumps(payload), **({"requestId": "request-1"} if field == "announcementsWrite" else {}), **({"actorKind": "agent"} if agent else {})}
    context.envelope = handle({"fieldName": field, "identity": identity, "arguments": arguments}, client_factory=lambda: context.backend, files_factory=lambda client: None,
                              delivery_files_factory=lambda client: context.deliveries.files, issue_persist=memory_story_persist(context.backend))
    if context.envelope.get("ok"):
        context.issue = context.envelope["result"]


def _head(context):
    return int(context.deliveries.documents.row(_issue(context))["version"])


def _show(context, **kwargs):
    _call(context, "announcementsRead", "announcements_issue_show", {"issue": _issue(context)}, **kwargs)
    assert context.envelope["ok"], context.envelope


def _write(context, op, payload, identity=EDITOR, agent=False, version=None):
    _show(context)
    _call(context, "announcementsWrite", op, {"issue": _issue(context), "replaces": version if version is not None else context.issue["version"], **payload}, identity, agent)


@when("an editor reads the issue through the read door")
def read(context):
    _show(context)


@given('an editor removes "{story}" from the issue saying "{reason}"')
@when('an editor removes "{story}" from the issue saying "{reason}"')
def remove(context, story, reason):
    _write(context, "announcements_issue_remove", {"story": story, "reason": reason})


@when('an editor removes "{story}" naming the version the issue had before, saying "{reason}"')
def remove_stale(context, story, reason):
    _write(context, "announcements_issue_remove", {"story": story, "reason": reason}, version=context.issue["version"] - 1)


@when('an editor restores "{story}" to the issue')
def restore(context, story):
    _write(context, "announcements_issue_restore", {"story": story})


@given('an editor rewrites "{story}" in the issue as "{words}"')
@when('an editor rewrites "{story}" in the issue as "{words}"')
def rewrite(context, story, words):
    _write(context, "announcements_issue_rewrite", {"story": story, "blurb": f"[{words}](https://machines.example/{story})"})


@when('an MCP agent removes "{story}" from the issue saying "{reason}"')
def agent_remove(context, story, reason):
    _write(context, "announcements_issue_remove", {"story": story, "reason": reason}, MCP_AGENT, True)


@when('an MCP agent restores "{story}" to the issue')
def agent_restore(context, story):
    _write(context, "announcements_issue_restore", {"story": story}, MCP_AGENT, True)


@when('an MCP agent rewrites "{story}" in the issue as "{words}"')
def agent_rewrite(context, story, words):
    _write(context, "announcements_issue_rewrite", {"story": story, "blurb": f"[{words}](https://machines.example/{story})"}, MCP_AGENT, True)


@when("an MCP agent approves the issue")
def agent_approve(context):
    _call(context, "announcementsWrite", "announcements_issue_approve", {"issue": _issue(context)}, MCP_AGENT, True)


@when("an admin approves the issue")
def admin_approves(context):
    _call(context, "announcementsWrite", "announcements_issue_approve", {"issue": _issue(context)}, ADMIN)
    assert context.envelope["ok"], context.envelope
    _show(context)


def _entries(context):
    return {entry["story"]: entry for entry in context.issue["entries"]}


@then('the issue shows the entries {names}')
def shows(context, names):
    wanted = [name.strip().strip('"') for name in names.replace(" and ", ",").split(",") if name.strip()]
    _show(context)
    assert sorted(_entries(context)) == sorted(wanted), context.issue["entries"]


@then('the issue holds both entries, each written by the inserter')
def shows_both(context):
    assert sorted(_entries(context)) == ["slow-water", "tide-tables"] and all(entry["owner"] == "machine" and not entry["pinned"] for entry in context.issue["entries"]), context.issue


@then("the issue is a draft and its inserter is running")
def draft_running(context):
    _show(context)
    assert context.issue["status"] == "draft" and context.issue["inserter"] == "running", context.issue


@then("the issue is approved and its inserter is paused")
def approved_paused(context):
    assert context.issue["status"] == "approved" and context.issue["inserter"] == "paused" and context.issue["approvedBy"], context.issue


@then("the issue says it was edited after approval")
def edited_after(context):
    assert "Edited after approval" in (context.issue.get("note") or ""), context.issue


@then('the issue lists "{story}" as left out because "{reason}", removed by "{who}"')
def left_out(context, story, reason, who):
    _show(context)
    item = next(item for item in context.issue["leftOut"] if item["story"] == story)
    assert (item["kind"], item["reason"], item["by"]) == ("excluded", reason, who), item


@then('the entry "{story}" is a person\'s and pinned')
def human_pinned(context, story):
    _show(context)
    entry = _entries(context)[story]
    assert (entry["owner"], entry["pinned"]) == ("human", True), entry


@then('the entry "{story}" reads "{words}"')
def reads(context, story, words):
    _show(context)
    assert words in _entries(context)[story]["blurb"], _entries(context)[story]


@then('the door refused with "{code}" saying "{text}"')
def refused(context, code, text):
    assert context.envelope["ok"] is False and context.envelope["error"]["code"] == code and text in context.envelope["error"]["message"], context.envelope


@then('the operation table has "{name}" for agents from the observe rung')
def table_reads(context, name):
    item = operations.BY_NAME[name]
    assert item.agent_rung == "observe" and item.effect == "read" and item.group == "announcements" and item.cli, item


@then('the operation table has "{a}", "{b}" and "{c}" for agents from the draft rung')
def table_agents(context, a, b, c):
    for name in (a, b, c):
        item = operations.BY_NAME[name]
        assert item.agent_rung == "draft" and item.group == "announcements" and item.cli, item


@then('the operation table has "{name}" for a person only')
def table_person(context, name):
    assert not operations.BY_NAME[name].agent_allowed


@given("the newsroom knows those Stories by their titles")
def titles(context):
    for story in context.wd_qualified:
        context.backend.add_story(story.lineage, stars=4, title=story.title.capitalize())


@then('the left out Story "{story}" is titled "{title}", of the kind "{kind}", because "{reason}"')
def left_out_titled(context, story, title, kind, reason):
    _show(context)
    item = next(item for item in context.issue["leftOut"] if item["story"] == story)
    assert (item["title"], item["kind"], item["reason"]) == (title, kind, reason), item


@given("the issue is locked for its send")
def locked(context):
    row = _delivery(context)
    context.deliveries._change(context.deliveries.approve(row, version=int(row["version"]), by="ryan", now=LOCK), {"lockedAt": LOCK, "lockedVersion": 1}, by="deliver", note="locked", now=LOCK)


@given("a Delivery that never held a Story in a slot")
def not_an_issue(context):
    from papyrus_content.announcements.deliveries import Plan

    made = context.announcements.announce(dedupe_key="story-published:slow-water", kind="story_published", stories=[], stories_optional=True, created_by="announce", trigger="change",
                                          release_at="2026-11-17T09:00:00Z", now="2026-11-17T09:00:00Z",
                                          plans=[Plan(channel="email", account_id="site-one", approval="hard", approval_policy="spec", text="Slow water rises.", audience=("stories",), drafted_by="announce")])
    context.plain_delivery = made.deliveries[0]["id"]


@when("an editor reads that Delivery as an issue")
def reads_plain(context):
    _call(context, "announcementsRead", "announcements_issue_show", {"issue": context.plain_delivery})
