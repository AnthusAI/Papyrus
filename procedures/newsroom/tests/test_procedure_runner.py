"""Cloud procedure runner, site procedure registration, and monitor-triggered procedure runs."""
import json
from pathlib import Path

import pytest

from papyrus_content.agent_policy import PersonStart
from papyrus_content import model_attachments, procedure_runner as pr, run_bodies, site_procedures as sp
from papyrus_content.run_bodies_fakes import MemoryRunBodies
from papyrus_content.monitoring_cloud import DynamoStore
from papyrus_content.monitoring_router import Router, RouterStore, run_router, validate_router_config

from test_monitoring_router import ENDPOINT, Delivery, FakeTable
from test_monitoring_ttab import NOW, collected_table, direct_router_config

PROCEDURE = """Procedure {
    input = {
        proceeding = field.string{required = true, description = "Proceeding number"},
        opinion_url = field.string{required = true},
        corpus = field.string{default = "knowledge-corpus-example"}
    },
    output = {
        title = field.string{required = true}
    },
    function(input)
        return {title = input.proceeding}
    end
}
"""
PROCEDURE_WITH_SKILL = PROCEDURE.replace("Procedure {", """analyst = Agent {
    provider = "openai",
    model = "gpt-6-luna",
    system_prompt = "Follow the skill.",
    skills = {".claude/skills/example-skill"},
    skills_mode = "full"
}

Procedure {""")
KEY_PARAMETER = "/amplify/shared/app123/OPENAI_API_KEY"
TRIGGER = {"procedureKey": "distinctive.ttab.ruling-analysis",
           "input": {"proceeding": "{sourceIdPrefix}", "opinion_url": "{documentUrl}"}}
#: Where the site's agent policy is: a publication that starts procedures must name both (the runner refuses a wake without them).
SITE_POLICY = {"tenantId": "distinctive", "siteBucket": "distinctive-storage-bucket"}


# --- monitor triggers --------------------------------------------------------------------------------

class TriggerTable(FakeTable):
    def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, ExpressionAttributeNames=None, **_):
        item = self.items[(Key["pk"], Key["sk"])]
        for assignment in UpdateExpression.removeprefix("SET ").split(", "):
            name, value = assignment.split(" = ")
            item[(ExpressionAttributeNames or {}).get(name, name)] = ExpressionAttributeValues[value]



class SiteWithTheTtabAutomation:
    """A site's AppSync client whose Automation records govern the named procedures' triggers of the distinctive publication on the ttab monitor."""

    def __init__(self, procedure_keys=(TRIGGER["procedureKey"],)):
        self.procedure_keys = procedure_keys

    def list_records(self, model):
        return [{"id": "distinctive.ttab" if index == 0 else f"distinctive.ttab.{index}", "enabled": True, "procedureKey": key,
                 "trigger": json.dumps({"kind": "monitor", "config": {"monitorId": "ttab", "publicationId": "distinctive"}}),
                 "limits": json.dumps({"timeoutSeconds": 840, "maxConcurrent": 5})} for index, key in enumerate(self.procedure_keys)]


def triggered_table(**publication):
    table = TriggerTable()
    table.items.update(collected_table().items)
    distinctive = {"publicationId": "distinctive", "site": "distinctive-mark.com", "appsyncEndpoint": ENDPOINT,
                   "openaiKeyParameter": KEY_PARAMETER, "procedureTriggers": [TRIGGER], **SITE_POLICY, **publication}
    table.put_item(direct_router_config(publications=[distinctive]))
    return table


def route(table, delivery, started, now=NOW + 60, procedure_keys=(TRIGGER["procedureKey"],)):
    return run_router(RouterStore(table), "ttab", now=now, cyclotron=None, deliver=delivery,
                      appsync=lambda endpoint, tenant=None: SiteWithTheTtabAutomation(procedure_keys), start_procedure=started.append,
                      context_receipt=lambda client, publication: {"contextHash": "h", "reason": None})


def test_triggers_need_no_key_parameter_and_only_known_placeholders():
    base = {"publicationId": "distinctive", "site": "d.example", "appsyncEndpoint": ENDPOINT, "procedureTriggers": [TRIGGER], **SITE_POLICY}
    assert validate_router_config(direct_router_config(publications=[base]))["publications"][0]["procedureTriggers"] == [TRIGGER]
    bad = {**base, "openaiKeyParameter": KEY_PARAMETER,
           "procedureTriggers": [{"procedureKey": "k", "input": {"proceeding": "{secret}"}}]}
    with pytest.raises(ValueError, match="input proceeding"):
        validate_router_config(direct_router_config(publications=[bad]))
    good = validate_router_config(direct_router_config(publications=[{**base, "openaiKeyParameter": KEY_PARAMETER}]))
    assert good["publications"][0]["procedureTriggers"] == [TRIGGER]


@pytest.mark.parametrize("missing", ["tenantId", "siteBucket"])
def test_triggers_need_the_site_policy_location_or_the_config_is_refused(missing):
    """The runner refuses a wake that does not say where the site's agent policy is (no_site_policy), so a trigger without it is refused up front."""
    entry = {"publicationId": "distinctive", "site": "d.example", "appsyncEndpoint": ENDPOINT, "procedureTriggers": [TRIGGER],
             "openaiKeyParameter": KEY_PARAMETER, **SITE_POLICY}
    entry.pop(missing)
    with pytest.raises(ValueError, match=f"no {missing}.*no_site_policy"):
        validate_router_config(direct_router_config(publications=[entry]))
    without_triggers = {key: value for key, value in entry.items() if key != "procedureTriggers"}
    assert validate_router_config(direct_router_config(publications=[without_triggers]))["publications"][0]["procedureTriggers"] == []


