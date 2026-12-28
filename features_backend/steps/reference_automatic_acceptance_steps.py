"""Automatic acceptance (features_backend/references/reference-automatic-acceptance.feature). The backend and the Cyclotron are fakes."""
from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stdout
from unittest import mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))
sys.path.insert(0, str(REPO_ROOT / "procedures" / "newsroom" / "tests"))

import test_monitoring_router as tr  # noqa: E402
from ideas_fixtures import NOW, reference  # noqa: E402
from papyrus_content.auto_accept import SINCE_SK_PREFIX, SinceRow, bar_for, run_auto_accept, validate_auto_accept  # noqa: E402
from papyrus_content.monitoring_cloud import DynamoStore, run_collection  # noqa: E402
from papyrus_content.monitoring_router import CyclotronClient, run_router, validate_router_config  # noqa: E402
from papyrus_content.reference_vote import latest_vote  # noqa: E402
from papyrus_content.relevance_decisions import human_label_for_review  # noqa: E402
from test_monitor_stories import decision, provenance  # noqa: E402

CORPUS = "knowledge-corpus-anth-us"
EDITOR = "user:sub-1"


class AutoClient:
    """A publication's backend: References, their Cyclotron verdicts, and the writes an automatic acceptance makes."""

    def __init__(self):
        self.rows, self.relations, self.messages, self.written, self.incoming = {}, {}, [], [], {}
        self.summary, self.summary_down = [], False   # the NewsroomSummary deltas sent, and whether the summary store is unreachable

    def list_semantic_relations_by_object_state(self, key):
        return list(self.incoming.get(key.split("#")[1], []))

    def list_by_index(self, index, key):
        assert index == "referencesByCurationStatusKey", index
        return [dict(row) for row in self.rows.values() if f"{row['corpusId']}#{row['curationStatus']}" == key]

    def list_semantic_relations_by_subject_state(self, key):
        return list(self.relations.get(key.split("#")[1], []))

    def get_record(self, model, record_id):
        assert model == "Reference"
        row = self.rows.get(record_id)
        return dict(row) if row else None

    def update_record(self, model, payload):
        self.written.append((model, payload))
        self.rows[payload["id"]].update(payload)

    def update_newsroom_summary(self, delta, *, actor_label=None, reason=None):
        if self.summary_down:
            raise RuntimeError("the summary store is unreachable")
        self.summary.append(delta)
        return {}

    def upsert(self, model, payload):
        self.written.append((model, payload))
        if model == "Message":
            self.messages.append(payload)
        return "created"


def world(context):
    return context.auto


ACTOR_KINDS_OF_LABEL = {EDITOR: "human", "editor@example.test": "human", "auto:cyclotron": "cyclotron"}   # the kind each fixture label recorded


def add(context, *, status, actor, verdict, created_days_ago, voted_after_days=None, label="include", kind="by-label", delegation=None, queued_days_ago="at-creation"):
    held = world(context)
    number = len(held.client.rows) + 1
    row = reference(number, status=status, days_ago=created_days_ago, corpus=CORPUS)
    row["curationStatusUpdatedBy"] = actor
    kind = ACTOR_KINDS_OF_LABEL.get(actor) if kind == "by-label" else kind
    if kind:
        row["curationActorKind"] = kind
    if delegation:
        row["curationDelegation"] = json.dumps(delegation)
    if voted_after_days is not None:
        created = datetime.fromisoformat(row["createdAt"].replace("Z", "+00:00"))
        row["curationStatusUpdatedAt"] = (created + timedelta(days=voted_after_days)).isoformat().replace("+00:00", "Z")
    if queued_days_ago == "at-creation":   # unless a scenario says otherwise, the Reference was visible in the queue the moment it was created
        row.update(predictedAcceptProbability=verdict, predictionDecidedAt=row["createdAt"])
    elif queued_days_ago is not None:
        row.update(predictedAcceptProbability=verdict, predictionDecidedAt=(NOW - timedelta(days=queued_days_ago)).isoformat().replace("+00:00", "Z"))
    held.client.rows[row["id"]] = row
    held.client.relations[row["lineageId"]] = [decision(row, verdict, label)]
    return row


