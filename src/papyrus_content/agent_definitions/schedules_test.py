"""Names, the cron translation and the wake an entry sends (the behaviour is features_backend/agents/schedule-trigger.feature)."""
import json

import pytest

from papyrus_content import agent_wakes, wake_keys
from papyrus_content.agent_definitions import schedules
from papyrus_content.agent_definitions.cron import CronError, scheduler_expression


def test_the_names_are_the_ones_the_agents_stack_builds():
    names = schedules.names_for("Machines.On Machines")
    assert (names.group, names.role, names.queue) == ("papyrus-machines-on-machines-agent-schedules", "papyrus-machines-on-machines-agent-scheduler",
                                                      "papyrus-machines-on-machines-agent-wakes.fifo")
    longest = schedules.names_for("x" * 80)
    assert len(longest.group) <= 64 and len(longest.role) <= 64 and len(longest.queue) <= 80


def test_an_entry_is_named_from_the_agent_and_a_long_id_keeps_a_digest_of_all_of_it():
    assert schedules.entry_name("rate-daily") == "agent-rate-daily"
    first, second = schedules.entry_name("a" * 100), schedules.entry_name("a" * 99 + "b")
    assert len(first) == len(second) == 64 and first != second and first.startswith("agent-aaaa")


@pytest.mark.parametrize("cron", ["0 6 15 * 1", "0 9 * * 5-7", "0 25 * * *", "0 6 * *", "0 6 * * 9", "0 6 * * 1#9", "* * ? * ?"])
def test_a_schedule_the_scheduler_cannot_express_is_refused(cron):
    with pytest.raises(CronError):
        scheduler_expression(cron)


def test_the_entrys_message_is_a_wake_the_runner_accepts_once_the_scheduler_fills_in_the_time():
    record = {"id": "rate-daily", "procedureKey": "rate_items", "limits": {"timeoutSeconds": 840}, "inputTemplate": {"mode": "daily"},
              "trigger": {"kind": "schedule", "config": {"monitorId": "hn", "publicationId": "distinctive"}}}
    publication = {"publicationId": "distinctive", "appsyncEndpoint": "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql",
                   "tenantId": "distinctive", "siteBucket": "distinctive-bucket", "openaiKeyParameter": "/amplify/shared/app/OPENAI_API_KEY"}
    names = schedules.names_for("distinctive")
    entry = schedules.entry_for(record, {"cron": "0 6 * * *", "timeZone": "America/New_York"}, publication, names,
                                queue_arn="arn:aws:sqs:us-east-1:123456789012:" + names.queue, role_arn="arn:aws:iam::123456789012:role/" + names.role)
    body = entry["Target"]["Input"].replace(schedules.SCHEDULED_TIME, "2026-11-17T11:00:00Z")
    request = agent_wakes.request_from_event({"Records": [{"eventSource": "aws:sqs", "body": body}]})
    assert request["wakeKey"] == wake_keys.schedule_key("rate-daily", "2026-11-17T11:00:00Z")
    assert (request["tenantId"], request["siteBucket"], request["timeoutSeconds"], request["input"]) == ("distinctive", "distinctive-bucket", 840, {"mode": "daily"})
    assert request["trigger"]["automationId"] == "rate-daily" and request["trigger"]["kind"] == "schedule"
    assert entry["Target"]["SqsParameters"]["MessageGroupId"] == agent_wakes.group_id(agent_wakes.wake_of(request))
    assert json.loads(entry["Target"]["Input"])["wake"]["key"] == "rate-daily|schedule|" + schedules.SCHEDULED_TIME


def test_the_queue_facts_come_from_the_queues_own_address():
    class Sqs:
        def get_queue_url(self, QueueName):
            return {"QueueUrl": f"https://sqs.eu-west-1.amazonaws.com/123456789012/{QueueName}"}

    names = schedules.names_for("distinctive")
    assert schedules.queue_facts(Sqs(), names) == (f"arn:aws:sqs:eu-west-1:123456789012:{names.queue}", f"arn:aws:iam::123456789012:role/{names.role}")


def _record_and_publication():
    record = {"id": "assembler", "procedureKey": "assembler", "limits": {}, "inputTemplate": {},
              "trigger": {"kind": "schedule", "config": {"monitorId": "hn", "publicationId": "machines-on-machines"}}}
    publication = {"publicationId": "machines-on-machines", "appsyncEndpoint": "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql",
                   "tenantId": "machines-on-machines", "siteBucket": "bucket", "openaiKeyParameter": "/amplify/shared/app/OPENAI_API_KEY"}
    return record, publication


