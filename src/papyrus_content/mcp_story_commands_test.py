"""The stories commands as handlers on the staff adapter: each one asks the site's own operation and nothing here writes a row."""
from __future__ import annotations

import json

import pytest

from features_backend.fixtures.tool_session import call_tool
from .command_runner import InvalidArgument, NotFound, Principal, StaffReads, StaleRevision, ToolForbidden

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
    ("story_retire", "retire", {"lineageId": "s", "expectedCurrentVersionId": "v", "expectedRevision": "r"}, None),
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


class TranslationStaff(Staff):
    """The staff adapter over a Spanish translation of ``story-1``: its newest version names the original it translates."""

    def __init__(self, site, **row):
        super().__init__(site)
        self.row = {**CURRENT, "id": "story-1--es-419-v2", "lineageId": "story-1--es-419", "versionNumber": 2, "stage": "copywriting", "language": "es-419", "languageGroupId": "story-1", **row}

    def _story_versions(self, lineage_id):
        return [dict(self.row)]


def _translation_site(monkeypatch, **row):
    from . import story_checklist
    from .newsroom_process import DEFAULT_PROCEDURE

    monkeypatch.setattr(story_checklist, "procedure_of", lambda client: DEFAULT_PROCEDURE)
    sent_steps = []

    def record(variables):
        sent_steps.append(json.loads(variables["input"]))
        return json.dumps({"ok": True, "step": {"stepKey": sent_steps[-1]["stepKey"], "state": sent_steps[-1]["state"]}})

    site = Site(setStoryStep=record)
    return TranslationStaff(site, **row), site, sent_steps


@pytest.mark.parametrize("step, state, extra", [("translate", "done", {"note": "Checked against the English, no correction needed"}),
                                                ("faithfulness", "done", {"note": "Numbers, names and quotes match"}),
                                                ("copy_edit", "skipped", {"reason": "Read in Spanish, nothing to edit"}),
                                                ("translate", "not_applicable", {"reason": "Independently written, not translated"}),
                                                ("human_review", "done", {"note": "Read against the English"})])
def test_complete_step_on_a_translation_accepts_the_language_checklist_steps(monkeypatch, step, state, extra):
    adapter, site, sent_steps = _translation_site(monkeypatch)
    answer = adapter.story_complete_step(EDITOR, lineageId="story-1--es-419", step=step, state=state, **extra)
    assert answer["step"] == {"stepKey": step, "state": state}
    assert sent_steps[0]["lineageId"] == "story-1--es-419" and sent_steps[0]["stepKey"] == step and sent_steps[0]["state"] == state


def test_complete_step_on_a_translation_refuses_an_original_only_step_and_lists_the_language_steps(monkeypatch):
    adapter, site, sent_steps = _translation_site(monkeypatch)
    with pytest.raises(InvalidArgument) as refused:
        adapter.story_complete_step(EDITOR, lineageId="story-1--es-419", step="research", note="x")
    assert "Unknown step 'research'" in refused.value.message
    assert "translate, faithfulness, copy_edit, human_review, publish" in refused.value.message and not sent_steps


def test_complete_step_on_an_authored_edition_keeps_the_sites_own_steps(monkeypatch):
    adapter, site, sent_steps = _translation_site(monkeypatch, metadata=json.dumps({"authoredEdition": {"kind": "independent"}}))
    with pytest.raises(InvalidArgument, match="Unknown step 'translate'"):
        adapter.story_complete_step(EDITOR, lineageId="story-1--es-419", step="translate", note="x")
    assert not sent_steps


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


def test_a_long_complete_step_refusal_is_shown_whole_and_only_text_past_the_safety_bound_is_cut():
    from .mcp_story_commands import REMOTE_MESSAGE_LIMIT

    long_text = "This step needs a person's own words, quoted from them. " * 30   # about 1,700 characters, past the old 500
    refused = Site(setStoryStep=lambda variables: json.dumps({"ok": False, "errors": [{"code": "delegation-required", "message": long_text}]}))
    with pytest.raises(InvalidArgument) as shown:
        staff(refused).story_complete_step(EDITOR, lineageId="story-1", step="review_people", note="x")
    assert shown.value.message == long_text and len(long_text) > 500
    enormous = Site(setStoryStep=lambda variables: json.dumps({"ok": False, "errors": [{"code": "x", "message": "y" * (REMOTE_MESSAGE_LIMIT + 50)}]}))
    with pytest.raises(InvalidArgument) as cut:
        staff(enormous).story_complete_step(EDITOR, lineageId="story-1", step="review_people", note="x")
    assert len(cut.value.message) == REMOTE_MESSAGE_LIMIT and cut.value.message.endswith("…")


