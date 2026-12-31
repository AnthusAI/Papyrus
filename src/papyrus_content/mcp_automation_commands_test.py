"""The automation and distribution commands (PPY-50ce3b): procedures, monitors, announcements, assignments create and the review changes."""
import json

import pytest

from . import command_runner, mcp_tools
from .command_registry import BY_ROUTE, GRAMMAR, VERBS_BY_ROUTE
from .images.handlers import ImageOperationError, Outcome
from .images.operations import BY_NAME
from features_backend.fixtures.tool_session import call_tool
from .command_runner import Principal, StaffReads, run_command
from .registry_automation import AUTOMATION_COMMANDS

AGENT = Principal("staff", "an-agent", is_agent=True)
PERSON = Principal("staff", "Ada Editor")
IAM_OPERATOR = Principal("staff", "operator", is_operator=True)


class Client:
    """A site client that answers each GraphQL operation by a word of its text and remembers the calls."""
    tenant_id = None

    def __init__(self, **answers):
        self.answers, self.calls, self.records = answers, [], {}

    def graphql(self, query, variables=None):
        self.calls.append((query, variables))
        for word, answer in self.answers.items():
            if word in query:
                return answer(variables) if callable(answer) else answer
        raise AssertionError(f"unexpected operation: {query[:80]}")

    def get_record(self, model, record_id):
        return self.records.get((model, record_id))


def answered(field, value):
    return {field: json.dumps(value)}


def staff(client=None, **named):
    adapter = StaffReads(client or Client())
    for name, function in named.items():
        setattr(adapter, name, function)
    return adapter


def as_tool(principal, route, arguments, adapter):
    """Run the command ``<group>_<command>`` by its grammar words."""
    return run_command(principal, VERBS_BY_ROUTE[route.replace("_", ":", 1)][0], arguments, staff=adapter)


def test_operation_backed_verbs_derive_their_flags_from_the_operation_table():
    operation_commands = [command for command in AUTOMATION_COMMANDS if command.operation]
    assert len(operation_commands) >= 35
    for command in operation_commands:
        item = BY_NAME[command.operation]
        properties = item.input["properties"]
        arguments = {**command.required, **command.optional}
        scalar = {name for name, rule in properties.items() if isinstance(rule.get("type"), str) and rule["type"] in ("string", "integer", "boolean")}
        assert set(arguments) - {"changes", "entry", "emailSettings"} <= scalar, command.route   # the documents a body carries: a settings change, one list's entry, and the site's email look
        if "emailSettings" in arguments:
            assert properties["emailSettings"]["type"] == "object", command.route   # the flag is a YAML or JSON document that the command parses into the table's object
        assert command.writes == ("reads" if item.effect == "read" else "writes") and command.handler == "run_operation"
    budget = BY_ROUTE["announcements:set-budget"]
    assert set(budget.required) == {"budget"} and set(budget.optional) == {"billingCycleDay"}
    update = BY_ROUTE["announcements:settings-update"]
    assert {"changes", "mode", "budget", "billingCycleDay", "labelConfirmed"} <= set(update.optional) and not update.required


def test_every_new_command_is_reached_by_its_words_and_refuses_a_named_call():
    assert {tool["name"] for tool in mcp_tools.list_tools(AGENT, staff=StaffReads(Client()))} == {"papyrus", "papyrus_write"}
    for command in AUTOMATION_COMMANDS:
        with pytest.raises(command_runner.ToolForbidden):
            call_tool(AGENT, f"{command.group}_{command.command}", {}, staff=StaffReads(Client()))
    assert not [command.route for command in AUTOMATION_COMMANDS if command.route not in {verb.route for verb in GRAMMAR}]


def fake_handlers(**by_name):
    def installed(self):
        return {name: (lambda arguments, caller, _name=name: by_name[_name](arguments, caller)) for name in by_name}
    return installed


