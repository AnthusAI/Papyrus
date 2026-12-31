"""Automations step 2 (PPY-112007): the monitoring router honours the Automation record before it starts a procedure.

The rules, from papyrus_content/automation_gate.py: no record for the trigger starts nothing (the item waits and one flag says so); records that cannot be read start nothing (the item waits and one flag says so); a
disabled automation starts nothing and records "skipped"; maxConcurrent refuses with a recorded reason; the record's
timeout travels with the request."""
import json

import pytest

from papyrus_content import automation_gate as gate
from papyrus_content import monitoring_router
from papyrus_content.monitoring_router import Router, RouterStore, run_router

from test_monitoring_router import Delivery
from test_monitoring_ttab import NOW
from test_procedure_runner import TRIGGER, triggered_table

@pytest.fixture(autouse=True)
def no_waiting_between_reads(monkeypatch):
    monkeypatch.setattr(monitoring_router, "AUTOMATION_READ_RETRY_SECONDS", 0)


PROCEDURE = TRIGGER["procedureKey"]
AUTOMATION = {"id": "distinctive.ttab", "enabled": True,
              "trigger": json.dumps({"kind": "monitor", "config": {"monitorId": "ttab", "publicationId": "distinctive"}}),
              "procedureKey": PROCEDURE, "inputTemplate": json.dumps(TRIGGER["input"]),
              "limits": json.dumps({"timeoutSeconds": 840, "maxConcurrent": 5})}


def automation(**changes):
    row = {**AUTOMATION, **changes}
    return {key: (json.dumps(value) if key in ("limits", "trigger") and isinstance(value, dict) else value) for key, value in row.items()}


class SiteClient:
    """The site's AppSync client as the router sees it: it can list Automation records, or fail to."""

    def __init__(self, rows=None, error=None, failures_before_success=None):
        self.rows, self.error, self.reads, self.reviews = rows or [], error, 0, {}
        self.failures_left = failures_before_success

    def get_record(self, model, record_id):
        assert model == "ReviewRequest"
        return self.reviews.get(record_id)

    def create_record(self, model, record):
        assert model == "ReviewRequest"
        self.reviews[record["id"]] = record

    def update_record(self, model, record):
        assert model == "ReviewRequest"
        self.reviews[record["id"]] = {**self.reviews[record["id"]], **record}

    def list_by_index(self, index, key):
        return [row for row in self.reviews.values() if row.get("reviewStateKey") == key]

    def list_records(self, model):
        assert model == "Automation"
        self.reads += 1
        if self.failures_left is not None:
            if self.failures_left > 0:
                self.failures_left -= 1
                raise self.error
            return self.rows
        if self.error:
            raise self.error
        return self.rows


def sweep(table, client, *, now=NOW + 60, started=None):
    started = [] if started is None else started
    result = run_router(RouterStore(table), "ttab", now=now, cyclotron=None, deliver=Delivery(), appsync=lambda endpoint, tenant=None: client,
                        start_procedure=started.append, context_receipt=lambda c, p: {"contextHash": "h", "reason": None})
    return result, started


def trigger_rows(table):
    return table.by_prefix("TRIGGER#")


# --- no record that governs the trigger: nothing starts, the items wait and one flag says so ---------------------------------


@pytest.mark.parametrize("client", [
    SiteClient([]),                                                  # no record at all
    SiteClient([automation(procedureKey="some.other.procedure")]),    # a record for another procedure
    SiteClient([automation(trigger={"kind": "monitor", "config": {"monitorId": "hn", "publicationId": "distinctive"}})]),
    SiteClient([automation(trigger={"kind": "monitor", "config": {"monitorId": "ttab", "publicationId": "elsewhere"}})]),
    SiteClient([automation(trigger={"kind": "schedule", "config": {}})]),
    SiteClient([automation(trigger="{not json")]),                    # a record the router cannot read governs nothing
    SiteClient([{"id": "broken"}]),
])
def test_with_no_record_that_governs_the_trigger_nothing_starts_and_the_items_wait(client):
    table = triggered_table()
    result, started = sweep(table, client)
    assert started == [] and result["counts"]["proceduresStarted"] == 0 and result["counts"]["procedureDeferred"] == 2
    rows = trigger_rows(table)
    assert {row["status"] for row in rows} == {"deferred"} and all("no automation record governs the trigger" in row["reason"] for row in rows)