def test_a_tick_carries_the_sites_public_address_the_deploy_named_and_none_when_it_named_none():
    record, publication = _record_and_publication()
    schedule = {"cron": "0 4 * * 1", "timeZone": "America/New_York"}
    assert schedules.wake_request(record, schedule, publication, site_origin="https://machines.example")["siteOrigin"] == "https://machines.example"
    assert "siteOrigin" not in schedules.wake_request(record, schedule, publication)


def test_a_list_tick_is_refused_when_the_deploy_gave_the_step_no_public_address():
    record, publication = _record_and_publication()
    row = {"id": "assembler"}
    names = schedules.names_for("machines-on-machines")
    lists = {"weekly": {"agent": "assembler", "cron": "0 4 * * 1", "timeZone": "America/New_York"}}
    from unittest import mock

    with mock.patch.object(schedules, "read_record", lambda _row: {**record, "enabled": True}), mock.patch.object(schedules, "registered_schedules", lambda rows: {}):
        arguments = dict(publication_for=lambda _record: publication, queue_arn="arn:aws:sqs:us-east-1:123456789012:q.fifo", role_arn="arn:aws:iam::123456789012:role/r", lists=lists)
        with pytest.raises(schedules.ScheduleError, match="PAPYRUS_SITE_ORIGIN"):
            schedules.desired_entries([row], names, **arguments)
        [entry] = schedules.desired_entries([row], names, site_origin="https://machines.example", **arguments).values()
    body = entry["Target"]["Input"].replace(schedules.SCHEDULED_TIME, "2026-12-14T09:00:00Z")
    assert agent_wakes.request_from_event({"Records": [{"eventSource": "aws:sqs", "body": body}]})["siteOrigin"] == "https://machines.example"


def _entry(expression: str, wake_input: dict | None = None, state: str = "ENABLED") -> dict:
    return {"ScheduleExpression": expression, "ScheduleExpressionTimezone": "America/New_York", "FlexibleTimeWindow": {"Mode": "OFF"}, "State": state,
            "Target": {"Arn": "arn:queue", "RoleArn": "arn:role", "Input": json.dumps(wake_input or {"wake": {"key": "k"}}), "SqsParameters": {"MessageGroupId": "g"}}}


def test_a_changed_entry_names_each_field_that_changes_and_the_key_inside_its_message():
    stored = _entry("cron(0 6 * * ? *)", {"wake": {"key": "k"}, "siteOrigin": "https://site.example"}, state="DISABLED")
    wanted = _entry("cron(0 7 * * ? *)", {"wake": {"key": "k"}})
    assert schedules.field_changes(stored, wanted) == [
        {"field": "ScheduleExpression", "from": "cron(0 6 * * ? *)", "to": "cron(0 7 * * ? *)"},
        {"field": "State", "from": "DISABLED", "to": "ENABLED"},
        {"field": "Target.Input.siteOrigin", "from": "https://site.example", "to": None}]
    assert schedules.field_changes(wanted, wanted) == []


class _SchedulerWithEntries:
    def __init__(self, stored):
        self.stored, self.written = dict(stored), []

    def list_schedules(self, **_):
        return {"Schedules": [{"Name": name} for name in self.stored]}

    def get_schedule(self, Name, GroupName):
        return self.stored[Name]

    def update_schedule(self, **entry):
        self.written.append(("update", entry["Name"]))

    def delete_schedule(self, Name, GroupName):
        self.written.append(("delete", Name))

    def create_schedule(self, **entry):
        self.written.append(("create", entry["Name"]))


def test_syncing_one_entry_leaves_every_other_entry_alone_and_says_what_changes_in_it():
    names = schedules.names_for("distinctive")
    scheduler = _SchedulerWithEntries({"agent-rate": _entry("cron(0 6 * * ? *)"), "agent-list-daily": _entry("cron(0 5 * * ? *)"), "agent-stray": _entry("cron(0 1 * * ? *)")})
    desired = {"agent-rate": _entry("cron(0 7 * * ? *)") | {"Name": "agent-rate"}, "agent-list-daily": _entry("cron(0 9 * * ? *)") | {"Name": "agent-list-daily"}}
    result = schedules.reconcile(scheduler, names, desired, apply=True, only_entry="agent-rate")
    assert (result["updated"], result["created"], result["deleted"]) == (["agent-rate"], [], []) and scheduler.written == [("update", "agent-rate")]
    assert result["changes"]["agent-rate"] == [{"field": "ScheduleExpression", "from": "cron(0 6 * * ? *)", "to": "cron(0 7 * * ? *)"}]
    scheduler.written.clear()
    assert schedules.reconcile(scheduler, names, {}, apply=True, only_entry="agent-stray")["deleted"] == ["agent-stray"] and scheduler.written == [("delete", "agent-stray")]