def test_procedure_verbs_run_for_an_agent_in_a_signed_in_session_as_for_a_person(monkeypatch):
    from . import actor_identity

    seen = []
    handlers = {name: (lambda arguments, caller: seen.append((caller.kind, arguments)) or Outcome({"done": True}, "pub"))
                for name in ("agents_wake", "agents_redirect", "agents_wake_overdue", "agents_pause", "agents_resume", "agents_undo")}
    monkeypatch.setattr(StaffReads, "_operation_handlers", fake_handlers(**handlers))
    monkeypatch.setattr(actor_identity, "actor_kind", lambda *a, **k: "person")
    cases = {"procedures_wake": {"agent": "fact-checker", "subject": "story-1", "reason": "again"}, "procedures_redirect": {"agent": "fact-checker", "subject": "story-1", "say": "dates first"},
             "procedures_overdue-wake": {"record": "Delivery", "id": "d-1", "reason": "missed"}, "procedures_pause": {"reason": "wrong"}, "procedures_resume": {"reason": "fixed"},
             "procedures_runs-undo": {"run": "run-1", "reason": "oops"}}
    for route, arguments in cases.items():
        assert as_tool(AGENT, route, arguments, staff()) == {"done": True}, route
        assert as_tool(PERSON, route, arguments, staff()) == {"done": True}
    assert [kind for kind, _ in seen] == ["agent", "person"] * 6


def test_a_stale_delivery_version_is_reported_as_stale_revision(monkeypatch):
    def stale(arguments, caller):
        raise ImageOperationError("stale_version", "The Delivery moved on to version 3.")

    monkeypatch.setattr(StaffReads, "_operation_handlers", fake_handlers(announcements_draft=stale))
    with pytest.raises(command_runner.ToolError) as refused:
        as_tool(AGENT, "announcements_save-revision", {"delivery": "d-1", "replaces": 2, "text": "Hello"}, staff())
    assert refused.value.code == "stale_revision" and "version 3" in refused.value.message


def test_update_settings_merges_the_body_document_with_flags(monkeypatch):
    seen = []
    monkeypatch.setattr(StaffReads, "_operation_handlers", fake_handlers(announcements_settings_set=lambda arguments, caller: seen.append(arguments) or Outcome({"saved": True}, "pub"),
                                                                       announcements_settings_check=lambda arguments, caller: seen.append(arguments) or Outcome({"checked": True}, "pub")))
    document = "rules:\n  - storyTypes: [post]\n    minStars: 4\nmode: dry_run\nprices:\n  createPost: 1\n"
    as_tool(PERSON, "announcements_settings-update", {"changes": document, "mode": "on"}, staff())
    assert seen[0]["mode"] == "on" and seen[0]["rules"] == [{"storyTypes": ["post"], "minStars": 4}] and seen[0]["prices"] == {"createPost": 1} and "changes" not in seen[0]
    as_tool(PERSON, "announcements_settings-check", {"changes": document}, staff())
    assert seen[1]["mode"] == "dry_run"
    with pytest.raises(command_runner.InvalidArgument):
        as_tool(PERSON, "announcements_settings-update", {"changes": "- a\n- b\n"}, staff())


def test_a_lists_entry_is_a_yaml_or_json_document_that_becomes_the_operations_object(monkeypatch):
    seen = []
    monkeypatch.setattr(StaffReads, "_operation_handlers", fake_handlers(announcements_lists_check=lambda arguments, caller: seen.append(arguments) or Outcome({"checked": True}, "pub"),
                                                                       announcements_lists_update=lambda arguments, caller: seen.append(arguments) or Outcome({"saved": True}, "pub")))
    entry = '{"name": "Daily summary", "cadence": "daily", "sendAt": {"time": "07:00"}}'
    as_tool(AGENT, "announcements_lists-check", {"list": "daily", "entry": entry}, staff())
    assert seen[0] == {"list": "daily", "entry": {"name": "Daily summary", "cadence": "daily", "sendAt": {"time": "07:00"}}}
    as_tool(PERSON, "announcements_lists-update", {"list": "daily", "entry": "name: Daily\ncadence: daily\n", "reason": "x"}, staff())
    assert seen[1]["entry"] == {"name": "Daily", "cadence": "daily"}
    with pytest.raises(command_runner.InvalidArgument):
        as_tool(PERSON, "announcements_lists-update", {"list": "daily", "entry": "- a\n- b\n", "reason": "x"}, staff())


def test_the_command_runner_serves_every_list_settings_operation():
    from .announcements.list_settings_handlers import LIST_SETTINGS_HANDLERS

    served = StaffReads(Client())._operation_handlers()
    assert not [name for name in LIST_SETTINGS_HANDLERS if name not in served]


