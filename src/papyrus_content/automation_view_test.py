"""The automation-view function runs the field Amplify names: `runAutomation` is never answered with the overview."""
from papyrus_content.appsync_event import NO_OPERATION_MESSAGE, amplify_function_event, user_pool_identity
from papyrus_content.automation_view import handle


def test_run_automation_is_the_field_amplify_names():
    editor = user_pool_identity("edie", ["editor"])
    assert handle(amplify_function_event("Mutation", "runAutomation", {}, editor), env={}) == {"error": "bad_request"}


def test_a_request_naming_no_field_says_so():
    event = amplify_function_event("Query", "automationOverview", {}, user_pool_identity("edie", ["editor"]))
    del event["fieldName"]
    assert handle(event, env={}) == {"error": "bad_request", "message": NO_OPERATION_MESSAGE}


class ListClient:
    """The site's records and one batched read of the newest runs. Anything else a list asked for would be an AttributeError."""

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def list_records(self, model):
        self.calls.append(("list", model))
        if self.fail:
            raise RuntimeError("the table did not answer")
        return [{"id": f"agent-{number}", "title": f"Agent {number}", "procedureKey": f"agent-{number}", "enabled": True, "trigger": {"kind": "event", "config": {}}} for number in range(9)]

    def newest_procedure_runs(self, ids):
        self.calls.append(("newest", len(ids)))
        return {"agent-3": {"id": "run-7", "runStatus": "completed", "outcome": "acted", "requestedAt": "2026-12-22T10:00:00Z"}}


def no_reader():
    raise AssertionError("a list never opens the monitoring table")


def summary(client, **arguments):
    event = amplify_function_event("Query", "automationOverview", {"view": "summary", **arguments}, user_pool_identity("edie", ["editor"]))
    return handle(event, env={}, client_factory=lambda: client, reader_factory=no_reader)


def test_a_list_of_nine_procedures_is_two_reads_and_no_history():
    client = ListClient()
    answer = summary(client)
    assert client.calls == [("list", "Automation"), ("newest", 9)]
    assert answer["state"] == "ready" and len(answer["automations"]) == 9
    by_id = {row["id"]: row for row in answer["automations"]}
    assert by_id["agent-3"]["lastRun"]["status"] == "completed" and by_id["agent-3"]["lastRun"]["startedAt"] == "2026-12-22T10:00:00Z"
    assert by_id["agent-1"]["lastRun"] is None and "runs" not in by_id["agent-1"]


def test_a_list_that_fails_says_unavailable_and_an_unknown_view_is_refused():
    assert summary(ListClient(fail=True)) == {"state": "unavailable"}
    event = amplify_function_event("Query", "automationOverview", {"view": "everything"}, user_pool_identity("edie", ["editor"]))
    assert handle(event, env={}, client_factory=ListClient)["error"] == "bad_request"