TESTED_OVERRIDE = {"by": "ada@example.test", "reason": "the scenario is about something other than editors' agreement"}


def policy_without_hold(publication):
    return validate_auto_accept(publication, {"agreementOverride": TESTED_OVERRIDE})


@given('a router with the publication "{publication}" and no autoAccept setting')
def step_router(context, publication):
    table = tr.FakeTable()
    table.put_item(tr.COLLECTOR_CONFIG)
    run_collection(DynamoStore(table), "hn", fetch=lambda url: tr.FEED, now=1000)
    store, cyclotron = tr.setup_router(table)
    context.auto = type("State", (), {"table": table, "store": store, "cyclotron": cyclotron, "client": AutoClient(), "lines": [], "target": None})()
    config = table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"]
    config["publications"][0]["autoAccept"] = {"agreementOverride": TESTED_OVERRIDE}   # unless a scenario removes it, the hold for low agreement is lifted: the scenarios are about something else
    table.items[("MONITOR#hn", "CONFIG#router")] = table._dec(config)
    set_since(context, publication, 30)   # unless a scenario says otherwise, the sliding scale went live on the site 30 days ago


def since_key(publication):
    return {"pk": "MONITOR#hn", "sk": SINCE_SK_PREFIX + publication}


def set_since(context, publication, days_ago):
    held = world(context)
    moment = (NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")
    held.table.put_item({**since_key(publication), "publicationId": publication, "since": moment})


def since_row(context, publication="anth-us"):
    return world(context).table.get_item(since_key(publication)).get("Item")


@given("the publication's autoAccept setting is {setting}")
def step_setting(context, setting):
    held = world(context)
    config = held.table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"]
    config["publications"][0]["autoAccept"] = json.loads(setting)
    held.table.items[("MONITOR#hn", "CONFIG#router")] = held.table._dec(config)


@given("the editors accepted {count:d} References the Cyclotron was {percent:d}% sure were relevant, each within {days:d} days")
def step_accepted(context, count, percent, days):
    for _ in range(count):
        add(context, status="accepted", actor=EDITOR, verdict=percent / 100, created_days_ago=9, voted_after_days=days)


@given("the editors rejected {count:d} References the Cyclotron was {percent:d}% sure were relevant, each within {days:d} days")
def step_rejected(context, count, percent, days):
    for _ in range(count):
        add(context, status="rejected", actor=EDITOR, verdict=percent / 100, created_days_ago=20, voted_after_days=days)


@given("the Cyclotron accepted {count:d} more References automatically that it was {percent:d}% sure about")
def step_auto_voted(context, count, percent):
    for _ in range(count):
        add(context, status="accepted", actor="auto:cyclotron", verdict=percent / 100, created_days_ago=20, voted_after_days=15)


@given('{count:d} References the Cyclotron was {percent:d}% sure were relevant were {status} by "{label}" with the recorded actor kind "{kind}"')
def step_recorded_kind(context, count, percent, status, label, kind):
    for _ in range(count):
        add(context, status=status, actor=label, verdict=percent / 100, created_days_ago=20, voted_after_days=2, kind=kind)


@given('{count:d} References the Cyclotron was {percent:d}% sure were relevant were {status} by "{label}" with no recorded actor kind')
def step_no_kind(context, count, percent, status, label):
    for _ in range(count):
        add(context, status=status, actor=label, verdict=percent / 100, created_days_ago=20, voted_after_days=2, kind=None)


@given('{count:d} References the Cyclotron was {percent:d}% sure were relevant were {status} by the agent "{label}" on the recorded instruction of "{person}"')
def step_instructed(context, count, percent, status, label, person):
    for _ in range(count):
        add(context, status=status, actor=label, verdict=percent / 100, created_days_ago=20, voted_after_days=2, kind="agent",
            delegation={"onInstructionOf": person, "instruction": "Accept it."})


@given("{count:d} pending References delivered {days:d} days ago that the Cyclotron judged relevant with {percent:d}% confidence")
def step_many_pending(context, count, days, percent):
    for _ in range(count):
        add(context, status="pending", actor="papyrus-monitoring-worker", verdict=percent / 100, created_days_ago=days, label="include")


@given("a pending Reference delivered {days:d} days ago that the Cyclotron judged {judged} with {percent:d}% confidence")
@given("a pending Reference delivered {days:d} day ago that the Cyclotron judged {judged} with {percent:d}% confidence")
def step_pending(context, days, judged, percent):
    label = "include" if judged == "relevant" else "exclude"
    world(context).target = add(context, status="pending", actor="papyrus-monitoring-worker", verdict=percent / 100, created_days_ago=days, label=label)


@given("the editors accepted {count:d} References the Cyclotron was {percent:d}% sure were relevant, each within {days:d} days of reaching the queue, though created 20 days before")
def step_accepted_from_queue(context, count, percent, days):
    for _ in range(count):   # created 20 days ago, in the queue 15 days ago (5 days after creation), voted `days` days after that
        add(context, status="accepted", actor=EDITOR, verdict=percent / 100, created_days_ago=20, queued_days_ago=15, voted_after_days=5 + days)


@given("a pending Reference created {created:d} days ago that reached the curation queue {queued:d} days ago, which the Cyclotron judged relevant with {percent:d}% confidence")
def step_pending_queued(context, created, queued, percent):
    world(context).target = add(context, status="pending", actor="papyrus-monitoring-worker", verdict=percent / 100, created_days_ago=created, queued_days_ago=queued)


@given("a pending Reference delivered {days:d} days ago with no prediction that the Cyclotron judged relevant with {percent:d}% confidence")
def step_pending_unpredicted(context, days, percent):
    world(context).target = add(context, status="pending", actor="papyrus-monitoring-worker", verdict=percent / 100, created_days_ago=days, queued_days_ago=None)


@given("an editor reopened that Reference")
def step_reopened(context):
    world(context).client.rows[world(context).target["id"]].update(curationStatusUpdatedBy="editor@example.test", curationActorKind="human")


@given("the sliding scale first ran on \"{publication}\" {days:d} days ago")
def step_since(context, publication, days):
    set_since(context, publication, days)


@given("the sliding scale has not run on \"{publication}\" yet")
def step_no_since(context, publication):
    world(context).table.items.pop(("MONITOR#hn", SINCE_SK_PREFIX + publication), None)


@when("the router runs its automatic acceptance an hour later")
def step_run_later(context):
    step_run(context, offset=3600)


@when("the operator dry-runs the automatic acceptance for \"{publication}\"")
def step_dry_run(context, publication):
    held = world(context)
    pub = {"publicationId": publication, "corpusId": CORPUS, "positiveLabel": "include"}
    held.result = run_auto_accept(held.client, pub, policy_without_hold(publication), now=NOW, dry_run=True, since_row=SinceRow(held.store, "hn"))
    held.lines = [{"autoAccept": held.result["status"], **held.result}]


@when("the router runs its automatic acceptance")
def step_run(context, offset=0):
    held = world(context)
    config = validate_router_config(held.store.get_router_config("hn"))
    cyclotron = CyclotronClient(config, sign=lambda m, u, b: {}, http=held.cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    out = io.StringIO()
    with redirect_stdout(out):
        held.result = run_router(held.store, "hn", now=NOW.timestamp() + offset, task="auto-accept", cyclotron=cyclotron,
                                 appsync=lambda endpoint: held.client, deliver=tr.Delivery())
    held.lines = [json.loads(line) for line in out.getvalue().splitlines() if line.startswith('{"autoAccept"')]


def target_row(context):
    held = world(context)
    return held.client.rows[held.target["id"]]


def line_for(context, publication):
    lines = [line for line in world(context).lines if line["publicationId"] == publication]
    assert len(lines) == 1, (publication, world(context).lines)
    return lines[0]


@then('the Reference is accepted by "{actor}"')
def step_accepted_by(context, actor):
    row = target_row(context)
    assert (row["curationStatus"], row["curationStatusUpdatedBy"]) == ("accepted", actor), row
    assert row["curationStatusKey"] == f"{CORPUS}#accepted" and row["curationStatusUpdatedAt"], row


@then("the Reference stays pending")
def step_pending_still(context):
    assert target_row(context)["curationStatus"] == "pending", target_row(context)
    assert not world(context).client.written


@then("its reason names the {confidence}% confidence, the bar {bar}% and {votes:d} votes")
def step_reason(context, confidence, bar, votes):
    reason = target_row(context)["curationStatusReason"]
    for fact in (f"{confidence}% sure", f"bar of {bar}%", f"cast {votes} votes", "slides toward 85.0%"):
        assert fact in reason, (fact, reason)


@then("its reason names the {days:d}.0 days delay")
def step_reason_delay(context, days):
    assert f"within {days}.0 days" in target_row(context)["curationStatusReason"]


@then('the log line for "{publication}" says status "{status}", {votes:d} votes, bar {bar:f}, candidates {candidates:d} and accepted {accepted:d}')
def step_log(context, publication, status, votes, bar, candidates, accepted):
    line = line_for(context, publication)
    assert (line["status"], line["votes"], round(line["threshold"], 2), line["candidates"], line["accepted"]) == (status, votes, bar, candidates, accepted), line
    assert line["autoAccept"] == status and (line["startBar"], line["floorBar"], line["halfLifeVotes"]) == (0.98, 0.85, 75.0), line


@then("the log line counts {votes:d} agent votes not timed")
def step_agent_not_timed(context, votes):
    line = world(context).result
    assert line["agentVotesNotTimed"] == votes, line


@then("the log line has no learned delay")
def step_no_delay(context):
    line = line_for(context, "anth-us")
    assert line["delayLearned"] is False and line["delaySeconds"] is None and line["latencySamples"] == 0, line


@then("the log line uses the fixed wait of 7 days from {samples:d} samples")
def step_fixed_wait(context, samples):
    line = line_for(context, "anth-us")
    assert (line["delayLearned"], line["delaySeconds"], line["latencySamples"]) == (False, 7 * 86400, samples), line


@then("the log line counts {votes:d} backlog votes not timed")
def step_backlog_not_timed(context, votes):
    assert line_for(context, "anth-us")["backlogVotesNotTimed"] == votes, line_for(context, "anth-us")


@given("the editors accepted {count:d} References that reached the queue 20 days ago, each within {days:d} days, on a site whose scale went live 10 days ago")
def step_accepted_backlog(context, count, days):
    set_since(context, "anth-us", 10)
    for _ in range(count):
        add(context, status="accepted", actor=EDITOR, verdict=0.9, created_days_ago=20, voted_after_days=days)


@given("the editors accepted {count:d} References that reached the queue 9 days ago, each within {days:d} days")
def step_accepted_fresh(context, count, days):
    for _ in range(count):
        add(context, status="accepted", actor=EDITOR, verdict=0.9, created_days_ago=9, voted_after_days=days)


@then("the log line has a learned delay of {days:d} days from {samples:d} samples")
def step_learned_delay(context, days, samples):
    line = line_for(context, "anth-us")
    assert (line["delaySeconds"], line["latencySamples"], line["delayLearned"]) == (days * 86400, samples, True), line


@then("the log line counts {pending:d} pending and {votes:d} votes without a queue arrival")
def step_without_arrival(context, pending, votes):
    line = line_for(context, "anth-us")
    assert (line["withoutQueueArrival"], line["votesWithoutQueueArrival"]) == (pending, votes), line


@then("the log line counts {votes:d} votes and {unclassified:d} unclassified")
def step_votes_and_unclassified(context, votes, unclassified):
    line = line_for(context, "anth-us")
    assert (line["votes"], line["unclassifiedVotes"]) == (votes, unclassified), line


@then("the log line counts {votes:d} votes")
def step_votes(context, votes):
    assert line_for(context, "anth-us")["votes"] == votes


@then('there is no log line for "{publication}"')
def step_no_line(context, publication):
    assert [line for line in world(context).lines if line["publicationId"] == publication] == []


@then("the autoAccept setting {setting} is accepted as written")
def step_valid(context, setting):
    expected = {"enabled": True, "latencyQuantile": 0.9, "startBar": 0.98, "floorBar": 0.85, "halfLifeVotes": 75.0, **json.loads(setting)}
    assert validate_auto_accept("anth-us", json.loads(setting)) == {**{key: float(value) if key != "enabled" else value for key, value in expected.items()}, "minimumAgreement": 0.9, "agreementOverride": None}


@then('the sites {sites} with no autoAccept setting all slide on the same curve')
def step_same_rule(context, sites):
    names = [name.strip().strip('"') for name in sites.replace(" and ", ",").split(",") if name.strip()]
    policies = [validate_auto_accept(name, None) for name in names]
    assert len(names) == 3 and all(policy == policies[0] for policy in policies)
    assert [round(bar_for(votes), 3) for votes in (0, 25, 75, 179, 500)] == [0.98, 0.953, 0.915, 0.875, 0.851]


@then("the autoAccept setting {setting} is refused")
def step_invalid(context, setting):
    try:
        validate_auto_accept("anth-us", json.loads(setting))
    except ValueError:
        return
    raise AssertionError(f"{setting} was accepted")


@then("the Reference records an automatic accept by the Cyclotron that is not a human label and no Message is written")
def step_message(context):
    assert not world(context).client.messages
    row = target_row(context)
    vote = latest_vote(row)
    assert (vote["actorKind"], vote["action"]) == ("cyclotron", "accept"), vote
    assert human_label_for_review(row, labels=["include", "exclude"]) is None


# --- monitors that deliver by a fixed rule -----------------------------------------------------------------------------------------


@given("the monitor delivers by a fixed rule that takes every collected item")
def step_direct(context):
    held = world(context)
    config = held.table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"]
    config.update(decisions="direct", cyclotron=None)
    config.pop("rule", None)
    held.table.put_item(config)


@given('a pending Reference the router is about to deliver for "{publication}"')
def step_to_deliver(context, publication):
    held = world(context)
    identifier = f"reference-{publication}-101"
    held.target = {"id": identifier, "lineageId": identifier, "versionState": "current", "corpusId": f"knowledge-corpus-{publication}",
                   "title": "A delivered item", "curationStatus": "pending", "curationStatusUpdatedBy": "papyrus-monitoring-worker",
                   "createdAt": "2027-01-14T00:00:00Z"}
    held.client.rows[identifier] = held.target


@when("the router delivers the item")
def step_deliver(context):
    held = world(context)
    out = io.StringIO()
    with redirect_stdout(out):
        held.result = tr.go(held.table, held.store, None, now=2000, deliver=tr.Delivery(), appsync=lambda endpoint: held.client)
    held.lines = [json.loads(line) for line in out.getvalue().splitlines() if line.startswith('{"autoAccept"')]


@then('its reason names the monitor "{monitor}" and the rule "{rule}"')
def step_rule_reason(context, monitor, rule):
    reason = target_row(context)["curationStatusReason"]
    assert f"{monitor} monitor's rule ({rule})" in reason and "no relevance prediction" in reason, reason


@then("the Reference records an automatic accept by the rule that is not a human label and no Message is written")
def step_rule_message(context):
    assert not world(context).client.messages
    row = target_row(context)
    vote = latest_vote(row)
    assert (vote["actorKind"], vote["action"]) == ("rule", "accept"), vote
    assert human_label_for_review(row, labels=["include", "exclude"]) is None


def site_client(context, site):
    held = world(context)
    held.site, held.corpus = site, f"knowledge-corpus-{site}"
    held.client = AutoClient()
    return held


def delivered(held, monitor, verdict=None):
    number = len(held.client.rows) + 1
    row = reference(number, status="pending", days_ago=3, corpus=held.corpus)
    row["curationStatusUpdatedBy"] = "papyrus-monitoring-worker"
    held.client.rows[row["id"]] = row
    held.client.incoming[row["lineageId"]] = [provenance(row, monitor)]
    held.client.relations[row["lineageId"]] = [decision(row, verdict)] if verdict is not None else []
    return row


@given('the site "{site}" whose monitor "{monitor}" delivered {count:d} pending References by its rule')
def step_rule_site(context, site, monitor, count):
    held = site_client(context, site)
    for _ in range(count):
        delivered(held, monitor)


@given("an editor already rejected one of them")
def step_editor_rejected(context):
    row = next(iter(world(context).client.rows.values()))
    row.update(curationStatus="rejected", curationStatusUpdatedBy="editor@example.test", curationActorKind="human")
    world(context).rejected = row["id"]


@given('the monitor "{monitor}" delivered {count:d} pending References the Cyclotron judged relevant')
def step_judged_site(context, monitor, count):
    for _ in range(count):
        delivered(world(context), monitor, verdict=0.97)


def run_cli(context, flags):
    from papyrus_content.references_commands import references_auto_accept
    held = world(context)
    out = io.StringIO()
    with mock.patch("papyrus_content.references_commands.create_authoring_client", return_value=(held.client, None)), redirect_stdout(out):
        references_auto_accept(flags)
    held.cli = [json.loads(line) for line in out.getvalue().splitlines() if line.startswith('{"autoAccept"')]
    held.backfill = next(line for line in held.cli if line["autoAccept"] == "rule-backfill")


@when('the operator runs references accept-automatically for "{site}" as a dry run')
def step_cli_dry(context, site):
    run_cli(context, ["--site", site, "--dry-run"])


@when('the operator runs references accept-automatically for "{site}"')
def step_cli(context, site):
    run_cli(context, ["--site", site])


@then('the backfill lists {count:d} deliveries from "{monitor}" and nothing was written')
def step_backfill_listed(context, count, monitor):
    held = world(context)
    assert held.backfill["dryRun"] and held.backfill["candidates"] == count and held.backfill["accepted"] == 0, held.backfill
    assert {entry["monitorId"] for entry in held.backfill["references"]} == {monitor}, held.backfill["references"][:2]
    assert held.client.written == [] and all(row["curationStatus"] != "accepted" for row in held.client.rows.values())


@then('{count:d} deliveries are accepted by "{actor}" and the editor\'s Reject stands')
def step_backfill_done(context, count, actor):
    held = world(context)
    accepted = [row for row in held.client.rows.values() if row["curationStatus"] == "accepted"]
    assert len(accepted) == count and all(row["curationStatusUpdatedBy"] == actor for row in accepted), len(accepted)
    assert held.client.rows[held.rejected]["curationStatus"] == "rejected"
    assert held.backfill["accepted"] == count


# --- the incremental Newsroom summary --------------------------------------------------------------------------------------------


@given("the Newsroom summary cannot be reached")
def step_summary_down(context):
    world(context).client.summary_down = True


@then("the Newsroom summary was told {count:d} References moved from pending to accepted in \"{corpus}\"")
def step_summary_moved(context, count, corpus):
    deltas = world(context).client.summary
    assert len(deltas) == 1, deltas
    delta = deltas[0]
    assert delta["referenceStatusDeltas"] == {"pending": -count, "accepted": count}, delta
    assert delta["facetDeltas"]["references"]["statusByCorpus"] == {corpus: {"pending": -count, "accepted": count}}, delta


@then("the Newsroom summary was not changed")
def step_summary_untouched(context):
    assert world(context).client.summary == [], world(context).client.summary


@then("the Reference stays accepted")
def step_stays_accepted(context):
    assert target_row(context)["curationStatus"] == "accepted" and target_row(context)["curationStatusUpdatedBy"] == "auto:cyclotron"


@given("the Cyclotron accepted a Reference automatically that an editor then confirmed, {days:d} days after delivery")
def step_confirmed(context, days):
    # The record an editor's Accept leaves on an automatically accepted Reference: same status, but the editor is the actor.
    add(context, status="accepted", actor=EDITOR, verdict=0.95, created_days_ago=20, voted_after_days=days)


# --- only References that arrive after the sliding scale went live ------------------------------------------------------------------


@then('the log line for "{publication}" says the sliding scale started at the time of this run, with {older:d} older pending')
def step_since_now(context, publication, older):
    line = line_for(context, publication)
    assert line["since"] == NOW.isoformat().replace("+00:00", "Z") and line["olderPending"] == older, line


@then('the log line for "{publication}" says the sliding scale started {days:d} days ago, with {older:d} older pending')
def step_since_days(context, publication, days, older):
    line = line_for(context, publication)
    assert line["since"] == (NOW - timedelta(days=days)).isoformat().replace("+00:00", "Z") and line["olderPending"] == older and line["sinceRecorded"], line


@then('the since row for "{publication}" holds the time of the first run')
def step_row_first(context, publication):
    assert since_row(context, publication)["since"] == NOW.isoformat().replace("+00:00", "Z"), since_row(context, publication)


@then('there is no since row for "{publication}"')
def step_row_none(context, publication):
    assert since_row(context, publication) is None


@then('the dry run reports it would record the time of the run as since and accept {count:d}')
def step_dry_report(context, count):
    result = world(context).result
    assert result["status"] == "dry-run" and not result["sinceRecorded"] and result["since"] == NOW.isoformat().replace("+00:00", "Z"), result
    assert result["candidates"] == count and not world(context).client.written, result


@then("the dry run lists {count:d} examples with the lowest confidence first")
def step_examples(context, count):
    examples = world(context).result["examples"]
    assert len(examples) == count and [e["confidence"] for e in examples] == sorted(e["confidence"] for e in examples), examples


@when('the operator previews the monitor\'s pass for "{publication}"')
def step_preview_monitor(context, publication):
    from papyrus_content.monitoring_router import preview_auto_accept
    held = world(context)
    held.preview = preview_auto_accept(held.client, held.store, "hn", publication, now=NOW)


@then("the preview lists {count:d} examples and nothing was written")
def step_preview_examples(context, count):
    held = world(context)
    assert len(held.preview["examples"]) == count, held.preview
    assert not held.client.written


@then("the References the router's pass accepted are the ones the preview listed")
def step_same_candidates(context):
    held = world(context)
    previewed = {example["referenceId"] for example in held.preview["examples"]}
    accepted = {row["id"] for row in held.client.rows.values() if row.get("curationStatusUpdatedBy") == "auto:cyclotron"}
    assert previewed == accepted and previewed, (previewed, accepted)


@given("the publication has no agreement override")
def step_no_override(context):
    held = world(context)
    config = held.table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"]
    config["publications"][0]["autoAccept"] = {}
    held.table.items[("MONITOR#hn", "CONFIG#router")] = held.table._dec(config)


@given('an admin lifted the hold for low agreement as "{who}" because "{why}"')
def step_override(context, who, why):
    held = world(context)
    config = held.table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"]
    config["publications"][0]["autoAccept"] = {"agreementOverride": {"by": who, "reason": why}}
    held.table.items[("MONITOR#hn", "CONFIG#router")] = held.table._dec(config)


@then('the log line says the site is held because "{text}"')
def step_held(context, text):
    line = line_for(context, "anth-us")
    assert line["held"] is True and text in line["holdReason"] and line["accepted"] == 0, line


@then("the log line says the site is not held")
def step_not_held(context):
    line = line_for(context, "anth-us")
    assert line["held"] is False and line["holdReason"] is None, line


@then('the log line says the hold was lifted by "{who}"')
def step_lifted(context, who):
    line = line_for(context, "anth-us")
    assert line["held"] is False and line["holdLiftedBy"] == who and line["holdReason"], line


@then('its reason says the hold was lifted by "{who}" because "{why}"')
def step_reason_lifted(context, who, why):
    reason = target_row(context)["curationStatusReason"]
    assert f"lifted by {who}: {why}" in reason, reason