def test_a_new_reference_starts_its_procedure_once_with_mapped_input():
    table, delivery, started = triggered_table(), Delivery(), []

    first = route(table, delivery, started)
    router = Router(RouterStore(table), validate_router_config(table.items[("MONITOR#ttab", "CONFIG#router")]),
                    monitor_id="ttab", now=NOW + 120, run_id="run-2", cyclotron=None, appsync=lambda e, tenant=None: SiteWithTheTtabAutomation(),
                    start_procedure=started.append)
    disc = DynamoStore._clean(table.by_prefix("DISC#97752244-EXA_26#")[0])
    router.start_procedures(router.publications["distinctive"], disc, {"referenceId": "reference-again"})
    second = {"counts": router.counts}
    assert first["counts"]["proceduresStarted"] == 2 and second["counts"]["proceduresStarted"] == 0
    assert len(started) == 2
    wemby = next(request for request in started if request["trigger"]["sourceId"] == "97752244-EXA_26")
    assert wemby["input"] == {"proceeding": "97752244", "opinion_url":
                              "https://ttab-reading-room.uspto.gov/ttab-document//legal-proceeding/97752244/decision/EXA_26.pdf"}
    assert "openaiKeyParameter" not in wemby and wemby["procedureKey"] == TRIGGER["procedureKey"]
    row = table.by_prefix("TRIGGER#distinctive#distinctive.ttab.ruling-analysis#97752244-EXA_26")[0]
    assert row["status"] == "started" and wemby["trigger"]["sk"] == row["sk"]


def test_a_reused_reference_does_not_start_a_procedure():
    table, started = triggered_table(), []

    class ReusingDelivery(Delivery):
        def __call__(self, *args):
            return {**super().__call__(*args), "referenceReused": True}

    result = route(table, ReusingDelivery(), started)

    assert started == [] and result["counts"]["procedureNotTriggered"] == 2 and result["counts"]["delivered"] == 2
    assert {row["status"] for row in table.by_prefix("TRIGGER#")} == {"notTriggered"}


def test_a_failed_start_is_recorded_and_never_fails_the_delivery():
    table, delivery = triggered_table(), Delivery()

    def unavailable(request):
        raise RuntimeError("lambda throttled")

    result = run_router(RouterStore(table), "ttab", now=NOW + 60, cyclotron=None, deliver=delivery,
                        appsync=lambda endpoint, tenant=None: SiteWithTheTtabAutomation(), start_procedure=unavailable,
                        context_receipt=lambda client, publication: {"contextHash": "h", "reason": None})

    assert result["counts"]["delivered"] == 2 and result["counts"]["procedureStartFailed"] == 2
    assert result["counts"]["routed"] == 2
    assert {row["status"] for row in table.by_prefix("TRIGGER#")} == {"startFailed"}


# --- the runner --------------------------------------------------------------------------------------

class NewsroomClient(MemoryRunBodies):
    """The newsroom as the runner sees it. A run's output and error are its stored body (run_bodies_fakes.py): ``stored_body(run_id)`` reads it."""

    def __init__(self, *, status="published", source="attachment://code.tac", skills=()):
        self.keep_run_bodies()
        self.version = {"id": "version-1", "status": status, "isCurrent": True, "versionNumber": 1, "tactusSource": source}
        self.attachments = [{"id": "a-code", "role": "code", "sortKey": "code", "status": "active", "body": PROCEDURE.encode()}]
        self.attachments = [{"id": f"a-{n}", "role": "code", "sortKey": f"skill:{path}", "status": "active", "body": body}
                            for n, (path, body) in enumerate(skills)] + self.attachments
        self.started, self.updates = [], []

    def graphql(self, query, variables):
        if "getNewsroomProcedureDefinition" in query:
            return {"getNewsroomProcedureDefinition": json.dumps(
                {"id": "procedure-1", "enabled": True, "currentVersionId": "version-1", "currentVersion": self.version})}
        if "startNewsroomProcedureRun" in query:
            self.started.append(variables)
            return {"startNewsroomProcedureRun": json.dumps({"ok": True, "runId": "run-1", "duplicate": False, "procedureVersionId": "version-1"})}
        if "updateProcedureRun" in query:
            self.updates.append(variables["input"])
            return {"updateProcedureRun": variables["input"]}
        raise AssertionError(query)

    def list_by_index(self, index, key, limit=100):
        assert index == "modelAttachmentsByOwnerRoleAndSortKey"
        if key != "version-1":
            return super().list_by_index(index, key, limit=limit)   # a run's stored body
        return self.attachments

    def stored_body(self, run_id):
        return run_bodies.read_run_body(self, run_id)


@pytest.fixture(autouse=True)
def attachment_bodies(monkeypatch):
    monkeypatch.setattr(model_attachments, "download_attachment_buffer", lambda client, entry, **_: entry["body"])


REQUEST = {"appsyncEndpoint": ENDPOINT, "procedureKey": "distinctive.ttab.ruling-analysis",
           "wakeKey": "distinctive.ttab|manual|request-1",
           "openaiKeyParameter": KEY_PARAMETER, "input": {"proceeding": "97752244", "opinion_url": "https://x/a.pdf"}}