def test_set_budget_sends_only_budget_and_cycle_day(monkeypatch):
    seen = []
    monkeypatch.setattr(StaffReads, "_operation_handlers", fake_handlers(announcements_settings_set=lambda arguments, caller: seen.append(arguments) or Outcome({"saved": True}, "pub")))
    as_tool(PERSON, "announcements_set-budget", {"budget": "10.00", "billingCycleDay": 3}, staff())
    assert seen == [{"budget": "10.00", "billingCycleDay": 3}]
    with pytest.raises(command_runner.InvalidArgument):
        as_tool(PERSON, "announcements_set-budget", {"budget": "10.00", "mode": "on"}, staff())
    with pytest.raises(command_runner.InvalidArgument):
        as_tool(PERSON, "announcements_set-budget", {}, staff())


# --- procedures ------------------------------------------------------------------------------------------------------------------------------

AUTOMATION = {"id": "daily-digest", "title": "Daily digest", "procedureKey": "digest", "responsibility": "digest", "trigger": {"kind": "schedule", "config": {}}, "enabled": True,
              "limits": {}, "runs": [{"runId": "r-2", "status": "completed", "outcome": "done", "startedAt": "2026-12-07T10:00:00Z"}, {"runId": "r-1", "status": "failed"}],
              "lastRun": {"runId": "r-2", "status": "completed", "outcome": "done", "startedAt": "2026-12-07T10:00:00Z", "cost": 1}, "outsideRuns": [], "outsideNotice": None}


def overview_client(**more):
    return Client(AutomationOverview=lambda variables: answered("automationOverview", {"state": "ready", "monitoring": "ready", "automations": [AUTOMATION]}), **more)


def test_procedures_list_and_run_use_the_site_api_signed_in_and_the_direct_path_on_the_iam_lane(monkeypatch):
    client = overview_client(RunAutomation=lambda variables: answered("runAutomation", {"state": "started", "automationId": "daily-digest", "key": "MANUAL#1"}))
    adapter = staff(client)
    listed = as_tool(AGENT, "procedures_list", {}, adapter)
    assert listed == {"procedures": [{"id": "daily-digest", "title": "Daily digest", "procedureKey": "digest", "responsibility": "digest", "trigger": "schedule", "enabled": True,
                                      "lastRun": {"runId": "r-2", "status": "completed", "outcome": "done", "startedAt": "2026-12-07T10:00:00Z"}}]}
    shown = as_tool(AGENT, "procedures_show", {"id": "daily-digest"}, adapter)["procedure"]
    assert shown["lastRun"]["runId"] == "r-2" and "runs" not in shown
    assert as_tool(AGENT, "procedures_runs-list", {"id": "daily-digest", "limit": 1}, adapter)["runs"][0]["runId"] == "r-2"
    with pytest.raises(command_runner.NotFound):
        as_tool(AGENT, "procedures_show", {"id": "missing"}, staff(Client(AutomationOverview=lambda v: answered("automationOverview", {"state": "empty", "automations": []}))))
    started = as_tool(AGENT, "procedures_run", {"id": "daily-digest", "input": {"day": "2026-12-07"}}, adapter)
    assert started["state"] == "started" and client.calls[-1][1] == {"automationId": "daily-digest", "input": '{"day": "2026-12-07"}'}
    with pytest.raises(command_runner.InvalidArgument):   # a dry run is the operator lane's
        as_tool(IAM_OPERATOR, "procedures_run", {"id": "daily-digest", "dryRun": True}, adapter)
    refused = overview_client(RunAutomation=lambda variables: answered("runAutomation", {"state": "refused", "reason": "this automation is disabled"}))
    with pytest.raises(command_runner.InvalidArgument, match="disabled"):
        as_tool(AGENT, "procedures_run", {"id": "daily-digest"}, staff(refused))

    from . import automations

    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    direct = []
    monkeypatch.setattr(automations, "automation_summary", lambda client, **options: direct.append(options) or {"state": "ready", "automations": [AUTOMATION]})
    monkeypatch.setattr(automations, "monitoring_reader_from_environment", lambda: "reader")
    iam = Client()
    assert as_tool(IAM_OPERATOR, "procedures_list", {}, staff(iam))["procedures"][0]["id"] == "daily-digest"
    assert direct == [{"automation_id": None}] and iam.calls == []
    # a hosted tool is never on the operator's lane, whatever the environment says
    assert as_tool(AGENT, "procedures_list", {}, staff(overview_client()))["procedures"]


