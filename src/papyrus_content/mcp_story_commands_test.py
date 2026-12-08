"""The stories commands as handlers on the staff adapter: each one asks the site's own operation and nothing here writes a row."""
from __future__ import annotations

import json

import pytest

from .mcp_tools import InvalidArgument, NotFound, Principal, StaffReads, StaleRevision, ToolForbidden, call_tool

EDITOR = Principal("staff", "someone", is_agent=True)
CLI = Principal("staff", "cli")
REVISION = '["2026-12-07T10:00:00Z",null]'
CURRENT = {"id": "story-1-v1", "lineageId": "story-1", "versionNumber": 1, "versionState": "current", "stage": "reporting", "type": "article", "title": "T", "bodyMarkus": "Text.",
           "metadata": "{}", "updatedAt": "2026-12-07T10:00:00Z", "starRating": 2}


class Site:
    """The site: it records every GraphQL request and answers ``storyCommand`` with a canned operation answer."""

    tenant_id = None

    def __init__(self, answer=None, **responses):
        self.requests = []
        self.answer = answer or {"ok": True}
        self.responses = responses

    def graphql(self, query, variables=None):
        self.requests.append((query, variables))
        for name, response in self.responses.items():
            if f"{name}(" in query:
                return {name: response(variables) if callable(response) else response}
        if "storyCommand(" in query:
            return {"storyCommand": json.dumps(self.answer)}
        raise AssertionError(f"unexpected request: {query[:60]}")


class Staff(StaffReads):
    def _story_versions(self, lineage_id):
        return [dict(CURRENT)]

    def _story_links(self, lineage_id):
        return {"links": None}

    def _story_checklist(self, lineage_id):
        return []


def staff(site):
    return Staff(site)


def sent(site):
    """The operation and arguments the one ``storyCommand`` request carried."""
    (query, variables), = [request for request in site.requests if "storyCommand(" in request[0]]
    return json.loads(variables["input"])


OPERATION_CALLS = [
    ("story_create", "create", {"title": "T", "section": "news"}, {"title": "T", "section": "news"}),
    ("story_update", "update", {"lineageId": "s", "expectedCurrentVersionId": "v", "expectedRevision": "r", "slug": "x-y"}, {"lineageId": "s", "expectedCurrentVersionId": "v", "expectedRevision": "r", "slug": "x-y"}),
    ("story_move_stage", "move_stage", {"lineageId": "s", "expectedCurrentVersionId": "v", "expectedRevision": "r", "stage": "copywriting"}, None),
    ("story_spike", "spike", {"lineageId": "s", "expectedCurrentVersionId": "v", "expectedRevision": "r", "reason": "why"}, None),
    ("story_retire", "retire", {"lineageId": "s", "expectedCurrentVersionId": "v", "expectedRevision": "r", "redirectTo": "t"}, None),
    ("story_delete", "delete", {"lineageId": "s", "expectedCurrentVersionId": "v", "expectedRevision": "r", "reason": "why"}, None),
    ("story_publish", "publish", {"lineageId": "s", "expectedCurrentVersionId": "v"}, None),
    ("story_unpublish", "unpublish", {"lineageId": "s", "expectedCurrentVersionId": "v", "reason": "why"}, None),
    ("story_localize", "localize", {"lineageId": "s", "language": "es-419"}, None),
    ("story_localizations", "list_localizations", {"lineageId": "s"}, None),
    ("story_link_reference", "link_reference", {"lineageId": "s", "reference": "r1", "role": "cited"}, None),
    ("story_unlink_reference", "unlink_reference", {"lineageId": "s", "reference": "r1"}, None),
    ("story_link_concept", "link_concept", {"lineageId": "s", "concept": "School boards"}, None),
    ("story_unlink_concept", "unlink_concept", {"lineageId": "s", "concept": "School boards"}, None),
    ("story_link_story", "link_story", {"lineageId": "s", "to": "t"}, None),
    ("story_unlink_story", "unlink_story", {"lineageId": "s", "to": "t"}, None),
]