def test_one_flag_names_the_trigger_no_record_governs_however_many_items_wait_and_it_is_not_raised_twice():
    site = SiteClient([])
    table = triggered_table()
    sweep(table, site)
    sweep(table, site, now=NOW + 120)
    flags = [row for row in site.reviews.values() if row["mode"] == "flag"]
    assert len(flags) == 1 and flags[0]["state"] == "open" and flags[0]["raisedBy"] == "router:ttab"
    assert "has no automation record for a trigger" in flags[0]["reason"] and "create-automation" in flags[0]["ask"]


def test_when_the_record_exists_the_waiting_items_start_once_each_and_the_flag_is_withdrawn():
    site = SiteClient([])
    table = triggered_table()
    sweep(table, site)
    site.rows = [automation()]
    result, started = sweep(table, site, now=NOW + 120)
    assert len(started) == 2 and result["counts"]["procedureRetried"] == 2
    assert all(request["trigger"]["automationId"] == "distinctive.ttab" for request in started)
    assert [row["state"] for row in site.reviews.values()] == ["withdrawn"]


UNREADABLE = [
    SiteClient(error=PermissionError("not authorized to call listAutomations")),
    SiteClient(error=TimeoutError("AppSync timed out")),
    object(),
]


@pytest.mark.parametrize("client", UNREADABLE)
def test_records_that_cannot_be_read_start_nothing_and_the_items_wait(client):
    table = triggered_table()
    result, started = sweep(table, client)
    assert started == [] and result["counts"]["proceduresStarted"] == 0
    assert result["counts"]["procedureDeferred"] == 2 and result["counts"]["delivered"] == 2
    rows = trigger_rows(table)
    assert {row["status"] for row in rows} == {"deferred"} and all(row["reason"].startswith("deferred: the site's automations could not be read") for row in rows)
    assert all(isinstance(row["request"], dict) and not row.get("automationId") for row in rows)


def test_the_records_are_tried_a_few_times_before_the_items_wait():
    site = SiteClient([automation()], error=TimeoutError("AppSync timed out"), failures_before_success=2)
    result, started = sweep(triggered_table(), site)
    assert site.reads == 3 and len(started) == 2 and result["counts"]["procedureDeferred"] == 0 and site.reviews == {}
    failing = SiteClient(error=TimeoutError("AppSync timed out"))
    sweep(triggered_table(), failing)
    assert failing.reads == monitoring_router.AUTOMATION_READ_ATTEMPTS


def test_one_flag_says_so_however_many_items_wait_and_it_is_not_raised_twice():
    site = SiteClient(error=TimeoutError("AppSync timed out"))
    table = triggered_table()
    sweep(table, site)
    sweep(table, site, now=NOW + 120)
    flags = [row for row in site.reviews.values() if row["mode"] == "flag"]
    assert len(flags) == 1 and flags[0]["state"] == "open" and flags[0]["raisedBy"] == "router:ttab"
    assert "cannot read the site's automations" in flags[0]["reason"]


def test_when_the_records_can_be_read_again_the_waiting_items_start_once_each_and_the_flag_is_withdrawn():
    site = SiteClient(error=TimeoutError("AppSync timed out"))
    table = triggered_table()
    sweep(table, site)
    site.error = None
    site.rows = [automation()]
    result, started = sweep(table, site, now=NOW + 120)
    assert len(started) == 2 and result["counts"]["procedureRetried"] == 2
    assert {row["status"] for row in trigger_rows(table)} == {"started"}
    assert all(request["trigger"]["automationId"] == "distinctive.ttab" for request in started)
    assert [row["state"] for row in site.reviews.values()] == ["withdrawn"]
    again, started_again = sweep(table, site, now=NOW + 180)
    assert started_again == [] and again["counts"]["procedureRetried"] == 0


