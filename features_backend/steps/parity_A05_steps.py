"""Steps for features_backend/references/parity-a05.feature: references retire-citation-stubs on a fake site. No network, login or AWS."""
import copy

from behave import given, then, when

from papyrus_content.command_registry import BY_PATH
from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.parity.probe import Recorder, poisoned_world
from papyrus_content.reference_citation_stubs import RETIRED_BY, STUB_CHANGE_REASON, STUB_CREATED_BY, STUB_STATUS_REASON

CORPUS_ID = "knowledge-corpus-example"
VERB = BY_PATH[("references", "retire-citation-stubs")]
ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_PERSON = Principal("staff", "ed@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")


def _stub(name):
    return {"id": f"{name}-v1", "lineageId": name, "versionNumber": 1, "versionState": "current", "corpusId": CORPUS_ID, "changeReason": STUB_CHANGE_REASON,
            "curationStatus": "pending", "curationStatusKey": f"{CORPUS_ID}#pending", "curationStatusUpdatedBy": STUB_CREATED_BY,
            "curationStatusReason": STUB_STATUS_REASON, "curationStatusUpdatedAt": "2026-10-01T00:00:00Z", "createdAt": "2026-10-01T00:00:00Z",
            "sourceUri": f"https://example.org/{name}", "inboundCitationCount": 0, "newsroomFeedKey": "references", "reviewedFeedKey": None}


class _Site:
    tenant_id = None

    def __init__(self):
        self.rows = {row["id"]: row for row in (_stub("a"), _stub("b"))}
        self.writes = []

    def list_by_index(self, index, key):
        return [copy.deepcopy(row) for row in self.rows.values() if f"{row['corpusId']}#{row['curationStatus']}" == key]

    def update_record(self, model, payload):
        self.writes.append(payload)
        self.rows[payload["id"]].update(payload)


def _run(context, principal, admin, arguments):
    staff = StaffReads(client=context.site)
    staff.site_admin = admin
    context.recorder = Recorder()
    context.error = None
    with poisoned_world(context.recorder):
        try:
            context.answer = run_command(principal, VERB, arguments, staff=staff)
        except (ToolForbidden, InvalidArgument) as error:
            context.error = error


@given("a site that holds two citation stubs")
def step_site(context):
    context.site = _Site()


@when("an admin person runs references retire-citation-stubs for the corpus")
def step_admin_runs(context):
    _run(context, ADMIN_PERSON, True, {"corpusKey": "example"})


@when("an admin person runs references retire-citation-stubs as a dry run")
def step_admin_dry_run(context):
    _run(context, ADMIN_PERSON, True, {"corpusKey": "example", "dryRun": True})


@when("an editor runs references retire-citation-stubs for the corpus")
def step_editor_runs(context):
    _run(context, EDITOR_PERSON, False, {"corpusKey": "example"})


@when("an admin's agent runs references retire-citation-stubs without an instruction")
def step_agent_runs(context):
    _run(context, ADMIN_AGENT, True, {"corpusKey": "example"})


@then("both stubs are archived by the machine")
def step_archived(context):
    assert context.error is None and all(row["curationStatusUpdatedBy"] == RETIRED_BY for row in context.site.rows.values())


@then("no AWS call was made")
def step_no_aws(context):
    assert context.recorder.aws_calls == []


@then("no stub is written")
def step_nothing_written(context):
    assert context.site.writes == []


@then("the call is refused for the admin group and nothing is written")
def step_refused(context):
    assert isinstance(context.error, ToolForbidden) and "admin group" in str(context.error) and context.site.writes == []


@then("the call asks for the instruction and its quote")
def step_asks(context):
    assert isinstance(context.error, InvalidArgument) and "--on-instruction-of and --quote" in str(context.error)