def test_schedule_publish_sends_the_quoted_version_as_a_check_only():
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
    answer = staff(site).story_set_rating(EDITOR, lineageId="story-1", stars=4, expectedCurrentVersionId="story-1-v1", expectedRevision=_revision(), dryRun=True)
    assert answer == {"lineageId": "story-1", "previous": 2, "stars": 4, "applied": False} and not site.requests


def _revision():
    from .command_runner import _revision

    return _revision(CURRENT)


def test_set_rating_sends_the_agent_label():
    site = Site(agentSetItemStars=lambda variables: {"ok": True, "itemId": "story-1-v1", "lineageId": "story-1", "stars": 4})
    answer = staff(site).story_set_rating(CLI, lineageId="story-1", stars=4, expectedCurrentVersionId="story-1-v1", expectedRevision=_revision(), agentLabel="Claude")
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


def test_save_revision_from_files_is_a_signed_in_command_the_hosted_tools_do_not_offer_and_refuses_a_stale_version(monkeypatch):
    from . import story_reporting
    from .command_registry import BY_PATH, EDITORIAL
    from .hosted_commands import hosted_commands

    verb = BY_PATH[("stories", "save-revision-from-files")]
    assert verb.lane == EDITORIAL and "AWS" not in verb.help and "--auth iam" not in verb.help
    assert "stories save-revision-from-files" not in hosted_commands({}, tenant=None, single_publication=False)   # it reads a folder on the caller's machine
    site = Site()
    monkeypatch.setattr(story_reporting, "current_story_version", lambda client, lineage: dict(CURRENT, id="story-1-v2"))
    with pytest.raises(StaleRevision):
        Staff(site).story_save_revision_from_files(CLI, lineageId="story-1", expectedCurrentVersionId="story-1-v1", body="x", reason="r", images="pictures")
    assert site.requests == []   # refused before any upload slot or save was asked for


def call_tool_unified(staff_instance, command, body=None):
    staff_instance.site_names = frozenset({"x"})
    return call_tool(EDITOR, "papyrus_write", {"command": command, **({"body": body} if body else {})}, staff=staff_instance)


def test_the_new_commands_refuse_to_run_as_named_tools():
    with pytest.raises(ToolForbidden, match="papyrus and papyrus_write"):
        call_tool(EDITOR, "stories_delete", {"lineageId": "s", "expectedCurrentVersionId": "v", "expectedRevision": "r", "reason": "x"}, staff=staff(Site()))


@pytest.fixture(autouse=True)
def default_procedure(monkeypatch):
    """A fake site saved no procedure of its own, so the default list applies (the procedure read is exercised in the behave specs)."""
    from . import newsroom_process

    monkeypatch.setattr(newsroom_process, "procedure_of", lambda client: newsroom_process.DEFAULT_PROCEDURE)


# --- create --with-assignment, the type check and the next step after a save ----------------------------------------------------------------------

CREATED = {"ok": True, "lineageId": "story-9", "versionId": "story-9-v1", "revision": REVISION}


def test_create_with_assignment_opens_a_reporting_assignment_for_the_new_story(monkeypatch):
    from . import assignments_workflow

    seen = []

    def made(client, options):
        seen.append(options)
        return {"assignmentId": "assignment-1", "assignmentTypeKey": "reporting.candidate", "queueKey": "reporting:news:exploratory", "status": "open"}

    monkeypatch.setattr(assignments_workflow, "create_reporting_assignment", made)
    site = Site(CREATED)
    answer = staff(site).story_create(CLI, title="Council vote", section="news", type="post", withAssignment=True)
    assert answer["assignment"] == {"created": True, "id": "assignment-1", "assignmentTypeKey": "reporting.candidate", "queueKey": "reporting:news:exploratory", "status": "open"}
    assert seen[0]["content-item"] == "story-9" and seen[0]["type"] == "reporting.candidate" and seen[0]["title"] == "Council vote" and seen[0]["section"] == "news"
    assert sent(site)["arguments"] == {"title": "Council vote", "section": "news", "type": "post"}   # the flag never reaches the site's create operation


