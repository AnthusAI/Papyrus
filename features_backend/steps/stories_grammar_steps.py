"""Steps for stories-grammar.feature and story-delete.feature: the grammar over a recording site, and the operations over the fake authoring client."""
import json

from behave import given, then, when

from procedures.newsroom.tests.schedule_support import LINEAGE
from papyrus_content import story_operations
from papyrus_content.command_grammar import tokenize, parse_command, Run, CommandLineError
from features_backend.fixtures.tool_session import call_tool
from features_backend.fixtures.tool_session import call_tool as call_unified_tool
from papyrus_content.command_runner import Principal, _revision
from papyrus_content.mcp_story_commands_test import CURRENT, Site, Staff
from papyrus_content.story_operations_test import AGENT, EDITOR, NEWSROOM, NOW, Serving, World, current_relation, error_code, publish_the_story
from papyrus_content.story_next_commands import hint_facts

AGENT_PRINCIPAL = Principal("staff", "editor", is_agent=True)


def unified(staff, tool, command, body=None):
    staff.site_names = frozenset({"x"})
    return call_unified_tool(AGENT_PRINCIPAL, tool, {"command": command, **({"body": body} if body else {})}, staff=staff)


# --- the grammar over a recording site ------------------------------------------------------------------------------------------------------------
@given("an editor reads a Story on a site that schedules")
def reading_site(context):
    context.site = Site(scheduleItem=json.dumps({"ok": True, "timeZone": "UTC", "schedules": [{"state": "scheduled", "versionNumber": 1, "scheduledPublishAt": "2099-01-01T09:00:00Z"}]}),
                        agentSetItemStars=lambda variables: {"ok": True, "itemId": "story-1-v1", "lineageId": "story-1", "stars": 4})
    context.staff = Staff(context.site)
    from unittest.mock import patch

    from papyrus_content import newsroom_process

    # This site saved no procedure of its own, so the default list applies.
    default = patch.object(newsroom_process, "procedure_of", lambda client: newsroom_process.DEFAULT_PROCEDURE)
    default.start()
    context.add_cleanup(default.stop)


@when('the editor reads "{command}" through papyrus')
def run_on_papyrus(context, command):
    context.answer = unified(context.staff, "papyrus", command)


@then("the answer carries the card, the signals and the schedule")
def card(context):
    result = context.answer["result"]
    assert result["story"]["id"] == "story-1-v1" and result["signals"]["lineageId"] == "story-1" and result["schedule"][0]["state"] == "scheduled", result


@then("an operator also gets the newsroom rows")
def newsroom_rows(context):
    import papyrus_content.story_commands as story_commands

    original = story_commands.operator_story_show
    story_commands.operator_story_show = lambda client, lineage, bucket: {"lineageId": lineage}
    try:
        answer = context.staff.story_get(Principal("staff", "cli", is_operator=True), lineageId="story-1")
    finally:
        story_commands.operator_story_show = original
    assert answer["newsroom"] == {"lineageId": "story-1"}


@when('the editor completes a step called "{step}"')
def complete_step(context, step):
    from papyrus_content.command_runner import ToolError

    try:
        context.answer = unified(context.staff, "papyrus_write", f"stories steps complete story-1 --step {step}")
    except ToolError as error:   # the hosted handler turns this into the invalid_argument envelope
        context.answer = {"ok": False, "error": {"code": error.code, "message": error.message}}


LONG_REFUSAL = "This step needs a person's own words, quoted from them. " * 30


@given("an editor reads a Story on a site whose checklist refuses the review step with a long explanation")
def long_refusal_site(context):
    context.site = Site(setStoryStep=lambda variables: json.dumps({"ok": False, "errors": [{"code": "delegation-required", "message": LONG_REFUSAL}]}))
    context.staff = Staff(context.site)
    context.staff.story_procedure_show = lambda principal, lineageId: {"procedure": {"steps": [{"key": "review_people"}]}}   # the Story's procedure names the step


@then("the refusal is shown whole, not cut short")
def refusal_whole(context):
    assert context.answer["ok"] is False and context.answer["error"]["message"] == LONG_REFUSAL and len(LONG_REFUSAL) > 500, context.answer


@then("it is refused and lists the Story's steps")
def lists_steps(context):
    assert context.answer["ok"] is False and "This Story's steps:" in context.answer["error"]["message"], context.answer