def test_the_runner_materializes_skills_records_the_run_and_its_output(tmp_path):
    client = NewsroomClient(skills=[(".claude/skills/example-skill/SKILL.md", b"# Example")])
    seen = {}

    def execute(workdir, source_path, inputs, *, timeout_seconds, environment):
        seen.update(skill=(workdir / ".claude/skills/example-skill/SKILL.md").read_text(), source=source_path.read_text(),
                    inputs=inputs, timeout=timeout_seconds)
        return {"success": True, "output": {"title": "Wemby"}, "seconds": 42}

    result = pr.run_procedure_request(REQUEST, policy=PersonStart(), client=client, execute=execute, seconds_available=900,
                                      environment={}, workroot=tmp_path)

    assert result == {"runId": "run-1", "procedureKey": REQUEST["procedureKey"], "wakeKey": REQUEST["wakeKey"], "versionId": "version-1",
                      "runStatus": "completed", "outcome": "acted", "outcomeReason": None, "seconds": 42, "error": None, "costUsd": None, "costRecorded": False,
                      "responsibility": None, "spend": None, "usageReported": False, "output": {"title": "Wemby"}}
    assert seen["skill"] == "# Example" and "Procedure {" in seen["source"] and seen["timeout"] == 840
    assert json.loads(client.started[0]["input"])["__papyrusExecutionMode"] == "external_cli"
    assert client.updates[0]["runStatus"] == "completed" and client.stored_body("run-1")["output"] == {"title": "Wemby"}
    assert not {"input", "normalizedInput", "output", "error"} & set(client.updates[0]), "the run's row holds no body"
    assert "title: Wemby" in client.updates[0]["resultSummary"]
    assert list(tmp_path.iterdir()) == []


def run_with(request, outcome, *, client=None, seconds_available=900, tmp_path=None, **kwargs):
    client = client or NewsroomClient()
    seen = {}

    def execute(workdir, source_path, inputs, *, timeout_seconds, environment):
        seen["timeout"] = timeout_seconds
        return outcome

    result = pr.run_procedure_request({**REQUEST, **request}, policy=PersonStart(), client=client, execute=execute, seconds_available=seconds_available,
                                      environment={}, workroot=tmp_path, **kwargs)
    return result, client, seen


@pytest.mark.parametrize("requested, available, expected", [
    (None, 900, 840),        # no limit in the request: what the Lambda has left, less the recording margin (as before)
    (300, 900, 300),         # the automation's timeout is shorter
    (5000, 900, 840),        # asked for more than the Lambda has: capped at the Lambda's limit
    (840, 400, 340),         # the Lambda's own remaining time still wins
])
def test_the_automations_timeout_is_the_childs_deadline_capped_at_the_lambdas_limit(tmp_path, requested, available, expected):
    request = {} if requested is None else {"timeoutSeconds": requested}
    _, _, seen = run_with(request, {"success": True, "output": {}, "seconds": 1}, seconds_available=available, tmp_path=tmp_path)
    assert seen["timeout"] == expected


@pytest.mark.parametrize("bad", [0, -5, "300", True, 1.5])
def test_a_timeout_that_is_not_a_positive_whole_number_is_not_runnable(bad):
    with pytest.raises(pr.ProcedureNotRunnable, match="timeoutSeconds"):
        pr.validate_request({**REQUEST, "timeoutSeconds": bad})


CALLS = [{"agent": "analyst", "model": "gpt-6-luna", "provider": "openai", "promptTokens": 100_000, "completionTokens": 10_000, "cachedTokens": 0},
         {"agent": "analyst", "model": "gpt-6-luna", "provider": "openai", "promptTokens": 100_000, "completionTokens": 0, "cachedTokens": 50_000}]


def test_the_usage_and_an_estimated_cost_are_stored_on_the_procedure_run(tmp_path):
    result, client, _ = run_with({}, {"success": True, "output": {"title": "x"}, "seconds": 5, "usage": CALLS}, tmp_path=tmp_path)
    update = client.updates[0]
    assert update["costUsd"] == pytest.approx(0.015 + 0.0055) and result["costUsd"] == pytest.approx(0.0205) and result["costRecorded"] is True
    usage = json.loads(update["usage"])
    assert (usage["calls"], usage["promptTokens"], usage["completionTokens"], usage["complete"]) == (2, 200_000, 10_000, True)
    assert usage["models"] == {"gpt-6-luna": 2} and usage["perCall"] == CALLS


def test_the_tools_used_are_stored_by_name_and_count_without_arguments(tmp_path):
    tools = ["papyrus_story_version", {"name": "papyrus_fetch_pdf_text", "args": {"url": "https://x.test/secret"}}, "papyrus_story_version", {"x": 1}]
    _, client, _ = run_with({}, {"success": True, "output": {}, "usage": CALLS, "toolsUsed": tools}, tmp_path=tmp_path)
    usage = json.loads(client.updates[0]["usage"])
    assert usage["toolsUsed"] == {"papyrus_story_version": 2, "papyrus_fetch_pdf_text": 1} and "secret" not in json.dumps(usage)


def test_a_run_with_tools_but_no_model_call_stores_only_the_tools(tmp_path):
    result, client, _ = run_with({}, {"success": True, "output": {}, "usage": [], "toolsUsed": ["papyrus_story_version"]}, tmp_path=tmp_path)
    assert json.loads(client.updates[0]["usage"]) == {"toolsUsed": {"papyrus_story_version": 1}}
    assert client.updates[0]["costUsd"] is None and result["costRecorded"] is False


def test_a_failed_run_still_records_the_cost_of_the_calls_it_made(tmp_path):
    result, client, _ = run_with({}, {"success": False, "error": "boom", "usage": CALLS[:1]}, tmp_path=tmp_path)
    assert result["runStatus"] == "failed" and client.updates[0]["runStatus"] == "failed" and client.updates[0]["costUsd"] == pytest.approx(0.015)