def test_a_failure_while_counting_runs_starts_nothing_and_the_item_waits():
    table = triggered_table()
    store = RouterStore(table)

    def broken(monitor_id, prefix):
        raise RuntimeError("Query denied")
    store.query_prefix = broken
    started = []
    result = run_router(store, "ttab", now=NOW + 60, cyclotron=None, deliver=Delivery(), appsync=lambda e, tenant=None: SiteClient([automation()]),
                        start_procedure=started.append, context_receipt=lambda c, p: {"contextHash": "h", "reason": None})
    assert started == [] and result["counts"]["proceduresStarted"] == 0 and result["counts"]["procedureDeferred"] == 2


# --- enabled ----------------------------------------------------------------------------------------------------------------


def test_a_disabled_automation_starts_nothing_and_records_skipped_with_the_reason():
    table, client = triggered_table(), SiteClient([automation(enabled=False)])
    result, started = sweep(table, client)
    assert started == []
    assert result["counts"]["procedureSkipped"] == 2 and result["counts"]["proceduresStarted"] == 0
    assert result["counts"]["delivered"] == 2 and result["counts"]["routed"] == 2   # the delivery is not affected
    rows = trigger_rows(table)
    assert {row["status"] for row in rows} == {"skipped"} and {row["reason"] for row in rows} == {"automation disabled"}
    assert {row["automationId"] for row in rows} == {"distinctive.ttab"} and all("startedAt" not in row for row in rows)


def test_a_skipped_item_is_not_started_later_by_the_same_trigger():
    table = triggered_table()
    sweep(table, SiteClient([automation(enabled=False)]))
    router = Router(RouterStore(table), __import__("papyrus_content.monitoring_router", fromlist=["x"]).validate_router_config(
        table.items[("MONITOR#ttab", "CONFIG#router")]), monitor_id="ttab", now=NOW + 120, run_id="again", cyclotron=None,
        appsync=lambda e, tenant=None: SiteClient([automation(enabled=True)]), start_procedure=lambda request: None)
    from papyrus_content.monitoring_cloud import DynamoStore
    disc = DynamoStore._clean(table.by_prefix("DISC#97752244-EXA_26#")[0])
    router.start_procedures(router.publications["distinctive"], disc, {"referenceId": "reference-again"})
    assert router.counts["proceduresStarted"] == 0 and router.counts["procedureSkipped"] == 0   # the row exists: exactly once
    assert {row["status"] for row in trigger_rows(table)} == {"skipped"}


def test_an_enabled_automation_starts_and_its_timeout_and_id_go_with_the_request():
    table = triggered_table()
    result, started = sweep(table, SiteClient([automation(limits={"timeoutSeconds": 300, "maxConcurrent": 5})]))
    assert result["counts"]["proceduresStarted"] == 2 and len(started) == 2
    assert all(request["timeoutSeconds"] == 300 and request["trigger"]["automationId"] == "distinctive.ttab" for request in started)
    assert {row["automationId"] for row in trigger_rows(table)} == {"distinctive.ttab"}


def test_an_automation_that_runs_one_at_a_time_puts_every_wake_in_one_message_group():
    from papyrus_content import agent_wakes

    table = triggered_table()
    _, started = sweep(table, SiteClient([automation(limits={"timeoutSeconds": 840, "serialBy": "agent"})]))
    assert len(started) == 2 and all(request["trigger"]["serialBy"] == "agent" for request in started)
    assert len({agent_wakes.group_id(agent_wakes.wake_of(request)) for request in started}) == 1


def test_an_automation_with_no_serial_scope_keeps_a_group_for_each_subject():
    from papyrus_content import agent_wakes

    _, started = sweep(triggered_table(), SiteClient([automation(limits={"timeoutSeconds": 840})]))
    assert len(started) == 2 and all("serialBy" not in request["trigger"] for request in started)
    assert len({agent_wakes.group_id(agent_wakes.wake_of(request)) for request in started}) == 2


def test_an_item_that_waited_for_its_record_starts_in_the_automations_serial_group():
    table = triggered_table()
    sweep(table, SiteClient([]))
    _, started = sweep(table, SiteClient([automation(limits={"timeoutSeconds": 840, "serialBy": "agent"})]), now=NOW + 120)
    assert len(started) == 2 and all(request["trigger"]["serialBy"] == "agent" for request in started)


