"""Steps for features_backend/mcp/mcp-unified-automation.feature. The connection and the generic "runs ... on papyrus" steps are those of mcp-unified-tools.feature."""
from features_backend.fixtures.tool_session import connection_arguments
import json

from behave import given, then, when

from papyrus_content import assignments_workflow, automations, review_requests
from papyrus_content.images.handlers import Outcome
from papyrus_content.command_runner import StaffReads

EDITOR = {"kind": "staff", "subject": "editor", "idToken": "token"}


def call(context, tool, **arguments):
    context.result = context.handler.handler({"operation": "call", "principal": EDITOR, "name": tool, "arguments": connection_arguments(arguments)}, None)
    context.answer = context.result["structuredContent"]


def error(context):
    assert context.result["isError"] and context.answer["ok"] is False, context.answer
    return context.answer["error"]

CHANGED = "_changed_by_automation_steps"


def patch(context, owner, name, value):
    had = name in vars(owner)
    original = vars(owner).get(name)
    setattr(owner, name, value)
    context.add_cleanup(lambda: setattr(owner, name, original) if had else delattr(owner, name))


def answer_by_field(context, answers):
    """Make the site API answer each field of its GraphQL as these JSON values, and remember what was asked."""
    context.asked, context.asked_queries = [], []

    def fetch(self, query, field, variables, noun):
        context.asked.append((field, variables))
        context.asked_queries.append(query)
        return answers[field]

    patch(context, StaffReads, "_fetch", fetch)


@given('the site\'s automation overview holds the procedure "{procedure}" whose last run {status}')
def overview(context, procedure, status):
    run = {"runId": "run-7", "status": status, "outcome": "done", "startedAt": "2026-12-07T10:00:00Z"}
    answer_by_field(context, {"automationOverview": {"state": "ready", "monitoring": "ready", "automations": [
        {"id": procedure, "title": "Daily digest", "procedureKey": "digest", "responsibility": "digest", "trigger": {"kind": "schedule", "config": {}}, "enabled": True, "runs": [run], "lastRun": run}]}})


@then('the answer lists the procedure "{procedure}" with its last run "{status}"')
def lists_procedure(context, procedure, status):
    rows = context.answer["result"]["procedures"]
    assert [(row["id"], row["lastRun"]["status"]) for row in rows] == [(procedure, status)], context.answer


@given('the site starts runs of the procedure "{procedure}"')
def starts_runs(context, procedure):
    answer_by_field(context, {"runAutomation": {"state": "started", "automationId": procedure, "key": "MANUAL#1"}})


@then('the site was asked to run "{procedure}" with the input day "{day}"')
def asked_to_run(context, procedure, day):
    field, variables = context.asked[-1]
    assert field == "runAutomation" and variables["automationId"] == procedure and json.loads(variables["input"]) == {"day": day}, context.asked


@then("the answer says the run started")
def run_started(context):
    assert context.answer["result"]["state"] == "started", context.answer


@given('the site holds the completed run "{run}" that suggested {stars:d} stars for "{story}"')
def completed_run(context, run, stars, story):
    row = {"id": run, "runStatus": "completed", "startedAt": "2026-12-07T10:00:00Z",
           "output": {"result": {"writes": [{"kind": "rating_suggestion", "id": story, "operation": "ratings_suggest", "stars": stars}]}}}
    patch(context, automations, "read_run", lambda client, run_id: dict(row))


@then('the answer lists the write "{words}"')
def lists_write(context, words):
    assert [write["says"] for write in context.answer["result"]["run"]["writes"]] == [words], context.answer


@then("the answer refuses because only a person may do it")
def person_only(context):
    assert error(context)["code"] in ("human_required", "blocked"), context.answer


@given('the site\'s monitoring overview lists the feed "{feed}"')
def monitoring(context, feed):
    answer_by_field(context, {"monitoringOverview": {"state": "ready", "asOf": "2026-12-07T00:00:00Z", "router": {"mode": "live"}, "feeds": [{"id": feed, "enabled": True}]}})


@then('the answer lists the feed "{feed}"')
def lists_feed(context, feed):
    assert [item["id"] for item in context.answer["result"]["feeds"]] == [feed], context.answer


@then('the answer is the feed "{feed}"')
def is_feed(context, feed):
    assert context.answer["result"]["monitor"]["id"] == feed, context.answer


def operations(context, **handlers):
    patch(context, StaffReads, "_operation_handlers", lambda self: {name: (lambda arguments, caller, _handler=handler: _handler(arguments, caller)) for name, handler in handlers.items()})


@given('the site has a Delivery scheduled whose words are "{words}"')
def scheduled(context, words):
    line = {"id": "announcement-1#x#handle#g1", "channel": "x", "state": "ready", "dueAt": "2026-12-09T15:00:00Z", "stories": [{"lineageId": "story-1", "title": "Budget"}], "text": words}
    operations(context, announcements_scheduled=lambda arguments, caller: Outcome({"scheduled": [line], "next": None}, "pub"))


@then('the answer lists the scheduled Delivery with the words "{words}"')
def lists_scheduled(context, words):
    assert [line["text"] for line in context.answer["result"]["scheduled"]] == [words], context.answer