def test_a_list_asks_for_the_summary_and_a_history_is_asked_for_once():
    client = overview_client()
    as_tool(AGENT, "procedures_list", {}, staff(client))
    assert len(client.calls) == 1 and 'view: "summary"' in client.calls[0][0], "a list never asks for the histories (PPY-52a02a)"
    client = overview_client()
    as_tool(AGENT, "procedures_runs-list", {"id": "daily-digest"}, staff(client))
    assert len(client.calls) == 1, "one history is one request to the site"


def test_show_run_lists_writes_and_says_why_when_it_cannot(monkeypatch):
    from . import automations

    row = {"id": "run-1", "runStatus": "completed", "startedAt": "2026-12-07T10:00:00Z", "output": {"result": {"writes": [{"kind": "rating_suggestion", "id": "story-1", "operation": "ratings_suggest", "stars": 4}]}}}
    monkeypatch.setattr(automations, "read_run", lambda client, run_id: dict(row) if run_id == "run-1" else ({**row, "runStatus": "failed"} if run_id == "run-2" else None))
    shown = as_tool(AGENT, "procedures_runs-show", {"run": "run-1"}, staff())["run"]
    assert shown["writes"] == [{"kind": "rating_suggestion", "id": "story-1", "operation": "ratings_suggest", "says": "Suggested 4 stars for story-1."}] and shown["writesNote"] is None
    assert shown["conduct"]["writes"][0]["says"] == "Suggested 4 stars for story-1." and shown["conduct"]["refused"] == []
    failed = as_tool(AGENT, "procedures_runs-show", {"run": "run-2"}, staff())["run"]
    assert failed["writes"] is None and "not completed" in failed["writesNote"]
    assert failed["conduct"]["writes"], "a run that did not complete still shows what it asked and wrote"
    with pytest.raises(command_runner.NotFound):
        as_tool(AGENT, "procedures_runs-show", {"run": "run-9"}, staff())


# --- monitors --------------------------------------------------------------------------------------------------------------------------------

def test_monitors_list_pages_each_section_and_show_finds_one_feed(monkeypatch):
    overview = {"state": "ready", "asOf": "2026-12-07T00:00:00Z", "router": {"mode": "live"}, "feeds": [{"id": "hn", "enabled": True}], "runs": [{"runId": "x"}],
                "autoAccept": [{"publicationId": "anth-us", "state": "active", "summary": "40 editor votes, bar 94%."}]}
    client = Client(MonitoringOverview=lambda v: answered("monitoringOverview", overview), MonitoringPage=lambda v: answered("monitoringPage", {"list": v["list"], "rows": [], "cursor": None}))
    adapter = staff(client)
    listed = as_tool(AGENT, "monitors_list", {}, adapter)
    assert listed == {"state": "ready", "asOf": "2026-12-07T00:00:00Z", "router": {"mode": "live"}, "feeds": [{"id": "hn", "enabled": True}],
                      "autoAccept": [{"publicationId": "anth-us", "state": "active", "summary": "40 editor votes, bar 94%."}]}
    for section, name in (("runs", "runs"), ("router-runs", "routerRuns"), ("items", "items"), ("email-submissions", "emailSubmissions"), ("classifier-status", "cyclotronStatus")):
        as_tool(AGENT, "monitors_list", {"section": section, "cursor": "c-1"}, adapter)
        assert client.calls[-1][1] == {"list": name, "cursor": "c-1", "filter": None, "scope": "publication"}
    as_tool(AGENT, "monitors_list", {"section": "email-submissions", "held": True, "scope": "all"}, adapter)
    assert client.calls[-1][1] == {"list": "emailSubmissions", "cursor": None, "filter": "held", "scope": "all"}
    with pytest.raises(command_runner.InvalidArgument):
        as_tool(AGENT, "monitors_list", {"section": "items", "held": True}, adapter)
    assert as_tool(AGENT, "monitors_show", {"id": "hn"}, adapter) == {"monitor": {"id": "hn", "enabled": True}}
    with pytest.raises(command_runner.NotFound):
        as_tool(AGENT, "monitors_show", {"id": "nope"}, adapter)
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", "iam")
    with pytest.raises(command_runner.Unavailable, match="login session"):
        as_tool(IAM_OPERATOR, "monitors_list", {}, adapter)


