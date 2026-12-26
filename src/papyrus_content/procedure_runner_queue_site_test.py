"""The runner takes a wake's site from the ARN of the queue that delivered it, and refuses a wake that declares another site."""
import json
import sys
from types import SimpleNamespace
from unittest import mock

import pytest

from papyrus_content import agent_wakes, agentcore_host, graphql_authoring, procedure_runner, site_runtime_record
from papyrus_content.images import round_wake
from papyrus_content.site_runtime_record_fakes import records_of, site_record

QUEUE_SITE = "distinctive"
QUEUE_ARN = f"arn:aws:sqs:us-east-1:123456789012:papyrus-{QUEUE_SITE}-agent-wakes.fifo"
REQUEST = {"wakeKey": "distinctive.ttab|manual|request-1", "publicationId": QUEUE_SITE, "procedureKey": "distinctive.ttab.ruling-analysis",
           "appsyncEndpoint": "https://abc123.appsync-api.us-east-1.amazonaws.com/graphql",
           "trigger": {"kind": "monitor", "summary": "Started by monitor ttab", "pk": "MONITOR#ttab", "sk": f"TRIGGER#{QUEUE_SITE}#ruling#reference-1"}}


def wake_event(request, queue_arn=QUEUE_ARN):
    record = {"eventSource": "aws:sqs", "messageId": "m-1", "body": agent_wakes.message_body(request)}
    return {"Records": [record if queue_arn is None else {**record, "eventSourceARN": queue_arn}]}


@pytest.fixture
def runner(monkeypatch):
    aws = mock.MagicMock()
    monkeypatch.setitem(sys.modules, "boto3", aws)
    for name in ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID"):
        monkeypatch.setenv(name, "unused")
    monkeypatch.setenv("TRIGGER_TABLE_NAME", "monitoring")
    site_client = mock.Mock()
    run = mock.Mock(return_value={"runStatus": "completed", "runId": "run-1", "outcome": "acted", "skipped": True})
    make_image_round = mock.Mock(return_value={"runStatus": "made"})
    monkeypatch.setattr(site_runtime_record, "RECORDS", records_of(site_record(QUEUE_SITE, appsyncEndpoint=REQUEST["appsyncEndpoint"], openaiKeyParameter=None)))
    monkeypatch.setattr(graphql_authoring, "PapyrusGraphQLAuthoringClient", site_client)
    monkeypatch.setattr(procedure_runner, "run_procedure_request", run)
    monkeypatch.setattr(procedure_runner, "policy_for", mock.Mock())
    monkeypatch.setattr(procedure_runner, "record_spend", mock.Mock())
    monkeypatch.setattr(round_wake, "run_wake", make_image_round)
    return SimpleNamespace(aws=aws, site_client=site_client, run=run, make_image_round=make_image_round, table=aws.resource.return_value.Table.return_value)


def assert_nothing_ran(runner):
    runner.run.assert_not_called()
    runner.make_image_round.assert_not_called()
    runner.site_client.assert_not_called()
    runner.aws.client.assert_not_called()


def logged_outcome(capsys):
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])


def test_a_wake_from_its_own_sites_queue_runs(runner):
    assert procedure_runner.handler(wake_event(REQUEST), None)["runStatus"] == "completed"
    assert runner.run.call_count == 1 and runner.run.call_args.args[0]["publicationId"] == QUEUE_SITE


def test_a_wake_that_declares_another_site_is_refused_with_a_failed_outcome(runner, capsys):
    with pytest.raises(agent_wakes.WakeSiteRejected, match="another-newsroom"):
        procedure_runner.handler(wake_event({**REQUEST, "publicationId": "another-newsroom"}), None)
    assert_nothing_ran(runner)
    outcome = logged_outcome(capsys)
    assert outcome["outcome"] == "failed" and outcome["outcomeReason"] == "wake_site_rejected" and outcome["queueSite"] == QUEUE_SITE
    written = runner.table.update_item.call_args.kwargs
    assert written["Key"] == {"pk": "MONITOR#ttab", "sk": REQUEST["trigger"]["sk"]}
    assert written["ExpressionAttributeValues"][":o"] == "failed" and written["ExpressionAttributeValues"][":w"] == "wake_site_rejected"


@pytest.mark.parametrize("row", ["TRIGGER#another-newsroom#ruling#reference-1", "TRIGGER##x", "CONFIG#router", "MANUAL#distinctive#x", None])
def test_a_refused_wake_cannot_mark_a_row_that_is_not_its_queues_sites(runner, capsys, row):
    request = {**REQUEST, "publicationId": "another-newsroom", "trigger": {**REQUEST["trigger"], "sk": row}}
    with pytest.raises(agent_wakes.WakeSiteRejected):
        procedure_runner.handler(wake_event(request), None)
    runner.table.update_item.assert_not_called()
    assert logged_outcome(capsys)["outcome"] == "failed"