def test_a_failed_assignment_keeps_the_story_and_says_so_with_the_command_to_retry(monkeypatch):
    from . import assignments_workflow

    def refuse(client, options):
        raise ValueError("Unknown NewsroomSection for --section news.")

    monkeypatch.setattr(assignments_workflow, "create_reporting_assignment", refuse)
    answer = staff(Site(CREATED)).story_create(CLI, title="Council vote", section="news", withAssignment=True)
    assert answer["lineageId"] == "story-9" and answer["assignment"]["created"] is False
    assert "Unknown NewsroomSection" in answer["assignment"]["error"] and answer["assignment"]["retry"].startswith("papyrus assignments create story-9 --kind reporting")


def test_no_assignment_is_opened_unless_asked(monkeypatch):
    from . import assignments_workflow

    monkeypatch.setattr(assignments_workflow, "create_reporting_assignment", lambda *_: pytest.fail("an assignment was opened"))
    assert "assignment" not in staff(Site(CREATED)).story_create(CLI, title="Council vote")


def site_with_types(tmp_path, monkeypatch, *names):
    import json as _json

    (tmp_path / "projection.json").write_text(_json.dumps({"storyTypes": {"default": names[0], "types": list(names)}}))
    monkeypatch.setenv("PAPYRUS_SITE_STATIC_DIR", str(tmp_path))


def test_create_and_update_check_the_type_against_the_types_the_site_offers(tmp_path, monkeypatch):
    site_with_types(tmp_path, monkeypatch, "article", "post")
    site = Site(CREATED)
    with pytest.raises(InvalidArgument, match=r"'essay' is not one of this site's Story types \(article, post\)"):
        staff(site).story_create(CLI, title="T", type="essay")
    with pytest.raises(InvalidArgument, match="not one of this site's Story types"):
        staff(site).story_update(CLI, lineageId="s", expectedCurrentVersionId="v", expectedRevision="r", type="essay")
    assert not [request for request in site.requests if "storyCommand(" in request[0]], "nothing is sent for a type the site does not offer"
    staff(site).story_create(CLI, title="T", type="post")
    assert sent(site)["arguments"]["type"] == "post"