def test_the_serial_scope_of_a_record_is_subject_or_agent_and_nothing_else():
    from papyrus_content import automations

    assert automations.validate_limits({"serialBy": "agent"})["serialBy"] == "agent"
    with pytest.raises(automations.AutomationError, match="serialBy"):
        automations.validate_limits({"serialBy": "key:account"})
    assert gate.limits_of({"limits": json.dumps({"serialBy": "somewhere"})}) == {}


def test_the_retry_request_of_a_deferred_row_carries_the_automations_serial_scope():
    row = in_flight_row("deferred")
    request = gate.retry_request(row, gate.Gate("start", None, "distinctive.ttab", 300, serial_by="agent"), PUBLICATION)
    assert request["trigger"]["serialBy"] == "agent"


def test_the_timeout_defaults_to_the_runners_limit_and_is_capped_there():
    _, started = sweep(triggered_table(), SiteClient([automation(limits={"maxConcurrent": 5})]))
    assert {request["timeoutSeconds"] for request in started} == {840}
    _, started = sweep(triggered_table(), SiteClient([automation(limits={"timeoutSeconds": 99999, "maxConcurrent": 5})]))
    assert {request["timeoutSeconds"] for request in started} == {840}


def test_the_record_is_read_once_per_publication_and_not_when_the_reference_already_existed():
    client = SiteClient([automation()])
    sweep(triggered_table(), client)
    assert client.reads == 1
    reused = SiteClient([automation()])

    class ReusingDelivery(Delivery):
        def __call__(self, *args):
            return {**super().__call__(*args), "referenceReused": True}
    run_router(RouterStore(triggered_table()), "ttab", now=NOW + 60, cyclotron=None, deliver=ReusingDelivery(), appsync=lambda e, tenant=None: reused,
               start_procedure=lambda request: None, context_receipt=lambda c, p: {"contextHash": "h", "reason": None})
    assert reused.reads == 0


# --- maxConcurrent -----------------------------------------------------------------------------------------------------------


def three_decisions():
    """A TTAB monitor with three new decisions collected, delivering to Distinctive with the procedure trigger."""
    from papyrus_content.monitoring_cloud import DynamoStore
    from test_monitoring_ttab import OVERLAND, WEMBY, TTAB_CONFIG, decision, direct_router_config, run_collection, search_response, FakeTable
    from test_procedure_runner import KEY_PARAMETER, TriggerTable
    from test_monitoring_router import ENDPOINT
    third = decision("/legal-proceeding/91000001/decision/EXA_30.pdf", 91000001, "Third Corporation", "Refusal Affirmed", kind="EXA")
    scratch = FakeTable()
    scratch.put_item(TTAB_CONFIG)
    run_collection(DynamoStore(scratch), "ttab", fetch=lambda url, body: search_response(WEMBY, OVERLAND, third), now=NOW)
    table = TriggerTable()
    table.items.update(scratch.items)
    table.put_item(direct_router_config(publications=[{"publicationId": "distinctive", "site": "distinctive-mark.com", "appsyncEndpoint": ENDPOINT,
                                                       "openaiKeyParameter": KEY_PARAMETER, "procedureTriggers": [TRIGGER],
                                                       "tenantId": "distinctive", "siteBucket": "distinctive-storage-bucket"}]))
    return table


def statuses(table):
    return sorted(row["status"] for row in trigger_rows(table))


def finish_started_runs(table):
    for row in trigger_rows(table):
        if row["status"] in ("started", "starting", "running"):
            table.items[(row["pk"], row["sk"])]["status"] = "completed"


def test_with_no_limit_set_a_sweep_of_three_decisions_starts_three():
    for record in (automation(limits={"timeoutSeconds": 840}), automation(limits={})):   # no maxConcurrent: no limit, as today
        table = three_decisions()
        result, started = sweep(table, SiteClient([record]))
        assert len(started) == 3 and result["counts"]["proceduresStarted"] == 3 and result["counts"]["procedureDeferred"] == 0
        assert statuses(table) == ["started"] * 3