@when("the editor schedules the version and then cancels the schedule")
def schedule_and_cancel(context):
    unified(context.staff, "papyrus_write", "stories schedule story-1 --version-id story-1-v1 --at '2099-01-01 09:00'")
    unified(context.staff, "papyrus_write", "stories clear-schedule story-1")


@then("the site was asked to schedule that version and then to clear it")
def scheduled(context):
    sent = [json.loads(variables["input"]) for query, variables in context.site.requests if "scheduleItem(" in query]
    assert sent[0]["arguments"]["itemId"] == "story-1-v1" and sent[1]["arguments"] == {"storyLineageId": "story-1", "clear": True}, sent


@then("the answer names papyrus_write")
def names_write(context):
    assert context.answer["error"]["code"] == "wrong_tool" and "papyrus_write" in context.answer["error"]["message"], context.answer


@when('the editor rates it {stars:d} stars with the agent label "{label}"')
def rate(context, stars, label):
    revision = _revision(CURRENT)
    context.answer = unified(context.staff, "papyrus_write", f"stories set-rating story-1 --version-id story-1-v1 --revision '{revision}' --stars {stars} --agent {label}")


@then("the site is asked to rate it with that label and the revision the editor read")
def rated(context):
    assert context.answer["ok"] is True, context.answer
    variables = context.site.requests[-1][1]
    assert variables["agentLabel"] == "Claude" and variables["expectedUpdatedAt"] == CURRENT["updatedAt"], variables


# --- the operations over the fake authoring client --------------------------------------------------------------------------------------------
@given("a Story in a site's records")
def world(context):
    context.world = World()
    original = story_operations._serving
    story_operations._serving = lambda client: ({"languages": {}}, Serving())
    context.add_cleanup(lambda: setattr(story_operations, "_serving", original))


@given("the Story has a published page")
def published(context):
    publish_the_story(context.world)


@given("a published Story on a site that translates into Spanish")
def published_spanish(context):
    context.world = World()
    publish_the_story(context.world)
    context.original = story_operations._serving
    story_operations._serving = lambda client: ({"languages": {}}, Serving())
    context.add_cleanup(lambda: setattr(story_operations, "_serving", context.original))


@when("the editor updates its title and dek")
def update(context):
    context.old = context.world.current
    context.answer = context.world.run("update", **context.world.quote(), title="A better title", dek="Sub")


@then("a new version is saved with the merged front matter")
def saved(context):
    assert context.answer["changed"] is True and context.world.current["id"] == context.answer["versionId"]


@then("updating again with the old revision is refused as stale")
def stale(context):
    old = context.old
    refused = context.world.run("update", lineageId=LINEAGE, expectedCurrentVersionId=old["id"], expectedRevision=_revision(old), title="Again")
    assert error_code(refused) == "stale_version"


@when("the editor moves it to the stages published, spiked and retired")
def move(context):
    context.answers = {stage: context.world.run("move_stage", **context.world.quote(), stage=stage) for stage in ("published", "spiked", "retired")}


@then("each is refused and names its own command")
def own_command(context):
    for stage, verb in (("published", "stories publish"), ("spiked", "stories spike"), ("retired", "stories retire")):
        assert error_code(context.answers[stage]) == "use-verb" and verb in context.answers[stage]["errors"][0]["message"]


@when("the editor asks for next-steps")
def next_steps(context):
    steps = [{"key": key, "state": "not_done", "manual": key.startswith("review"), "status": "live"} for key in ("draft", "rated", "publish", "review_people")]
    from papyrus_content.hints import Facts, select

    context.suggested = select(Facts("stories procedure show", result={"procedure": hint_facts("story-1", CURRENT, steps, next_stage="review")}))


@then("every hinted command parses in the grammar")
def parses(context):
    from papyrus_content.hints.checks import SAMPLE_FLAGS
    import shlex

    assert context.suggested
    for entry in context.suggested:
        line = " ".join([entry["command"], *(f"{flag} {shlex.quote(SAMPLE_FLAGS.get(flag, 'sample'))}" for flag in entry["needs"])])
        assert isinstance(parse_command(tokenize(line), body="x" if entry["body"] else None), Run), line


@when('the editor asks for a translation into "{language}"')
def localize(context, language):
    context.answer = context.world.run("localize", lineageId=LINEAGE, language=language)


@then("the request asks for the clean translation to be published")
def request_publishes(context):
    assert context.world.client.tables["LocalizationRequest"][f"{LINEAGE}#es-419"]["publish"] is True