def test_monitors_pause_and_resume_send_only_the_named_change_through_the_data_api():
    sent = []
    client = Client(MonitorsChange=lambda variables: sent.append(variables) or answered("monitorsChange", {"publication": "old", "changed": []}))
    adapter = staff(client)
    as_tool(PERSON, "monitors_pause", {"publication": "old", "dryRun": True, "scope": "all"}, adapter)
    as_tool(PERSON, "monitors_resume", {"publication": "old", "monitor": "m1", "reason": "back"}, adapter)
    assert [(v["op"], json.loads(v["input"]), v["scope"]) for v in sent] == [
        ("pause-site", {"publication": "old", "dryRun": True}, "all"), ("resume-site", {"publication": "old", "monitor": "m1", "reason": "back"}, "publication")]


# --- assignments -----------------------------------------------------------------------------------------------------------------------------

def test_assignment_create_research_reporting_and_handoff(monkeypatch):
    from . import assignments_workflow

    made = []

    def create(kind):
        def run(client, options):
            made.append((kind, options))
            print("assignments\tcreate\tchatter")   # the library prints its own summary; the tool returns data
            return {"assignmentId": "assignment-1", "assignmentTypeKey": options.get("type") or f"{kind}.candidate", "queueKey": "q", "status": "open", "contentItemLineageId": "story-1"}
        return run

    monkeypatch.setattr(assignments_workflow, "create_research_assignment", create("research"))
    monkeypatch.setattr(assignments_workflow, "create_reporting_assignment", create("reporting"))
    handoffs = []
    monkeypatch.setattr(StaffReads, "_operation_handlers", fake_handlers(handoffs_request=lambda arguments, caller: handoffs.append(arguments) or Outcome({"assignment": {"id": "a-9"}}, "pub")))
    checked = []
    adapter = staff(_story_current=lambda principal, lineageId: checked.append(lineageId) or {})
    research = as_tool(AGENT, "assignments_create", {"story": "story-1", "kind": "research", "title": "Who owns the mill", "direction": "Start with the deed", "type": "research.multi", "priority": 70, "section": "news"}, adapter)
    assert research == {"assignment": {"id": "assignment-1", "assignmentTypeKey": "research.multi", "queueKey": "q", "status": "open", "title": "Who owns the mill", "itemLineageId": "story-1"}}
    kind, options = made[0]
    assert kind == "research" and options == {"title": "Who owns the mill", "content-item": "story-1", "actor-label": "agent:an-agent", "section": "news", "type": "research.multi", "priority": "70", "direction": "Start with the deed"}
    as_tool(PERSON, "assignments_create", {"story": "story-1", "kind": "reporting", "title": "Visit the site", "direction": "Photos"}, adapter)
    assert made[1][0] == "reporting" and made[1][1]["instructions"] == "Photos" and made[1][1]["actor-label"] == "Ada Editor" and checked == ["story-1", "story-1"]
    as_tool(AGENT, "assignments_create", {"story": "story-1", "kind": "handoff", "responsibility": "fact-checker", "direction": "Check the dates"}, adapter)
    assert handoffs == [{"story": "story-1", "responsibility": "fact-checker", "why": "Check the dates"}]
    for arguments in ({"story": "story-1", "kind": "research"}, {"story": "story-1", "kind": "handoff", "responsibility": "fact-checker"}):
        with pytest.raises(command_runner.InvalidArgument):
            as_tool(AGENT, "assignments_create", arguments, adapter)


def test_assignments_list_filters_by_status_type_queue_and_section_for_an_agent(monkeypatch):
    rows = [{"id": "a-1", "itemLineageId": "story-1", "status": "open", "assignmentTypeKey": "research.multi", "queueKey": "research:news", "sectionKey": "news"},
            {"id": "a-2", "itemLineageId": "story-1", "status": "done", "assignmentTypeKey": "research.multi", "queueKey": "research:news", "sectionId": "news"},
            {"id": "a-3", "itemLineageId": "story-1", "status": "open", "assignmentTypeKey": "reporting.candidate", "queueKey": "reporting:sport", "sectionKey": "sport"}]
    client = Client(StoryAssignments={"listAssignmentsByItemLineageAndCreatedAt": {"items": rows, "nextToken": None}})
    adapter = staff(client, _story_current=lambda principal, lineageId: {})

    def ids(**filters):
        return [row["id"] for row in as_tool(AGENT, "assignments_list", {"storyLineageId": "story-1", **filters}, adapter)["assignments"]]

    assert ids() == ["a-1", "a-2", "a-3"] and ids(status="open") == ["a-1", "a-3"] and ids(type="research.multi") == ["a-1", "a-2"]
    assert ids(queue="reporting:sport") == ["a-3"] and ids(section="news") == ["a-1", "a-2"] and ids(status="open", section="news") == ["a-1"]
    assert "queueKey sectionKey sectionId" in client.calls[0][0]