@pytest.mark.parametrize("handler, operation, arguments, expected", OPERATION_CALLS, ids=[call[1] for call in OPERATION_CALLS])
def test_each_op_verb_sends_its_operation_and_arguments(handler, operation, arguments, expected):
    site = Site()
    assert getattr(staff(site), handler)(EDITOR, **arguments) == {"ok": True}
    assert sent(site) == {"operation": operation, "arguments": expected or arguments}


def test_refusal_codes_map_to_stale_not_found_and_invalid():
    for code, error in (("stale_version", StaleRevision), ("not-found", NotFound), ("story-published", InvalidArgument), ("anything-else", InvalidArgument)):
        site = Site({"ok": False, "errors": [{"code": code, "message": f"{code} says no"}]})
        with pytest.raises(error, match="says no"):
            staff(site).story_publish(EDITOR, lineageId="s", expectedCurrentVersionId="v")


def test_complete_step_refuses_an_unknown_step_and_lists_valid_names():
    site = Site()
    with pytest.raises(InvalidArgument) as refused:
        staff(site).story_complete_step(EDITOR, lineageId="story-1", step="nonsense")
    assert "Unknown step 'nonsense'" in refused.value.message and "draft" in refused.value.message and not [r for r in site.requests if "setStoryStep" in r[0]]


def test_complete_step_sends_the_step_to_the_site_and_marks_an_agent():
    site = Site(setStoryStep=lambda variables: json.dumps({"ok": True, "step": {"stepKey": "review_search", "state": "done"}}))
    answer = staff(site).story_complete_step(EDITOR, lineageId="story-1", step="review_search", note="Reads well")
    assert answer["step"]["state"] == "done"
    payload = json.loads(site.requests[-1][1]["input"])
    assert payload == {"lineageId": "story-1", "stepKey": "review_search", "state": "done", "note": "Reads well", "agent": "AI agent"}
    staff(site).story_complete_step(CLI, lineageId="story-1", step="review_search", note="Reads well")
    assert "agent" not in json.loads(site.requests[-1][1]["input"])
    refused = Site(setStoryStep=lambda variables: json.dumps({"ok": False, "errors": [{"code": "delegation-required", "message": "Needs a person's words."}]}))
    with pytest.raises(InvalidArgument, match="Needs a person's words"):
        staff(refused).story_complete_step(EDITOR, lineageId="story-1", step="review_people", note="x")


def test_schedule_publish_pins_the_quoted_version():
    site = Site(scheduleItem=json.dumps({"ok": True, "scheduledPublishAt": "2026-12-09T14:00:00Z"}))
    staff(site).story_schedule_publish(EDITOR, lineageId="story-1", expectedCurrentVersionId="story-1-v1", at="2026-12-09 09:00")
    assert json.loads(site.requests[-1][1]["input"]) == {"operation": "schedule", "arguments": {"storyLineageId": "story-1", "itemId": "story-1-v1", "at": "2026-12-09 09:00"}}
    staff(site).story_cancel_schedule(EDITOR, lineageId="story-1")
    assert json.loads(site.requests[-1][1]["input"])["arguments"] == {"storyLineageId": "story-1", "clear": True}
    refused = Site(scheduleItem=json.dumps({"ok": False, "errors": [{"code": "nonexistent-time", "message": "That time does not exist."}]}))
    with pytest.raises(InvalidArgument, match="nonexistent-time"):
        staff(refused).story_schedule_publish(EDITOR, lineageId="story-1", expectedCurrentVersionId="v", at="x")


def test_refresh_page_runs_the_story_rerender_operation():
    site = Site(refreshSitePages=json.dumps({"ok": True, "operation": "site_rerender_pages", "scheduled": False}))
    staff(site).story_refresh_page(EDITOR, lineageId="story-1", confirm=True)
    payload = json.loads(site.requests[-1][1]["input"])
    assert payload["operation"] == "site_rerender_pages" and payload["scope"] == "story" and payload["storyLineageId"] == "story-1" and payload["confirm"] is True


def test_update_needs_at_least_one_field():
    site = Site()
    with pytest.raises(InvalidArgument, match="at least one"):
        staff(site).story_update(EDITOR, lineageId="s", expectedCurrentVersionId="v", expectedRevision="r")
    assert not site.requests