def test_at_maxconcurrent_the_rest_are_deferred_and_started_on_later_runs():
    table, site = three_decisions(), SiteClient([automation(limits={"timeoutSeconds": 840, "maxConcurrent": 1})])
    first, started = sweep(table, site)
    assert len(started) == 1 and first["counts"]["procedureDeferred"] == 2 and first["counts"]["delivered"] == 3
    assert statuses(table) == ["deferred", "deferred", "started"]
    deferred = [row for row in trigger_rows(table) if row["status"] == "deferred"]
    assert all(row["reason"] == "deferred: concurrency limit: 1 running, at most 1 at a time" and row["automationId"] == "distinctive.ttab"
               and "startedAt" not in row and isinstance(row["request"], dict) for row in deferred)

    # While the first run is still running nothing more starts, and the two stay deferred (not dropped).
    again, started_again = sweep(table, site, now=NOW + 120)
    assert started_again == [] and again["counts"]["procedureRetried"] == 0 and statuses(table) == ["deferred", "deferred", "started"]

    # The first run finishes: one deferred item starts, the other keeps waiting.
    finish_started_runs(table)
    second, started_second = sweep(table, site, now=NOW + 240)
    assert len(started_second) == 1 and second["counts"]["procedureRetried"] == 1
    assert statuses(table) == ["completed", "deferred", "started"]
    assert started_second[0]["timeoutSeconds"] == 840 and started_second[0]["trigger"]["automationId"] == "distinctive.ttab"
    retried = next(row for row in trigger_rows(table) if row["status"] == "started" and row.get("retriedAt"))
    assert "reason" not in retried and retried["request"] == started_second[0]

    # And the last one after that. Oldest first, every item exactly once.
    finish_started_runs(table)
    third, started_third = sweep(table, site, now=NOW + 360)
    assert len(started_third) == 1 and statuses(table) == ["completed", "completed", "started"]
    sources = [r["trigger"]["sourceId"] for r in started + started_second + started_third]
    assert len(set(sources)) == 3
    finish_started_runs(table)
    final, none_left = sweep(table, site, now=NOW + 480)
    assert none_left == [] and final["counts"]["procedureRetried"] == 0


def test_a_deferred_item_is_skipped_if_the_automation_is_disabled_while_it_waits():
    table = three_decisions()
    sweep(table, SiteClient([automation(limits={"maxConcurrent": 1})]))
    finish_started_runs(table)
    result, started = sweep(table, SiteClient([automation(enabled=False, limits={"maxConcurrent": 1})]), now=NOW + 240)
    assert started == [] and result["counts"]["procedureSkipped"] == 2
    assert statuses(table) == ["completed", "skipped", "skipped"]


def test_a_deferred_item_keeps_waiting_if_the_record_is_gone():
    table = three_decisions()
    sweep(table, SiteClient([automation(limits={"maxConcurrent": 1})]))
    finish_started_runs(table)
    result, started = sweep(table, SiteClient([]), now=NOW + 240)
    assert started == [] and statuses(table) == ["completed", "deferred", "deferred"]


def test_a_failing_retry_is_recorded_and_never_fails_the_sweep():
    table, site = three_decisions(), SiteClient([automation(limits={"maxConcurrent": 1})])
    sweep(table, site)
    finish_started_runs(table)

    def unavailable(request):
        raise RuntimeError("lambda throttled")
    result = run_router(RouterStore(table), "ttab", now=NOW + 240, cyclotron=None, deliver=Delivery(), appsync=lambda e, tenant=None: site,
                        start_procedure=unavailable, context_receipt=lambda c, p: {"contextHash": "h", "reason": None})
    assert result["status"] in ("complete", "partial") and result["counts"]["procedureStartFailed"] >= 1
    assert "startFailed" in statuses(table)


def test_a_limit_of_two_lets_two_start_and_defers_the_third():
    table = three_decisions()
    result, started = sweep(table, SiteClient([automation(limits={"timeoutSeconds": 840, "maxConcurrent": 2})]))
    assert len(started) == 2 and result["counts"]["procedureDeferred"] == 1


def test_a_run_now_row_in_flight_counts_against_the_limit():
    table = triggered_table()
    from datetime import datetime, timezone
    recent = datetime.fromtimestamp(NOW + 30, timezone.utc).isoformat().replace("+00:00", "Z")
    table.put_item({"pk": "MONITOR#ttab", "sk": f"MANUAL#distinctive.ttab#{recent}", "status": "running", "startedAt": recent,
                    "automationId": "distinctive.ttab"})
    result, started = sweep(table, SiteClient([automation(limits={"timeoutSeconds": 840, "maxConcurrent": 1})]))
    assert started == [] and result["counts"]["procedureDeferred"] == 2