@pytest.mark.parametrize("queue_arn", [
    None, "", "arn:aws:sqs:us-east-1:123456789012:papyrus-distinctive-agent-wakes-dead-letters.fifo", "arn:aws:sqs:us-east-1:123456789012:other.fifo",
    "arn:aws:sns:us-east-1:123456789012:papyrus-distinctive-agent-wakes.fifo", QUEUE_ARN + "\n"])
def test_a_wake_that_names_no_wake_queue_is_refused(runner, capsys, queue_arn):
    with pytest.raises(agent_wakes.WakeSiteRejected, match="does not name the wake queue"):
        procedure_runner.handler(wake_event(REQUEST, queue_arn), None)
    assert_nothing_ran(runner)
    runner.table.update_item.assert_not_called()
    assert logged_outcome(capsys)["outcomeReason"] == "wake_site_rejected"


@pytest.mark.parametrize("declared", [None, "", "---", 7])
def test_a_wake_that_declares_no_usable_site_is_refused(runner, declared):
    with pytest.raises(agent_wakes.WakeSiteRejected):
        procedure_runner.handler(wake_event({**REQUEST, "publicationId": declared}), None)
    assert_nothing_ran(runner)


def test_a_site_without_a_record_runs_on_its_message_with_a_warning_until_records_are_required(runner, monkeypatch, capsys):
    monkeypatch.setattr(site_runtime_record, "RECORDS", records_of())
    monkeypatch.setattr(site_runtime_record, "SITE_RECORD_REQUIRED", False)
    place = {"tenantId": QUEUE_SITE, "siteBucket": "distinctive-bucket", "openaiKeyParameter": "/amplify/shared/app/OPENAI_API_KEY"}
    assert procedure_runner.handler(wake_event({**REQUEST, **place}), None)["runStatus"] == "completed"
    ran = runner.run.call_args.args[0]
    assert {name: ran[name] for name in site_runtime_record.SITE_FIELDS if ran[name] is not None} == {"appsyncEndpoint": REQUEST["appsyncEndpoint"], **place}
    warning = json.loads(capsys.readouterr().out.splitlines()[0])
    assert warning["level"] == "WARNING" and warning["parameter"] == "/papyrus/sites/distinctive/runtime"

    runner.run.reset_mock(), runner.site_client.reset_mock(), runner.aws.client.reset_mock()
    with pytest.raises(agent_wakes.WakeSiteRejected, match="another-newsroom"):
        procedure_runner.handler(wake_event({**REQUEST, "publicationId": "another-newsroom"}), None)
    monkeypatch.setattr(site_runtime_record, "SITE_RECORD_REQUIRED", True)
    with pytest.raises(agent_wakes.WakeSiteRejected, match="has no record"):
        procedure_runner.handler(wake_event({**REQUEST, **place}), None)
    assert_nothing_ran(runner)
    assert logged_outcome(capsys)["outcomeReason"] == "wake_site_rejected"


def test_an_image_round_wake_for_another_site_is_refused_too(runner):
    request = {**REQUEST, "imageRound": {"roundId": "round-1", "provider": "openai"}}
    assert procedure_runner.handler(wake_event(request), None) == {"runStatus": "made"}
    runner.make_image_round.reset_mock()
    with pytest.raises(agent_wakes.WakeSiteRejected):
        procedure_runner.handler(wake_event({**request, "publicationId": "another-newsroom"}), None)
    assert_nothing_ran(runner)


def test_the_agentcore_runtime_refuses_it_as_the_lambda_does(runner):
    payload = {"event": wake_event({**REQUEST, "publicationId": "another-newsroom"}), "deadlineEpoch": 2_000_000_000}
    answer = agentcore_host.run_in_runtime(payload, run_wake=procedure_runner.run_wake, environment={})
    assert answer["raised"] is True and answer["errorType"] == "WakeSiteRejected"
    assert_nothing_ran(runner)


@pytest.mark.parametrize("brand", ["Machines.On Machines", "x" * 80, "p-apyr-us"])
def test_the_site_is_compared_in_the_form_the_queue_name_keeps(brand):
    arn = f"arn:aws:sqs:eu-west-1:123456789012:{agent_wakes.queue_name(brand)}"
    assert agent_wakes.require_the_queues_site(wake_event(REQUEST, arn), {"publicationId": brand}) == agent_wakes.site_id(brand)