@then("the request for the published text is written")
def request_written(context):
    row = context.world.client.tables["LocalizationRequest"][f"{LINEAGE}#es-419"]
    assert row["state"] == "wanted" and row["sourceVersionId"] == LINEAGE and context.answer["ok"] is True


@when("the editor lists the localizations")
def list_localizations(context):
    context.answer = context.world.run("list_localizations", lineageId=LINEAGE)


@then('there is a row for "{language}" that is not up to date')
def row_for(context, language):
    assert [(row["language"], row["upToDate"]) for row in context.answer["languages"]] == [(language, False)]


@given("a current link from the Story to a Reference")
def link(context):
    context.world.client.tables["Reference"] = {"ref-1": {"id": "ref-1", "lineageId": "ref-1", "versionState": "current", "curationStatus": "accepted"}}
    current_relation(context.world.client, "rel-1", objectId="ref-1")


@when("the editor unlinks the Reference twice")
def unlink(context):
    context.outcomes = [context.world.run("unlink_reference", lineageId=LINEAGE, reference="ref-1")["outcome"] for _ in range(2)]


@then("the link is taken back once and the second time nothing changes")
def taken_back(context):
    assert context.outcomes == ["retracted", "absent"]


@when("the CLI, an agent and the newsroom each publish it")
def publish_each(context):
    context.approvers = {}
    for caller in (EDITOR, AGENT, NEWSROOM):
        context.world.recorder.published.clear()
        context.world.run("publish", caller, lineageId=LINEAGE, expectedCurrentVersionId=context.world.current["id"])
        context.approvers[caller.lane] = context.world.recorder.published[0][2]


@then("every publish carries who approved it, and the newsroom's carries the person")
def every_publish_approved(context):
    # An editor's agent in a signed-in session approves and publishes as that editor does (the approval says it was by the CLI or by an agent).
    assert context.approvers == {"cli-session": "Sam via cli", "mcp-session": "agent:sub-1", "newsroom-session": "sam-sub"}


@when("the editor unpublishes with the wrong version and then the right one")
def unpublish(context):
    context.first = context.world.run("unpublish", lineageId=LINEAGE, expectedCurrentVersionId="older", reason="Correction")
    context.second = context.world.run("unpublish", lineageId=LINEAGE, expectedCurrentVersionId=LINEAGE, reason="Correction")


@then("the first is refused as stale and the second takes the page down")
def unpublished(context):
    assert error_code(context.first) == "stale_version" and context.second["ok"] is True and context.world.recorder.unpublished


@when("the editor spikes it")
def spike(context):
    context.answer = context.world.run("spike", **context.world.quote(), reason="No")


@then("it is refused and names the unpublish command")
def names_unpublish(context):
    assert error_code(context.answer) == "story-published" and "stories unpublish" in context.answer["errors"][0]["message"]


@when("the editor retires a Story that was never published")
def retire(context):
    context.world.services.projector = lambda client: None
    context.world.services.schedule = lambda client: None
    context.answer = context.world.run("retire", **context.world.quote())


@then("the retirement is refused and nothing changes")
def retire_refused(context):
    assert context.answer["ok"] is False and context.world.current["stage"] == "reporting"


# --- delete -----------------------------------------------------------------------------------------------------------------------------------------
@when("the editor deletes it with a reason")
def delete(context):
    from unittest.mock import patch

    context.removed_from_search = []
    # The site's search document is a separate module with its own specs: here the hook is a recording stand-in.
    with patch("papyrus_content.search_document_hooks.story_removed", lambda client, lineage: context.removed_from_search.append(lineage) or {"state": "removed"}):
        context.answer = context.world.run("delete", **context.world.quote(), reason="Duplicate")


@then("the delete is refused and says to unpublish first")
def unpublish_first(context):
    assert error_code(context.answer) == "story-published" and "stories unpublish" in context.answer["errors"][0]["message"]


@then("nothing was written to the audit record or removed")
def nothing_written(context):
    assert not context.world.s3.objects and context.world.current["id"] == LINEAGE


@when("the editor deletes it with a blank reason")
def delete_blank(context):
    context.answer = context.world.run("delete", **context.world.quote(), reason="   ")


@then("the delete is refused for the missing reason")
def missing_reason(context):
    assert error_code(context.answer) in ("invalid-input", "missing-reason")


@when("the audit record cannot be written")
def audit_fails(context):
    context.world.s3.fail = True
    context.answer = context.world.run("delete", **context.world.quote(), reason="Duplicate")