def test_runs_that_finished_do_not_count():
    table = triggered_table()
    from datetime import datetime, timezone
    recent = datetime.fromtimestamp(NOW + 30, timezone.utc).isoformat().replace("+00:00", "Z")
    for status in ("completed", "failed", "startFailed", "deferred", "skipped", "notTriggered", "notRunnable"):
        table.put_item({"pk": "MONITOR#ttab", "sk": f"TRIGGER#distinctive#{PROCEDURE}#old-{status}", "status": status, "startedAt": recent})
    result, started = sweep(table, SiteClient([automation(limits={"timeoutSeconds": 840, "maxConcurrent": 2})]))
    assert len(started) == 2


def test_another_automations_or_procedures_runs_do_not_count():
    table = triggered_table()
    from datetime import datetime, timezone
    recent = datetime.fromtimestamp(NOW + 30, timezone.utc).isoformat().replace("+00:00", "Z")
    table.put_item({"pk": "MONITOR#ttab", "sk": "MANUAL#another.automation#x", "status": "running", "startedAt": recent})
    table.put_item({"pk": "MONITOR#ttab", "sk": "TRIGGER#distinctive#another.procedure#x", "status": "running", "startedAt": recent})
    result, started = sweep(table, SiteClient([automation(limits={"timeoutSeconds": 840, "maxConcurrent": 1})]))
    assert len(started) == 1


# --- the pure rules ----------------------------------------------------------------------------------------------------------


def row(status, started="2026-10-24T09:00:00Z"):
    return {"status": status, "startedAt": started}


def epoch(text):
    return gate._epoch(text)


@pytest.mark.parametrize("status, counts", [("starting", True), ("started", True), ("running", True), ("completed", False),
                                            ("failed", False), ("startFailed", False), ("deferred", False), ("skipped", False)])
def test_only_runs_in_flight_count(status, counts):
    assert gate.in_flight_count([row(status)], now=epoch("2026-10-24T09:05:00Z"), window_seconds=960) == (1 if counts else 0)


def test_a_run_older_than_its_timeout_and_grace_no_longer_counts():
    now = epoch("2026-10-24T09:20:00Z")
    assert gate.in_flight_count([row("started")], now=now, window_seconds=840 + gate.GRACE_SECONDS) == 0       # 20 minutes old
    assert gate.in_flight_count([row("started", "2026-10-24T09:10:00Z")], now=now, window_seconds=960) == 1    # 10 minutes old
    assert gate.in_flight_count([row("started", None)], now=now, window_seconds=960) == 1                       # no time: counted, not lost


def test_the_window_follows_the_automations_own_timeout():
    short = {"id": "a", "enabled": True, "limits": {"timeoutSeconds": 60, "maxConcurrent": 1}}
    now = epoch("2026-10-24T09:10:00Z")
    assert gate.decide(short, [row("started", "2026-10-24T09:05:00Z")], now=now).action == "start"    # 300 s > 60 + 120
    assert gate.decide(short, [row("started", "2026-10-24T09:08:30Z")], now=now).action == "defer"   # 90 s


def test_decide_returns_the_action_status_and_reason():
    now = epoch("2026-10-24T09:05:00Z")
    assert gate.decide(None, [], now=now) == gate.START_AS_BEFORE and gate.START_AS_BEFORE.status is None
    disabled = gate.decide({"id": "a", "enabled": False, "limits": {}}, [], now=now)
    assert (disabled.action, disabled.status, disabled.reason) == ("skip", "skipped", "automation disabled")
    deferred = gate.decide({"id": "a", "enabled": True, "limits": {"maxConcurrent": 1}}, [row("running")], now=now)
    assert (deferred.action, deferred.status) == ("defer", "deferred") and deferred.reason == "concurrency limit: 1 running, at most 1 at a time"
    unlimited = gate.decide({"id": "a", "enabled": True, "limits": {}}, [row("running")] * 9, now=now)
    assert unlimited.action == "start" and unlimited.timeout_seconds == 840