def test_an_unpriced_model_is_recorded_as_usage_without_a_cost(tmp_path):
    odd = [{**CALLS[0], "model": "mystery-1"}]
    result, client, _ = run_with({}, {"success": True, "output": {}, "usage": odd}, tmp_path=tmp_path)
    usage = json.loads(client.updates[0]["usage"])
    assert client.updates[0]["costUsd"] is None and usage["complete"] is False and usage["unpricedModels"] == ["mystery-1"]
    assert result["costRecorded"] is True and result["costUsd"] is None


def test_a_run_with_no_model_call_and_no_tool_sends_no_usage_fields(tmp_path):
    _, client, _ = run_with({}, {"success": True, "output": {}, "usage": []}, tmp_path=tmp_path)
    assert "usage" not in client.updates[0] and "costUsd" not in client.updates[0]


def test_a_backend_without_the_usage_fields_still_gets_the_outcome(tmp_path):
    class OldBackend(NewsroomClient):
        def graphql(self, query, variables):
            if "updateProcedureRun" in query and "usage" in variables["input"]:
                raise RuntimeError("Validation error: The variables input contains a field name 'usage' that is not defined")
            return super().graphql(query, variables)
    client = OldBackend()
    result, _, _ = run_with({}, {"success": True, "output": {"title": "x"}, "usage": CALLS}, client=client, tmp_path=tmp_path)
    assert result["runStatus"] == "completed" and result["costRecorded"] is False and result["costUsd"] == pytest.approx(0.0205)
    assert client.updates[0]["runStatus"] == "completed" and "usage" not in client.updates[0]


def test_a_failure_to_record_that_is_not_about_usage_still_raises(tmp_path):
    class Down(NewsroomClient):
        def graphql(self, query, variables):
            if "updateProcedureRun" in query:
                raise RuntimeError("AppSync is down")
            return super().graphql(query, variables)
    with pytest.raises(RuntimeError, match="down"):
        run_with({}, {"success": True, "output": {}}, client=Down(), tmp_path=tmp_path)


def test_the_trigger_row_names_its_run_while_it_runs_and_a_failure_to_say_so_does_not_stop_the_run(tmp_path):
    seen = []
    result, _, _ = run_with({}, {"success": True, "output": {}}, run_started=seen.append, tmp_path=tmp_path)
    assert seen == ["run-1"] and result["runStatus"] == "completed"

    def failing(run_id):
        raise RuntimeError("AccessDenied")
    result, _, _ = run_with({}, {"success": True, "output": {}}, run_started=failing, tmp_path=tmp_path)
    assert result["runStatus"] == "completed"


def test_record_trigger_run_marks_the_row_running_with_the_run_id():
    table = TriggerTable()
    table.put_item({"pk": "MONITOR#ttab", "sk": "MANUAL#a#1", "status": "starting"})
    pr.record_trigger_run(table, {"pk": "MONITOR#ttab", "sk": "MANUAL#a#1"}, "run-7")
    row = table.items[("MONITOR#ttab", "MANUAL#a#1")]
    assert row["status"] == "running" and row["runId"] == "run-7" and row["runStartedAt"].endswith("Z")
    pr.record_trigger_run(None, {"pk": "p", "sk": "s"}, "run-8")           # no table: nothing to do
    pr.record_trigger_run(table, None, "run-8")                            # no trigger: nothing to do


def test_name_trigger_run_sets_only_the_run_id_and_leaves_the_status_alone():
    table = TriggerTable()
    table.put_item({"pk": "MONITOR#ttab", "sk": "TRIGGER#a", "status": "started"})
    pr.name_trigger_run(table, {"pk": "MONITOR#ttab", "sk": "TRIGGER#a"}, "run-3")
    assert table.items[("MONITOR#ttab", "TRIGGER#a")] == {"pk": "MONITOR#ttab", "sk": "TRIGGER#a", "status": "started", "runId": "run-3"}
    pr.name_trigger_run(None, {"pk": "p", "sk": "s"}, "run-4")             # no table: nothing to do
    pr.name_trigger_run(table, None, "run-4")                              # no trigger: nothing to do


def test_the_row_names_its_run_as_soon_as_the_record_exists_even_when_the_run_dies_before_the_policy_gate(tmp_path):
    named = []

    class Dies:
        def decide(self, request):
            assert named == ["run-1"], "the row was named before the policy gate was asked"
            raise RuntimeError("the worker died")

    with pytest.raises(RuntimeError, match="died"):
        pr.run_procedure_request({**REQUEST}, policy=Dies(), client=NewsroomClient(), execute=None, seconds_available=900, environment={}, workroot=tmp_path,
                                 run_recorded=named.append)
    assert named == ["run-1"]


def test_a_row_that_cannot_be_named_does_not_stop_the_run(tmp_path):
    def failing(run_id):
        raise RuntimeError("AccessDenied")
    result, _, _ = run_with({}, {"success": True, "output": {}}, run_recorded=failing, tmp_path=tmp_path)
    assert result["runStatus"] == "completed"


def test_the_automation_id_in_the_request_survives_validation():
    request = pr.validate_request({**REQUEST, "timeoutSeconds": 300, "trigger": {"kind": "manual", "automationId": "distinctive.ttab"}})
    assert request["timeoutSeconds"] == 300 and request["trigger"]["automationId"] == "distinctive.ttab"


def test_a_failed_run_is_recorded_as_failed_with_its_error(tmp_path):
    client = NewsroomClient()

    result = pr.run_procedure_request(REQUEST, policy=PersonStart(), client=client, workroot=tmp_path, seconds_available=900, environment={},
                                      execute=lambda *a, **k: {"success": False, "error": "timed out after 840 s", "seconds": 840})

    assert result["runStatus"] == "failed" and client.updates[0]["errorSummary"] == "timed out after 840 s"