@then("the delete is refused and the Story is still there")
def still_there(context):
    assert error_code(context.answer) == "audit-failed" and context.world.current["id"] == LINEAGE


@then("when the record can be written the delete names the editor, the lane and the reason in it")
def audit_names(context):
    context.world.s3.fail = False
    context.world.run("delete", **context.world.quote(), reason="Duplicate")
    (body,) = [json.loads(value) for key, value in context.world.s3.objects.items() if key.startswith("audit/story-deletions/")]
    assert (body["actor"], body["lane"], body["reason"]) == ("Sam via cli", "cli-session", "Duplicate")


@given("a Story with versions, a step, a picture, attachments, relations and a translation request")
def everything(context):
    from papyrus_content.story_operations_test import add_everything_a_story_owns

    context.world = World()
    context.original = story_operations._serving
    story_operations._serving = lambda client: ({"languages": {}}, Serving())
    context.add_cleanup(lambda: setattr(story_operations, "_serving", context.original))
    add_everything_a_story_owns(context.world)


@then("all of them are gone and the answer counts them")
def gone(context):
    counts = context.answer["deleted"]
    assert counts["versions"] == 2 and counts["mediaAssets"] == 1 and counts["relations"] == 4 and counts["localizationRequests"] == 1
    assert not context.world.client.tables.get("SemanticRelation") and not context.world.client.tables.get("MediaAsset")


@then("the search entry is removed")
def search_removed(context):
    assert context.answer["searchDocument"] == {"state": "removed"} and context.removed_from_search == [LINEAGE], context.answer


@when("the Story changes after the editor read it and the editor deletes it")
def changed_then_delete(context):
    quote = context.world.quote()
    context.world.client.tables["Item"][LINEAGE]["updatedAt"] = "2026-12-07T11:00:00Z"
    context.answer = context.world.run("delete", **quote, reason="Duplicate")


@then("the delete is refused as stale and the Story is still there")
def stale_delete(context):
    assert error_code(context.answer) == "stale_version" and LINEAGE in context.world.client.tables["Item"]


# --- a Story that was only created, what a write leaves to say, create --with-assignment and the type check --------------------------------------
CREATED = {"ok": True, "lineageId": "story-9", "versionId": "story-9-v1", "revision": '["2026-12-07T10:00:00Z",null]'}


def _row_of(context):
    return context.world.client.tables["Item"][context.created["versionId"]]


@given("a Story that was created and never saved")
def never_saved(context):
    context.world = World()
    context.created = context.world.run("create", title="Fresh idea", stage="idea")
    assert context.created["ok"] is True and _row_of(context)["versionState"] == "draft", context.created


def coverage_recorded(context, lineage):
    """The pitch is committed by the move that follows, so the coverage step is closed first (an idea cannot leave the idea stage with it open)."""
    from papyrus_content import story_checklist

    # Force this write to advance the revision beyond the World create clock.
    story_checklist.set_step(context.world.client, lineage, "coverage", "done", actor={"kind": "person", "label": "Editor"}, note="Checked the archive: nothing overlaps.", now="2026-12-07T10:00:01Z")
    revision = _revision(_row_of(context))
    assert revision != context.created["revision"], "recording coverage must advance the Story revision"
    return revision


@when("the editor reads it, moves it to the next stage and then retitles it")
def read_move_retitle(context):
    from papyrus_content.command_runner import StaffReads

    class Reading(StaffReads):
        def _story_versions(self, lineage_id):
            return self.client.list_by_index("itemsByLineageAndVersion", lineage_id)

    lineage, version = context.created["lineageId"], context.created["versionId"]
    context.read = Reading(context.world.client)._story_current(Principal("staff", "cli"), lineageId=lineage)
    revision = coverage_recorded(context, lineage)
    context.moved = context.world.run("move_stage", lineageId=lineage, expectedCurrentVersionId=version, expectedRevision=revision, stage="reporting")
    assert context.moved["ok"] is True, context.moved
    context.retitled = context.world.run("update", lineageId=lineage, expectedCurrentVersionId=version, expectedRevision=context.moved["revision"], title="Fresh idea, retitled")


@then("each answers with the version it quoted instead of a stale version")
def not_stale(context):
    version = context.created["versionId"]
    assert context.read["story"]["id"] == version, context.read
    assert context.moved["ok"] is True and context.moved["versionId"] == version, context.moved
    assert context.retitled["ok"] is True and context.retitled["changed"] is True, context.retitled


