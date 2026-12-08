"""Steps for stories-grammar.feature and story-delete.feature: the grammar over a recording site, and the operations over the fake authoring client."""
import json

from behave import given, then, when

from procedures.newsroom.tests.schedule_support import LINEAGE
from papyrus_content import story_operations
from papyrus_content.command_grammar import tokenize, parse_command, Run, CommandLineError
from papyrus_content.mcp_tools import Principal, _revision, call_tool, call_unified_tool
from papyrus_content.mcp_story_commands_test import CURRENT, Site, Staff
from papyrus_content.story_operations_test import AGENT, EDITOR, NEWSROOM, NOW, Serving, World, current_relation, error_code, publish_the_story
from papyrus_content.story_next_commands import suggestions

AGENT_PRINCIPAL = Principal("staff", "editor", is_agent=True)


def unified(staff, tool, command, body=None):
    staff.unified_tools = True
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
    from papyrus_content.mcp_tools import ToolError

    try:
        context.answer = unified(context.staff, "papyrus_write", f"stories complete-step story-1 --step {step}")
    except ToolError as error:   # the hosted handler turns this into the invalid_argument envelope
        context.answer = {"ok": False, "error": {"code": error.code, "message": error.message}}


@then("it is refused and lists the Story's steps")
def lists_steps(context):
    assert context.answer["ok"] is False and "This Story's steps:" in context.answer["error"]["message"], context.answer


@when("the editor schedules the version and then cancels the schedule")
def schedule_and_cancel(context):
    unified(context.staff, "papyrus_write", "stories schedule-publish story-1 --version-id story-1-v1 --at '2099-01-01 09:00'")
    unified(context.staff, "papyrus_write", "stories cancel-schedule story-1")


@then("the site was asked to schedule that version and then to clear it")
def scheduled(context):
    sent = [json.loads(variables["input"]) for query, variables in context.site.requests if "scheduleItem(" in query]
    assert sent[0]["arguments"]["itemId"] == "story-1-v1" and sent[1]["arguments"] == {"storyLineageId": "story-1", "clear": True}, sent


@then("the answer names papyrus_write")
def names_write(context):
    assert context.answer["error"]["code"] == "wrong_tool" and "papyrus_write" in context.answer["error"]["message"], context.answer


@when('someone runs the old command "{line}"')
def old_command(context, line):
    try:
        parse_command(tokenize(line))
    except CommandLineError as error:
        context.refusal = error


@then('the answer says it is now "{first}" and "{second}"')
def now_words(context, first, second):
    assert first in context.refusal.message + context.refusal.usage and second in context.refusal.usage, (context.refusal.message, context.refusal.usage)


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


@when("the editor updates its title and subtitle")
def update(context):
    context.old = context.world.current
    context.answer = context.world.run("update", **context.world.quote(), title="A better title", subtitle="Sub")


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
    context.suggested = suggestions("story-1", CURRENT, steps, next_stage="copywriting")


@then("every suggested command parses in the grammar")
def parses(context):
    from papyrus_content.story_next_commands import SAMPLE_VALUES
    import shlex

    assert context.suggested
    for entry in context.suggested:
        line = " ".join([entry["command"], *(f"{flag} {shlex.quote(SAMPLE_VALUES[flag])}" for flag in entry["needs"])])
        assert isinstance(parse_command(tokenize(line), body="x" if entry["body"] else None), Run), line


@when('the editor asks for a translation into "{language}"')
def localize(context, language):
    context.answer = context.world.run("localize", lineageId=LINEAGE, language=language)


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


@then("only the newsroom's publish carries the person")
def only_newsroom(context):
    assert context.approvers == {"cli-session": None, "mcp-session": None, "newsroom-session": "sam-sub"}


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


@when("the editor retires it into a Story that is not published")
def retire(context):
    context.world.services.projector = lambda client: None
    context.world.services.schedule = lambda client: None
    context.answer = context.world.run("retire", **context.world.quote(), redirectTo="nowhere")


@then("the retirement is refused and nothing changes")
def retire_refused(context):
    assert context.answer["ok"] is False and context.world.current["stage"] == "copywriting"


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