# --- reviews ---------------------------------------------------------------------------------------------------------------------------------

def review(identifier, **fields):
    return {"id": identifier, "subject": json.dumps({"type": "story", "id": "story-1"}), "mode": "hard_gate", "reason": "Approve publishing", "raisedBy": "someone", "raisedAt": "2026-12-07T10:00:00Z",
            "state": "open", "updatedAt": "2026-12-07T10:00:00Z", **fields}


def test_review_answer_records_a_person_as_a_person_and_an_agent_as_an_agent():
    updates = []

    def update(variables):
        updates.append(json.loads(variables["input"]["answer"])["by"])
        return {"updateReviewRequest": {"id": "review-1"}}

    for principal, expected in ((PERSON, "Ada Editor"), (AGENT, "agent:an-agent")):
        client = Client(ConditionalReview=update)
        client.records[("ReviewRequest", "review-1")] = review("review-1", mode="soft_review")
        adapter = staff(client, _story_current=lambda principal, lineageId: {})
        as_tool(principal, "reviews_answer", {"id": "review-1", "expectedRevision": "2026-12-07T10:00:00Z", "decision": "approve"}, adapter)
        assert updates[-1] == expected


def the_site_shows_today(principal, **arguments):
    return {"state": "ready"}


def today_refused_by_the_site_with(status_code, message):
    from .operator_errors import GraphQLRequestError

    def graphql_refuses(variables):
        raise GraphQLRequestError(message, status_code=status_code)

    return Client(TodayOverview=graphql_refuses)


THREE_OPEN_REVIEWS = ("rr-publish-1", "rr-2", "rr-3")


def site_with_three_open_reviews(monkeypatch, client=None, **named):
    from . import review_requests
    from .publish_gate import RAISED_BY

    rows = [review("rr-publish-1", raisedBy=RAISED_BY), review("rr-2", mode="soft_review"), review("rr-3", mode="flag")]
    monkeypatch.setattr(review_requests, "rows_in_state", lambda client, state: rows if state == "open" else [])
    return staff(client, _story_current=lambda principal, lineageId: {}, **named)


@pytest.mark.parametrize("editor_or_admin", [PERSON, AGENT])
def test_an_editor_or_admin_of_the_site_lists_its_open_reviews_with_no_subject(monkeypatch, editor_or_admin):
    adapter = site_with_three_open_reviews(monkeypatch, today=the_site_shows_today)
    everything_open = as_tool(editor_or_admin, "reviews_list", {"state": "open"}, adapter)
    assert sorted(row["id"] for row in everything_open["reviews"]) == sorted(THREE_OPEN_REVIEWS)
    open_flags = as_tool(editor_or_admin, "reviews_list", {"kind": "flag", "state": "open"}, adapter)
    assert [row["id"] for row in open_flags["reviews"]] == ["rr-3"]
    with pytest.raises(command_runner.InvalidArgument, match="subjectType"):   # a subject id still needs its type
        as_tool(editor_or_admin, "reviews_list", {"subjectId": "story-1"}, adapter)


def test_the_role_that_lets_a_caller_list_every_review_is_the_sites_answer_to_today_not_the_callers_claims(monkeypatch):
    asked = []
    adapter = site_with_three_open_reviews(monkeypatch, today=lambda principal, **arguments: asked.append(principal) or {"state": "ready"})
    as_tool(PERSON, "reviews_list", {"state": "open"}, adapter)
    assert asked == [PERSON]
    asked.clear()
    as_tool(PERSON, "reviews_list", {"subjectType": "story", "subjectId": "story-1"}, adapter)
    assert asked == []   # a caller who names a record is not checked against Today, as before