@then("the retitle is the Story's second version and the first is superseded")
def second_version(context):
    table = context.world.client.tables["Item"]
    assert context.retitled["versionNumber"] == 2 and table[context.created["versionId"]]["versionState"] == "superseded"
    assert table[context.retitled["versionId"]]["versionState"] == "current"


@when("the editor moves it to the next stage and then saves a new version from files")
def move_then_save(context):
    from unittest import mock

    from papyrus_content import story_checklist
    from stories_bridge import SiteOverFake, save_revision_from_files

    synced = []
    original = story_checklist.sync_quietly

    def recording(client, lineage, **kwargs):
        synced.append(lineage)
        return original(client, lineage, **kwargs)

    lineage, version = context.created["lineageId"], context.created["versionId"]
    client, create_record = context.world.client, context.world.client.create_record
    client.create_record = lambda model, payload: create_record(model, {**payload, "updatedAt": payload.get("updatedAt") or NOW})   # the store stamps every row it writes
    context.add_cleanup(lambda: setattr(client, "create_record", create_record))
    revision = coverage_recorded(context, lineage)
    with mock.patch.object(story_checklist, "sync_quietly", recording), \
            mock.patch("papyrus_content.editorial_commands.check_saved_version_best_effort", return_value={"notChecked": "test"}), \
            mock.patch("papyrus_content.story_triggers.deliver_from_environment"):
        context.moved = context.world.run("move_stage", lineageId=lineage, expectedCurrentVersionId=version, expectedRevision=revision, stage="reporting")
        assert context.moved["ok"] is True, context.moved
        context.after_move = list(synced)
        ran = save_revision_from_files(SiteOverFake(context.world.client), lineage, "A second version.\n", "Tighten", extra="--json", version_id=version)
        assert ran.status == 0, ran.text
        context.saved = json.loads(ran.out)["result"]
    context.synced = synced


@then("the creation, the move and the save each answer with the next step as commands the grammar accepts")
def next_step_commands(context):
    import shlex

    from papyrus_content.hints import Facts, select
    from papyrus_content.hints.checks import SAMPLE_FLAGS

    for words, answer in (("stories create", context.created), ("stories set-stage", context.moved), ("stories save-revision", context.saved)):
        steps = answer["nextSteps"]
        hints = select(Facts(words, result=answer))
        assert steps["next"] and hints and "suggest" not in steps, answer
        for entry in hints:
            line = " ".join([entry["command"], *(f"{flag} {shlex.quote(SAMPLE_FLAGS.get(flag, 'sample'))}" for flag in entry["needs"])])
            assert isinstance(parse_command(tokenize(line), body="x" if entry["body"] else None), Run), line


@then("the checklist was brought up to date by the move and by the save")
def checklist_synced(context):
    lineage = context.created["lineageId"]
    assert context.after_move and set(context.after_move) == {lineage}, context.after_move
    assert len(context.synced) > len(context.after_move) and set(context.synced) == {lineage}, context.synced


@then("the text output of each prints the next step")
def prints_next(context):
    from papyrus_content.grammar.stories import _create_lines, _move_stage_lines, _save_from_files_lines

    for lines in (_create_lines(context.created, {}), _move_stage_lines(context.moved, {}), _save_from_files_lines(context.saved, {})):
        assert any(line.startswith("next\t") for line in lines) and not any(line.startswith("suggest\t") for line in lines), lines   # the commands are hint lines


@when("the editor creates a Story with an assignment")
def create_with_assignment(context):
    from unittest import mock

    context.site.answer = CREATED
    context.options = []

    def made(client, options):
        context.options.append(options)
        return {"assignmentId": "assignment-1", "assignmentTypeKey": "reporting.candidate", "queueKey": "reporting:news:exploratory", "status": "open"}

    with mock.patch("papyrus_content.assignments_workflow.create_reporting_assignment", made):
        context.answer = unified(context.staff, "papyrus_write", "stories create --title 'Council vote' --section news --type post --with-assignment")


@then("the Story is created without the flag being sent to the site and the reporting assignment names it")
def created_with_assignment(context):
    assert context.answer["ok"] is True and context.answer["result"]["assignment"]["id"] == "assignment-1", context.answer
    sent_to_site = [json.loads(variables["input"]) for query, variables in context.site.requests if "storyCommand(" in query]
    assert sent_to_site[0]["arguments"] == {"title": "Council vote", "section": "news", "type": "post"}, sent_to_site
    assert context.options[0]["content-item"] == "story-9" and context.options[0]["type"] == "reporting.candidate"