def test_an_entry_that_neither_a_live_agent_nor_the_group_has_is_refused_by_name():
    with pytest.raises(schedules.ScheduleError, match="agent-nothing"):
        schedules.reconcile(_SchedulerWithEntries({"agent-rate": _entry("cron(0 6 * * ? *)")}), schedules.names_for("distinctive"), {}, apply=False, only_entry="agent-nothing")


def test_a_list_tick_that_needs_the_public_address_does_not_stop_the_sync_of_another_entry():
    record, publication = _record_and_publication()
    names = schedules.names_for("machines-on-machines")
    lists = {"weekly": {"agent": "assembler", "cron": "0 4 * * 1", "timeZone": "America/New_York"}}
    from unittest import mock

    with mock.patch.object(schedules, "read_record", lambda _row: {**record, "enabled": True}), mock.patch.object(schedules, "registered_schedules", lambda rows: {"assembler": {"cron": "0 5 * * *", "timeZone": "America/New_York"}}):
        arguments = dict(publication_for=lambda _record: publication, queue_arn="arn:aws:sqs:us-east-1:123456789012:q.fifo", role_arn="arn:aws:iam::123456789012:role/r", lists=lists)
        with pytest.raises(schedules.ScheduleError, match="PAPYRUS_SITE_ORIGIN"):
            schedules.desired_entries([{"id": "assembler"}], names, **arguments)
        assert list(schedules.desired_entries([{"id": "assembler"}], names, only_entry="agent-assembler", **arguments)) == ["agent-assembler"]


def test_a_write_that_would_erase_the_site_settings_from_a_stored_wake_is_refused_before_anything_is_written():
    stored = _entry("cron(0 6 * * ? *)", {"wake": {"key": "k"}, "request": {"siteOrigin": "https://site.example", "siteUrls": {"storyAddress": "id"}}})
    wanted = _entry("cron(0 7 * * ? *)", {"wake": {"key": "k"}, "request": {}}) | {"Name": "agent-rate"}
    assert schedules.settings_a_write_would_erase(stored, wanted) == ["PAPYRUS_SITE_ORIGIN", "SITE_URLS_JSON or the site's projection.json"]
    scheduler = _SchedulerWithEntries({"agent-rate": stored})
    with pytest.raises(schedules.ScheduleError, match="Nothing was written.*PAPYRUS_SITE_ORIGIN"):
        schedules.reconcile(scheduler, schedules.names_for("distinctive"), {"agent-rate": wanted}, apply=True)
    assert scheduler.written == []
    assert schedules.settings_a_write_would_erase(_entry("x", {"wake": {}}), wanted) == []


def test_a_tick_carries_the_deploys_amplify_app_and_branch_for_the_hygiene_sweep():
    record, publication = _record_and_publication()
    schedule = {"cron": "0 6 * * *", "timeZone": "America/New_York"}
    request = schedules.wake_request(record, schedule, {**publication, "deployApp": "d2xke8ygmrzqpp", "deployBranch": "main"})
    assert (request["deployApp"], request["deployBranch"]) == ("d2xke8ygmrzqpp", "main")
QUEUE_AND_ROLE = dict(queue_arn="arn:aws:sqs:us-east-1:123456789012:q.fifo", role_arn="arn:aws:iam::123456789012:role/r")
DEPLOY_SITE = {"publicationId": "anth-us", "appsyncEndpoint": "https://abcdefghijklmnopqrstuvwxyz.appsync-api.us-east-1.amazonaws.com/graphql",
               "tenantId": "anth-us", "siteBucket": "anth-us-bucket"}