def test_limits_that_are_not_usable_are_ignored_not_errors():
    assert gate.limits_of({"limits": json.dumps({"timeoutSeconds": 0, "maxConcurrent": "many", "budgetUsdPerRun": -1})}) == {}
    assert gate.limits_of({"limits": "{broken"}) == {} and gate.limits_of({}) == {}
    assert gate.limits_of({"limits": {"timeoutSeconds": 30, "maxConcurrent": 2, "budgetUsdPerRun": 0.5}}) == {
        "timeoutSeconds": 30, "maxConcurrent": 2}   # the per-run budget is the agent policy's and never gates a start


def test_matching_prefers_the_lowest_id_when_two_records_name_the_same_trigger():
    rows = [automation(id="b.second"), automation(id="a.first", enabled=False)]
    found = gate.matching_automation(rows, monitor_id="ttab", publication_id="distinctive", procedure_key=PROCEDURE)
    assert found["id"] == "a.first" and found["enabled"] is False


def test_a_record_with_enabled_missing_counts_as_enabled_like_the_console_reads_it():
    row_without = {k: v for k, v in automation().items() if k != "enabled"}
    assert gate.matching_automation([row_without], monitor_id="ttab", publication_id="distinctive", procedure_key=PROCEDURE)["enabled"] is True