@pytest.mark.parametrize("caller, the_sites_refusal", [
    ("a curator", (403, "Not Authorized to access todayOverview on type Query")),
    ("a signed-in account with no group", (401, "Unauthorized")),
    ("a delegated token without the editor role", (403, "Not Authorized to access todayOverview on type Query")),
    ("an outside token", (401, "UnauthorizedException")),
    ("an editor of another tenant", (403, "forbidden: the token names another tenant")),
])
def test_a_caller_the_site_does_not_show_today_must_still_name_a_record(monkeypatch, caller, the_sites_refusal):
    adapter = site_with_three_open_reviews(monkeypatch, client=today_refused_by_the_site_with(*the_sites_refusal))
    for arguments in ({}, {"state": "open"}, {"kind": "flag"}, {"mode": "soft_review"}):
        with pytest.raises(command_runner.InvalidArgument, match="Missing required argument: subjectType"):
            as_tool(PERSON, "reviews_list", arguments, adapter)
    scoped = as_tool(PERSON, "reviews_list", {"kind": "soft-review", "subjectType": "story", "subjectId": "story-1"}, adapter)
    assert [row["id"] for row in scoped["reviews"]] == ["rr-2"]


def test_a_site_that_cannot_answer_today_shows_nobody_every_review(monkeypatch):
    def today_is_unreachable(principal, **arguments):
        raise command_runner.Unavailable("Today could not be read.")

    adapter = site_with_three_open_reviews(monkeypatch, today=today_is_unreachable)
    with pytest.raises(command_runner.InvalidArgument, match="Missing required argument: subjectType"):
        as_tool(PERSON, "reviews_list", {"state": "open"}, adapter)


def test_reading_a_review_returns_the_links_that_say_what_it_asks_about(monkeypatch):
    from . import review_requests

    links_of_the_weekly_records_review = [{"label": "river-ai/River-1-Base (reference-1)", "url": "https://huggingface.co/river-ai/River-1-Base"}]
    rows = [review("rr-monitor-records-shipped-2026-w53", mode="soft_review", subject=json.dumps({"type": "batch", "id": "monitor-records-shipped-2026-W53"}),
                   links=json.dumps(links_of_the_weekly_records_review))]
    monkeypatch.setattr(review_requests, "rows_in_state", lambda client, state: rows if state == "open" else [])
    adapter = staff(_story_current=lambda principal, lineageId: {}, today=the_site_shows_today)
    listed = as_tool(AGENT, "reviews_list", {"state": "open"}, adapter)
    assert listed["reviews"][0]["links"] == links_of_the_weekly_records_review
    printed = review_requests.review_lines(review_requests.read_review(rows[0]))
    assert "link\triver-ai/River-1-Base (reference-1)\thttps://huggingface.co/river-ai/River-1-Base" in printed


def test_a_soft_review_of_a_batch_is_refused_when_it_names_nothing():
    from . import review_requests

    with pytest.raises(review_requests.ReviewError, match="names what it asks about"):
        review_requests.raise_review(Client(), subject={"type": "batch", "id": "ratings-2026-11-27"}, mode="soft_review", reason="1 rating suggested", raised_by="agent:rate")


def test_reviews_list_kind_filters_publish_approvals_and_lists_handoffs(monkeypatch):
    from . import review_requests
    from .publish_gate import RAISED_BY

    rows = [review("rr-publish-1", raisedBy=RAISED_BY), review("rr-2", mode="soft_review"), review("rr-3", mode="flag")]
    monkeypatch.setattr(review_requests, "rows_in_state", lambda client, state: rows if state == "open" else [])
    adapter = staff(_story_current=lambda principal, lineageId: {})
    approvals = as_tool(AGENT, "reviews_list", {"kind": "publish-approval", "state": "open"}, adapter)
    assert [row["id"] for row in approvals["reviews"]] == ["rr-publish-1"]
    soft = as_tool(AGENT, "reviews_list", {"kind": "soft-review", "subjectType": "story", "subjectId": "story-1"}, adapter)
    assert [row["id"] for row in soft["reviews"]] == ["rr-2"]
    with pytest.raises(command_runner.InvalidArgument):
        as_tool(AGENT, "reviews_list", {"kind": "flag", "mode": "flag", "subjectType": "story", "subjectId": "story-1"}, adapter)
    with pytest.raises(command_runner.InvalidArgument):   # a kind other than publish-approval still names its record
        as_tool(AGENT, "reviews_list", {"kind": "flag"}, adapter)
    adapter.assignments_list = lambda principal, storyLineageId: {"assignments": [{"id": "a-1", "assignmentTypeKey": "responsibility.fact-checker"}, {"id": "a-2", "assignmentTypeKey": "research.multi"}]}
    handoffs = as_tool(AGENT, "reviews_list", {"kind": "handoff", "subjectType": "story", "subjectId": "story-1"}, adapter)
    assert handoffs == {"reviews": [], "handoffs": [{"id": "a-1", "assignmentTypeKey": "responsibility.fact-checker", "responsibility": "fact-checker"}]}
    with pytest.raises(command_runner.InvalidArgument):
        as_tool(AGENT, "reviews_list", {"kind": "handoff"}, adapter)