def test_set_rating_dry_run_writes_nothing():
    site = Site()
    answer = staff(site).story_star(EDITOR, lineageId="story-1", stars=4, expectedCurrentVersionId="story-1-v1", expectedRevision=_revision(), dryRun=True)
    assert answer == {"lineageId": "story-1", "previous": 2, "stars": 4, "applied": False} and not site.requests


def _revision():
    from .mcp_tools import _revision

    return _revision(CURRENT)


def test_set_rating_sends_the_agent_label():
    site = Site(agentSetItemStars=lambda variables: {"ok": True, "itemId": "story-1-v1", "lineageId": "story-1", "stars": 4})
    answer = staff(site).story_star(CLI, lineageId="story-1", stars=4, expectedCurrentVersionId="story-1-v1", expectedRevision=_revision(), agentLabel="Claude")
    variables = site.requests[-1][1]
    assert variables["agentLabel"] == "Claude" and variables["stars"] == 4 and variables["expectedUpdatedAt"] == "2026-12-07T10:00:00Z"
    assert answer["applied"] is True and answer["previous"] == 2


def test_clear_rating_is_conditional():
    site = Site(agentSetItemStars=lambda variables: {"ok": True, "itemId": "story-1-v1", "lineageId": "story-1", "stars": None})
    answer = staff(site).story_clear_rating(CLI, lineageId="story-1", expectedCurrentVersionId="story-1-v1", expectedRevision=_revision())
    query, variables = site.requests[-1]
    assert "clear: true" in query and variables["expectedUpdatedAt"] == "2026-12-07T10:00:00Z" and variables["itemId"] == "story-1-v1" and answer["stars"] == 0
    with pytest.raises(StaleRevision):
        staff(site).story_clear_rating(CLI, lineageId="story-1", expectedCurrentVersionId="story-1-v0", expectedRevision=_revision())
    with pytest.raises(StaleRevision):
        staff(site).story_clear_rating(CLI, lineageId="story-1", expectedCurrentVersionId="story-1-v1", expectedRevision='["other",null]')


def test_save_revision_from_files_is_cli_only_and_refuses_a_stale_version(monkeypatch):
    from .command_grammar import CommandLineError
    from .command_registry import BY_PATH

    verb = BY_PATH[("stories", "save-revision-from-files")]
    assert verb.lane == "operator-write"
    refused = call_tool_unified(staff(Site()), 'stories save-revision-from-files story-1 --version-id v --reason r', body="x")
    assert refused["ok"] is False
    import papyrus_content.story_commands as story_commands

    class Client:
        def list_by_index(self, index, key, **kwargs):
            return [dict(CURRENT, id="story-1-v2")]

        def get_record(self, model, record_id):
            return None

    monkeypatch.setattr(story_commands, "current_story_version", lambda client, lineage: dict(CURRENT, id="story-1-v2"))
    with pytest.raises(StaleRevision):
        Staff(Client()).story_save_revision_from_files(Principal("staff", "operator", is_operator=True), lineageId="story-1", expectedCurrentVersionId="story-1-v1", body="x", reason="r")
    assert CommandLineError


def call_tool_unified(staff_instance, command, body=None):
    staff_instance.unified_tools = True
    staff_instance.site_names = frozenset({"x"})
    return call_tool(EDITOR, "papyrus_write", {"command": command, **({"body": body} if body else {})}, staff=staff_instance)


def test_the_new_commands_refuse_to_run_as_named_tools():
    with pytest.raises(ToolForbidden):
        call_tool(EDITOR, "stories_delete", {"lineageId": "s", "expectedCurrentVersionId": "v", "expectedRevision": "r", "reason": "x"}, staff=staff(Site()))


@pytest.fixture(autouse=True)
def default_procedure(monkeypatch):
    """A fake site saved no procedure of its own, so the default list applies (the procedure read is exercised in the behave specs)."""
    from . import newsroom_process

    monkeypatch.setattr(newsroom_process, "procedure_of", lambda client: newsroom_process.DEFAULT_PROCEDURE)