def test_only_a_published_version_runs_and_skills_cannot_escape_the_workdir(tmp_path):
    with pytest.raises(pr.ProcedureNotRunnable, match="published"):
        pr.run_procedure_request(REQUEST, policy=PersonStart(), client=NewsroomClient(status="draft"), execute=None, seconds_available=900, environment={})
    escaping = NewsroomClient(skills=[("../outside/SKILL.md", b"x")])
    result = pr.run_procedure_request(REQUEST, policy=PersonStart(), client=escaping, workroot=tmp_path, seconds_available=900, environment={},
                                      execute=lambda *a, **k: {"success": True})
    assert result["runStatus"] == "failed" and "escapes" in result["error"]


def test_the_child_process_runs_real_tactus_with_input_defaults(tmp_path):
    pytest.importorskip("tactus")
    source_path = tmp_path / "procedure.tac"
    source_path.write_text(PROCEDURE)

    outcome = pr.execute_in_child(tmp_path, source_path, {"proceeding": "91287216", "opinion_url": "https://x/b.pdf"},
                                  timeout_seconds=120, environment=pr.child_environment(
                                      {"appsyncEndpoint": ENDPOINT}, None) | {"PYTHONPATH": str(Path(pr.__file__).parents[1])})

    assert outcome["success"] is True and outcome["output"] == {"title": "91287216"}


# --- registration ------------------------------------------------------------------------------------

def site(tmp_path, source=PROCEDURE_WITH_SKILL):
    (tmp_path / "procedures").mkdir(parents=True)
    (tmp_path / "procedures" / "example.tac").write_text(source)
    skill = tmp_path / ".claude" / "skills" / "example-skill"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: example-skill\ndescription: An example.\n---\n# Example\n")
    return tmp_path / "procedures" / "example.tac"


def test_a_registration_plan_carries_the_input_schema_and_every_skill_file(tmp_path):
    pytest.importorskip("tactus")
    plan = sp.registration_plan(site(tmp_path), root=tmp_path, procedure_key="example.procedure", title="Example")

    assert plan["parameterSchema"]["required"] == ["proceeding", "opinion_url"]
    assert plan["defaults"] == {"corpus": "knowledge-corpus-example"}
    assert [path for path, _ in plan["skills"]] == [".claude/skills/example-skill/SKILL.md"]
    assert plan["versionId"] == sp.registration_plan(site(tmp_path / "again"), root=tmp_path / "again",
                                                     procedure_key="example.procedure")["versionId"]


def test_a_skill_directory_without_a_skill_file_is_refused(tmp_path):
    pytest.importorskip("tactus")
    source = site(tmp_path)
    (tmp_path / ".claude" / "skills" / "example-skill" / "SKILL.md").unlink()
    with pytest.raises(ValueError, match="no SKILL.md"):
        sp.registration_plan(source, root=tmp_path, procedure_key="example.procedure")


class RegistryClient:
    def __init__(self):
        self.records, self.uploads = {}, []

    def get_record(self, model, record_id):
        return self.records.get((model, record_id))

    def create_record(self, model, payload):
        assert (model, payload["id"]) not in self.records
        self.records[(model, payload["id"])] = dict(payload)

    def owner_exists(self, attachment):
        return ("ProcedureVersion", attachment["ownerId"]) in self.records

    def update_record(self, model, payload):
        self.records[(model, payload["id"])].update(payload)

    def list_by_index(self, index, key, limit=100):
        return [record for (model, _), record in self.records.items()
                if model == "ProcedureVersion" and record["procedureId"] == key]


def test_registering_publishes_a_version_and_archives_the_previous_one(tmp_path, monkeypatch):
    pytest.importorskip("tactus")
    client = RegistryClient()
    monkeypatch.setattr(model_attachments, "upload_attachment_body",
                        lambda client_, attachment, body: client.owner_exists(attachment)
                        and client.uploads.append((attachment["sortKey"], body)) or attachment)
    first_plan = sp.registration_plan(site(tmp_path), root=tmp_path, procedure_key="example.procedure")

    first = sp.register_site_procedure(client, first_plan, now="2026-10-21T00:00:00Z")
    again = sp.register_site_procedure(client, first_plan, now="2026-10-21T00:01:00Z")
    (tmp_path / "procedures" / "example.tac").write_text(PROCEDURE_WITH_SKILL.replace("Follow the skill.", "Follow it."))
    second = sp.register_site_procedure(client, sp.registration_plan(
        tmp_path / "procedures" / "example.tac", root=tmp_path, procedure_key="example.procedure"), now="2026-10-21T00:02:00Z")

    assert first["status"] == "registered" and again["status"] == "unchanged" and second["versionNumber"] == 2
    definition = client.records[("ProcedureDefinition", "procedure-example-procedure")]
    assert definition["currentVersionId"] == second["versionId"]
    assert client.records[("ProcedureVersion", first["versionId"])]["status"] == "archived"
    assert client.records[("ProcedureVersion", second["versionId"])]["status"] == "published"
    assert ("skill:.claude/skills/example-skill/SKILL.md", client.uploads[0][1]) == client.uploads[0]
    assert {sort_key for sort_key, _ in client.uploads} == {"code", "skill:.claude/skills/example-skill/SKILL.md"}
    assert len(client.uploads) == 4


# --- templates ---------------------------------------------------------------------------------------