def _site_wide_sweep_row_with_no_router_publication():
    from unittest import mock

    record = {"id": "hygiene", "procedureKey": "operations_hygiene", "limits": {}, "inputTemplate": {}, "enabled": True,
              "trigger": {"kind": "schedule", "config": {}}}
    schedule = {"cron": "0 6 * * *", "timeZone": "America/New_York"}
    return record, schedule, mock.patch.multiple(schedules, read_record=lambda _row: record, registered_schedules=lambda rows: {"hygiene": schedule})


def test_a_site_wide_sweep_of_a_site_with_no_monitors_takes_its_site_from_the_deploy():
    record, schedule, patched = _site_wide_sweep_row_with_no_router_publication()
    with patched:
        [entry] = schedules.desired_entries([{"id": "hygiene"}], schedules.names_for("anth-us"), publication_for=lambda _record: pytest.fail("no router was asked"),
                                            deploy_site=DEPLOY_SITE, endpoint=DEPLOY_SITE["appsyncEndpoint"], **QUEUE_AND_ROLE).values()
    request = agent_wakes.request_from_event({"Records": [{"eventSource": "aws:sqs", "body": entry["Target"]["Input"].replace(schedules.SCHEDULED_TIME, "2026-12-26T11:00:00Z")}]})
    assert (request["publicationId"], request["tenantId"], request["siteBucket"]) == ("anth-us", "anth-us", "anth-us-bucket")
    assert "monitorId" not in request["trigger"]


def test_a_router_publication_that_names_no_tenant_or_bucket_gets_them_from_the_deploy():
    record, schedule, patched = _site_wide_sweep_row_with_no_router_publication()
    record["trigger"]["config"] = {"monitorId": "hn", "publicationId": "anth-us"}
    router_entry = {"publicationId": "anth-us", "appsyncEndpoint": DEPLOY_SITE["appsyncEndpoint"], "openaiKeyParameter": "/amplify/shared/app/OPENAI_API_KEY"}
    with patched:
        [entry] = schedules.desired_entries([{"id": "hygiene"}], schedules.names_for("anth-us"), publication_for=lambda _record: router_entry,
                                            deploy_site=DEPLOY_SITE, **QUEUE_AND_ROLE).values()
    request = agent_wakes.request_from_event({"Records": [{"eventSource": "aws:sqs", "body": entry["Target"]["Input"].replace(schedules.SCHEDULED_TIME, "2026-12-26T11:00:00Z")}]})
    assert (request["tenantId"], request["siteBucket"], request["openaiKeyParameter"]) == ("anth-us", "anth-us-bucket", "/amplify/shared/app/OPENAI_API_KEY")


def test_a_deploy_that_knows_no_bucket_still_refuses_the_tick_and_says_who_lacked_it():
    record, schedule, patched = _site_wide_sweep_row_with_no_router_publication()
    with patched, pytest.raises(schedules.ScheduleError, match="neither the router publication anth-us nor the deploy names siteBucket"):
        schedules.desired_entries([{"id": "hygiene"}], schedules.names_for("anth-us"), publication_for=lambda _record: {},
                                  deploy_site={key: value for key, value in DEPLOY_SITE.items() if key != "siteBucket"}, **QUEUE_AND_ROLE)


def test_the_site_reconcile_takes_the_deploy_site_and_needs_no_monitoring_table_for_an_agent_that_names_no_router_publication():
    from unittest import mock

    record, schedule, patched = _site_wide_sweep_row_with_no_router_publication()
    sqs = mock.Mock()
    sqs.get_queue_url.return_value = {"QueueUrl": "https://sqs.us-east-1.amazonaws.com/123456789012/" + schedules.names_for("anth-us").queue}
    scheduler = mock.Mock()
    scheduler.list_schedules.return_value = {"Schedules": []}
    with patched:
        result = schedules.reconcile_site(sqs, scheduler, [{"id": "hygiene"}], "anth-us", reader=None, endpoint=DEPLOY_SITE["appsyncEndpoint"], apply=False, deploy_site=DEPLOY_SITE)
    assert result["created"] == ["agent-hygiene"]


UNTENANTED_DEPLOY_SITE = {"publicationId": "anth-us", "appsyncEndpoint": DEPLOY_SITE["appsyncEndpoint"], "siteBucket": "anth-us-bucket", "policyOwner": "anth-us"}