def test_a_refused_monitor_change_says_why_and_lists_every_problem():
    problems = ["binding.accountId is needed", "xRead.connectionFunction is the name of the site's X connection function"]
    refused = Client(MonitorsChange=lambda variables: answered("monitorsChange", {"error": "invalid", "message": "The settings were refused: 2 problems.", "problems": problems}))
    with pytest.raises(command_runner.InvalidArgument) as error:
        as_tool(PERSON, "monitors_create", {"id": "news-mom", "type": "x-news"}, staff(refused))
    assert "The settings were refused: 2 problems." in str(error.value.message)
    assert all(problem in error.value.message for problem in problems)


def test_a_missing_monitor_is_not_found_with_the_sites_words():
    missing = Client(MonitorsRead=lambda variables: answered("monitorsRead", {"error": "not_found", "message": "There is no monitor nope.", "problems": []}))
    with pytest.raises(command_runner.NotFound) as error:
        as_tool(PERSON, "monitors_status", {"id": "nope"}, staff(missing))
    assert "There is no monitor nope." in error.value.message


def test_monitors_run_mode_from_the_command_line_is_sent_as_a_list_of_modes():
    sent = []

    def changed(variables):
        sent.append(json.loads(variables["input"]))
        return answered("monitorsChange", {"monitor": {"id": "news-mom"}, "changed": ["run"]})

    as_tool(PERSON, "monitors_run", {"id": "news-mom", "mode": "sections"}, staff(Client(MonitorsChange=changed)))
    assert sent[0]["modes"] == ["sections"]


class SmallRoster:
    ENDPOINT = "https://aaaaaaaaaaaaaaaaaaaaaaaaaa.appsync-api.us-east-1.amazonaws.com/graphql"

    def __init__(self):
        self.rows = {("feed-mine", "CONFIG#router"): {"publications": [{"publicationId": "mine", "appsyncEndpoint": self.ENDPOINT}]}}

    def get(self, monitor_id, sk):
        return self.rows.get((monitor_id, sk))

    def put(self, monitor_id, sk, record):
        self.rows[(monitor_id, sk)] = record


def test_every_answer_of_monitors_prime_rubric_gets_through_the_adapter_and_is_not_shown_as_unavailable():
    from . import monitor_settings

    answers = {"ready": {"rubric": "Synthetic rubric for tests.", "characters": 27, "fingerprint": "abc", "wouldSend": True, "state": "ready"},
               "no_rubric": {"rubric": "", "characters": 0, "fingerprint": "e3b0", "wouldSend": False, "state": "no_rubric"},
               "sent": {"rubric": "r", "state": "sent", "outcome": "filled", "revision": 4},
               "unchanged": {"rubric": "r", "state": "unchanged"},
               "rubric_learned": {"rubric": "r", "state": "rubric_learned", "outcome": "hint", "revision": 5},
               "needs_writing": {"state": "needs_writing"}, "working": {"state": "working"}}
    for name, from_function in answers.items():
        caller = monitor_settings.Caller(("admin",), SmallRoster.ENDPOINT, "person")
        reply = monitor_settings.handle(SmallRoster(), caller, "prime-rubric", {"id": "feed-mine", "send": name in ("sent", "unchanged", "rubric_learned"), "reason": "why"},
                                        invoke_prime_rubric=lambda event, wait=True, _answer=from_function: _answer)
        assert "state" not in reply, name
        client = Client(MonitorsChange=lambda variables, _reply=reply: answered("monitorsChange", _reply))
        shown = as_tool(PERSON, "monitors_prime-rubric", {"id": "feed-mine"}, staff(client))
        assert shown["publication"] == "mine" and ("rubricState" in shown) == ("state" in from_function), name
        if name in ("needs_writing", "working"):
            assert shown["rubricState"] == "writing" and "rubric" not in shown