def cloudformation(path):
    import yaml

    class Loader(yaml.SafeLoader):
        pass
    Loader.add_multi_constructor("!", lambda loader, suffix, node: (
        suffix, loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else loader.construct_sequence(node)))
    return yaml.load(path.read_text(), Loader=Loader)


INFRA = Path(__file__).resolve().parents[3] / "infra"


def test_the_runner_never_retries_and_stops_inside_its_lambda_timeout():
    resources = cloudformation(INFRA / "procedures" / "papyrus-procedure-runner.yaml")["Resources"]
    function = resources["RunnerFunction"]["Properties"]
    assert function["PackageType"] == "Image" and function["Timeout"] == 900
    assert resources["RunnerInvokeConfig"]["Properties"]["MaximumRetryAttempts"] == 0
    assert pr.SECONDS_KEPT_FOR_RECORDING < function["Timeout"]
    statements = resources["RunnerRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    assert {statement["Sid"] for statement in statements} == {
        "Logs", "FailedInvocations", "PublicationOpenAiKeys", "AgentModelKeyParameters", "TriggerOutcomes", "StageTriggerRows", "SiteDeployJobsRead",
        "ReadWakeQueues", "PutWakes", "PublicationNewsrooms", "SiteAgentPolicyBody", "SpendLedger", "ContinuationTimers", "PassSchedulerRole", "SiteBroadcastFunctions",
        "AgentRuntimeLogs", "AgentRuntimeSwitch", "RunWakesOnTheAgentRuntime", "SiteCyclotronStore", "ListSiteCyclotronStore", "SiteListsDocument", "WakeDeadLetterQueuesRead",
        "SiteRuntimeRecords", "StartKnowledgeRuns", "ReadKnowledgeRunsOfJobs", "StopKnowledgeRunsOfJobs",
        "OpenAiFederationSetting", "IdentityTokenForOpenAi"}
    assert all("*" != statement["Resource"] for statement in statements if statement["Sid"] != "IdentityTokenForOpenAi"), "an identity token has no resource to name; its audience is limited instead"
    by_sid = {statement["Sid"]: statement for statement in statements}
    start, read, stop = by_sid["StartKnowledgeRuns"], by_sid["ReadKnowledgeRunsOfJobs"], by_sid["StopKnowledgeRunsOfJobs"]
    states_arn = "arn:${AWS::Partition}:states:${AWS::Region}:${AWS::AccountId}:"
    assert start == {"Sid": "StartKnowledgeRuns", "Effect": "Allow", "Action": "states:StartExecution", "Resource": ("Sub", f"{states_arn}stateMachine:papyrus-*-knowledge-run")}
    assert read == {"Sid": "ReadKnowledgeRunsOfJobs", "Effect": "Allow", "Action": "states:DescribeExecution", "Resource": ("Sub", f"{states_arn}execution:papyrus-*-knowledge-run:job-*")}
    assert stop == {"Sid": "StopKnowledgeRunsOfJobs", "Effect": "Allow", "Action": "states:StopExecution", "Resource": ("Sub", f"{states_arn}execution:papyrus-*-knowledge-run:job-*")}
    assert sum("states:" in str(statement["Action"]) for statement in statements) == 3
    site_records = by_sid["SiteRuntimeRecords"]   # where each site is, written by its own deploy: read only
    assert site_records["Action"] == "ssm:GetParameter" and site_records["Resource"][1].endswith(":parameter/papyrus/sites/*/runtime")
    dead_letters = by_sid["WakeDeadLetterQueuesRead"]   # the hygiene sweep reads how many wakes a site's dead-letter queue holds: no receive, no delete, no send
    assert set(dead_letters["Action"]) == {"sqs:GetQueueUrl", "sqs:GetQueueAttributes"} and dead_letters["Resource"][1].endswith("papyrus-*-agent-wakes-dead-letters.fifo")
    store = by_sid["SiteCyclotronStore"]   # the section agent's site cyclotron: its saved store and approved Section proof, and nothing else in a site's bucket
    assert set(store["Action"]) == {"s3:GetObject", "s3:PutObject"} and store["Resource"][1].endswith("/tenants/*/site/cyclotron/*")
    listing = by_sid["ListSiteCyclotronStore"]   # so a missing store reads as not found, not access denied; the same prefix only
    assert listing["Action"] == "s3:ListBucket" and listing["Condition"]["StringLike"]["s3:prefix"] == "tenants/*/site/cyclotron/*"
    lists_document = by_sid["SiteListsDocument"]   # PPY-0bb72a: read the lists document's objects only, never write them
    assert lists_document["Action"] == "s3:GetObject" and lists_document["Resource"][1].endswith(":::*/tenants/*/site/lists/*")
    rows = by_sid["StageTriggerRows"]
    assert set(rows["Action"]) == {"dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:Query"}
    assert rows["Condition"]["ForAllValues:StringLike"]["dynamodb:LeadingKeys"] == ["MONITOR#*"]
    ledger = by_sid["SpendLedger"]   # PPY-fa165c: the spend ledger rows of the shared table, and no other key
    assert set(ledger["Action"]) == {"dynamodb:UpdateItem", "dynamodb:PutItem", "dynamodb:GetItem", "dynamodb:Query"}
    assert ledger["Condition"]["ForAllValues:StringLike"]["dynamodb:LeadingKeys"] == ["SPEND#*"]
    broadcast = by_sid["SiteBroadcastFunctions"]   # each site's X broadcast function, and no other function
    assert broadcast["Action"] == "lambda:InvokeFunction" and broadcast["Resource"][1].endswith(":function:papyrus-notifications-broadcast-*")
    model_key = by_sid["AgentModelKeyParameters"]   # PPY-8a374e: named parameters only, GetParameter alone (no decrypt, no wildcard under /papyrus/); PPY-fa51b5 adds the one shared decision-model key
    assert model_key["Action"] == "ssm:GetParameter" and len(model_key["Resource"]) == 2
    assert [arn[1].split(":parameter")[1] for arn in model_key["Resource"]] == ["/papyrus/shipped/openai-api-key", "/papyrus/shared/typesafe-api-key"]
    policy_body = by_sid["SiteAgentPolicyBody"]   # PPY-c8175e: read one document's objects, nothing else of S3
    assert policy_body["Action"] == "s3:GetObject" and policy_body["Resource"][1].endswith(":::*/tenants/*/site/agents/*")
    queues = ":papyrus-*-agent-wakes.fifo"   # the wake queues by name pattern (PPY-567bf9); the dead-letter queues do not match
    consume, send = by_sid["ReadWakeQueues"], by_sid["PutWakes"]
    assert consume["Action"] == ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"] and consume["Resource"][1].endswith(queues)
    assert send["Action"] == ["sqs:GetQueueUrl", "sqs:SendMessage"] and send["Resource"][1].endswith(queues)
    timers, pass_role = by_sid["ContinuationTimers"], by_sid["PassSchedulerRole"]   # PPY-c023ab: follow-up entries only, and the scheduler's own role only, handed to the scheduler alone
    assert timers["Action"] == ["scheduler:CreateSchedule", "scheduler:UpdateSchedule", "scheduler:DeleteSchedule"] and timers["Resource"][1].endswith("schedule/papyrus-*-agent-schedules/follow-up-*")
    variables = function["Environment"]["Variables"]   # PPY-e2829f: a procedure's follow-up timers name the runner's own account and partition
    assert variables["PAPYRUS_AWS_ACCOUNT_ID"] == ("Ref", "AWS::AccountId") and variables["PAPYRUS_AWS_PARTITION"] == ("Ref", "AWS::Partition")
    assert pass_role["Action"] == "iam:PassRole" and pass_role["Resource"][1].endswith(":role/papyrus-*-agent-scheduler")
    assert pass_role["Condition"]["StringEquals"]["iam:PassedToService"] == "scheduler.amazonaws.com"
    assert not any("lambda:" in str(statement["Action"]) for statement in statements if statement["Sid"] != "SiteBroadcastFunctions"), \
        "the runner invokes no function but each site's X broadcast function, never itself"
    assert "papyrus-procedure-runner" not in str(by_sid["SiteBroadcastFunctions"]["Resource"])