def test_a_site_with_no_tenant_ticks_with_the_owner_it_names_and_no_tenant():
    record, schedule, patched = _site_wide_sweep_row_with_no_router_publication()
    with patched:
        [entry] = schedules.desired_entries([{"id": "hygiene"}], schedules.names_for("anth-us"), publication_for=lambda _record: pytest.fail("no router was asked"),
                                            deploy_site=UNTENANTED_DEPLOY_SITE, endpoint=DEPLOY_SITE["appsyncEndpoint"], **QUEUE_AND_ROLE).values()
    request = agent_wakes.request_from_event({"Records": [{"eventSource": "aws:sqs", "body": entry["Target"]["Input"].replace(schedules.SCHEDULED_TIME, "2026-12-26T11:00:00Z")}]})
    assert request.get("tenantId") is None and (request["policyOwner"], request["siteBucket"]) == ("anth-us", "anth-us-bucket")


def test_a_site_that_names_neither_a_tenant_nor_an_owner_is_still_refused():
    record, schedule, patched = _site_wide_sweep_row_with_no_router_publication()
    with patched, pytest.raises(schedules.ScheduleError, match="policyOwner"):
        schedules.desired_entries([{"id": "hygiene"}], schedules.names_for("anth-us"), publication_for=lambda _record: pytest.fail("no router was asked"),
                                  deploy_site={key: value for key, value in UNTENANTED_DEPLOY_SITE.items() if key != "policyOwner"}, **QUEUE_AND_ROLE)


def _two_site_wide_agents_one_of_which_lacks_the_bucket():
    from unittest import mock

    schedule = {"cron": "0 6 * * *", "timeZone": "America/New_York"}
    records = {name: {"id": name, "procedureKey": f"operations_{name}", "limits": {}, "inputTemplate": {}, "enabled": True, "trigger": {"kind": "schedule", "config": {}}}
               for name in ("hygiene", "tidy")}
    return mock.patch.multiple(schedules, read_record=lambda row: records[row["id"]], registered_schedules=lambda rows: {row["id"]: schedule for row in rows})


def test_agents_that_cannot_be_scheduled_are_named_with_their_reason_instead_of_stopping_the_step():
    unschedulable = []
    with _two_site_wide_agents_one_of_which_lacks_the_bucket():
        entries = schedules.desired_entries([{"id": "hygiene"}, {"id": "tidy"}], schedules.names_for("anth-us"), publication_for=lambda _record: {},
                                            deploy_site={key: value for key, value in DEPLOY_SITE.items() if key != "siteBucket"}, unschedulable=unschedulable,
                                            **QUEUE_AND_ROLE)

    assert entries == {}
    assert sorted(refused["entry"] for refused in unschedulable) == ["agent-hygiene", "agent-tidy"]
    assert all("siteBucket" in refused["problem"] for refused in unschedulable)


def test_an_agent_that_cannot_be_scheduled_keeps_the_entry_it_already_has_and_the_others_are_still_written():
    from unittest import mock

    sqs = mock.Mock()
    sqs.get_queue_url.return_value = {"QueueUrl": "https://sqs.us-east-1.amazonaws.com/123456789012/" + schedules.names_for("anth-us").queue}
    scheduler = mock.Mock()
    scheduler.list_schedules.return_value = {"Schedules": [{"Name": "agent-tidy"}]}
    records = {"hygiene": {"id": "hygiene", "procedureKey": "operations_hygiene", "limits": {}, "inputTemplate": {}, "enabled": True, "trigger": {"kind": "schedule", "config": {}}},
               "tidy": {"id": "tidy", "procedureKey": "operations_tidy", "limits": {}, "inputTemplate": {}, "enabled": True,
                        "trigger": {"kind": "schedule", "config": {"monitorId": "other", "publicationId": "another-site"}}}}
    schedule = {"cron": "0 6 * * *", "timeZone": "America/New_York"}
    patched = mock.patch.multiple(schedules, read_record=lambda row: records[row["id"]], registered_schedules=lambda rows: {row["id"]: schedule for row in rows})

    with patched:
        result = schedules.reconcile_site(sqs, scheduler, [{"id": "hygiene"}, {"id": "tidy"}], "anth-us", reader=None, endpoint=DEPLOY_SITE["appsyncEndpoint"], apply=True,
                                          deploy_site=DEPLOY_SITE)

    assert result["created"] == ["agent-hygiene"]
    assert result["deleted"] == []
    assert [refused["entry"] for refused in result["unscheduled"]] == ["agent-tidy"]
    scheduler.delete_schedule.assert_not_called()