@given('the site shows the channel preview of the Delivery "{delivery}"')
def preview(context, delivery):
    operations(context, announcements_preview=lambda arguments, caller: Outcome({"delivery": arguments["delivery"], "version": arguments.get("version"), "checks": []}, "pub"))


@then('the answer is the channel preview of version {version:d} of "{delivery}"')
def preview_answer(context, version, delivery):
    assert (context.answer["result"]["delivery"], context.answer["result"]["version"]) == (delivery, version), context.answer


@given('the site holds the publish approval "{approval}" and the soft review "{soft}", both open')
def approvals(context, approval, soft):
    from papyrus_content.publish_gate import RAISED_BY

    def row(identifier, **more):
        return {"id": identifier, "subject": json.dumps({"type": "story", "id": "story-1"}), "mode": "hard_gate", "reason": "Approve", "raisedBy": "someone", "raisedAt": "2026-12-07T10:00:00Z",
                "state": "open", "updatedAt": "2026-12-07T10:00:00Z", **more}

    rows = [row(approval, raisedBy=RAISED_BY), row(soft, mode="soft_review")]
    patch(context, review_requests, "rows_in_state", lambda client, state: rows if state == "open" else [])


@then('the answer lists only the review "{review}"')
def lists_review(context, review):
    assert [item["id"] for item in context.answer["result"]["reviews"]] == [review], context.answer


@given('the Story "{story}" has a handoff to the responsibility "{responsibility}"')
def handoff(context, story, responsibility):
    patch(context, StaffReads, "_story_current", lambda self, principal, lineageId: {})
    patch(context, StaffReads, "assignments_list", lambda self, principal, storyLineageId, **more: {"assignments": [{"id": "a-1", "assignmentTypeKey": f"responsibility.{responsibility}"}], "nextToken": None})


@then('the answer lists no reviews and the handoff to "{responsibility}"')
def lists_handoff(context, responsibility):
    result = context.answer["result"]
    assert result["reviews"] == [] and [item["responsibility"] for item in result["handoffs"]] == [responsibility], context.answer


@given('the Story "{story}" exists and research assignments can be created')
def research_creatable(context, story):
    context.created = []
    patch(context, StaffReads, "_story_current", lambda self, principal, lineageId: {})

    def create(client, options):
        context.created.append(options)
        return {"assignmentId": "assignment-1", "assignmentTypeKey": "research.candidate", "queueKey": "research:unsectioned:exploratory", "status": "open", "contentItemLineageId": options["content-item"]}

    patch(context, assignments_workflow, "create_research_assignment", create)


@when('the editor sends "{command}" to papyrus_write with the direction "{direction}"')
def sends_with_body(context, command, direction):
    call(context, "papyrus_write", command=command, body=direction)


@then('the research assignment is created on "{story}" with the direction "{direction}" in the name of the agent')
def research_created(context, story, direction):
    options = context.created[0]
    assert options["content-item"] == story and options["direction"] == direction and options["actor-label"] == "agent:editor" and options["title"] == "Who owns the old mill", options
    assert context.answer["result"]["assignment"]["itemLineageId"] == story, context.answer


@given('the site builds the draft post of the Story "{story}" from its own address')
def draft_post(context, story):
    operations(context, announcements_dry_run=lambda arguments, caller: Outcome({"lineageId": arguments["story"], "eligible": True, "text": "A draft.", "post": "A draft. https://news.example/a/1/slow/", "link": "https://news.example/a/1/slow/",
                                                                                   "passed": True, "failures": [], "sent": False}, "pub"))


@then('the answer is the draft post of "{story}" with its link on the site\'s address and sent false')
def draft_post_answer(context, story):
    result = context.answer["result"]
    assert result["lineageId"] == story and result["link"].startswith("https://news.example/") and result["sent"] is False and result["post"], context.answer


@then("the help of the announcements group lists preview")
def lists_preview(context):
    call(context, "papyrus", command="announcements --help")
    assert "Build the exact post a Story would get" in context.answer["result"]["text"], context.answer


@then("the site was asked once, for the summary")
def asked_for_the_summary(context):
    assert len(context.asked) == 1, context.asked
    from papyrus_content.automations_signed_in import SUMMARY_QUERY

    assert context.asked_queries == [SUMMARY_QUERY]


@given("the site takes longer to answer than the connector may wait")
def slow_site(context):
    context.waited = []

    class Slow:
        def open(self, request, timeout):
            context.waited.append(timeout)
            raise TimeoutError("timed out")

    patch(context, context.handler.urllib.request, "build_opener", lambda *handlers: Slow())


@when('the editor runs "{command}" on papyrus with {seconds:d} seconds left')
def runs_with_seconds_left(context, command, seconds):
    class Limit:
        def get_remaining_time_in_millis(self):
            return seconds * 1000

    context.result = context.handler.handler({"operation": "call", "principal": EDITOR, "name": "papyrus", "arguments": connection_arguments({"command": command})}, Limit())
    context.answer = context.result["structuredContent"]


@then("the answer is a documented error that says the site did not answer in time")
def documented_timeout(context):
    refused = error(context)
    assert refused["code"] and "did not answer in time" in refused["message"] and "usage" in refused, refused


@then("the connector stopped waiting before its own limit")
def stopped_in_time(context):
    assert context.waited and all(0 < waited <= 1 for waited in context.waited), context.waited