def test_the_runner_role_reaches_exactly_the_newsrooms_it_is_granted():
    """Each API in NewsroomApiIds: every Query and Mutation field, nothing else (no Subscription), and no other API (PPY-31e4dd)."""
    import test_procedure_runner_pipeline as pipeline

    ids = ["distinctive", "anthus", "mom", "ti", "dataparade", "pilobolus", "shipped"]
    granted = pipeline.granted_api_resources(ids)
    assert {resource.split("apis/")[1].split("/")[0] for resource in granted} == set(ids)
    for api in ids:
        kinds = sorted(resource.split("/types/")[1] for resource in granted if f"apis/{api}/" in resource)
        assert kinds == ["Mutation/fields/*", "Query/fields/*"]


def test_the_router_may_only_put_wakes_on_the_site_queues():
    template = cloudformation(INFRA / "monitoring" / "papyrus-monitoring.yaml")
    assert "RouterProcedureRunnerPolicy" not in template["Resources"] and "ProcedureRunnerFunctionName" not in template["Parameters"]
    statement = template["Resources"]["RouterWakeQueuePolicy"]["Properties"]["PolicyDocument"]["Statement"]
    assert len(statement) == 1 and statement[0]["Action"] == ["sqs:GetQueueUrl", "sqs:SendMessage"]
    assert statement[0]["Resource"][1].endswith(":papyrus-*-agent-wakes.fifo")


def test_the_runner_hook_never_raises_when_delivery_fails(monkeypatch, capsys):
    from papyrus_content import graphql_authoring, procedure_runner, story_triggers

    monkeypatch.setattr(graphql_authoring, "PapyrusGraphQLAuthoringClient", lambda: object())

    def boom(*args, **kwargs):
        raise RuntimeError("no table")

    monkeypatch.setattr(story_triggers, "deliver_after_run", boom)
    procedure_runner.fire_story_triggers_after_run(object(), None, {"runStatus": "completed", "output": {"story": "s"}})
    assert "could not be delivered" in capsys.readouterr().out


def test_a_run_the_spend_brake_stops_is_recorded_as_nothing_and_never_executed(tmp_path):
    from papyrus_content.spend_brake import BUDGET_REACHED, Stop

    class Brake:
        def stop_for(self, request, decision, *, estimate_usd):
            return Stop(BUDGET_REACHED, "The site's budget for this month is reached.")

    def never_executed(*arguments, **keywords):
        raise AssertionError("a run the brake stopped was executed")

    client = NewsroomClient()
    result = pr.run_procedure_request(REQUEST, policy=PersonStart(), client=client, execute=never_executed, seconds_available=900, environment={},
                                      workroot=tmp_path, spend_brake=Brake())
    assert result["skipped"] is True and result["outcome"] == "nothing" and result["outcomeReason"] == BUDGET_REACHED
    assert client.updates[0]["outcomeReason"] == BUDGET_REACHED