def test_the_gate_module_stays_light_for_the_routers_zip():
    import ast
    from pathlib import Path
    tree = ast.parse(Path(gate.__file__).read_text())
    imported = {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imported |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    assert not any(name.startswith(".") or "papyrus" in name for name in imported), imported   # stdlib only, and not the router


def test_the_routers_zip_carries_the_gate():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[3] / "infra/monitoring/build.py"
    spec = importlib.util.spec_from_file_location("monitoring_build", path)
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    assert "automation_gate" in build.router_modules()
    assert "automations" not in build.router_modules()   # the router does not pull in the CLI and console code


def test_the_routers_role_may_read_automation_records_of_distinctive_only_and_update_its_rows():
    from test_monitoring_router import _template
    resources = _template()["Resources"]
    policy = resources["RouterAutomationReadPolicy"]["Properties"]
    assert policy["Roles"] == [("Ref", "RouterRole")]
    (statement,) = [s for s in policy["PolicyDocument"]["Statement"] if s["Sid"] == "DistinctiveAutomationRead"]   # the policy also carries the X news Section reads
    assert statement["Action"] == "appsync:GraphQL"
    (resource,) = [entry[1] for entry in statement["Resource"]]
    assert resource.endswith("apis/${DistinctiveApiId}/types/Query/fields/listAutomations")   # one read field, one API, no write
    table = next(s for s in resources["RouterRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"] if s["Sid"] == "MonitoringTable")
    assert "dynamodb:UpdateItem" in table["Action"] and "dynamodb:Scan" not in table["Action"]


def test_the_price_table_ships_inside_the_package():
    import importlib.resources
    text = importlib.resources.files("papyrus_content").joinpath("data", "model_prices.json").read_text()
    assert "gpt-6-luna" in json.loads(text)["models"]


# --- runs with no outcome, and the next deferred item (PPY-c2763e) ---------------------------------------------------------------------


def in_flight_row(status="started", began=NOW, timeout=840, **extra):
    from datetime import datetime, timezone
    stamp = datetime.fromtimestamp(began, timezone.utc).isoformat().replace("+00:00", "Z")
    return {"status": status, "startedAt": stamp, "automationId": "distinctive.ttab", "procedureKey": PROCEDURE,
            "referenceId": "reference-distinctive-1", "request": {"timeoutSeconds": timeout, "wakeKey": "stored-and-ignored"}, **extra}


def test_the_settling_delivery_is_the_runners_whole_length_as_overdue_reads_it():
    from papyrus_content import overdue
    assert gate.SETTLING_DELIVERY_SECONDS == overdue.RUNNER_TIMEOUT_SECONDS + overdue.RECORDING_MARGIN_SECONDS


@pytest.mark.parametrize("status, age, timeout, expected", [
    ("started", 840 + 120 + 960, 840, True),
    ("started", 840 + 120 + 959, 840, False),
    ("running", 300 + 120 + 960, 300, True),
    ("starting", 5000, 840, True),
    ("completed", 99999, 840, False),
    ("deferred", 99999, 840, False),
    ("failed", 99999, 840, False),
])
def test_a_run_expires_after_its_timeout_the_grace_and_the_settling_delivery(status, age, timeout, expected):
    assert gate.expired(in_flight_row(status, began=NOW, timeout=timeout), now=NOW + age) is expected


def test_a_timeout_above_the_runners_limit_or_missing_uses_the_limit():
    assert gate.expiry_seconds(in_flight_row(timeout=5000)) == 840 + 120 + 960
    assert gate.expiry_seconds({"status": "started"}) == 840 + 120 + 960


def test_the_settle_request_is_the_rows_own_request_with_its_key_built_again():
    from decimal import Decimal
    row = in_flight_row()
    row["request"]["timeoutSeconds"] = Decimal("840")   # as DynamoDB returns it
    request = gate.settle_request(row)
    assert request["settle"] == "expired" and request["timeoutSeconds"] == 840 and isinstance(request["timeoutSeconds"], int)
    assert request["wakeKey"] == gate.wake_key_of(row) != "stored-and-ignored"
    json.dumps(request)


def test_the_retry_request_carries_the_automations_timeout_and_never_a_settle():
    row = in_flight_row("deferred")
    row["request"]["settle"] = "expired"
    request = gate.retry_request(row, gate.Gate("start", None, "distinctive.ttab", 300), PUBLICATION)
    assert "settle" not in request and request["timeoutSeconds"] == 300 and request["trigger"]["automationId"] == "distinctive.ttab"


PUBLICATION = {"publicationId": "distinctive", "appsyncEndpoint": "https://site.example/graphql", "openaiKeyParameter": "/key",
               "tenantId": "distinctive", "siteBucket": "distinctive-bucket"}


def test_the_retry_request_takes_where_the_site_is_from_the_publication_as_it_is_now():
    row = in_flight_row("deferred")
    row["request"].update(tenantId="old-tenant", siteBucket="old-bucket", appsyncEndpoint="https://old.example/graphql", openaiKeyParameter="/old",
                          procedureKey=PROCEDURE)
    request = gate.retry_request(row, gate.Gate("start"), PUBLICATION)
    assert {key: request[key] for key in ("tenantId", "siteBucket", "appsyncEndpoint")} == {
        key: PUBLICATION[key] for key in ("tenantId", "siteBucket", "appsyncEndpoint")}
    assert "openaiKeyParameter" not in request
    assert request["procedureKey"] == PROCEDURE


def test_a_row_deferred_before_the_site_had_a_tenant_gets_the_tenant_on_retry():
    row = in_flight_row("deferred")
    assert "tenantId" not in row["request"] and "siteBucket" not in row["request"]
    request = gate.retry_request(row, gate.Gate("start"), PUBLICATION)
    assert (request["tenantId"], request["siteBucket"]) == ("distinctive", "distinctive-bucket")


def test_a_publication_that_no_longer_names_a_tenant_leaves_none_on_the_retry():
    row = in_flight_row("deferred")
    row["request"].update(tenantId="old-tenant", siteBucket="old-bucket")
    request = gate.retry_request(row, gate.Gate("start"), {key: value for key, value in PUBLICATION.items() if key not in ("tenantId", "siteBucket")})
    assert "tenantId" not in request and "siteBucket" not in request


def test_the_oldest_deferred_row_with_a_request_comes_first():
    rows = [{**in_flight_row("deferred"), "createdAt": "2026-12-10T12:02:19Z", "sk": "b"},
            {**in_flight_row("deferred"), "createdAt": "2026-12-10T12:02:18Z", "sk": "a"},
            {"status": "deferred", "createdAt": "2026-12-10T12:00:00Z", "sk": "no-request"},
            {**in_flight_row("started"), "createdAt": "2026-12-10T11:00:00Z", "sk": "started"}]
    assert [row["sk"] for row in gate.oldest_deferred(rows)] == ["a", "b"]


def test_an_automation_read_by_id_is_the_gates_view_of_it():
    assert gate.automation_of(None) is None
    view = gate.automation_of(automation(limits={"maxConcurrent": 1, "timeoutSeconds": 840}, enabled=False))
    assert view == {"id": "distinctive.ttab", "enabled": False, "limits": {"maxConcurrent": 1, "timeoutSeconds": 840}}