@when("the editor creates a Story with an assignment that cannot be opened")
def create_with_failing_assignment(context):
    from unittest import mock

    context.site.answer = CREATED

    def refuse(client, options):
        raise ValueError("Unknown NewsroomSection for --section news.")

    with mock.patch("papyrus_content.assignments_workflow.create_reporting_assignment", refuse):
        context.answer = unified(context.staff, "papyrus_write", "stories create --title 'Council vote' --section news --with-assignment")


@then("the Story is created and the answer says the assignment was not created and how to retry")
def assignment_failed(context):
    result = context.answer["result"]
    assert context.answer["ok"] is True and result["lineageId"] == "story-9" and result["assignment"]["created"] is False, context.answer
    assert "Unknown NewsroomSection" in result["assignment"]["error"] and result["assignment"]["retry"].startswith("papyrus assignments create story-9 --kind reporting")


@then("the text output says so")
def text_says_so(context):
    from papyrus_content.grammar.stories import _create_lines

    lines = _create_lines(context.answer["result"], {})
    assert any("assignment NOT created" in line for line in lines) and any(line.startswith("stories\tcreate\tretry\tpapyrus assignments create") for line in lines), lines


@given('a checkout of a site that offers the types "{first}" and "{second}"')
def checkout_with_types(context, first, second):
    import tempfile
    from pathlib import Path
    from unittest import mock

    folder = Path(tempfile.mkdtemp())
    (folder / "projection.json").write_text(json.dumps({"storyTypes": {"default": first, "types": [first, second]}}))
    patch = mock.patch.dict("os.environ", {"PAPYRUS_SITE_STATIC_DIR": str(folder)})
    patch.start()
    context.add_cleanup(patch.stop)
    context.site = Site(CREATED)
    context.staff = Staff(context.site)


@when('the editor creates a Story of type "{name}" and updates a Story to type "{same}"')
def create_and_update_with_type(context, name, same):
    from papyrus_content.command_runner import InvalidArgument

    context.refusals = []
    for call in (lambda: context.staff.story_create(Principal("staff", "cli"), title="T", type=name),
                 lambda: context.staff.story_update(Principal("staff", "cli"), lineageId="s", expectedCurrentVersionId="v", expectedRevision="r", type=same)):
        try:
            call()
        except InvalidArgument as error:
            context.refusals.append(error.message)


@when('the editor lists the Stories of the type "{name}"')
def list_with_type(context, name):
    from papyrus_content.command_runner import InvalidArgument

    context.type_refusal = None
    try:
        context.staff.story_list(Principal("staff", "cli"), type=name, status="published")
    except InvalidArgument as error:
        context.type_refusal = error.message if error.field == "type" else None
    except Exception:   # noqa: BLE001 - the recording site has no table to list: only a refusal of the type matters here
        pass


@then("the list is not refused for its type")
def list_not_refused(context):
    assert context.type_refusal is None, context.type_refusal


@when('the editor lists Stories of type "{name}" and searches Stories of type "{same}"')
def list_and_search_with_type(context, name, same):
    from papyrus_content.command_runner import InvalidArgument

    context.refusals = []
    for call in (lambda: context.staff.story_list(Principal("staff", "cli"), type=name),
                 lambda: context.staff.story_search(Principal("staff", "cli"), query="q", type=same)):
        try:
            call()
        except InvalidArgument as error:
            context.refusals.append(error.message)


@then("both are refused naming the types the site offers and nothing is sent to the site")
def types_refused(context):
    assert len(context.refusals) == 2 and all("not one of this site's Story types (" in message for message in context.refusals), context.refusals
    assert not [request for request in context.site.requests if "storyCommand(" in request[0]]


@when('a person in the newsroom asks for a translation into "{language}"')
def newsroom_localize(context, language):
    context.answer = context.world.run("localize", caller=NEWSROOM, lineageId=LINEAGE, language=language)


@then("the request for the published text is written for that person")
def request_written_for_person(context):
    row = context.world.client.tables["LocalizationRequest"][f"{LINEAGE}#es-419"]
    assert context.answer["ok"] is True and row["state"] == "wanted" and row["requestedBy"] == NEWSROOM.actor, row


@then("it is refused as a language the site does not translate into and nothing is written")
def refused_language(context):
    assert error_code(context.answer) == "language-not-enabled" and not context.world.client.tables.get("LocalizationRequest"), context.answer