def test_every_child_is_told_when_the_runner_will_stop_it_and_a_stopped_child_still_has_its_calls_counted(tmp_path):
    import subprocess
    import time
    from unittest import mock

    from papyrus_content import model_usage
    from papyrus_content.agent_gate.run_context import DEADLINE_KEY, deadline_from_environment

    seen = {}

    def execute(workdir, source_path, inputs, *, timeout_seconds, environment):
        seen.update(environment=environment, timeout=timeout_seconds)
        return {"success": True, "output": {}, "seconds": 1}

    before = time.time()
    pr.run_procedure_request(REQUEST, policy=PersonStart(), client=NewsroomClient(), execute=execute, seconds_available=900, environment={}, workroot=tmp_path)
    deadline = deadline_from_environment(seen["environment"])
    assert before + seen["timeout"] <= deadline <= time.time() + seen["timeout"] and seen["environment"][DEADLINE_KEY]
    assert deadline_from_environment({}) is None

    # the child writes each model call to its log as it is made; the runner reads the log when the child is stopped and left no result
    def stopped(command, *, env, **_):
        with mock.patch.dict("os.environ", {model_usage.LOG_KEY: env[model_usage.LOG_KEY]}):
            model_usage.record({"agent": "agent", "model": "gpt-6-luna", "provider": "openai", "promptTokens": 1000, "completionTokens": 100, "cachedTokens": 0})
        raise subprocess.TimeoutExpired(command, 839, stderr="")

    with mock.patch("subprocess.run", stopped):
        outcome = pr.execute_in_child(tmp_path, tmp_path / "p.tac", {}, timeout_seconds=839, environment={})
    assert outcome["success"] is False and "timed out after 839 s" in outcome["error"] and len(outcome["usage"]) == 1
    usage, cost = pr.usage_record(outcome)
    assert usage["calls"] == 1 and cost is not None and cost > 0   # a run that was cut off is never "cost unknown"


def test_a_log_line_cut_off_mid_write_is_left_out(tmp_path):
    from papyrus_content import model_usage

    log = tmp_path / "usage.jsonl"
    log.write_text('{"agent": "a"}\n{"agent": "b"', encoding="utf-8")
    assert model_usage.read_log(str(log)) == [{"agent": "a"}] and model_usage.read_log(str(tmp_path / "none")) == []


# --- a Story write the gate refused inside the run is settled with the gate when the run ends (PPY-0b0f90) ---------------------------------

class AgentStart:
    """A gate that decided an agent's run at one rung, with the policy document the run's tools are asked under."""

    def __init__(self, rung):
        from papyrus_content.agent_policy.resolve import PolicyState

        self.rung = rung
        self.state = PolicyState(4, {"schemaVersion": 1, "site": {}, "agents": {"research": {"rung": rung}}})

    def decide(self, request):
        return pr.RunDecision(True, "research", self.rung, 4, state=self.state)


def run_whose_tool_asks_to_save(rung, tmp_path, monkeypatch):
    from papyrus_content.agent_gate import story_write_gate

    monkeypatch.setattr(pr.run_end.review_requests, "raise_review", lambda client, **kwargs: {"id": "rr-gate-1"})
    client = NewsroomClient()

    def execute(workdir, source_path, inputs, *, timeout_seconds, environment):
        try:
            story_write_gate.ask_before_writing("stories_save_version", environment)
            saved = True
        except (story_write_gate.StoryWriteRefused, story_write_gate.StoryWriteWouldDo):
            saved = False
        return {"success": True, "output": {"story": "story-1", "saved": saved}, "seconds": 1}

    result = pr.run_procedure_request(REQUEST, policy=AgentStart(rung), client=client, execute=execute, seconds_available=900, environment={}, workroot=tmp_path)
    return result, client


def test_a_run_above_its_rung_ends_asked_and_the_refusal_is_on_the_run_record(tmp_path, monkeypatch):
    result, client = run_whose_tool_asks_to_save("propose", tmp_path, monkeypatch)
    assert result["output"]["saved"] is False
    assert result["outcome"] == "asked" and result["outcomeReason"] == "human_required"
    answers = result["output"]["gate"]["gate"]
    assert [(answer["operation"], answer["answer"], answer["neededRung"]) for answer in answers] == [("stories_save_version", "human_required", "draft")]
    assert result["output"]["gate"]["reviewRequestId"] == "rr-gate-1"
    assert client.updates[-1]["outcomeReason"] == "human_required"


def test_a_run_at_observe_is_the_dry_run_it_is_not_asked_and_its_would_do_is_on_the_run_record(tmp_path, monkeypatch):
    result, client = run_whose_tool_asks_to_save("observe", tmp_path, monkeypatch)
    assert result["output"]["saved"] is False
    assert result["outcome"] == "acted" and "gate" not in result["output"], "a dry run raises no review request and is not asked"
    assert [(entry["operation"], entry["answer"]) for entry in result["output"]["conduct"]["asked"]] == [("stories_save_version", "would_do")]
    assert client.updates[-1]["outcomeReason"] != "human_required"


def test_a_run_whose_agent_is_off_fails_blocked_and_says_so_on_the_run_record(tmp_path, monkeypatch):
    result, _ = run_whose_tool_asks_to_save("off", tmp_path, monkeypatch)
    assert result["runStatus"] != "completed" and result["outcomeReason"] == "gate_blocked"
    assert result["output"]["gate"]["gate"][0]["answer"] == "blocked"


def test_a_run_at_draft_saves_and_records_no_refusal(tmp_path, monkeypatch):
    result, _ = run_whose_tool_asks_to_save("draft", tmp_path, monkeypatch)
    assert result["output"]["saved"] is True and "gate" not in result["output"] and result["outcome"] == "acted"