def test_a_type_is_accepted_by_shape_when_the_sites_list_cannot_be_read(tmp_path, monkeypatch):
    monkeypatch.delenv("PAPYRUS_SITE_STATIC_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    site = Site(CREATED)
    staff(site).story_create(CLI, title="T", type="essay")
    assert sent(site)["arguments"]["type"] == "essay"
    with pytest.raises(InvalidArgument, match="lowercase name"):
        staff(site).story_create(CLI, title="T", type="Not A Type")


def test_save_revision_from_files_checks_the_checklist_and_names_the_next_step(monkeypatch):
    from procedures.newsroom.tests.schedule_support import LINEAGE, new_story
    from procedures.newsroom.tests.fake_client import FakeAuthoringClient
    from features_backend.steps.stories_bridge import SiteOverFake, save_revision_from_files
    from unittest import mock

    from . import story_checklist

    monkeypatch.setenv("PAPYRUS_PROVENANCE", '{"actorKind": "person"}')
    client = FakeAuthoringClient()
    new_story(client)
    synced = []
    original = story_checklist.sync_quietly
    with mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", return_value={"notChecked": "test"}), \
            mock.patch("papyrus_content.story_triggers.deliver_from_environment"), \
            mock.patch.object(story_checklist, "sync_quietly", lambda *args, **kwargs: (synced.append(args[1]), original(*args, **kwargs))[1]):
        ran = save_revision_from_files(SiteOverFake(client), LINEAGE, "Version two.\n", "r", extra="--json")
    assert ran.status == 0, ran.text
    answer = json.loads(ran.out)["result"]
    assert synced and set(synced) == {LINEAGE}
    steps = answer["nextSteps"]
    assert steps["stage"] and steps["versionId"] and "suggest" not in steps   # the commands to run are hints built from these facts
    from .grammar.stories import _save_from_files_lines

    lines = _save_from_files_lines(answer, {})
    assert any(line.startswith("next\t") for line in lines) and not any(line.startswith("suggest\t") for line in lines)


def test_assign_research_opens_the_assignment_and_moves_an_idea_to_reporting_as_the_signed_in_session(monkeypatch):
    from . import story_commands

    class IdeaStaff(Staff):
        def _story_versions(self, lineage_id):
            return [{**CURRENT, "stage": "idea"}]

    site = Site(answer={"ok": True, "changed": True})
    seen = []
    monkeypatch.setattr(story_commands, "assign_research", lambda client, lineage, direction, **kwargs: seen.append((lineage, direction, kwargs)) or
                        {"assignmentId": "assignment-1", "assignmentTypeKey": "research.multi", "queueKey": "q", "status": "open", "story": {"stage": "idea"}})
    answer = IdeaStaff(site).story_assign_research(EDITOR, lineageId="story-1", direction="Find the rulings", type="research.multi")
    assert answer["assignmentId"] == "assignment-1" and answer["movedToReporting"] is True
    assert seen == [("story-1", "Find the rulings", {"actor": "agent:someone", "title": None, "kind": "research.multi"})]
    moved = json.loads(site.requests[-1][1]["input"])
    assert moved["operation"] == "move_stage" and moved["arguments"]["stage"] == "reporting"


def test_assign_research_leaves_a_story_past_the_idea_stage_where_it_is(monkeypatch):
    from . import story_commands

    site = Site()
    monkeypatch.setattr(story_commands, "assign_research", lambda client, lineage, direction, **kwargs:
                        {"assignmentId": "assignment-1", "assignmentTypeKey": "research.multi", "queueKey": "q", "status": "open", "story": {"stage": "reporting"}})
    synced = []
    from . import story_checklist

    monkeypatch.setattr(story_checklist, "sync_quietly", lambda client, lineage, **kwargs: synced.append(lineage))
    answer = staff(site).story_assign_research(EDITOR, lineageId="story-1", direction="Find the rulings")
    assert answer["movedToReporting"] is False and not site.requests
    assert synced == ["story-1"]   # the Assignment is the evidence that closes the direction step: the checklist catches up with the command, as after the command line's


def test_check_lenses_is_a_read_on_the_hosted_tools_with_no_network_fetch(monkeypatch, tmp_path):
    from . import lens_evidence, site_settings, story_reporting

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PAPYRUS_SITE_STATIC_DIR", raising=False)
    monkeypatch.setattr(site_settings, "BUNDLE_ROOT", tmp_path / "no-bundle")
    seen = {}
    monkeypatch.setattr(story_reporting, "current_story_version", lambda client, lineage: {**CURRENT, "lineageId": lineage})
    monkeypatch.setattr(lens_evidence, "run_checks", lambda story, site, *, lens=None, fetch_image=None, story_lookup=None: seen.update(lens=lens, fetch=fetch_image, site=site, lookup=story_lookup) or [])
    answer = staff(Site()).story_check_lenses(EDITOR, lineageId="story-1", lens="people", noNetwork=True)
    assert answer["lineageId"] == "story-1" and answer["findings"] == [] and answer["siteSettingsRead"] is False
    assert seen["lens"] == "people" and seen["fetch"] is None   # --no-network skips the share-picture fetch
    assert seen["lookup"] is not None   # the links to the site's own Stories (P19) are answered from the site's records


def test_check_lenses_reads_the_settings_the_deploy_bundled_into_the_hosted_function(monkeypatch, tmp_path):
    from . import site_settings, story_reporting

    bundled = tmp_path / "bundle" / "site_static"
    bundled.mkdir(parents=True)
    (bundled / "projection.json").write_text(json.dumps({"site": {"name": "Example", "productionUrl": "https://example.test"}, "urls": {"storyAddress": "id", "basePath": "/articles"}}))
    monkeypatch.chdir(tmp_path)   # no checkout and no PAPYRUS_SITE_STATIC_DIR: the hosted function has neither
    monkeypatch.delenv("PAPYRUS_SITE_STATIC_DIR", raising=False)
    monkeypatch.setattr(site_settings, "BUNDLE_ROOT", tmp_path / "bundle")
    body = "Read [the gap](/articles/the-comprehension-gap/)."

    class NoStories:   # the site's records: no Story has this slug
        def __init__(self, client): pass
        def by_slug(self, slug): return []
        def by_public_id(self, public_id): return None

    monkeypatch.setattr("papyrus_content.story_link_check.ClientLookup", NoStories)
    monkeypatch.setattr(story_reporting, "current_story_version", lambda client, lineage: {**CURRENT, "lineageId": lineage, "bodyMarkus": body})
    answer = staff(Site()).story_check_lenses(EDITOR, lineageId="story-1", noNetwork=True)
    p19 = next(row for row in answer["findings"] if row["check"] == "P19")
    assert answer["siteSettingsRead"] is True
    assert p19["state"] != "not_assessable" and "cannot read this site's settings" not in p19["message"]
    assert p19["severity"] != "error" and "P19" not in answer["problems"]   # a warning only: it blocks nothing
    assert not [row for row in answer["findings"] if row["state"] == "not_assessable" and "cannot read this site's settings" in row["message"]]


def test_import_translation_attaches_the_copy_as_the_signed_in_session_and_never_publishes(monkeypatch):
    from .localize import import_copy

    seen = {}

    def imported(client, **kwargs):
        seen.update(kwargs)
        return import_copy.Imported(lineage="story-1--es-419", language="es-419", run_key="r", pairs=[{"block": 1}], record={"id": "story-1--es-419-v1"})

    monkeypatch.setattr(import_copy, "import_translation", imported)
    answer = staff(Site()).story_import_translation(EDITOR, lineageId="story-1", language="es-419", body="Texto.", writtenBy="Pat", reason="Translation")
    assert answer["versionId"] == "story-1--es-419-v1" and answer["published"] is False and answer["blockCount"] == 1 and "blocks" not in answer
    full = staff(Site()).story_import_translation(EDITOR, lineageId="story-1", language="es-419", body="Texto.", writtenBy="Pat", reason="Translation", includeText=True)
    assert full["blocks"] == [{"block": 1}]
    assert seen["applied_by"] == "agent:someone" and seen["apply"] is True and seen["story"] == "story-1" and seen["drafting_by_ai"] is False

    def refused(client, **kwargs):
        raise ValueError("The copy does not line up with the English.")

    monkeypatch.setattr(import_copy, "import_translation", refused)
    with pytest.raises(InvalidArgument, match="line up"):
        staff(Site()).story_import_translation(EDITOR, lineageId="story-1", language="es-419", body="x", writtenBy="Pat", reason="r")


def _scheduled_answer():
    job = {"jobId": "job-1", "state": "queued"}
    return json.dumps({"ok": True, "operation": "site_rerender_pages", "scheduled": True, "jobKey": "rerender#story#story-1#purge#", "job": job})


def test_refresh_page_starts_the_job_and_answers_at_once_without_asking_how_it_ended():
    site = Site(refreshSitePages=_scheduled_answer())
    answer = staff(site).story_refresh_page(EDITOR, lineageId="story-1", confirm=True)
    payloads = [json.loads(variables["input"]) for query, variables in site.requests if "refreshSitePages(" in query]
    assert len(payloads) == 1 and payloads[0]["async"] is True and "jobStatus" not in payloads[0]   # the connector's function is stopped after 25 s: it never waits for the job
    assert answer["jobKey"] == "rerender#story#story-1#purge#"
    assert answer["check"] == "papyrus stories page status story-1 --job-key 'rerender#story#story-1#purge#'"


def test_page_status_says_how_the_job_ended_with_the_failure_reason():
    ended = {"ok": True, "operation": "site_rerender_pages", "jobKey": "k#", "job": {"state": "failed", "jobId": "job-1", "error": "Projection lease is held",
                                                                                      "rendered": {"ok": False, "count": 0, "errors": ["Projection lease is held"]}}}
    site = Site(refreshSitePages=json.dumps(ended))
    answer = staff(site).story_page_status(EDITOR, lineageId="story-1", jobKey="k#")
    payload = json.loads(site.requests[-1][1]["input"])
    assert payload["jobStatus"] is True and payload["jobKey"] == "k#"
    assert answer["state"] == "failed" and "lease" in answer["reason"]


@pytest.mark.parametrize("job,state", [({"state": "done", "rendered": {"ok": True, "count": 1, "errors": []}}, "done"), ({"state": "running"}, "running"), ({"state": "unknown", "reason": "no records"}, "unknown")])
def test_page_status_reports_done_running_and_unknown(job, state):
    site = Site(refreshSitePages=json.dumps({"ok": True, "operation": "site_rerender_pages", "jobKey": "k#", "job": job}))
    assert staff(site).story_page_status(EDITOR, lineageId="story-1")["state"] == state
