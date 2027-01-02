"""Cloud HN router: dry-run, live decisions, refusals, delivery isolation, feedback, packaging, template."""
from copy import deepcopy
from decimal import Decimal
import json
import re
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest
import yaml

from papyrus_content import monitoring_router as mr
from papyrus_content.monitoring_cloud import DynamoStore, run_collection
from papyrus_content.monitoring_router import validate_router_publications
from papyrus_content.monitoring_router import (
    CyclotronClient, RouterStore, build_decide_request, request_id, run_router, validate_request,
    validate_router_config)

ROOT = Path(__file__).resolve().parents[3]
TEMPLATE = ROOT / "infra" / "monitoring" / "papyrus-monitoring.yaml"
FEED = b'''<rss><channel>
<item><title>Alpha source</title><link>https://example.org/alpha</link><comments>https://news.ycombinator.com/item?id=101</comments></item>
<item><title>Beta source</title><link>https://example.org/beta</link><comments>https://news.ycombinator.com/item?id=102</comments></item>
<item><title>Gamma source</title><link>https://example.org/gamma</link><comments>https://news.ycombinator.com/item?id=103</comments></item>
</channel></rss>'''
COLLECTOR_CONFIG = {"pk": "MONITOR#hn", "sk": "CONFIG", "sourceUrl": "https://news.ycombinator.com/rss",
                    "intervalSeconds": 900, "enabled": True}
ENDPOINT = "https://abc123.appsync-api.us-east-1.amazonaws.com/graphql"
ONE_FEED = FEED.split(b"<item>")[0] + b"<item>" + FEED.split(b"<item>")[1] + b"</channel></rss>"   # the first story only
LATE = 2000 + mr.DECISION_OVERDUE_SECONDS + 100   # a safety-net check of a job posted at 2000: the job is overdue by then
PUBS = ("anth-us", "p-apyr-us", "threat-intelligence")


def router_config(mode="live", **overrides):
    config = {"pk": "MONITOR#hn", "sk": "CONFIG#router", "mode": mode,
              "publications": [{"publicationId": p, "site": f"{p}.example", "appsyncEndpoint": ENDPOINT.replace("abc123", f"api{n}")}
                               for n, p in enumerate(PUBS)],
              "cyclotron": {"endpoint": "https://o01d28uizl.execute-api.us-east-1.amazonaws.com", "accountId": "acct-1",
                            "runId": "run-1", "bindingRevision": "1",
                            "roleArn": "arn:aws:iam::682849160744:role/cyclotron-machine-invoker", "pollSeconds": 10}}
    config["publications"][1]["corpusId"] = "knowledge-corpus-ai-ml-research"
    config.update(overrides)
    return config


class Conditional(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeBatch:
    """``Table.batch_writer()``: the items put inside the block are one request (``FakeTable.batches`` keeps each request's sort keys)."""

    def __init__(self, table):
        self.table, self.keys = table, []

    def __enter__(self):
        return self

    def put_item(self, Item):
        self.table.put_item(Item)
        self.keys.append(Item["sk"])

    def __exit__(self, *exc):
        self.table.batches.append(self.keys)


class FakeTable:
    def __init__(self):
        self.items = {}
        self.batches = []

    def batch_writer(self):
        return FakeBatch(self)

    @staticmethod
    def _types(value):
        if isinstance(value, dict):
            return {k: FakeTable._types(v) for k, v in value.items()}
        if isinstance(value, list):
            return [FakeTable._types(v) for v in value]
        return "float" if isinstance(value, float) else 0

    @staticmethod
    def _dec(value):
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, (int, float)):
            return Decimal(str(value))
        if isinstance(value, dict):
            return {k: FakeTable._dec(v) for k, v in value.items()}
        if isinstance(value, list):
            return [FakeTable._dec(v) for v in value]
        return value

    def get_item(self, Key, ConsistentRead=False):
        item = self.items.get((Key["pk"], Key["sk"]))
        return {"Item": deepcopy(item)} if item else {}

    def put_item(self, Item, ConditionExpression=None, ExpressionAttributeValues=None):
        if "float" in json.dumps(self._types(Item)):
            raise TypeError("Float types are not supported. Use Decimal types instead.")
        key, existing = (Item["pk"], Item["sk"]), self.items.get((Item["pk"], Item["sk"]))
        if ConditionExpression == "attribute_not_exists(pk)" and existing:
            raise Conditional()
        if ConditionExpression == "attribute_exists(pk) AND attribute_not_exists(outcome)" and (not existing or "outcome" in existing):
            raise Conditional()
        if ConditionExpression == "attribute_not_exists(pk) OR expiresAt < :now" and existing:
            if not existing["expiresAt"] < ExpressionAttributeValues[":now"]:
                raise Conditional()
        self.items[key] = self._dec(deepcopy(Item))

    def update_item(self, Key, UpdateExpression, ConditionExpression, ExpressionAttributeNames, ExpressionAttributeValues):
        item = self.items.get((Key["pk"], Key["sk"]))
        assert UpdateExpression == "REMOVE #f" and ConditionExpression == "#f.#r = :r"
        if not item or (item.get("final") or {}).get("reason") != ExpressionAttributeValues[":r"]:
            raise Conditional()
        del item["final"]

    def delete_item(self, Key, ConditionExpression=None, ExpressionAttributeNames=None, ExpressionAttributeValues=None):
        existing = self.items.get((Key["pk"], Key["sk"]))
        if ConditionExpression is None:
            self.items.pop((Key["pk"], Key["sk"]), None)
            return
        if not existing or existing["owner"] != ExpressionAttributeValues[":owner"]:
            raise Conditional()
        del self.items[(Key["pk"], Key["sk"])]

    def query(self, KeyConditionExpression, ExpressionAttributeValues, IndexName=None, ScanIndexForward=True, Limit=None, **_):
        if IndexName is None:   # the base table: one partition, sort keys that start with a prefix (or all of them)
            assert KeyConditionExpression in ("pk = :pk AND begins_with(sk, :prefix)", "pk = :pk")
            prefix = ExpressionAttributeValues.get(":prefix", "")
            rows = [deepcopy(v) for k, v in sorted(self.items.items())
                    if k[0] == ExpressionAttributeValues[":pk"] and k[1].startswith(prefix)]
            page = getattr(self, "page_size", None)    # a table that answers a few rows at a time, as DynamoDB does at 1 MB
            if page:
                start = int(_.get("ExclusiveStartKey") or 0)
                return {"Items": rows[start:start + page], **({"LastEvaluatedKey": start + page} if start + page < len(rows) else {})}
            return {"Items": rows}
        assert IndexName == "routing" and KeyConditionExpression in ("gsi1pk = :p", "gsi1pk = :p AND gsi1sk <= :t", "gsi1pk = :p AND gsi1sk >= :since")
        rows = sorted((v for v in self.items.values() if v.get("gsi1pk") == ExpressionAttributeValues[":p"]
                       and (":t" not in ExpressionAttributeValues or v["gsi1sk"] <= ExpressionAttributeValues[":t"])
                       and (":since" not in ExpressionAttributeValues or v["gsi1sk"] >= ExpressionAttributeValues[":since"])),
                      key=lambda v: v["gsi1sk"], reverse=not ScanIndexForward)
        self.index_reads = getattr(self, "index_reads", 0) + 1
        page = getattr(self, "page_size", None)
        if page:
            start = int(_.get("ExclusiveStartKey") or 0)
            rows, more = rows[start:start + page], start + page < len(rows)
            return {"Items": [deepcopy(r) for r in rows], **({"LastEvaluatedKey": start + page} if more else {})}
        return {"Items": [deepcopy(r) for r in rows[:Limit]]}

    def by_prefix(self, prefix):
        return [v for k, v in sorted(self.items.items()) if k[1].startswith(prefix)]


def status_answer(pub, **snapshot):
    """The lab's answer to the `status` operation: the binding's envelope, with one snapshot per bound output under `classifiers`."""
    return {"contractVersion": mr.CONTRACT_VERSION, "accountId": "account-1", "bindingId": pub, "bindingRevision": "1", "outputs": [{"id": f"{pub}-relevance"}],
            "classifiers": {f"{pub}-relevance": status_snapshot(pub, **snapshot)}}


def status_snapshot(pub, as_of="2026-11-02T10:00:00.000Z", refits=0, labels=0):
    """One output's cyclotron-status/v1 snapshot."""
    return {"schema": "cyclotron-status/v1", "asOf": as_of,
            "cyclotron": {"id": f"{pub}-relevance", "classifier": "relevant", "version": 3, "refits": refits, "fingerprint": f"fp-{pub}"},
            "alignment": {"window": 200, "labels": labels, "accuracy": None, "precision": None, "recall": None,
                          "positiveLabel": "include", "measuredOn": "reviews selected by the cyclotron"},
            "calibration": {"saysSure": None, "isRight": None, "gapPoints": None, "curve": []},
            "reviewRate": {"state": "onboarding", "rate": 1, "reason": "Getting started", "auditFloor": 0.05, "confidenceThreshold": None,
                           "override": None, "nextCheckAfterDecisions": 99, "nextStep": None, "expectedReviewsPerWeek": None},
            "lastChange": None, "pending": {"decisionsAwaitingReview": 0, "staleSince": None}}


def report_answer(pub, **overrides):
    """The lab's answer to the `report` operation, in the real shape of Cyclotron's classifier_report(): the binding's envelope with `schema`,
    `generatedAt` and `scope`, and one report per bound output under `outputs` (a dict here, where the status envelope's `outputs` is a list)."""
    output = f"{pub}-relevance"
    section = {
        "classifier": {"id": output, "revision": 2, "question": "Would a security engineer want to read this?", "criteriaFingerprint": f"cfp-{pub}",
                       "rubric": "Include practical security news.", "classes": ["include", "exclude"]},
        "learning": {"state": "not_active", "reason": "standing runs do not train on votes yet; votes are stored and change no classifier", "version": 3,
                     "refits": 0, "lastChange": None, "asOf": "2026-11-03T17:00:00.000Z", "unavailableReason": None},
        "agreementWithEditors": {"votes": 5, "compared": 4, "agreed": 3,
                                 "byClassifierRevision": [{"classifierRevision": "2", "votes": 5, "compared": 4, "agreed": 3}],
                                 "byDay": [{"day": "2026-11-02", "votes": 2, "compared": 1, "agreed": 1}, {"day": "2026-11-03", "votes": 3, "compared": 3, "agreed": 2}]},
        "heldOut": {"accuracy": None, "reason": "standing runs do not produce held-out evaluations yet"},
        "counts": {"labels": {"include": 3, "exclude": 2}, "reviewedDecisions": 4, "primedExamples": 30, "decisionsAwaitingReview": 1},
        "model": {"features": None, "weights": None, "reason": "no machine-learning model has been fitted for this classifier"},
    }
    section.update(overrides)
    return {"contractVersion": mr.CONTRACT_VERSION, "accountId": "account-1", "bindingId": pub, "bindingRevision": "1",
            "schema": "cyclotron-classifier-report/v1", "operation": "report", "generatedAt": "2026-11-03T18:00:00.000000+00:00",
            "scope": "votes recorded on this run", "outputs": {output: section}}


class FakeCyclotron:
    """Scriptable machine API: records every call; decisions share one id per item."""

    def __init__(self, labels=None):
        self.calls, self.jobs = [], {}
        self.labels = labels or {}            # (itemId, pub) -> label; default include for all
        self.confidence = {}                  # (itemId, pub) -> confidence the machine API reports
        self.post_override, self.poll_override = {}, {}
        self.feedback_override = None
        self.feedback_conflict_request_ids = set()
        self.feedback_conflicts_next = 0
        self.status_answers = {}              # pub -> (status, body) for the read-only `status` operation; default is a fresh snapshot
        self.prime_rubric_answers = {}          # pub -> (status, body) for `primeRubric`; the default is a lab that does not know the operation yet
        self.prime_rubric_bodies = []
        self.set_item_text_answers = {}       # pub -> (status, body) for `setItemText`; the default is a lab that does not know the operation yet
        self.set_item_text_bodies = []
        self.report_answers = {}              # pub -> (status, body) for the read-only `report` operation; default is a fresh report
        self.pending_polls = 0
        self.polls_needed = 0                 # each job answers "running" this many times before it completes
        self.job_gets = {}
        self.combined_calls, self.combined_jobs = [], {}
        self.combined_enabled = False         # False: the deployment predates POST /machine/decisions (404)
        self.combined_post_override = None    # (status, body) for POST /machine/decisions
        self.combined_busy_after = None       # accept this many POSTs, then answer 409 run_busy
        self.combined_poll_override = None    # (status, body) for GET /machine/decisions/{job}
        self.combined_entry_override = {}     # pub -> entry replacing that publication's receipt
        self.combined_post_queue = []         # one-shot (status, body) answers to POST /machine/decisions, first in first out
        self.combined_poll_queue = []         # one-shot (status, body) answers to GET /machine/decisions/{job}, first in first out

    def combined(self, method, path, data):
        if not self.combined_enabled:
            return 404, {"detail": "Not Found"}
        if method == "POST":
            if self.combined_post_queue:
                return self.combined_post_queue.pop(0)
            if self.combined_post_override:
                return self.combined_post_override
            if self.combined_busy_after is not None and len(self.combined_jobs) >= self.combined_busy_after:
                return 409, {"code": "run_busy"}
            job = f"cjob-{len(self.combined_jobs)}"
            self.combined_jobs[job] = (sorted(data["payload"]["bindings"]), data["payload"]["item"]["id"])
            return 202, {"contractVersion": mr.CONTRACT_VERSION, "accountId": "acct-1", "runId": "run-1", "jobId": job,
                         "status": "accepted", "bindings": data["payload"]["bindings"]}
        if self.combined_poll_queue:
            return self.combined_poll_queue.pop(0)
        if self.combined_poll_override:
            return self.combined_poll_override
        if self.pending_polls:
            self.pending_polls -= 1
            return 202, {"status": "running"}
        if self.still_running(path.rsplit("/", 1)[1]):
            return 202, {"status": "running"}
        pubs, item = self.combined_jobs[path.rsplit("/", 1)[1]]
        return 200, {"contractVersion": mr.CONTRACT_VERSION, "accountId": "acct-1", "runId": "run-1",
                     "jobId": path.rsplit("/", 1)[1], "decisionId": f"dec-{item}",
                     "decisions": {pub: self.combined_entry_override.get(pub) or self.single_receipt(pub, item)
                                      for pub in pubs}}

    def still_running(self, job):
        seen = self.job_gets[job] = self.job_gets.get(job, 0) + 1
        return seen <= self.polls_needed

    def output_entry(self, pub):
        entry = {"id": f"{pub}-relevance"}
        extra = getattr(self, "output_extra", {}).get(pub)
        return entry | extra if extra else entry

    def single_receipt(self, pub, item):
        return {"contractVersion": mr.CONTRACT_VERSION, "bindingId": pub, "bindingRevision": "1",
                "decision": {"decisionId": f"dec-{item}", "itemId": item, "classifiers": {
                    f"{pub}-relevance": {"label": self.labels.get((item, pub), "include"),
                                         "fingerprint": f"fp-{pub}", "version": 3,
                                         **({"confidence": self.confidence[(item, pub)]} if (item, pub) in self.confidence else {})}}},
                "outputs": [self.output_entry(pub)], "source": {"id": item, "revision": 2, "fingerprint": "sfp"}}

    def http(self, method, url, headers, body, timeout):
        path = url.split("amazonaws.com", 1)[1]
        if path.startswith("/machine/decisions"):
            self.combined_calls.append((method, path, json.loads(body) if body else None))
            return self.combined(method, path, json.loads(body) if body else None)
        self.calls.append((method, path, json.loads(body) if body else None))
        pub = path.split("/")[3]
        if method == "POST":
            data = json.loads(body)
            if data["operation"] == "status":
                return self.status_answers.get(pub) or (200, status_answer(pub))
            if data["operation"] == "report":
                return self.report_answers.get(pub) or (200, report_answer(pub))
            if data["operation"] == "primeRubric":
                self.prime_rubric_bodies.append((pub, data))
                return self.prime_rubric_answers.get(pub) or (400, {"detail": "publication contract with a machine request id required"})
            if data["operation"] == "setItemText":
                self.set_item_text_bodies.append((pub, data))
                return self.set_item_text_answers.get(pub) or (400, {"detail": "publication contract with a machine request id required"})
            if data["operation"] == "feedback":
                if data["requestId"] in self.feedback_conflict_request_ids or self.feedback_conflicts_next > 0:
                    self.feedback_conflicts_next = max(self.feedback_conflicts_next - 1, 0)
                    return FEEDBACK_CONFLICT
                return self.feedback_override or (200, {"status": "recorded", "feedbackId": "fb-" + data["requestId"][:8]})
            if pub in self.post_override:
                return self.post_override[pub]
            job = f"job-{pub}-{len(self.jobs)}"
            self.jobs[job] = (pub, data["payload"]["item"]["id"])
            return 202, {"jobId": job}
        job = path.rsplit("/", 1)[1]
        if pub in self.poll_override:
            return self.poll_override[pub]
        if self.pending_polls:
            self.pending_polls -= 1
            return 202, {"status": "running"}
        if self.still_running(job):
            return 202, {"status": "running"}
        _, item = self.jobs[job]
        return 200, {"contractVersion": mr.CONTRACT_VERSION, "bindingId": pub, "bindingRevision": "1",
                     "decision": {"decisionId": f"dec-{item}", "itemId": item, "classifiers": {
                         f"{pub}-relevance": {"label": self.labels.get((item, pub), "include"),
                                              "fingerprint": f"fp-{pub}", "version": 3,
                                              **({"confidence": self.confidence[(item, pub)]} if (item, pub) in self.confidence else {})}}},
                     "outputs": [self.output_entry(pub)], "source": {"id": item, "revision": 2, "fingerprint": "sfp"}}

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]


class Delivery:
    """Stands in for ReferenceIntake: idempotent by (publication, source id)."""

    def __init__(self):
        self.calls, self.fail = [], set()
        self.references = {}

    def __call__(self, client, publication, disc, decision, config):
        pub = publication["publicationId"]
        self.calls.append((pub, disc["sourceId"], decision["decisionId"], decision["label"]))
        if pub in self.fail:
            raise RuntimeError("backend unavailable")
        ref = self.references.setdefault((pub, disc["sourceId"]), f"reference-{pub}-{disc['sourceId']}")
        return {"referenceId": ref, "referenceLineageId": ref.removesuffix("-v1"), "referenceVersion": 1}


def collected_table(feed):
    t = FakeTable()
    t.put_item(COLLECTOR_CONFIG)
    run_collection(DynamoStore(t), "hn", fetch=lambda url: feed, now=1000)
    return t


@pytest.fixture
def table():
    return collected_table(ONE_FEED)      # one story: the router has no per-run batch limit, so tests that watch one story use one


@pytest.fixture
def table3():
    return collected_table(FEED)          # three stories


def setup_router(table, **config):
    table.put_item(router_config(**config))
    return RouterStore(table), FakeCyclotron()


def go(table, store, cyclotron, now=2000, **kwargs):
    kwargs.setdefault("deliver", Delivery())
    kwargs.setdefault("appsync", lambda endpoint: object())
    kwargs.setdefault("context_receipt", lambda client, publication: {"contextHash": "h-" + publication["publicationId"], "reason": None})
    client = CyclotronClient(validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"]),
                             sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0) if cyclotron else None
    return run_router(store, "hn", now=now, cyclotron=client, **kwargs)


def routing_of(table):
    return {k[1]: v["routing"] for k, v in sorted(table.items.items()) if k[1].startswith("DISC#")}


# --- config and request building -------------------------------------------------------------------

def test_config_validation_accepts_the_shape_and_rejects_unsafe_values():
    parsed = validate_router_config(router_config())
    assert "maxItemsPerRun" not in parsed and parsed["feedback"] is True and parsed["mode"] == "live"
    assert parsed["publications"][1]["corpusKey"] == "ai-ml-research"
    assert parsed["publications"][0]["output"] == "anth-us-relevance"
    for bad in ({"mode": "maybe"}, {"publications": []},
                {"cyclotron": {**router_config()["cyclotron"], "endpoint": "https://example.org"}},
                {"cyclotron": {**router_config()["cyclotron"], "roleArn": ""}},
                {"publications": [{**router_config()["publications"][0], "appsyncEndpoint": "https://evil.example/graphql"}]},
                {"publications": [router_config()["publications"][0]] * 2}):
        with pytest.raises(ValueError):
            validate_router_config({**router_config(), **bad})
    assert validate_router_config(router_config("dry-run", cyclotron={**router_config()["cyclotron"], "roleArn": ""}))["mode"] == "dry-run"


def test_request_ids_are_content_addressed_and_bound_to_every_input():
    payload = {"bindingRevision": "1", "item": {"id": "hn-1", "values": {"title": "T"}}}
    base = request_id("a", "r", "p", payload)
    assert base == request_id("a", "r", "p", payload) and len(base) == 64
    assert base == request_id("a", "r", "p", {"item": {"values": {"title": "T"}, "id": "hn-1"}, "bindingRevision": "1"})
    changed_value = {**payload, "item": {"id": "hn-1", "values": {"title": "U"}}}
    assert len({base, request_id("b", "r", "p", payload), request_id("a", "s", "p", payload),
                request_id("a", "r", "q", payload), request_id("a", "r", "p", payload, 1),
                request_id("a", "r", "p", {**payload, "bindingRevision": "2"}),
                request_id("a", "r", "p", changed_value)}) == 7


def test_decide_request_has_the_exact_contract_shape(table):
    config = validate_router_config(router_config())
    disc = table.items[("MONITOR#hn", "DISC#101#000001")]
    built = build_decide_request(config, config["publications"][0], disc)
    body = built["body"]
    assert built["path"] == "/machine/bindings/anth-us/operations"
    assert body["contractVersion"] == "cyclotron-decision/v1" and body["operation"] == "decide"
    assert body["requestId"] == request_id("acct-1", "run-1", "anth-us", body["payload"])
    assert body["payload"] == {"bindingRevision": "1", "item": {"id": "hn-101", "values": {
        "title": "Alpha source", "url": "https://example.org/alpha", "source": "hacker-news",
        "sourceItemUrl": "https://news.ycombinator.com/item?id=101", "text": "Alpha source\nhttps://example.org/alpha"}}}


@pytest.mark.parametrize("mutate", [
    lambda b: b.update(contractVersion="v0"), lambda b: b.update(operation="delete"),
    lambda b: b.update(requestId="short"), lambda b: b["payload"].update(extra=1),
    lambda b: b["payload"]["item"]["values"].update(text="mismatch"),
    lambda b: b["payload"]["item"]["values"].pop("url"),
    lambda b: b["payload"]["item"].update(id="other-1")])
def test_validation_rejects_off_contract_bodies(table, mutate):
    config = validate_router_config(router_config())
    body = deepcopy(build_decide_request(config, config["publications"][0], table.items[("MONITOR#hn", "DISC#101#000001")])["body"])
    mutate(body)
    with pytest.raises(ValueError):
        validate_request(body)


# --- dry run ------------------------------------------------------------------------------------------

def test_dry_run_builds_validates_and_records_receipts_without_any_cyclotron_call(table3):
    store, _ = setup_router(table3, mode="dry-run")
    contexts = {"anth-us": {"contextHash": None, "reason": "no stored policy"},
                "p-apyr-us": {"contextHash": None, "reason": "no stored policy"},
                "threat-intelligence": {"contextHash": "abc", "reason": None}}
    result = go(table3, store, None, context_receipt=lambda client, pub: contexts[pub["publicationId"]])
    assert result["status"] == "complete" and result["mode"] == "dry-run" and result["counts"]["dryRunValidated"] == 3
    assert set(routing_of(table3).values()) == {"dry-run-validated"}     # every collected story, not a batch of them
    route = table3.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert set(route["dryRun"]["requests"]) == set(PUBS) and route["dryRun"]["count"] == 1
    assert route["dryRun"]["contexts"]["anth-us"] == {"contextHash": None, "reason": "no stored policy"}
    assert route["dryRun"]["contexts"]["threat-intelligence"]["contextHash"] == "abc"
    request = route["dryRun"]["requests"]["p-apyr-us"]
    assert request["path"] == "/machine/bindings/p-apyr-us/operations" and request["body"]["operation"] == "decide"
    receipt = table3.by_prefix("ROUTERUN#")[0]
    assert receipt["mode"] == "dry-run" and receipt["counts"]["dryRunValidated"] == 3
    # the next dry-run advances through the backlog instead of revalidating the same items
    go(table3, store, None, now=3000)
    assert routing_of(table3)["DISC#103#000001"] == "dry-run-validated"
    assert table3.items[("MONITOR#hn", "ROUTE#101#000001")]["dryRun"]["count"] == 1


def test_dry_run_context_failure_is_recorded_not_fatal(table):
    store, _ = setup_router(table, mode="dry-run")

    def explode(client, publication):
        raise RuntimeError("never reached: the real receipt function catches")

    result = go(table, store, None, appsync=lambda e: (_ for _ in ()).throw(OSError("no route")),
                context_receipt=mr.editorial_context_receipt)
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert result["status"] == "complete"
    assert route["dryRun"]["contexts"]["anth-us"]["contextHash"] is None and "no route" in route["dryRun"]["contexts"]["anth-us"]["reason"]


def test_flipping_to_live_after_dry_run_processes_validated_items_with_identical_request_ids(table):
    store, cyclotron = setup_router(table, mode="dry-run")
    go(table, store, None)
    dry_ids = {p: r["requestId"] for p, r in table.items[("MONITOR#hn", "ROUTE#101#000001")]["dryRun"]["requests"].items()}
    table.put_item(router_config("live"))
    delivery = Delivery()
    go(table, store, cyclotron, now=3000, deliver=delivery)
    assert {c[2]["requestId"] for c in cyclotron.posts()} == set(dry_ids.values())
    assert routing_of(table)["DISC#101#000001"] == "routed"


# --- live ---------------------------------------------------------------------------------------------

def test_live_happy_path_one_shared_decision_and_per_publication_delivery(table):
    store, cyclotron = setup_router(table)
    cyclotron.labels = {("hn-101", "p-apyr-us"): "exclude"}
    delivery = Delivery()
    result = go(table, store, cyclotron, deliver=delivery)
    assert result["status"] == "complete" and result["counts"]["decided"] == 1 and result["counts"]["routed"] == 1
    assert [c[1] for c in cyclotron.posts()] == [f"/machine/bindings/{p}/operations" for p in PUBS]
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    decision = route["decision"]
    assert decision["decisionId"] == "dec-hn-101" and decision["source"]["revision"] == 2
    assert decision["publications"]["p-apyr-us"] == {"output": "p-apyr-us-relevance", "label": "exclude", "fingerprint": "fp-p-apyr-us", "version": 3}
    assert sorted(p for p, *_ in delivery.calls) == ["anth-us", "threat-intelligence"]
    assert set(route["publications"]) == {"anth-us", "threat-intelligence"} and all(s["delivered"] for s in route["publications"].values())
    disc = table.items[("MONITOR#hn", "DISC#101#000001")]
    assert disc["routing"] == "routed" and "gsi1pk" not in disc and "gsi1sk" not in disc
    assert {k[1] for k in table.items if k[1].startswith("DELIV#")} == {
        "DELIV#anth-us#reference-anth-us-101", "DELIV#threat-intelligence#reference-threat-intelligence-101"}
    feedback_row = table.items[("MONITOR#hn", "DELIV#anth-us#reference-anth-us-101")]
    assert feedback_row["gsi1pk"] == "FEEDBACK#hn#pending" and feedback_row["output"] == "anth-us-relevance"
    # a rerun neither re-sends nor re-delivers anything for the routed item
    go(table, store, cyclotron, now=3000, deliver=delivery)
    assert len([c for c in delivery.calls if c[1] == "101"]) == 2
    assert len([c for c in cyclotron.posts() if c[2]["payload"]["item"]["id"] == "hn-101"]) == 3
    assert routing_of(table)["DISC#101#000001"] == "routed"


def test_decision_receipt_keeps_a_valid_confidence_for_the_monitoring_page(table):
    store, cyclotron = setup_router(table)
    cyclotron.confidence = {("hn-101", "anth-us"): 0.91234, ("hn-101", "p-apyr-us"): 1.7, ("hn-101", "threat-intelligence"): "high"}
    go(table, store, cyclotron)
    publications = table.items[("MONITOR#hn", "ROUTE#101#000001")]["decision"]["publications"]
    assert publications["anth-us"]["confidence"] == Decimal("0.9123")
    assert "confidence" not in publications["p-apyr-us"] and "confidence" not in publications["threat-intelligence"]


def test_retired_ceilings_are_ignored_and_never_become_router_state():
    base = router_config()
    configured = validate_router_config({**base, "ceilings": {"decisionsTotal": 300, "decisionsPerDay": 100, "items": 300}})
    assert configured["mode"] == "live" and "ceilings" not in configured
    # Old stored quota payloads have no authority and may be malformed without
    # blocking routing or being reflected as active configuration.
    for retired in ({"decisionsTotal": 0}, {"decisionsPerDay": "many"}, {"items": -1}, {"surprise": 1}, "300"):
        assert "ceilings" not in validate_router_config({**base, "ceilings": retired})


def test_all_exclude_routes_without_delivery(table):
    store, cyclotron = setup_router(table)
    cyclotron.labels = {("hn-101", p): "exclude" for p in PUBS}
    delivery = Delivery()
    go(table, store, cyclotron, deliver=delivery)
    assert not delivery.calls and routing_of(table)["DISC#101#000001"] == "routed"
    assert not [k for k in table.items if k[1].startswith("DELIV#")]


@pytest.mark.parametrize("status,code", [(503, "provider_key_unavailable"), (429, "request_ceiling_reached"),
                                         (507, "standing_capacity_reached"), (409, "run_busy"),
                                         (503, "live publication predictions are disabled")])
def test_post_refusals_stop_the_sweep_and_leave_items_collected_without_retry(table, status, code):
    store, cyclotron = setup_router(table)
    cyclotron.post_override["anth-us"] = (status, {"code": code} if " " not in code else {"error": code})
    result = go(table, store, cyclotron)
    assert result["status"] == "stopped" and len(cyclotron.posts()) == 1
    assert set(routing_of(table).values()) == {"collected"}
    assert table.by_prefix("ROUTERUN#")[0]["stoppedBy"] == code
    assert "anth-us" not in table.items[("MONITOR#hn", "ROUTE#101#000001")].get("jobs", {})   # a refused POST may be sent later
    cyclotron.post_override.clear()
    go(table, store, cyclotron, now=3000)
    assert "routed" in set(routing_of(table).values())


def test_run_busy_poll_refusal_stops_the_sweep_and_never_reposts(table):
    store, cyclotron = setup_router(table)
    cyclotron.poll_override["p-apyr-us"] = (409, {"code": "run_busy"})
    result = go(table, store, cyclotron)
    assert result["status"] == "stopped" and result["stoppedBy"] == "run_busy"
    assert set(routing_of(table).values()) == {"collected"}
    posts = len(cyclotron.posts())
    cyclotron.poll_override.clear()
    go(table, store, cyclotron, now=3000)
    first = [c for c in cyclotron.posts() if c[2]["payload"]["item"]["id"] == "hn-101"]
    assert len(first) == 3 and len(cyclotron.posts()) > posts      # item 101 was not re-POSTed per publication
    assert routing_of(table)["DISC#101#000001"] == "routed"


@pytest.mark.parametrize("status,code", [(503, "provider_key_unavailable"), (429, "request_ceiling_reached"),
                                         (507, "standing_capacity_reached")])
def test_non_consuming_poll_refusals_retry_under_a_new_request_id(table, status, code):
    store, cyclotron = setup_router(table)
    cyclotron.poll_override["p-apyr-us"] = (status, {"code": code})
    result = go(table, store, cyclotron)
    assert result["status"] == "stopped" and result["stoppedBy"] == code
    assert set(routing_of(table).values()) == {"collected"}
    assert table.items[("MONITOR#hn", "ROUTE#101#000001")]["attempt"] == 1
    cyclotron.poll_override.clear()
    go(table, store, cyclotron, now=3000)
    ids = [c[2]["requestId"] for c in cyclotron.posts() if c[2]["payload"]["item"]["id"] == "hn-101"]
    assert len(ids) == len(set(ids)) and len(ids) >= 3
    assert routing_of(table)["DISC#101#000001"] == "routed"


def test_source_refused_marks_the_item_refused_and_moves_on(table):
    store, cyclotron = setup_router(table)
    cyclotron.post_override["anth-us"] = (409, {"code": "source_refused"})
    go(table, store, cyclotron)
    assert set(routing_of(table).values()) == {"refused"}
    disc = table.items[("MONITOR#hn", "DISC#101#000001")]
    assert "gsi1pk" not in disc and table.items[("MONITOR#hn", "ROUTE#101#000001")]["final"]["reason"] == "source_refused"


def test_uncertain_post_is_never_repeated(table):
    store, cyclotron = setup_router(table)
    cyclotron.post_override["anth-us"] = (500, {})
    go(table, store, cyclotron)
    assert routing_of(table)["DISC#101#000001"] == "uncertain"
    cyclotron.post_override.clear()
    go(table, store, cyclotron, now=3000)
    assert [c for c in cyclotron.posts() if c[2]["payload"]["item"]["id"] == "hn-101"] == [cyclotron.posts()[0]]


def test_pending_job_is_resumed_by_polling_only(table):
    store, cyclotron = setup_router(table)
    cyclotron.pending_polls = 10_000
    state = {"t": 0}
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    ticking = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http,
                              sleep=lambda s: state.__setitem__("t", state["t"] + s), clock=lambda: state["t"])
    result = run_router(store, "hn", now=2000, cyclotron=ticking, appsync=lambda e: object(), deliver=Delivery(),
                        context_receipt=lambda c, p: {})
    assert result["status"] == "awaiting" and result["stoppedBy"] == "awaiting"
    assert routing_of(table)["DISC#101#000001"] == "collected"
    job = table.items[("MONITOR#hn", "ROUTE#101#000001")]["jobs"]["anth-us"]
    assert job["jobId"] and len(cyclotron.posts()) == 3   # every binding is posted before anything waits
    cyclotron.pending_polls = 0
    go(table, store, cyclotron, now=2600)
    assert len(cyclotron.posts()) == 3          # one per publication in total: no POST was repeated
    assert routing_of(table)["DISC#101#000001"] == "routed"


def test_a_long_pending_per_publication_job_is_given_up_at_its_deadline_and_never_asked_again(table):
    store, cyclotron = setup_router(table)
    cyclotron.pending_polls = 10_000
    go(table, store, cyclotron, now=2000)
    assert not hasattr(mr, "MAX_PENDING_JOB_SECONDS")             # the old error-making age limit stays gone
    go(table, store, cyclotron, now=2000 + mr.DECISION_GIVE_UP_SECONDS - 1, task="collect")
    assert routing_of(table)["DISC#101#000001"] == "collected"
    go(table, store, cyclotron, now=2000 + mr.DECISION_GIVE_UP_SECONDS + mr.POLL_BACKOFF_MAX, task="collect")
    assert routing_of(table)["DISC#101#000001"] == "undecided"
    assert table.items[("MONITOR#hn", "ROUTE#101#000001")]["final"]["routing"] == "undecided"
    asked = len(cyclotron.calls)
    go(table, store, cyclotron, now=2000 + 31 * 86400, task="collect")
    assert len(cyclotron.calls) == asked and len(cyclotron.posts()) == 3


def test_reopen_stale_finals_restores_only_the_age_limit_finals_and_the_collector_delivers_them(table3):
    store, cyclotron = setup_router(table3)
    cyclotron.pending_polls = 10_000
    go(table3, store, cyclotron, now=2000)
    route_sk, disc_sk = ("MONITOR#hn", "ROUTE#101#000001"), ("MONITOR#hn", "DISC#101#000001")
    # what the old limit did: final error, out of the routing partition, jobs kept
    route = table3.items[route_sk]
    route["final"] = {"routing": "error", "reason": mr.STALE_FINAL_REASON, "at": "x"}
    original = dict(table3.items[disc_sk])
    mr.set_routing(store, "hn", table3.items[disc_sk], "error", None)
    other = table3.items[("MONITOR#hn", "ROUTE#102#000001")]
    other["final"] = {"routing": "error", "reason": "lab does not know the job", "at": "x"}
    mr.set_routing(store, "hn", table3.items[("MONITOR#hn", "DISC#102#000001")], "error", None)
    assert "gsi1pk" not in table3.items[disc_sk]
    jobs_before = deepcopy({k: route.get(k) for k in ("jobs", "combinedJob")})
    result = go(table3, store, cyclotron, now=3000, task="reopen-stale-finals")
    assert result["reopened"] == 1 and result["status"] == "complete"
    assert "final" not in table3.items[route_sk] and {k: table3.items[route_sk].get(k) for k in jobs_before} == jobs_before
    assert table3.items[disc_sk]["routing"] == "collected" and table3.items[disc_sk]["gsi1pk"] == "ROUTING#hn#collected"
    assert table3.items[disc_sk]["gsi1sk"] == original["gsi1sk"]
    assert table3.items[("MONITOR#hn", "ROUTE#102#000001")]["final"]["reason"] == "lab does not know the job"
    assert routing_of(table3)["DISC#102#000001"] == "error"
    assert go(table3, store, cyclotron, now=3001, task="reopen-stale-finals")["reopened"] == 0
    cyclotron.pending_polls = 0
    go(table3, store, cyclotron, now=4000, task="collect")
    assert routing_of(table3)["DISC#101#000001"] == "routed" and routing_of(table3)["DISC#102#000001"] == "error"


def test_divergent_decisions_are_an_error_not_a_delivery(table):
    store, cyclotron = setup_router(table)
    original = cyclotron.http

    def diverge(method, url, headers, body, timeout):
        status, payload = original(method, url, headers, body, timeout)
        if method == "GET" and "/threat-intelligence/" in url:
            payload["decision"]["decisionId"] = "other-decision"
        return status, payload

    cyclotron.http = diverge
    delivery = Delivery()
    go(table, store, cyclotron, deliver=delivery)
    assert routing_of(table)["DISC#101#000001"] == "error" and not delivery.calls


def test_delivery_failure_is_isolated_per_publication_and_retried_with_backoff(table3):
    store, cyclotron = setup_router(table3)
    delivery = Delivery()
    delivery.fail = {"p-apyr-us"}
    go(table3, store, cyclotron, deliver=delivery)
    route = table3.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert route["publications"]["anth-us"]["delivered"] and route["publications"]["threat-intelligence"]["delivered"]
    assert not route["publications"]["p-apyr-us"]["delivered"] and route["publications"]["p-apyr-us"]["attempts"] == 1
    assert "backend unavailable" in route["publications"]["p-apyr-us"]["lastError"]
    disc = table3.items[("MONITOR#hn", "DISC#101#000001")]
    assert disc["routing"] == "decided" and disc["gsi1pk"] == "ROUTING#hn#decided"
    # not due yet: the decided item is skipped, new items proceed
    go(table3, store, cyclotron, now=2100, deliver=delivery)
    assert route["publications"]["p-apyr-us"]["attempts"] == 1
    assert routing_of(table3)["DISC#102#000001"] == "decided"    # a new item was decided and delivered to the healthy publications
    assert table3.items[("MONITOR#hn", "ROUTE#102#000001")]["publications"]["anth-us"]["delivered"]
    delivery.fail = set()
    before = list(delivery.calls)
    go(table3, store, cyclotron, now=2000 + 301, deliver=delivery)
    new_calls = delivery.calls[len(before):]
    assert ("p-apyr-us", "101") in {(p, s) for p, s, *_ in new_calls}
    assert not {(p, s) for p, s, *_ in new_calls} & {("anth-us", "101"), ("threat-intelligence", "101")}
    assert routing_of(table3)["DISC#101#000001"] == "routed"
    assert len([k for k in table3.items if k[1].startswith("DELIV#") and "-101" in k[1]]) == 3


class HeldDelivery(Delivery):
    """A backend whose newsroom is on hold: the write is refused the way AppSync reports an explicit deny, until the hold is lifted."""

    REFUSAL = ("GraphQL request failed: User: arn:aws:sts::ACCOUNT:assumed-role/data-role/session is not authorized to perform: dynamodb:PutItem "
               "on resource: table/Reference with an explicit deny in a resource-based policy")

    def __init__(self):
        super().__init__()
        self.held = True

    def __call__(self, client, publication, disc, decision, config):
        if self.held and publication["publicationId"] == "anth-us":
            self.calls.append((publication["publicationId"], disc["sourceId"], decision["decisionId"], decision["label"]))
            raise RuntimeError(self.REFUSAL)
        return super().__call__(client, publication, disc, decision, config)


def test_a_delivery_refused_by_a_newsroom_hold_is_kept_logged_as_held_and_delivered_after_the_hold_is_lifted(table, capsys):
    store, cyclotron = setup_router(table)
    delivery = HeldDelivery()
    result = go(table, store, cyclotron, deliver=delivery)
    route_key = ("MONITOR#hn", "ROUTE#101#000001")
    state = table.items[route_key]["publications"]["anth-us"]
    assert result["counts"]["deliveryFailed"] >= 1 and not state["delivered"] and state["attempts"] == 1
    assert state["lastError"].startswith("This newsroom is on hold for a move") and "explicit deny" not in state["lastError"]
    printed = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{") and '"delivery"' in line]
    assert printed and printed[0]["delivery"] == "held" and "tried again after the hold is lifted" in printed[0]["message"]
    assert table.items[("MONITOR#hn", "DISC#101#000001")]["routing"] == "decided"
    delivery.held = False
    go(table, store, cyclotron, now=int(table.items[route_key]["nextAttemptAt"]), deliver=delivery)
    assert table.items[route_key]["publications"]["anth-us"]["delivered"] and routing_of(table)["DISC#101#000001"] == "routed"


def test_lease_contention_and_expiry(table):
    store, cyclotron = setup_router(table, mode="dry-run")
    assert store.acquire_router_lock("hn", "other", now=2000)
    assert go(table, store, None, now=2010)["status"] == "locked"
    assert not table.by_prefix("ROUTERUN#")
    assert ("MONITOR#hn", "LOCK") not in table.items          # the collector's lock key is separate
    assert go(table, store, None, now=2000 + mr.LEASE_SECONDS + 1)["status"] == "complete"
    assert ("MONITOR#hn", mr.ROUTER_LOCK_SK) not in table.items


def test_not_configured_and_disabled(table):
    store = RouterStore(table)
    assert run_router(store, "hn", now=1)["status"] == "not_configured"
    table.put_item(router_config(enabled=False))
    assert run_router(store, "hn", now=1)["status"] == "disabled"


# --- Cyclotron client -------------------------------------------------------------------------------------

def test_client_signs_with_sigv4_for_execute_api_and_the_account_header():
    pytest.importorskip("botocore")
    config = validate_router_config(router_config())
    sign = mr.sigv4_signer(config, lambda: {"key": "AKIDEXAMPLE", "secret": "secret", "token": "token"})
    headers = {k.lower(): v for k, v in sign("POST", config["cyclotron"]["endpoint"] + "/machine/bindings/anth-us/operations", b"{}").items()}
    assert "/us-east-1/execute-api/aws4_request" in headers["authorization"]
    assert headers["x-cyclotron-account"] == "acct-1" and headers["x-amz-security-token"] == "token"
    assert "x-cyclotron-account" in headers["authorization"]


# --- feedback -----------------------------------------------------------------------------------------------

class FakeAppSync:
    def __init__(self, references):
        self.references = references

    def get_record(self, model, record_id):
        assert model == "Reference"
        return self.references.get(record_id)

    def list_by_index(self, index, key, fields=None):
        """The References of the status named at the end of the key. Every publication sees all of them; a delivery row picks its own."""
        assert index == "referencesByCurationStatusKey"
        return [{"id": record_id, **record} for record_id, record in self.references.items() if record.get("curationStatus") == key.rsplit("#", 1)[1]]


def delivered_table(table, labels=None):
    store, cyclotron = setup_router(table)
    go(table, store, cyclotron, deliver=Delivery())
    return store, cyclotron


def feedback_run(table, store, cyclotron, references, now=5000, **kwargs):
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    return run_router(store, "hn", now=now, task="feedback", cyclotron=client,
                      appsync=lambda e: FakeAppSync(references), deliver=Delivery(), **kwargs)


def ref(status, actor, at="2026-10-21T01:00:00Z", kind="human", delegation=None):
    """A Reference with its latest vote. Whose vote it is comes from the recorded ``curationActorKind``, never from the label."""
    row = {"curationStatus": status, "curationStatusUpdatedBy": actor, "curationStatusUpdatedAt": at}
    if kind:
        row["curationActorKind"] = kind
    if delegation:
        row["curationDelegation"] = json.dumps(delegation)
    return row


def test_feedback_maps_accepted_and_rejected_to_labels_with_deterministic_request_ids(table):
    store, cyclotron = delivered_table(table)
    references = {"reference-anth-us-101": ref("accepted", "user:sub-1"),
                  "reference-p-apyr-us-101": ref("rejected", "user:sub-2"),
                  "reference-threat-intelligence-101": ref("pending", "papyrus-monitoring-worker", kind=None)}
    result = feedback_run(table, store, cyclotron, references)
    assert result["feedback"]["sent"] == 2 and result["feedback"]["pending"] == 0   # the worker's pending Reference is not a vote
    sent = {c[1].split("/")[3]: c[2] for c in cyclotron.posts() if c[2]["operation"] == "feedback"}
    assert sent["anth-us"]["payload"] == {"bindingRevision": "1", "itemId": "hn-101", "itemRevision": 2,
                                          "output": "anth-us-relevance", "label": "include",
                                          "caller": "anth-us.example", "reviewer": "user:sub-1"}
    assert sent["p-apyr-us"]["payload"]["label"] == "exclude"
    from hashlib import sha256
    assert sent["anth-us"]["requestId"] == sha256("\n".join(["reference-anth-us-101", "accepted", "2026-10-21T01:00:00Z", "item:hn:hn-101"]).encode()).hexdigest()
    fb = [v for k, v in table.items.items() if k[1].startswith("FB#")]
    assert {f["outcome"] for f in fb} == {"sent"} and len(fb) == 2
    done = table.items[("MONITOR#hn", "DELIV#anth-us#reference-anth-us-101")]
    assert done["feedback"] == "sent" and "gsi1pk" not in done
    # rerun: both votes have receipts, so nothing is re-sent
    again = feedback_run(table, store, cyclotron, references, now=6000)
    assert again["feedback"]["sent"] == 0 and again["feedback"]["unchanged"] == 2
    assert len([c for c in cyclotron.posts() if c[2]["operation"] == "feedback"]) == 2


def test_held_decisions_send_no_decide_request_and_say_so_in_the_receipt(table):
    store, cyclotron = setup_router(table, holdDecisions=True)
    result = go(table, store, cyclotron)
    assert cyclotron.posts() == [] and result["stoppedBy"] == "decisions_held"
    receipt = [v for k, v in table.items.items() if k[1].startswith("ROUTERUN#")][0]
    assert receipt["stoppedBy"] == "decisions_held"


def test_max_decisions_counts_combined_posts_across_stories_and_reports_them(table3):
    store, cyclotron = setup_router(table3)
    cyclotron.combined_enabled = True
    result = go(table3, store, cyclotron, max_decisions=1)
    combined = [c for c in cyclotron.combined_calls if c[0] == "POST"]
    assert len(combined) == 1 and cyclotron.posts() == []
    assert result["stoppedBy"] == "max_decisions" and len(result["posted"]) == 1
    sent = result["posted"][0]
    assert sent["requestId"] == combined[0][2]["requestId"] and sent["jobId"] and sent["sourceId"] == "101"
    receipt = [v for k, v in table3.items.items() if k[1].startswith("ROUTERUN#")][0]
    assert receipt["stoppedBy"] == "max_decisions" and receipt["posted"] == result["posted"]


def test_max_decisions_counts_per_publication_posts_together(table3):
    store, cyclotron = setup_router(table3)   # no combined endpoint: three publications per story, one POST each
    result = go(table3, store, cyclotron, max_decisions=2)
    assert len(cyclotron.posts()) == 2 and result["stoppedBy"] == "max_decisions"
    assert [p["requestId"] for p in result["posted"]] == [c[2]["requestId"] for c in cyclotron.posts()]
    assert all(p["jobId"] and p["sourceId"] for p in result["posted"])


def test_hold_override_posts_while_config_holds_and_never_changes_config(table):
    store, cyclotron = setup_router(table, holdDecisions=True)
    result = go(table, store, cyclotron, hold_override=True, max_decisions=1)
    assert len(cyclotron.posts()) == 1 and result["stoppedBy"] != "decisions_held" and len(result["posted"]) == 1
    assert table.items[("MONITOR#hn", "CONFIG#router")]["holdDecisions"] is True
    again = go(table, store, cyclotron, now=3000)
    assert again["stoppedBy"] == "decisions_held" and len(cyclotron.posts()) == 1


def test_without_the_canary_keys_a_run_is_unchanged(table3):
    store, cyclotron = setup_router(table3)
    result = go(table3, store, cyclotron)
    assert len(cyclotron.posts()) == 9 and result["stoppedBy"] != "max_decisions"
    held = collected_table(ONE_FEED)
    held_store, held_lab = setup_router(held, holdDecisions=True)
    assert go(held, held_store, held_lab)["stoppedBy"] == "decisions_held" and held_lab.posts() == []


def test_the_handler_passes_the_canary_keys_and_rejects_a_bad_cap(monkeypatch):
    import sys, types
    from papyrus_content import monitoring_router as mr
    seen = {}
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(resource=lambda n: types.SimpleNamespace(Table=lambda t: None), client=lambda n: None))
    monkeypatch.setenv("TABLE_NAME", "t")
    monkeypatch.setattr(mr, "RouterStore", lambda t: None)
    monkeypatch.setattr(mr, "run_router", lambda store, monitor, **kw: seen.update(kw) or {"runId": "r", "status": "complete", "posted": [{"requestId": "q", "jobId": "j", "sourceId": "s"}]})
    out = mr.handler({"maxDecisions": 1, "holdOverride": False}, None)
    assert seen["max_decisions"] == 1 and seen["hold_override"] is True and out["posted"][0]["jobId"] == "j"
    mr.handler({"holdOverride": True}, None)
    assert seen["max_decisions"] is None and seen["hold_override"] is False
    for bad in (0, -1, "2", True, 1.5):
        with pytest.raises(ValueError):
            mr.handler({"maxDecisions": bad}, None)


def test_a_disabled_router_still_does_nothing_even_when_decisions_are_held(table):
    store, cyclotron = setup_router(table, holdDecisions=True, enabled=False)
    assert go(table, store, cyclotron)["status"] == "disabled" and cyclotron.posts() == []


def test_feedback_is_still_sent_while_decisions_are_held(table):
    store, cyclotron = delivered_table(table)
    table.items[("MONITOR#hn", "CONFIG#router")]["holdDecisions"] = True
    before = len(cyclotron.posts())
    references = {"reference-anth-us-101": ref("accepted", "user:sub-1")}
    result = feedback_run(table, store, cyclotron, references)
    new = cyclotron.posts()[before:]
    assert result["feedback"]["sent"] == 1 and [c[2]["operation"] for c in new] == ["feedback"]


@pytest.mark.parametrize("record", [
    ref("accepted", "auto:cyclotron", kind="cyclotron"), ref("accepted", "auto:rule", kind="rule"),
    ref("accepted", "biblicus-import", kind="catalog"), ref("accepted", "papyrus-monitoring-worker", kind=None),
    ref("accepted", "auto:linked", kind=None)])
def test_feedback_skips_votes_a_machine_cast(table, record):
    store, cyclotron = delivered_table(table)
    result = feedback_run(table, store, cyclotron, {"reference-anth-us-101": record})
    assert result["feedback"]["sent"] == 0 and result["feedback"]["failed"] == 0 and result["feedback"]["unclassified"] == 0   # a machine's vote: never a candidate
    assert not [c for c in cyclotron.posts() if c[2]["operation"] == "feedback"]
    assert not [k for k in table.items if k[1].startswith("FB#")]


@pytest.mark.parametrize("label", ["Ryan via TI-c46828 E2E agent", "ChatGPT"])
def test_feedback_sends_an_agents_vote_as_a_label(table, label):
    store, cyclotron = delivered_table(table)
    result = feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", label, kind="agent")})
    assert result["feedback"]["sent"] >= 1 and result["feedback"]["unclassified"] == 0   # Ryan, 2026-12-23: an agent's label counts
    assert [c for c in cyclotron.posts() if c[2]["operation"] == "feedback"]


@pytest.mark.parametrize("label", ["Ryan via TI-c46828 E2E agent", "Papyrus content CLI", "ryan@example.com", "ChatGPT"])
def test_feedback_leaves_out_a_vote_with_no_recorded_actor_kind_and_counts_it(table, label):
    store, cyclotron = delivered_table(table)
    result = feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", label, kind=None)})
    assert result["feedback"]["sent"] == 0 and result["feedback"]["unclassified"] == 3   # whatever the label says: unknown decider, shown, never sent (the fake serves it to each of the 3 publications)
    assert not [c for c in cyclotron.posts() if c[2]["operation"] == "feedback"]


def test_feedback_sends_a_vote_a_person_cast_whatever_its_label_says(table):
    store, cyclotron = delivered_table(table)
    result = feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "Papyrus content CLI", kind="human")})
    assert result["feedback"]["sent"] == 1 and result["feedback"]["unclassified"] == 0


def test_feedback_sends_an_agents_vote_on_a_named_persons_recorded_instruction_as_that_person(table):
    store, cyclotron = delivered_table(table)
    instruction = {"onInstructionOf": "user:sub-9", "instruction": "Accept it."}
    result = feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "Claude", kind="agent", delegation=instruction)})
    sent = [c[2] for c in cyclotron.posts() if c[2]["operation"] == "feedback"]
    assert result["feedback"]["sent"] == 1 and sent[0]["payload"]["reviewer"] == "user:sub-9"


def test_feedback_is_off_unless_live_and_a_stored_switch_is_ignored(table):
    store, cyclotron = setup_router(table, feedback=False)   # a retired stored switch: no effect
    assert validate_router_config(router_config(feedback=False))["feedback"] is True
    go(table, store, cyclotron, deliver=Delivery())
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    assert feedback_run(table, store, cyclotron, refs)["feedback"]["status"] == "complete"
    sent = len([c for c in cyclotron.posts() if c[2]["operation"] == "feedback"])
    table.put_item(router_config("dry-run"))
    assert feedback_run(table, store, cyclotron, refs)["feedback"]["status"] == "off"
    assert len([c for c in cyclotron.posts() if c[2]["operation"] == "feedback"]) == sent


def test_feedback_refusal_stops_cleanly_and_uncertain_is_retried_later(table):
    store, cyclotron = delivered_table(table)
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    cyclotron.feedback_override = (503, {"code": "provider_key_unavailable"})
    result = feedback_run(table, store, cyclotron, refs)
    assert result["feedback"]["status"] == "stopped" and result["feedback"]["stoppedBy"] == "provider_key_unavailable"
    assert not [k for k in table.items if k[1].startswith("FB#")]          # nothing final was recorded: the next run asks again
    cyclotron.feedback_override = (500, {})
    assert feedback_run(table, store, cyclotron, refs, now=6000)["feedback"]["pending"] == 1
    cyclotron.feedback_override = None
    assert feedback_run(table, store, cyclotron, refs, now=7000)["feedback"]["sent"] == 1
    request_ids = {c[2]["requestId"] for c in cyclotron.posts() if c[2]["operation"] == "feedback"}
    assert len(request_ids) == 1           # every retry used the same idempotency key


def rebind(table, revision, since=None, only=None):
    cfg = router_config("live")
    cfg["cyclotron"] = cfg["cyclotron"] | {"bindingRevision": revision}
    for entry in cfg["publications"]:
        if since is not None and (only is None or entry["publicationId"] == only):
            entry["criteriaSince"] = since
    table.put_item(cfg)


def test_feedback_vote_under_older_binding_is_dropped_when_criteria_changed(table):
    store, cyclotron = delivered_table(table)
    rebind(table, "4", since="1", only="anth-us")          # anth-us criteria unchanged; the others default to "4"
    refs = {"reference-anth-us-101": ref("accepted", "user:a"), "reference-p-apyr-us-101": ref("accepted", "user:b")}
    result = feedback_run(table, store, cyclotron, refs)
    assert result["feedback"]["sent"] == 1 and result["feedback"]["skipped"] == 1
    sent = [c for c in cyclotron.posts() if c[2]["operation"] == "feedback"]
    assert len(sent) == 1 and "anth-us" in sent[0][1] and sent[0][2]["payload"]["bindingRevision"] == "4"
    dropped = table.items[("MONITOR#hn", "DELIV#p-apyr-us#reference-p-apyr-us-101")]
    assert dropped["feedback"] == "stale" and "gsi1pk" not in dropped
    assert [v["outcome"] for k, v in table.items.items() if k[1].startswith("FB#") and v["publicationId"] == "p-apyr-us"] == ["stale"]
    feedback_run(table, store, cyclotron, refs, now=6000)
    assert len([c for c in cyclotron.posts() if c[2]["operation"] == "feedback"]) == 1   # not retried


def test_criteria_unchanged_compares_numerically():
    from papyrus_content.monitoring_router import criteria_unchanged
    assert criteria_unchanged("10", "9") and not criteria_unchanged("3", "4") and criteria_unchanged("3", "3")
    assert criteria_unchanged("a", "a") and not criteria_unchanged("a", "b")


def test_feedback_for_an_item_decided_under_an_older_binding_is_sent_with_the_current_binding(table):
    store, cyclotron = delivered_table(table)
    rebind(table, "4", since="1")
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    row = table.items[("MONITOR#hn", "DELIV#anth-us#reference-anth-us-101")]
    assert row["bindingRevision"] == "1"
    assert feedback_run(table, store, cyclotron, refs)["feedback"]["sent"] == 1
    sent = [c[2] for c in cyclotron.posts() if c[2]["operation"] == "feedback"]
    assert [p["payload"]["bindingRevision"] for p in sent] == ["4"]


def test_feedback_binding_changed_is_retried_next_run_instead_of_stopping_the_sweep(table):
    store, cyclotron = delivered_table(table)
    refs = {"reference-anth-us-101": ref("accepted", "user:s"), "reference-p-apyr-us-101": ref("accepted", "user:t")}
    cyclotron.feedback_override = (409, {"detail": "publication binding changed"})
    result = feedback_run(table, store, cyclotron, refs)
    assert result["feedback"]["status"] == "partial" and result["feedback"]["failed"] == 2
    assert not [k for k in table.items if k[1].startswith("FB#")]
    cyclotron.feedback_override = None
    assert feedback_run(table, store, cyclotron, refs, now=6000)["feedback"]["sent"] == 2


def test_feedback_for_a_publication_missing_from_the_config_is_skipped_without_posting(table):
    store, cyclotron = delivered_table(table)
    cfg = router_config("live")
    cfg["publications"] = [p for p in cfg["publications"] if p["publicationId"] != "anth-us"]
    table.put_item(cfg)
    result = feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "user:s")})
    assert result["feedback"]["sent"] == 0 and result["feedback"]["failed"] == 0
    assert not [c for c in cyclotron.posts() if c[2]["operation"] == "feedback" and "anth-us" in c[1]]


def sent_feedback(cyclotron):
    return [c[2] for c in cyclotron.posts() if c[2]["operation"] == "feedback"]


def explained(status, actor, why, at="2026-10-21T01:00:00Z"):
    return ref(status, actor, at) | {"curationStatusReason": why}


def test_feedback_sends_the_editors_explanation_as_the_comment(table):
    store, cyclotron = delivered_table(table)
    refs = {"reference-anth-us-101": explained("rejected", "user:s", "  Just a product announcement.  "),
            "reference-p-apyr-us-101": ref("accepted", "user:t")}
    assert feedback_run(table, store, cyclotron, refs)["feedback"]["sent"] == 2
    sent = {c[1].split("/")[3]: c[2] for c in cyclotron.posts() if c[2]["operation"] == "feedback"}
    assert sent["anth-us"]["payload"]["comment"] == "Just a product announcement."
    assert "comment" not in sent["p-apyr-us"]["payload"]                   # no explanation: the field is left out, never sent empty
    from hashlib import sha256
    plain = sha256("\n".join(["reference-p-apyr-us-101", "accepted", "2026-10-21T01:00:00Z", f"item:hn:{sent['p-apyr-us']['payload']['itemId']}"]).encode()).hexdigest()
    assert sent["p-apyr-us"]["requestId"] == plain                         # a vote without an explanation leaves the explanation out of its id
    withwhy = sha256("\n".join(["reference-anth-us-101", "rejected", "2026-10-21T01:00:00Z", "Just a product announcement.", "item:hn:hn-101"]).encode()).hexdigest()
    assert sent["anth-us"]["requestId"] == withwhy
    receipts = {v["publicationId"]: v for k, v in table.items.items() if k[1].startswith("FB#")}
    assert receipts["anth-us"]["explained"] is True and receipts["p-apyr-us"]["explained"] is False
    assert "Just a product" not in json.dumps(receipts, default=str)       # the receipt does not copy the text


def test_a_changed_explanation_on_a_sent_vote_is_sent_again_as_a_new_request(table):
    store, cyclotron = delivered_table(table)
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    feedback_run(table, store, cyclotron, refs)
    assert feedback_run(table, store, cyclotron, refs, now=5500)["feedback"]["unchanged"] == 1
    refs = {"reference-anth-us-101": explained("accepted", "user:s", "Agent platforms.")}   # same status, same time: only the explanation is new
    again = feedback_run(table, store, cyclotron, refs, now=6000)
    assert again["feedback"]["sent"] == 1
    first, second = sent_feedback(cyclotron)
    assert first["requestId"] != second["requestId"] and "comment" not in first["payload"] and second["payload"]["comment"] == "Agent platforms."
    assert feedback_run(table, store, cyclotron, refs, now=7000)["feedback"]["sent"] == 0      # and then it is settled
    assert len(sent_feedback(cyclotron)) == 2


def test_an_editor_changing_a_sent_vote_reaches_the_cyclotron_as_a_correction(table):
    store, cyclotron = delivered_table(table)
    feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "user:s")})
    undone = explained("rejected", "user:s", "Not for us after all.", at="2026-10-22T01:00:00Z")   # Accept, then un-accept
    assert feedback_run(table, store, cyclotron, {"reference-anth-us-101": undone}, now=6000)["feedback"]["sent"] == 1
    first, second = sent_feedback(cyclotron)
    assert (first["payload"]["label"], second["payload"]["label"]) == ("include", "exclude") and second["payload"]["comment"] == "Not for us after all."
    assert len({first["requestId"], second["requestId"]}) == 2


def test_feedback_reads_the_votes_not_the_deliveries(table):
    """The pass starts from the editors' votes; it does not read each delivered Reference (a site has thousands, a few dozen are voted)."""
    store, cyclotron = delivered_table(table)
    reads = []

    class Counting(FakeAppSync):
        def get_record(self, model, record_id):
            reads.append(record_id)
            return super().get_record(model, record_id)

    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    refs = {"reference-anth-us-101": ref("accepted", "user:s"), "reference-p-apyr-us-101": ref("pending", "papyrus-monitoring-worker")}
    result = run_router(store, "hn", now=5000, task="feedback", cyclotron=client, appsync=lambda e: Counting(refs), deliver=Delivery())
    assert result["feedback"]["sent"] == 1 and reads == []


def test_feedback_reaches_a_vote_however_many_deliveries_came_before_it(table):
    store, cyclotron = delivered_table(table)
    for number in range(500):                                              # a long history of delivered, never-voted References
        key = f"DELIV#anth-us#reference-anth-us-old-{number}"
        table.items[("MONITOR#hn", key)] = {"pk": "MONITOR#hn", "sk": key, "publicationId": "anth-us", "referenceId": f"reference-anth-us-old-{number}",
                                            "itemId": "hn-1", "source": {"revision": 1}, "output": "anth-us-relevance", "bindingRevision": "1",
                                            "gsi1pk": "FEEDBACK#hn#pending", "gsi1sk": f"2026-10-01T00:00:00Z#{number}"}
    result = feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "user:s")})
    assert result["feedback"]["sent"] == 1


def test_a_routing_run_no_longer_runs_auto_accept_inline(table):
    store, cyclotron = delivered_table(table)
    result = go(table, store, cyclotron, now=6000)
    assert result["autoAccept"] == {}                                      # its own task, so a routing run can never starve it


def test_auto_accept_without_a_publication_fans_out_one_run_per_publication_and_does_nothing_itself(table):
    store, _ = setup_router(table)
    cfg = table.items[("MONITOR#hn", "CONFIG#router")]
    cfg["publications"][1]["autoAccept"] = {"enabled": False}
    started = []
    result = run_router(store, "hn", now=1, task="auto-accept", fan_out=started.append)
    expected = [p["publicationId"] for p in cfg["publications"] if p["publicationId"] != cfg["publications"][1]["publicationId"]]
    assert result["status"] == "fanned-out" and result["publications"] == expected == started
    assert not [k for k in table.items if k[1].startswith(("LOCK#", "ROUTERUN#"))]


def test_an_auto_accept_run_naming_a_publication_takes_its_own_lock_and_validates_the_name(table):
    store, _ = setup_router(table)
    cfg = table.items[("MONITOR#hn", "CONFIG#router")]
    pid = cfg["publications"][0]["publicationId"]
    assert run_router(store, "hn", now=1, task="route", publication_id=pid)["status"] == "error"
    assert run_router(store, "hn", now=1, task="auto-accept", publication_id="nowhere")["status"] == "error"
    assert store.acquire_router_lock("hn", "other", now=1000, sk=f"LOCK#auto-accept#{pid}")
    assert run_router(store, "hn", now=1010, task="auto-accept", publication_id=pid)["status"] == "locked"
    assert store.acquire_router_lock("hn", "route", now=1010)              # the routing lock and the other publications are not held
    assert store.acquire_router_lock("hn", "stories", now=1010, sk=f"LOCK#monitor-stories#{pid}")


def test_an_auto_accept_run_runs_only_the_named_publication(table, monkeypatch):
    store, cyclotron = setup_router(table)
    cfg = table.items[("MONITOR#hn", "CONFIG#router")]
    seen = []
    monkeypatch.setattr(mr, "run_auto_accept", lambda client, publication, policy, **kw: seen.append(publication["publicationId"]) or {
        "publicationId": publication["publicationId"], "status": "ran", "accepted": 0})
    pid = cfg["publications"][1]["publicationId"]
    result = run_router(store, "hn", now=1, task="auto-accept", publication_id=pid, cyclotron=object(), appsync=lambda e: object(), deliver=Delivery(),
                        time_left=lambda: 600)
    assert seen == [pid] and list(result["autoAccept"]) == [pid]


def test_auto_accept_has_its_own_hourly_schedules_for_hn_and_distinctive():
    resources = _template()["Resources"]
    hn, distinctive = resources["AutoAcceptSchedule"]["Properties"], resources["DistinctiveAutoAcceptSchedule"]["Properties"]
    assert json.loads(hn["Target"]["Input"]) == {"task": "auto-accept", "monitorId": "hn"}
    assert json.loads(distinctive["Target"]["Input"]) == {"task": "auto-accept", "monitorId": "web-distinctive"}
    for schedule in (hn, distinctive):
        assert schedule["ScheduleExpression"].startswith("cron(") and schedule["Target"]["RetryPolicy"]["MaximumRetryAttempts"] == 0
        assert schedule["Target"]["Arn"] == ("GetAtt", "RouterFunction.Arn")


# --- intake provenance, packaging, template --------------------------------------------------------------------

def test_intake_rationale_names_the_machine_decision():
    from papyrus_content.monitoring_intake import ReferenceIntake
    note = ReferenceIntake._machine_decision_note({"machineDecision": {"system": "cyclotron", "output": "x-relevance", "label": "include",
                                                                    "decisionId": "d1", "version": 3}})
    assert "cyclotron labelled x-relevance include" in note and "d1" in note
    assert ReferenceIntake._machine_decision_note({}) == ""


def test_the_router_zip_leaves_out_wheel_files_a_lambda_never_reads():
    sys.path.insert(0, str(ROOT / "infra" / "monitoring"))
    try:
        import build
    finally:
        sys.path.pop(0)
    for kept in ("humanus/check.py", "humanus/languages/zh-Hans.yml", "pydantic-2.12.5.dist-info/METADATA", "humanus-0.37.0.dist-info/entry_points.txt"):
        assert build.lambda_reads(kept), kept
    for dropped in ("pydantic-2.12.5.dist-info/RECORD", "pydantic_core/core_schema.pyi", "humanus/py.typed", "jsonschema/tests/test_validators.py", "jsonschema/benchmarks/issue232/issue.json"):
        assert not build.lambda_reads(dropped), dropped


def test_router_zip_imports_with_only_the_standard_library(tmp_path):
    sys.path.insert(0, str(ROOT / "infra" / "monitoring"))
    try:
        import build
        out = tmp_path / "router.zip"
        build.build_router(out)
    finally:
        sys.path.pop(0)
    root = tmp_path / "task"
    zipfile.ZipFile(out).extractall(root)
    names = zipfile.ZipFile(out).namelist()
    assert not [name for name in names if name.split("/")[0] in {"youtube_transcript_api", "defusedxml", "requests", "urllib3", "certifi", "charset_normalizer"}], \
        "the router zip carries no YouTube transcript package, nor the packages only it needed"
    assert any(name.startswith("yaml/") for name in names) and any(name.startswith("idna/") for name in names)
    assert out.stat().st_size < 6_820_000  # (PPY-4551d5: the finding dismissals module and the `guidelines findings dismiss` handler add about 3 KB, which together with the feedback pass code left under 6,760,000 too little room on the Mac; 12-25: the feedback pass's per-site counts, conflict outcome and waiting snapshot, and the site-by-site feedback commands, about 6 KB, which crossed 6,750,000; 12-24: the newsletter and LinkedIn code merged that day add about 3.5 KB, which crossed 6,700,000; batch 12-15 e: the measured related_content step and the automatic Reference links add about 4 KB, which crossed 6,600,000; 6.26: the quality decision, gated-write door, lists handlers and coverage lookup add about 130 KB; PPY-dd0653 and PPY-7b05f7: the agent context loader, the runbook generator and the `agents_runbook` row, about 30 KB; PPY-34785c: the neighbour evidence module and its gate in the section selector and the vote's recorded neighbourhood, about 20 KB; PPY-617c64 and PPY-08bb30: the references and knowledge handlers, the review writes and the grammar words net about 1 KB over the CLI commands they replace; PPY-ab68be: announcement hashtags chosen by their activity on X add the candidate proposal, the count through the broadcast function and the choice, measured 6,370,413 bytes; PPY-daf8fc: announcement rules as a list add the operation `announcements_settings_check`, the rule schemas and the rule-flag fields of the operation table, about 5 KB; PPY-45c2ef: monitor stories under the spend ledger bring the spend brake, ledger, unusual-cost flag and agent-policy reader, about 20 KB; the operation table grows with each operation the router carries but never calls: PPY-e4ae3a added three, PPY-51f96f one; PPY-9b8e59's review index and engine wake a few hundred bytes; PPY-97180c's agents_wake_overdue) PyYAML, the drafting modules, and the editorial gate's wheels (Humanus, the Jev client, pydantic-core, rpds); no YouTube transcript package (PPY-d294d8: YouTube refuses cloud addresses)
    code = (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "import papyrus_content.monitoring_router as r, papyrus_content.monitoring_intake as i, papyrus_content.editorial_context as e\n"
        "import papyrus_content.monitor_stories_spend, papyrus_content.ideas.story_plan  # the spend brake and ledger of monitor stories (PPY-45c2ef)\n"
        "from papyrus_content.relation_types import load_semantic_relation_type_seeds\n"
        "from papyrus_content.newsroom_doctrine import DOCTRINE_DEFINITION_BY_KIND\n"
        "assert load_semantic_relation_type_seeds() and DOCTRINE_DEFINITION_BY_KIND\n"
        "import yaml; assert not yaml.__with_libyaml__\n"
        "assert not any(m in sys.modules for m in ('pydantic', 'biblicus', 'httpx', 'tiktoken'))\n")
    env = {"PAPYRUS_ROOT": str(root), "PATH": "/usr/bin:/bin"}
    done = subprocess.run([sys.executable, "-S", "-c", code, str(root)], capture_output=True, text=True, env=env, cwd=tmp_path)
    assert done.returncode == 0, done.stderr


def test_collector_zip_is_independent_of_the_router():
    sys.path.insert(0, str(ROOT / "infra" / "monitoring"))
    try:
        import build
    finally:
        sys.path.pop(0)
    collector = build.package_modules(build.COLLECTOR_ROOTS)
    assert "monitoring_router" not in collector
    assert {"monitoring", "monitoring_cloud", "monitoring_huggingface", "monitoring_paging"} <= set(collector)


def test_collector_zip_imports_everything_it_needs(tmp_path):
    """The collector zip is the import closure of its roots, so a module added to monitoring_cloud is never left out."""
    sys.path.insert(0, str(ROOT / "infra" / "monitoring"))
    try:
        import build
    finally:
        sys.path.pop(0)
    import subprocess
    import zipfile
    out = tmp_path / "collector.zip"
    build.build(out)
    zipfile.ZipFile(out).extractall(tmp_path / "unzipped")
    result = subprocess.run([sys.executable, "-I", "-c", "import papyrus_content.monitoring_cloud"],
                            cwd=tmp_path / "unzipped", capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "web_structured_metadata" in build.router_modules() and "biblicus_runner" not in build.router_modules() and "monitoring_router" in build.router_modules()


def _template():
    class Loader(yaml.SafeLoader):
        pass
    Loader.add_multi_constructor("!", lambda loader, suffix, node: (suffix, loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode)
                                                                      else loader.construct_sequence(node, deep=True) if isinstance(node, yaml.SequenceNode)
                                                                      else loader.construct_mapping(node, deep=True)))
    return yaml.load(TEMPLATE.read_text(), Loader=Loader)


def test_router_role_may_batch_write_its_own_table_only():
    statements = _template()["Resources"]["RouterRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    batch = [s for s in statements if "dynamodb:BatchWriteItem" in (s["Action"] if isinstance(s["Action"], list) else [s["Action"]])]
    assert [s["Sid"] for s in batch] == ["MonitoringTable"]   # the plan's step rows (story_plan.ROW_BATCH) go in batches; nowhere else
    assert batch[0]["Resource"][0] == ("GetAtt", "MonitoringTable.Arn")


def test_router_role_is_least_privilege():
    template = _template()
    statements = template["Resources"]["RouterRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    assert {s["Sid"] for s in statements} == {"MonitoringTable", "OwnLogs", "FailedInvocations", "CyclotronMachineInvoker",
                                              "PublicationReferenceIntake", "SuggestQueueSend", "StoryQueueSend", "SiteAgentPolicyRows", "SiteAgentPolicyBody"}
    by_sid = {s["Sid"]: s for s in statements}
    assert by_sid["CyclotronMachineInvoker"]["Action"] == "sts:AssumeRole" and by_sid["CyclotronMachineInvoker"]["Resource"] == ("Ref", "CyclotronInvokerRoleArn")
    assert template["Parameters"]["CyclotronInvokerRoleArn"]["Default"] == "arn:aws:iam::682849160744:role/cyclotron-machine-invoker"
    intake = by_sid["PublicationReferenceIntake"]
    assert intake["Action"] == "appsync:GraphQL"
    resources = [r[1] for r in intake["Resource"]]
    assert all("/types/" in r and "/fields/" in r and "*" not in r for r in resources)
    fields = {r.rsplit("/", 1)[1] for r in resources}
    assert not any(f.startswith(("delete", "update")) and f != "updateReferenceAttachment" for f in fields)
    assert {r.split("apis/")[1].split("/")[0] for r in resources} == {"${AnthUsApiId}", "${PapyrusApiId}", "${ThreatIntelApiId}"}
    assert all(len([r for r in resources if f"${{{p}}}" in r]) == len(fields) for p in ("AnthUsApiId", "PapyrusApiId", "ThreatIntelApiId"))
    distinctive = template["Resources"]["RouterDistinctiveIntakePolicy"]["Properties"]
    assert distinctive["Roles"] == [("Ref", "RouterRole")]
    # RouterRole is at IAM's 20-managed-policy limit, so Machines on Machines shares this policy in a statement of its own.
    distinctive_statement, machines_statement = distinctive["PolicyDocument"]["Statement"]
    for statement, api in ((distinctive_statement, "DistinctiveApiId"), (machines_statement, "MachinesOnMachinesApiId")):
        assert statement["Action"] == "appsync:GraphQL"
        site_resources = [r[1] for r in statement["Resource"]]
        assert {r.split("apis/")[1].split("/")[0] for r in site_resources} == {"${" + api + "}"}
        assert {r.rsplit("/", 1)[1] for r in site_resources} == fields and "*" not in "".join(site_resources)
    # Lab decisions are written as relevance_decision_is relations (a SemanticNode per label; the old relation is superseded).
    # Every cyclotron-decided publication gets those grants, Distinctive too: its web monitor has its own Cyclotron (the TTAB monitor stays `direct`).
    relations = _template()["Resources"]["RouterDecisionRelationPolicy"]["Properties"]
    assert relations["Roles"] == [("Ref", "RouterRole")]
    (relation_statement,) = relations["PolicyDocument"]["Statement"]
    relation_resources = [r[1] for r in relation_statement["Resource"]]
    assert relation_statement["Action"] == "appsync:GraphQL" and "*" not in "".join(relation_resources)
    assert {r.rsplit("/", 1)[1] for r in relation_resources} == {
        "getSemanticNode", "listSemanticRelationsBySubjectState", "createSemanticNode", "updateSemanticRelation"}
    assert {r.split("apis/")[1].split("/")[0] for r in relation_resources} == {"${AnthUsApiId}", "${PapyrusApiId}", "${ThreatIntelApiId}", "${DataParadeApiId}", "${PilobolusApiId}", "${ShippedApiId}", "${DistinctiveApiId}", "${MachinesOnMachinesApiId}"}
    assert len(relation_resources) == 4 * 8
    assert len(json.dumps(statements).replace(" ", "")) < 9_500    # IAM inline policy limit is 10,240 characters
    assert all(a != "dynamodb:Scan" for a in by_sid["MonitoringTable"]["Action"])


def test_data_parade_gets_exactly_the_cyclotron_decided_grants():
    template = _template()
    assert template["Parameters"]["DataParadeApiId"]["Default"] == "rgfkmmyyyrc7fb55qd5smbfrpm"
    inline = {s["Sid"]: s for s in template["Resources"]["RouterRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]}["PublicationReferenceIntake"]
    # Intake lives in its own managed policy (the inline policy is near IAM's size limit), like Distinctive's.
    policy = template["Resources"]["RouterDataParadeIntakePolicy"]["Properties"]
    assert policy["Roles"] == [("Ref", "RouterRole")]
    (intake,) = policy["PolicyDocument"]["Statement"]
    relations = template["Resources"]["RouterDecisionRelationPolicy"]["Properties"]["PolicyDocument"]["Statement"][0]
    anth_intake = [r[1] for r in inline["Resource"]]
    anth_fields = {r.rsplit("/fields/", 1)[1] for r in anth_intake if "apis/${AnthUsApiId}/" in r}
    for statement in (intake, relations):
        assert statement["Action"] == "appsync:GraphQL"
        resources = [r[1] for r in statement["Resource"]]
        assert "*" not in "".join(resources) and all("/types/" in r and "/fields/" in r for r in resources)
        data_parade = {r.rsplit("/fields/", 1)[1] for r in resources if "apis/${DataParadeApiId}/" in r}
        anth_us = {r.rsplit("/fields/", 1)[1] for r in resources if "apis/${AnthUsApiId}/" in r}
        assert data_parade and data_parade == (anth_fields if statement is intake else anth_us)
    assert not any("DataParadeApiId" in r for r in anth_intake)


def test_pilobolus_gets_exactly_the_cyclotron_decided_grants():
    template = _template()
    assert template["Parameters"]["PilobolusApiId"]["Default"] == "2tvll2u5ejafbmawb3v2sdonvi"
    inline = {s["Sid"]: s for s in template["Resources"]["RouterRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]}["PublicationReferenceIntake"]
    # Intake lives in its own managed policy (the inline policy is near IAM's size limit), like Distinctive's.
    policy = template["Resources"]["RouterPilobolusIntakePolicy"]["Properties"]
    assert policy["Roles"] == [("Ref", "RouterRole")]
    (intake,) = policy["PolicyDocument"]["Statement"]
    relations = template["Resources"]["RouterDecisionRelationPolicy"]["Properties"]["PolicyDocument"]["Statement"][0]
    anth_intake = [r[1] for r in inline["Resource"]]
    anth_fields = {r.rsplit("/fields/", 1)[1] for r in anth_intake if "apis/${AnthUsApiId}/" in r}
    for statement in (intake, relations):
        assert statement["Action"] == "appsync:GraphQL"
        resources = [r[1] for r in statement["Resource"]]
        assert "*" not in "".join(resources) and all("/types/" in r and "/fields/" in r for r in resources)
        pilobolus = {r.rsplit("/fields/", 1)[1] for r in resources if "apis/${PilobolusApiId}/" in r}
        anth_us = {r.rsplit("/fields/", 1)[1] for r in resources if "apis/${AnthUsApiId}/" in r}
        assert pilobolus and pilobolus == (anth_fields if statement is intake else anth_us)
    assert not any("PilobolusApiId" in r for r in anth_intake)


def test_shipped_gets_exactly_the_cyclotron_decided_grants():
    template = _template()
    assert template["Parameters"]["ShippedApiId"]["Default"] == "6sw6454pozbgvdgm233gqkxsxu"
    inline = {s["Sid"]: s for s in template["Resources"]["RouterRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]}["PublicationReferenceIntake"]
    # Intake lives in its own managed policy (the inline policy is near IAM's size limit), like Distinctive's.
    policy = template["Resources"]["RouterShippedIntakePolicy"]["Properties"]
    assert policy["Roles"] == [("Ref", "RouterRole")]
    (intake,) = policy["PolicyDocument"]["Statement"]
    relations = template["Resources"]["RouterDecisionRelationPolicy"]["Properties"]["PolicyDocument"]["Statement"][0]
    anth_intake = [r[1] for r in inline["Resource"]]
    anth_fields = {r.rsplit("/fields/", 1)[1] for r in anth_intake if "apis/${AnthUsApiId}/" in r}
    for statement in (intake, relations):
        assert statement["Action"] == "appsync:GraphQL"
        resources = [r[1] for r in statement["Resource"]]
        assert "*" not in "".join(resources) and all("/types/" in r and "/fields/" in r for r in resources)
        shipped = {r.rsplit("/fields/", 1)[1] for r in resources if "apis/${ShippedApiId}/" in r}
        anth_us = {r.rsplit("/fields/", 1)[1] for r in resources if "apis/${AnthUsApiId}/" in r}
        assert shipped and shipped == (anth_fields if statement is intake else anth_us)
    assert not any("ShippedApiId" in r for r in anth_intake)


def test_router_function_schedule_and_collector_isolation():
    template = _template()["Resources"]
    function = template["RouterFunction"]["Properties"]
    assert function["Handler"] == "papyrus_content.monitoring_router.handler" and function["Runtime"] == "python3.13"
    assert function["Timeout"] > 120 and function["Timeout"] <= 900 and mr.LEASE_SECONDS > function["Timeout"]
    assert function["Environment"]["Variables"]["PAPYRUS_ROOT"] == "/var/task"
    assert function["Code"]["S3Key"] == ("Ref", "RouterCodeKey") and template["CollectorFunction"]["Properties"]["Code"]["S3Key"] == ("Ref", "CodeKey")
    assert template["RouteSchedule"]["Properties"]["ScheduleExpression"] == "cron(7/15 3,15 * * ? *)"
    assert template["RouterInvokeConfig"]["Properties"]["MaximumRetryAttempts"] == 0
    assert {"RouterErrorsAlarm", "RouterDeadLetterAlarm", "RouterLogGroup", "RouterDeadLetterQueue"} <= set(template)
    assert template["RouterLogGroup"]["Properties"]["RetentionInDays"] == 30


def test_table_name_is_published_for_the_read_only_monitoring_page():
    from papyrus_content.monitoring_view import TABLE_PARAMETER
    parameter = _template()["Resources"]["TableNameParameter"]
    assert parameter["Type"] == "AWS::SSM::Parameter"
    assert parameter["Properties"]["Name"] == TABLE_PARAMETER
    assert parameter["Properties"]["Value"] == ("Ref", "MonitoringTable")


# --- not-ready outputs (criteria_pending) --------------------------------------------------------------

def test_not_ready_binding_must_not_halt_the_sweep(table3):
    """Reproduces the halt: one binding answers 409 criteria_pending; the others must still decide and deliver."""
    store, cyclotron = setup_router(table3)
    cyclotron.post_override["threat-intelligence"] = (409, {"detail": "publication criteria are pending"})
    delivery = Delivery()
    result = go(table3, store, cyclotron, deliver=delivery)
    assert result["status"] == "complete" and result["stoppedBy"] is None
    assert result["counts"]["routed"] == 3                      # every candidate item reached the ready bindings
    assert {c[0] for c in delivery.calls} == {"anth-us", "p-apyr-us"}
    assert result["counts"]["skippedNotReady"] == 3
    assert result["waitingForClassifier"] == ["threat-intelligence"]
    assert [c for c in cyclotron.posts() if c[1].split("/")[3] == "threat-intelligence"][0:1]   # probed once, not per item
    assert len([c for c in cyclotron.posts() if c[1].split("/")[3] == "threat-intelligence"]) == 1


def parked(table, pub_id):
    """The rows of the items parked for a publication (PARK#<pub>#<sourceId>#<rev>), not its header."""
    return [v for k, v in sorted(table.items.items()) if k[1].startswith(f"PARK#{pub_id}#")]


def test_not_ready_binding_is_parked_probed_after_backoff_and_backfilled_when_ready(table3):
    store, cyclotron = setup_router(table3)
    cyclotron.post_override["threat-intelligence"] = (409, {"detail": "publication criteria are pending"})
    delivery = Delivery()
    ti = lambda: [c for c in cyclotron.posts() if c[1].split("/")[3] == "threat-intelligence"]
    first = go(table3, store, cyclotron, now=2000, deliver=delivery)
    assert first["status"] == "complete" and len(ti()) == 1
    park = table3.items[("MONITOR#hn", "PARK#threat-intelligence")]
    assert park["ready"] is False and park["nextProbeAt"] == 2000 + 1800 and len(parked(table3, "threat-intelligence")) == 3
    # inside the backoff window: no call at all for the waiting binding, other bindings carry on
    second = go(table3, store, cyclotron, now=2300, deliver=delivery)
    assert len(ti()) == 1 and second["waitingForClassifier"] == ["threat-intelligence"]
    # backoff elapsed and still pending: the next new story makes exactly one probe, backoff doubles
    delta = b"<item><title>Delta source</title><link>https://example.org/delta</link><comments>https://news.ycombinator.com/item?id=104</comments></item>"
    run_collection(DynamoStore(table3), "hn", fetch=lambda url: FEED.replace(b"</channel>", delta + b"</channel>"), now=3000)
    third = go(table3, store, cyclotron, now=3900, deliver=delivery)
    assert len(ti()) == 2 and third["status"] == "complete"
    park = table3.items[("MONITOR#hn", "PARK#threat-intelligence")]
    assert park["backoffSeconds"] == 3600 and park["probes"] == 1 and len(parked(table3, "threat-intelligence")) == 4
    # classifier ready: the next item's probe succeeds, then every parked item is decided
    cyclotron.post_override.clear()
    echo = b"<item><title>Echo source</title><link>https://example.org/echo</link><comments>https://news.ycombinator.com/item?id=105</comments></item>"
    run_collection(DynamoStore(table3), "hn", fetch=lambda url: FEED.replace(b"</channel>", delta + echo + b"</channel>"), now=7000)
    fourth = go(table3, store, cyclotron, now=8000, deliver=delivery)
    assert fourth["waitingForClassifier"] == [] and fourth["status"] == "complete"
    for n in range(1, 6):
        go(table3, store, cyclotron, now=8000 + 900 * n, deliver=delivery)
    assert {"101", "102", "103", "104", "105"} == {c[1] for c in delivery.calls if c[0] == "threat-intelligence"}
    assert ("MONITOR#hn", "PARK#threat-intelligence") not in table3.items


def many_stories(count, first=1000):
    items = "".join(f"<item><title>Story {n}</title><link>https://example.org/s{n}</link>"
                    f"<comments>https://news.ycombinator.com/item?id={n}</comments></item>" for n in range(first, first + count))
    return f"<rss><channel>{items}</channel></rss>".encode()


def test_more_than_25_parked_items_all_survive_and_are_backfilled_when_the_classifier_is_ready():
    table = collected_table(many_stories(40))
    table.page_size = 7                                   # DynamoDB answers a page at a time: the router must read them all
    store, cyclotron = setup_router(table)
    cyclotron.post_override["threat-intelligence"] = (409, {"detail": "publication criteria are pending"})
    delivery = Delivery()
    go(table, store, cyclotron, now=2000, deliver=delivery)
    assert len(parked(table, "threat-intelligence")) == 40       # nothing dropped: the old row kept the last 25
    assert not any("items" in v for k, v in table.items.items() if k[1].startswith("PARK#"))     # no row grows with the backlog

    cyclotron.post_override.clear()
    story = lambda n: f"<item><title>S{n}</title><link>https://example.org/s{n}</link><comments>https://news.ycombinator.com/item?id={n}</comments></item>".encode()
    run_collection(DynamoStore(table), "hn", fetch=lambda url: many_stories(40).replace(b"</channel>", story(2000) + b"</channel>"), now=7000)
    for n in range(12):
        go(table, store, cyclotron, now=8000 + 900 * n, deliver=delivery)
    expected = {str(n) for n in range(1000, 1040)} | {"2000"}
    assert expected == {c[1] for c in delivery.calls if c[0] == "threat-intelligence"}
    assert ("MONITOR#hn", "PARK#threat-intelligence") not in table.items and not parked(table, "threat-intelligence")


def test_a_park_row_written_with_its_items_inside_is_split_into_rows_when_read_and_keeps_every_item():
    table = collected_table(many_stories(3))
    store, cyclotron = setup_router(table)
    cyclotron.post_override["threat-intelligence"] = (409, {"detail": "publication criteria are pending"})
    go(table, store, cyclotron, now=2000)
    header = table.items[("MONITOR#hn", "PARK#threat-intelligence")]
    for key in [k for k in table.items if k[1].startswith("PARK#threat-intelligence#")]:
        del table.items[key]
    header["items"] = [{"sourceId": str(n), "revision": 1} for n in (1000, 1001, 1002)]        # the capped list of the old layout

    go(table, store, cyclotron, now=2300)                                                       # any run reads the park

    assert "items" not in table.items[("MONITOR#hn", "PARK#threat-intelligence")]
    assert [row["sourceId"] for row in parked(table, "threat-intelligence")] == ["1000", "1001", "1002"]


def test_unknown_409_skips_only_that_story_and_is_logged(table, caplog):
    store, cyclotron = setup_router(table)
    cyclotron.post_override["anth-us"] = (409, {"error": {"code": "something_else"}, "token": "SECRET"})
    with caplog.at_level("WARNING", logger="papyrus_content.monitoring_router"):
        result = go(table, store, cyclotron)
    assert result["status"] != "stopped" and result["stoppedBy"] is None
    assert "error" not in set(routing_of(table).values())   # not final: the story is retried later
    assert table.items[("MONITOR#hn", "ROUTE#101#000001")]["refusals"] == 1
    assert any("http 409" in e["message"] and "something_else" in e["message"] for e in result["errors"])
    assert "http 409" in caplog.text and "something_else" in caplog.text
    assert "SECRET" not in caplog.text and "SECRET" not in json.dumps(result["errors"])
    assert ("MONITOR#hn", "PARK#anth-us") not in table.items


def test_unknown_409_detail_is_truncated_to_300_characters():
    assert len(mr.body_excerpt(409, {"detail": "x" * 1000})) == 300
    assert mr.body_excerpt(502, {"detail": ["a", "b"]}) == 'http 502: detail=["a","b"]'
    assert mr.body_excerpt(500, "html") == "http 500: no detail"


def test_unknown_combined_409_continues_to_the_next_story(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_post_override = (409, {"detail": "something odd"})
    result = go(table, store, cyclotron)
    assert result["stoppedBy"] is None and routing_of(table)["DISC#101#000001"] == "collected"
    assert any("something odd" in e["message"] for e in result["errors"])


def refused_route(table):
    return table.items[("MONITOR#hn", "ROUTE#101#000001")]


def test_unknown_409_backs_off_exponentially_is_retried_and_never_final(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_post_override = (409, {"detail": "something odd"})
    waits = []
    for n, now in enumerate((2000, 2000 + 900, 2900 + 1800)):
        go(table, store, cyclotron, now=now)
        route = refused_route(table)
        waits.append(int(route["nextAttemptAt"]) - now)
        assert route["refusals"] == n + 1 and "final" not in route
        assert route["lastRefusal"]["message"].startswith("http 409") and "something odd" in route["lastRefusal"]["message"]
        assert routing_of(table)["DISC#101#000001"] == "collected"
    assert waits == [900, 1800, 3600]
    posts = len(post_ids(cyclotron))
    go(table, store, cyclotron, now=int(refused_route(table)["nextAttemptAt"]) - 1)   # still backing off: not asked
    assert len(post_ids(cyclotron)) == posts
    cyclotron.combined_post_override = None
    result = go(table, store, cyclotron, now=int(refused_route(table)["nextAttemptAt"]))
    assert result["status"] == "complete" and routing_of(table)["DISC#101#000001"] == "routed"
    assert len(set(post_ids(cyclotron))) == 1   # a refusal started nothing: the retry keeps the request identity


def test_the_backoff_is_capped_at_24_hours_and_has_no_limit_on_refusals(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_post_override = (409, {"detail": "something odd"})
    go(table, store, cyclotron, now=2000)
    refused_route(table)["refusals"] = 40
    now = int(refused_route(table)["nextAttemptAt"])
    go(table, store, cyclotron, now=now)
    route = refused_route(table)
    assert route["refusals"] == 41 and "final" not in route
    assert int(route["nextAttemptAt"]) - now == mr.REFUSAL_BACKOFF_MAX == 24 * 3600


def test_a_backed_off_story_does_not_hold_back_the_other_stories(table3):
    store, cyclotron = combined_setup(table3)
    cyclotron.combined_post_queue = [(409, {"detail": "something odd"})]
    result = go(table3, store, cyclotron)
    assert result["stoppedBy"] is None
    states = routing_of(table3)
    assert list(states.values()).count("collected") == 1 and "routed" in states.values() and "error" not in states.values()


def test_other_definite_4xx_refusals_back_off_but_400_and_422_stay_final(table):
    store, cyclotron = setup_router(table)
    cyclotron.post_override["anth-us"] = (410, {"detail": "gone for now"})
    go(table, store, cyclotron)
    assert routing_of(table)["DISC#101#000001"] == "collected" and refused_route(table)["refusals"] == 1
    cyclotron.post_override["anth-us"] = (422, {"detail": "bad"})
    go(table, store, cyclotron, now=int(refused_route(table)["nextAttemptAt"]))
    assert routing_of(table)["DISC#101#000001"] == "error"


def test_ceiling_refusals_still_stop_the_sweep(table):
    store, cyclotron = setup_router(table)
    cyclotron.post_override["anth-us"] = (507, {"code": "standing_capacity_reached"})
    result = go(table, store, cyclotron)
    assert result["status"] == "stopped" and result["stoppedBy"] == "standing_capacity_reached"


def test_typed_criteria_pending_code_is_also_not_ready(table):
    store, cyclotron = setup_router(table)
    cyclotron.post_override["anth-us"] = (409, {"error": {"code": "criteria_pending"}})
    assert go(table, store, cyclotron)["waitingForClassifier"] == ["anth-us"]


def test_all_bindings_not_ready_parks_the_item_without_looping(table3):
    store, cyclotron = setup_router(table3)
    for pub in PUBS:
        cyclotron.post_override[pub] = (409, {"code": "criteria_pending"})
    result = go(table3, store, cyclotron)
    assert result["status"] == "complete" and result["counts"]["parked"] == 3
    assert sorted(result["waitingForClassifier"]) == sorted(PUBS)
    assert set(routing_of(table3).values()) == {"parked"}


def test_resumed_route_with_a_stored_confidence_saves_without_float_errors(table):
    """A sweep that stops mid-item leaves checked jobs with confidence; the next run reads them back as floats."""
    store, cyclotron = setup_router(table)
    cyclotron.confidence.update({("hn-101", p): 0.55 for p in PUBS})
    cyclotron.post_override["threat-intelligence"] = (429, {"code": "rate_limited"})
    stopped = go(table, store, cyclotron, now=2000)
    assert stopped["status"] == "stopped"
    cyclotron.post_override.clear()
    resumed = go(table, store, cyclotron, now=2900)
    assert resumed["status"] == "complete" and resumed["errors"] == []
    assert table.items[("MONITOR#hn", "ROUTE#101#000001")]["decision"]["publications"]["anth-us"]["confidence"] == Decimal("0.55")


# --- lab decisions become relevance_decision_is relations (PPY-e987f2) -----------------------------------------

class LabAppSync:
    """An in-memory AppSync client for the real ReferenceIntake: records every operation it is asked to make."""

    tenant_id = None

    def __init__(self, endpoint, corpus_id):
        self.endpoint, self.corpus_id = endpoint, corpus_id
        self.rows, self.ops = {}, []

    def list_records(self, model, fields=None):
        self.ops.append(("list", model))
        if model == "KnowledgeCorpus":
            return [{"id": self.corpus_id, "role": "canonical"}]
        return [dict(r) for (m, _), r in self.rows.items() if m == model]

    def get_record(self, model, record_id):
        self.ops.append(("get", model))
        row = self.rows.get((model, record_id))
        return dict(row) if row else None

    def create_record(self, model, payload):
        self.ops.append(("create", model, payload.get("predicate")))
        if (model, payload["id"]) in self.rows:
            raise RuntimeError("ConditionalCheckFailed")
        json.dumps(payload)    # AppSync takes JSON: a Decimal anywhere in a write fails here
        self.rows[(model, payload["id"])] = dict(payload)

    def update_record(self, model, payload):
        self.ops.append(("update", model, payload.get("predicate")))
        json.dumps(payload)
        self.rows[(model, payload["id"])] = {**self.rows.get((model, payload["id"]), {}), **payload}   # an update changes only the fields it names

    def list_by_index(self, index, key, fields=None):
        self.ops.append(("index", index))
        return [dict(r) for (m, _), r in self.rows.items() if m == "SemanticRelation" and r.get("subjectStateKey") == key]

    def relations(self, state="current"):
        return [r for (m, _), r in self.rows.items() if m == "SemanticRelation" and r["predicate"] == "relevance_decision_is"
                and r["relationState"] == state]

    def writes(self):
        return [op for op in self.ops if op[0] in ("create", "update")]


@pytest.fixture
def lab(table, monkeypatch):
    monkeypatch.setattr("papyrus_content.records.upload_attachment_body", lambda client, expected, body: None)
    store, cyclotron = setup_router(table)
    clients = {}

    def appsync(endpoint):
        config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
        pub = next(p for p in config["publications"] if p["appsyncEndpoint"] == endpoint)
        return clients.setdefault(pub["publicationId"], LabAppSync(endpoint, pub["corpusId"]))

    def run(now=2000, **kwargs):
        return go(table, store, cyclotron, now=now, deliver=mr.deliver_reference, appsync=appsync, **kwargs)

    return type("Lab", (), {"table": table, "store": store, "cyclotron": cyclotron, "clients": clients, "run": staticmethod(run)})


def test_delivery_writes_one_current_relation_with_the_lab_metadata(lab):
    lab.cyclotron.confidence = {("hn-101", "anth-us"): 0.91234}
    lab.cyclotron.labels = {("hn-101", "p-apyr-us"): "exclude"}
    result = lab.run(task="route")
    assert result["status"] == "complete" and result["counts"]["delivered"] == 2 and result["counts"]["deliveryFailed"] == 0
    client = lab.clients["anth-us"]
    (relation,) = client.relations()
    reference = next(r for (m, _), r in client.rows.items() if m == "Reference")
    assert (relation["subjectKind"], relation["subjectId"], relation["subjectLineageId"]) == (
        "reference", reference["id"], reference["lineageId"])
    assert relation["objectLineageId"] == "semantic-node-relevance-include" and relation["rank"] == 1
    assert relation["classifierId"] == "anth-us-relevance/anth-us-relevance" and relation["modelVersion"] == "3"
    assert relation["confidence"] == 0.9123 and relation["reviewRecommended"] is False
    metadata = json.loads(relation["metadata"])
    assert metadata["cyclotronId"] == "anth-us-relevance" and metadata["classifier"] == "anth-us-relevance"
    assert metadata["decisionId"] == "dec-hn-101" and metadata["label"] == "include" and metadata["version"] == 3
    assert metadata["fingerprint"] == "fp-anth-us" and metadata["labels"] == ["include", "exclude"]
    assert metadata["positiveLabel"] == "include" and metadata["reviewControl"] == "thumbs"
    assert metadata["provenance"] == {
        "system": "cyclotron-lab", "accountId": "acct-1", "runId": "run-1", "bindingRevision": "1",
        "publicationId": "anth-us", "output": "anth-us-relevance", "decisionId": "dec-hn-101", "fingerprint": "fp-anth-us",
        "version": 3, "labelSet": ["include", "exclude"], "sourceId": "101"}
    assert ("SemanticNode", "semantic-node-relevance-include-v1") in client.rows
    assert "p-apyr-us" not in lab.clients      # an exclude decision delivers nothing, so no suggestion either


def test_delivery_writes_the_original_accept_probability_onto_the_reference(lab):
    lab.cyclotron.confidence = {("hn-101", "anth-us"): 0.91234}
    lab.run(task="route")
    client = lab.clients["anth-us"]
    (relation,) = client.relations()
    reference = next(r for (m, _), r in client.rows.items() if m == "Reference")
    assert reference["predictedAcceptProbability"] == relation["confidence"] == 0.9123
    assert reference["predictionDecidedAt"] and reference["feedStateKey"] == f"{reference['corpusId']}#unrated"
    assert reference["predictionSortKey"] == f"0.912300#{reference['feedArrivalAt']}#{reference['id']}"


def test_a_changed_decision_leaves_the_original_prediction_on_the_reference(lab):
    lab.cyclotron.confidence = {("hn-101", "anth-us"): 0.91}
    lab.run(task="route")
    client = lab.clients["anth-us"]
    reference = next(r for (m, _), r in client.rows.items() if m == "Reference")
    first = {key: reference[key] for key in ("predictedAcceptProbability", "predictionDecidedAt", "predictionSortKey")}
    redeliver(lab, "anth-us", decisionId="dec-hn-101-v2", decidedAt="2026-10-22T02:00:00Z", fingerprint="fp-new", version=4,
              confidence=Decimal("0.62"))
    again = next(r for (m, _), r in client.rows.items() if m == "Reference")
    assert {key: again[key] for key in first} == first


def test_each_publication_gets_its_own_relation_naming_its_own_lab_output(lab):
    lab.run()
    assert {p: json.loads(lab.clients[p].relations()[0]["metadata"])["cyclotronId"] for p in PUBS} == {
        p: f"{p}-relevance" for p in PUBS}


def redeliver(lab, pub, **receipt_changes):
    """Call the real deliver_reference again for item 101, with the stored discovery and the stored decision receipt."""
    config = validate_router_config(lab.table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    publication = next(p for p in config["publications"] if p["publicationId"] == pub)
    disc = lab.store.get_any("hn", "DISC#101#000001")
    decision = lab.store.get_any("hn", "ROUTE#101#000001")["decision"]
    receipt = {"decisionId": decision["decisionId"], "decidedAt": decision["decidedAt"], **decision["publications"][pub],
               **receipt_changes}
    return mr.deliver_reference(lab.clients[pub], publication, disc, receipt, config)


def test_redelivering_the_same_decision_writes_nothing_new(lab):
    lab.run()
    client = lab.clients["anth-us"]
    before = dict(client.rows)
    client.ops.clear()
    result = redeliver(lab, "anth-us")
    assert result["referenceId"] == next(r["id"] for (m, _), r in before.items() if m == "Reference")
    assert client.rows == before and not client.writes()
    assert len(client.relations()) == 1 and not client.relations("superseded")


def test_a_changed_decision_supersedes_the_old_relation_in_the_same_batch(lab):
    lab.run()
    client = lab.clients["anth-us"]
    (first,) = client.relations()
    client.ops.clear()
    redeliver(lab, "anth-us", decisionId="dec-hn-101-v2", decidedAt="2026-10-22T02:00:00Z", fingerprint="fp-new", version=4,
              confidence=Decimal("0.62"))
    (second,) = client.relations()
    assert second["id"] != first["id"] and json.loads(second["metadata"])["decisionId"] == "dec-hn-101-v2"
    assert second["confidence"] == 0.62 and second["modelVersion"] == "4"
    assert [r["id"] for r in client.relations("superseded")] == [first["id"]]
    from papyrus_content.relevance_decisions import current_relevance_decision
    current = current_relevance_decision([r for (m, _), r in client.rows.items() if m == "SemanticRelation"], first["subjectLineageId"])
    assert current["id"] == second["id"]    # does not raise: exactly one current


def test_a_sweep_relation_for_the_reference_is_superseded_by_the_lab_decision(lab):
    lab.run()
    client = lab.clients["anth-us"]
    (lab_first,) = client.relations()
    # a Mac-sweep relation that was current for the same Reference (as the references tab saw it before the lab delivered)
    sweep = {**lab_first, "id": "semantic-relation-sweep", "classifierId": "papyrus-relevance/relevance", "modelVersion": "9",
             "metadata": json.dumps({"decisionId": "sweep-1", "cyclotronId": "papyrus-relevance"})}
    client.rows[("SemanticRelation", sweep["id"])] = sweep
    del client.rows[("SemanticRelation", lab_first["id"])]
    redeliver(lab, "anth-us")
    assert [json.loads(r["metadata"])["decisionId"] for r in client.relations()] == ["dec-hn-101"]
    assert [r["id"] for r in client.relations("superseded")] == ["semantic-relation-sweep"]


def test_the_relation_adds_a_bounded_number_of_operations_and_no_cyclotron_calls(lab):
    lab.run(task="route")
    client = lab.clients["anth-us"]
    reads = [op for op in client.ops if op[0] == "index"]
    assert len(reads) == 1                                     # one query per delivered item, no whole-table list for relations
    assert ("list", "SemanticRelation") not in client.ops and ("list", "SemanticNode") not in client.ops
    decision_writes = [op for op in client.writes() if op[1] == "SemanticNode" or op[2] == "relevance_decision_is"]
    assert sorted(decision_writes) == [("create", "SemanticNode", None), ("create", "SemanticRelation", "relevance_decision_is")]
    assert len(lab.cyclotron.posts()) == 3                     # unchanged: one decide per binding, nothing for the relation


def test_a_parked_binding_gets_no_relation_and_the_others_still_do(lab):
    lab.cyclotron.post_override["threat-intelligence"] = (409, {"detail": "publication criteria are pending"})
    result = lab.run()
    assert result["status"] == "complete" and result["waitingForClassifier"] == ["threat-intelligence"]
    assert ("MONITOR#hn", "PARK#threat-intelligence") in lab.table.items
    assert len(lab.clients["anth-us"].relations()) == 1 and len(lab.clients["p-apyr-us"].relations()) == 1
    assert "threat-intelligence" not in lab.clients or not lab.clients["threat-intelligence"].relations()


def test_relation_confidence_is_json_safe_while_the_route_keeps_a_decimal(lab):
    lab.cyclotron.confidence = {("hn-101", p): 0.55 for p in PUBS}
    lab.cyclotron.post_override["threat-intelligence"] = (429, {"code": "rate_limited"})
    assert lab.run()["status"] == "stopped"
    lab.cyclotron.post_override.clear()
    resumed = lab.run(now=2900)               # confidence comes back from the table as a float, then a write must still serialise
    assert resumed["status"] == "complete" and resumed["errors"] == [] and resumed["counts"]["deliveryFailed"] == 0
    assert table_confidence(lab) == Decimal("0.55")
    assert [r["confidence"] for r in lab.clients["anth-us"].relations()] == [0.55]


def table_confidence(lab):
    return lab.table.items[("MONITOR#hn", "ROUTE#101#000001")]["decision"]["publications"]["anth-us"]["confidence"]


def test_a_direct_monitor_writes_no_decision_relation(lab):
    lab.table.put_item(router_config(decisions="direct", cyclotron=None))
    mr_result = go(lab.table, lab.store, None, now=2000, deliver=mr.deliver_reference,
                   appsync=lambda endpoint: lab.clients.setdefault(endpoint, LabAppSync(endpoint, "knowledge-corpus-" + (
                       "ai-ml-research" if "api1" in endpoint else "anth-us" if "api0" in endpoint else "threat-intelligence"))))
    assert mr_result["counts"]["delivered"] == 3
    assert not any(c.relations() for c in lab.clients.values())


# --- one combined machine request per story (POST /machine/decisions) --------------------------------------

def combined_setup(table, **config):
    store, cyclotron = setup_router(table, **config)
    cyclotron.combined_enabled = True
    return store, cyclotron


def test_combined_request_has_the_exact_contract_shape_and_a_stable_id(table):
    config = validate_router_config(router_config())
    disc = table.items[("MONITOR#hn", "DISC#101#000001")]
    built = mr.build_combined_request(config, config["publications"], disc)
    body = built["body"]
    assert built["path"] == "/machine/decisions"
    assert set(body) == {"contractVersion", "requestId", "payload"} and body["contractVersion"] == "cyclotron-decision/v1"
    assert body["payload"]["bindings"] == {p: "1" for p in sorted(PUBS)}
    assert body["payload"]["item"]["id"] == "hn-101" and "operation" not in body
    assert 8 <= len(body["requestId"]) <= 128 and mr.re.fullmatch(r"[A-Za-z0-9._:-]+", body["requestId"])
    assert body["requestId"] == mr.build_combined_request(config, config["publications"][::-1], disc)["body"]["requestId"]
    assert body["requestId"] != mr.build_combined_request(config, config["publications"][:2], disc)["body"]["requestId"]
    assert body["requestId"] != mr.build_combined_request(config, config["publications"], disc, 1)["body"]["requestId"]
    assert body["requestId"] == mr.build_combined_request(config, config["publications"], {**disc, "revision": 2})["body"]["requestId"]
    assert body["requestId"] != mr.build_combined_request(config, config["publications"], {**disc, "title": "Changed"})["body"]["requestId"]


def test_the_router_speaks_the_decision_contract_on_the_binding_routes(table):
    config = validate_router_config(router_config())
    disc = table.items[("MONITOR#hn", "DISC#101#000001")]
    single = mr.build_decide_request(config, config["publications"][0], disc)
    combined = mr.build_combined_request(config, config["publications"], disc)
    assert single["path"] == "/machine/bindings/anth-us/operations"
    assert single["body"]["contractVersion"] == combined["body"]["contractVersion"] == "cyclotron-decision/v1"
    # Cyclotron holds a combined request id to the contract it was first sent in: the id names the contract
    payload = combined["body"]["payload"]
    legacy = mr.sha256("\n".join(["decisions", config["cyclotron"]["accountId"], config["cyclotron"]["runId"],
                                   mr.canonical_json(payload)]).encode()).hexdigest()
    assert combined["body"]["requestId"] != legacy


def test_a_combined_job_posted_under_the_publication_contract_is_collected_from_its_old_shaped_receipt(table):
    store, cyclotron = combined_setup(table)
    original = cyclotron.combined

    def legacy(method, path, data):
        status, body = original(method, path, data)
        if method == "GET" and status == 200:
            body = {**body, "contractVersion": mr.LEGACY_CONTRACT_VERSION, "publications": {
                pub: {("publicationId" if key == "bindingId" else key): value for key, value in entry.items()}
                | {"contractVersion": mr.LEGACY_CONTRACT_VERSION} for pub, entry in body.pop("decisions").items()}}
        return status, body
    cyclotron.combined = legacy
    result = go(table, store, cyclotron, deliver=Delivery())
    assert result["counts"]["decided"] == 1 and result["counts"]["routed"] == 1
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert set(route["jobs"]) == set(PUBS) and all(job["checked"] for job in route["jobs"].values())


def test_an_old_shaped_answer_is_read_in_the_decision_contract_names():
    old = {"contractVersion": mr.LEGACY_CONTRACT_VERSION, "publicationId": "anth-us", "bindingRevision": "1"}
    assert mr.in_decision_contract(old) == {"contractVersion": mr.CONTRACT_VERSION, "bindingId": "anth-us", "bindingRevision": "1"}
    new = {"contractVersion": mr.CONTRACT_VERSION, "bindingId": "anth-us"}
    assert mr.in_decision_contract(new) is new and mr.in_decision_contract({"status": "running"}) == {"status": "running"}


def test_combined_success_is_one_post_one_poll_and_the_receipt_matches_the_per_publication_shape(table):
    store, cyclotron = combined_setup(table)
    cyclotron.labels = {("hn-101", "p-apyr-us"): "exclude"}
    delivery = Delivery()
    result = go(table, store, cyclotron, deliver=delivery)
    assert result["status"] == "complete" and result["counts"]["decided"] == 1 and result["counts"]["routed"] == 1
    assert cyclotron.calls == []                                   # no per-publication job at all
    assert [c[0] for c in cyclotron.combined_calls] == ["POST", "GET"]
    assert cyclotron.combined_calls[0][2]["payload"]["bindings"] == {p: "1" for p in sorted(PUBS)}
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert "combinedJob" not in route and set(route["jobs"]) == set(PUBS)
    assert route["jobs"]["anth-us"]["checked"] == {
        "decisionId": "dec-hn-101", "output": "anth-us-relevance", "label": "include", "fingerprint": "fp-anth-us",
        "version": 3, "source": {"id": "hn-101", "revision": 2, "fingerprint": "sfp"}}
    assert route["decision"]["publications"]["p-apyr-us"]["label"] == "exclude"
    assert sorted(c[0] for c in delivery.calls) == ["anth-us", "threat-intelligence"]
    # the same story decided publication by publication yields the identical receipt
    other = FakeTable()
    other.put_item(COLLECTOR_CONFIG)
    run_collection(DynamoStore(other), "hn", fetch=lambda url: FEED, now=1000)
    store2, single = setup_router(other)
    single.labels = cyclotron.labels
    go(other, store2, single)
    again = other.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert again["decision"]["publications"] == route["decision"]["publications"]
    assert {p: j["checked"] for p, j in again["jobs"].items()} == {p: j["checked"] for p, j in route["jobs"].items()}


def test_combined_confidence_and_all_stories_use_one_job_each(table3):
    store, cyclotron = combined_setup(table3)
    cyclotron.confidence = {("hn-101", "anth-us"): 0.91234}
    go(table3, store, cyclotron)
    assert len([c for c in cyclotron.combined_calls if c[0] == "POST"]) == 3 and cyclotron.calls == []
    assert table3.items[("MONITOR#hn", "ROUTE#101#000001")]["jobs"]["anth-us"]["checked"]["confidence"] == Decimal("0.9123")


def test_a_404_falls_back_to_per_publication_jobs_and_is_cached_for_the_run(table3):
    store, cyclotron = setup_router(table3)       # combined_enabled is False: the endpoint is 404
    result = go(table3, store, cyclotron)
    assert result["status"] == "complete" and result["counts"]["routed"] == 3
    assert [c[0] for c in cyclotron.combined_calls] == ["POST"]    # asked once; the 404 is remembered for the run
    assert len(cyclotron.posts()) == 9
    assert ("MONITOR#hn", "ROUTE#101#000001") in table3.items and "combinedJob" not in table3.items[("MONITOR#hn", "ROUTE#101#000001")]


def test_combined_409_binding_changed_stops_the_sweep_and_a_later_run_reposts(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_post_override = (409, {"detail": "publication binding changed"})
    result = go(table, store, cyclotron)
    assert result["status"] == "stopped" and result["stoppedBy"] == "binding_changed"
    assert set(routing_of(table).values()) == {"collected"} and cyclotron.calls == []
    assert "combinedJob" not in table.items[("MONITOR#hn", "ROUTE#101#000001")]
    cyclotron.combined_post_override = None
    go(table, store, cyclotron, now=3000)
    assert routing_of(table)["DISC#101#000001"] == "routed"


def test_combined_pending_output_409_decides_per_publication_for_that_story(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_post_override = (409, {"detail": "publication criteria are pending"})
    cyclotron.post_override["threat-intelligence"] = (409, {"detail": "publication criteria are pending"})
    result = go(table, store, cyclotron)
    assert result["status"] == "complete" and result["waitingForClassifier"] == ["threat-intelligence"]
    assert result["counts"]["decided"] == 1 and result["counts"]["skippedNotReady"] == 1
    assert set(table.items[("MONITOR#hn", "ROUTE#101#000001")]["decision"]["publications"]) == {"anth-us", "p-apyr-us"}


@pytest.mark.parametrize("where", ["post", "poll"])
def test_combined_run_busy_defers_without_repeating_the_post(table, where):
    store, cyclotron = combined_setup(table)
    override = (409, {"code": "run_busy"})
    if where == "post":
        cyclotron.combined_post_override = override
    else:
        cyclotron.combined_poll_override = override
    result = go(table, store, cyclotron)
    assert result["status"] == "stopped" and result["stoppedBy"] == "run_busy"
    assert set(routing_of(table).values()) == {"collected"}
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert ("combinedJob" in route) == (where == "poll")           # a refused POST may be sent again; an accepted job is polled
    cyclotron.combined_post_override = cyclotron.combined_poll_override = None
    go(table, store, cyclotron, now=3000)
    ids = [c[2]["requestId"] for c in cyclotron.combined_calls if c[0] == "POST" and c[2]["payload"]["item"]["id"] == "hn-101"]
    assert len(ids) == (2 if where == "post" else 1) and len(set(ids)) == 1
    assert routing_of(table)["DISC#101#000001"] == "routed"


def post_ids(cyclotron, item="hn-101"):
    return [c[2]["requestId"] for c in cyclotron.combined_calls if c[0] == "POST" and c[2]["payload"]["item"]["id"] == item]


def test_combined_job_records_the_run_and_binding_it_was_posted_under(table):
    store, cyclotron = combined_setup(table)
    cyclotron.pending_polls = 1
    assert go(table, store, cyclotron)["status"] in ("awaiting", "complete")
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    holder = route.get("combinedJob") or next(iter(route["jobs"].values()))
    assert (holder["runId"], holder["bindingRevision"]) == ("run-1", "1")


def leave_job_pending(table, store, cyclotron):
    """Run once against a lab that never finishes, so the story keeps its recorded job."""
    cyclotron.pending_polls = 10_000
    state = {"t": 0}
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    ticking = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http,
                              sleep=lambda s: state.__setitem__("t", state["t"] + s), clock=lambda: state["t"])
    result = run_router(store, "hn", now=2000, cyclotron=ticking, appsync=lambda e: object(), deliver=Delivery(),
                        context_receipt=lambda c, p: {})
    assert routing_of(table)["DISC#101#000001"] == "collected"
    return result


def stale_combined_job(table, store, cyclotron, **marker):
    """Leave the story holding a real combined job, then rewrite it as posted under another run / binding."""
    leave_job_pending(table, store, cyclotron)
    job = table.items[("MONITOR#hn", "ROUTE#101#000001")]["combinedJob"]
    for key in ("runId", "bindingRevision"):
        job.pop(key, None)
    job.update(marker)
    if not marker:
        job["requestId"] = "stale-request-id-0"
    cyclotron.pending_polls, cyclotron.combined_calls = 0, []
    return job["jobId"]


@pytest.mark.parametrize("marker", [{"runId": "run-0", "bindingRevision": "0"}, {"runId": "run-1", "bindingRevision": "0"}, {}])
def test_a_stored_combined_job_from_an_earlier_run_or_id_is_polled_and_collected_without_a_new_post(table, marker):
    store, cyclotron = combined_setup(table)
    old = stale_combined_job(table, store, cyclotron, **marker)
    result = go(table, store, cyclotron, now=LATE)
    assert result["status"] == "complete" and routing_of(table)["DISC#101#000001"] == "routed"
    assert any(c[0] == "GET" and c[1].endswith(old) for c in cyclotron.combined_calls)
    assert post_ids(cyclotron) == []


def test_a_stored_pending_combined_job_is_never_posted_behind(table):
    store, cyclotron = combined_setup(table)
    stale_combined_job(table, store, cyclotron)
    cyclotron.pending_polls = 10_000
    go(table, store, cyclotron, now=LATE)
    go(table, store, cyclotron, now=LATE + 100)
    assert post_ids(cyclotron) == [] and routing_of(table)["DISC#101#000001"] == "collected"


def test_a_failed_combined_job_is_reposted_once_under_a_new_id(table):
    store, cyclotron = combined_setup(table)
    old = stale_combined_job(table, store, cyclotron)
    cyclotron.combined_poll_queue = [(200, {"status": "failed"})]
    result = go(table, store, cyclotron, now=LATE)
    assert result["status"] == "complete" and routing_of(table)["DISC#101#000001"] == "routed"
    ids = post_ids(cyclotron)
    assert len(ids) == 1 and ids[0] != "stale-request-id-0"
    assert any(c[0] == "GET" and c[1].endswith(old) for c in cyclotron.combined_calls)


def test_a_combined_job_that_fails_again_after_the_repost_backs_the_story_off(table):
    store, cyclotron = combined_setup(table)
    stale_combined_job(table, store, cyclotron)
    cyclotron.combined_poll_override = (200, {"status": "failed"})
    go(table, store, cyclotron, now=LATE)
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert len(post_ids(cyclotron)) == 1 and routing_of(table)["DISC#101#000001"] == "collected"
    assert "final" not in route and route["nextAttemptAt"] == LATE + mr.REFUSAL_BACKOFF_FIRST
    assert "failed again" in route["lastRefusal"]["message"]


def test_a_story_backed_off_by_failed_jobs_is_decided_once_the_lab_recovers(table):
    store, cyclotron = combined_setup(table)
    stale_combined_job(table, store, cyclotron)
    cyclotron.combined_poll_override = (200, {"status": "failed"})
    go(table, store, cyclotron, now=LATE)
    posted = post_ids(cyclotron)
    go(table, store, cyclotron, now=LATE + 1)
    assert post_ids(cyclotron) == posted   # inside its backoff: no call about this story
    cyclotron.combined_poll_override = None
    result = go(table, store, cyclotron, now=LATE + mr.REFUSAL_BACKOFF_FIRST + 1)
    assert result["status"] == "complete" and routing_of(table)["DISC#101#000001"] == "routed"
    assert len(set(post_ids(cyclotron))) == len(post_ids(cyclotron))   # every attempt under its own id


def test_a_reconciled_combined_job_is_reposted_once_under_a_new_id(table):
    store, cyclotron = combined_setup(table)
    old = stale_combined_job(table, store, cyclotron)
    cyclotron.combined_poll_queue = [(409, {"code": "reconciliation_required"})]
    result = go(table, store, cyclotron, now=LATE)
    assert result["status"] == "complete" and routing_of(table)["DISC#101#000001"] == "routed"
    ids = post_ids(cyclotron)
    assert len(ids) == 1 and ids[0] != "stale-request-id-0"
    assert any(c[0] == "GET" and c[1].endswith(old) for c in cyclotron.combined_calls)


def test_a_second_reconciliation_required_is_not_reposted_again_in_that_run(table):
    store, cyclotron = combined_setup(table)
    stale_combined_job(table, store, cyclotron)
    cyclotron.combined_poll_override = (409, {"code": "reconciliation_required"})
    go(table, store, cyclotron, now=LATE)
    assert len(post_ids(cyclotron)) == 1 and routing_of(table)["DISC#101#000001"] == "collected"
    assert "combinedJob" not in table.items[("MONITOR#hn", "ROUTE#101#000001")]


def test_another_409_on_a_combined_poll_still_backs_off_without_a_repost(table):
    store, cyclotron = combined_setup(table)
    stale_combined_job(table, store, cyclotron)
    cyclotron.combined_poll_override = (409, {"code": "something_else"})
    go(table, store, cyclotron, now=LATE)
    assert post_ids(cyclotron) == [] and routing_of(table)["DISC#101#000001"] == "collected"


def test_a_reconciled_single_publication_job_is_reposted_once_and_a_repeat_backs_off(table):
    store, cyclotron = setup_router(table)
    cyclotron.poll_override["p-apyr-us"] = (409, {"code": "reconciliation_required"})
    go(table, store, cyclotron)
    ids = [c[2]["requestId"] for c in cyclotron.calls if c[0] == "POST" and "/p-apyr-us/" in c[1] and c[2]["payload"]["item"]["id"] == "hn-101"]
    assert len(ids) == 2 and ids[0] != ids[1]
    assert routing_of(table)["DISC#101#000001"] == "collected"


def test_combined_jobs_are_marked_and_never_polled_on_the_per_publication_route(table):
    store, cyclotron = combined_setup(table)
    go(table, store, cyclotron)
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert {j["via"] for j in route["jobs"].values()} == {"decisions"}
    assert not [c for c in cyclotron.calls if c[0] == "GET"]          # no GET on /machine/bindings/*/commands/*


def test_a_combined_job_entry_without_a_receipt_is_polled_via_decisions_not_commands(table):
    store, cyclotron = combined_setup(table)
    leave_job_pending(table, store, cyclotron)
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    job_id = route["combinedJob"]["jobId"]
    route["jobs"] = {"anth-us": {"requestId": "r", "postedAt": 1500, "jobId": job_id, "via": "decisions"}}
    del route["combinedJob"]
    cfg = router_config()
    cfg["publications"] = cfg["publications"][:1]          # one publication: the per-publication path handles it
    table.put_item(cfg)
    cyclotron.pending_polls, cyclotron.calls, cyclotron.combined_calls = 0, [], []
    go(table, store, cyclotron, now=LATE)
    assert not [c for c in cyclotron.calls if c[0] == "GET" and job_id in c[1]]
    assert any(c[0] == "GET" and c[1].endswith(job_id) for c in cyclotron.combined_calls)


def test_job_via_infers_decisions_for_legacy_entries_matching_the_combined_job():
    from papyrus_content.monitoring_router import job_via
    route = {"combinedJob": {"jobId": "cjob-0"}}
    assert job_via(route, {"jobId": "cjob-0"}) == "decisions"
    assert job_via(route, {"jobId": "job-x"}) == "publication"
    assert job_via({}, {"jobId": "cjob-0"}) == "publication"
    assert job_via(route, {"jobId": "cjob-0", "via": "publication"}) == "publication"


def test_a_404_on_a_stored_combined_job_reposts_once_in_the_same_run(table):
    store, cyclotron = combined_setup(table)
    stale_combined_job(table, store, cyclotron, runId="run-1", bindingRevision="1")
    cyclotron.combined_poll_queue = [(404, {"detail": "Not Found"})]
    result = go(table, store, cyclotron, now=LATE)
    assert result["status"] == "complete" and routing_of(table)["DISC#101#000001"] == "routed"
    assert len(post_ids(cyclotron)) == 1


def test_a_repeated_404_errors_only_that_story_and_the_run_continues(table3):
    store, cyclotron = combined_setup(table3)
    cyclotron.combined_poll_queue = [(404, {"detail": "Not Found"}), (404, {"detail": "Not Found"})]
    result = go(table3, store, cyclotron)
    assert result["status"] == "complete" and not result.get("stoppedBy")
    assert len(post_ids(cyclotron)) + len(post_ids(cyclotron, "hn-102")) == 3   # first story twice, the next story once
    states = routing_of(table3)
    assert sorted(states.values()).count("error") == 1 and "routed" in states.values()


def test_a_404_on_a_stored_single_publication_job_reposts_once_and_a_repeat_errors_the_story(table):
    store, cyclotron = setup_router(table)
    cyclotron.poll_override["p-apyr-us"] = (404, {"detail": "Not Found"})
    result = go(table, store, cyclotron)
    assert result["status"] == "complete" and not result.get("stoppedBy")
    assert routing_of(table)["DISC#101#000001"] == "error"
    assert len([c for c in cyclotron.posts() if c[1].split("/")[3] == "p-apyr-us"]) == 2   # posted, then re-posted once


def test_a_single_publication_job_from_an_earlier_run_is_still_polled_and_collected(table):
    store, cyclotron = setup_router(table)
    leave_job_pending(table, store, cyclotron)
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    old = route["jobs"]["anth-us"]["jobId"]
    route["jobs"]["anth-us"].update(runId="run-0", bindingRevision="0")
    cyclotron.pending_polls, cyclotron.calls = 0, []
    result = go(table, store, cyclotron, now=LATE)
    assert result["status"] == "complete" and routing_of(table)["DISC#101#000001"] == "routed"
    assert any(c[0] == "GET" and c[1].endswith(old) for c in cyclotron.calls)
    assert [c for c in cyclotron.posts() if c[1].split("/")[3] == "anth-us"] == []


def test_combined_503_provider_key_unavailable_retries_under_a_new_request_id(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_poll_override = (503, {"code": "provider_key_unavailable"})
    result = go(table, store, cyclotron)
    assert result["stoppedBy"] == "provider_key_unavailable"
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert route["attempt"] == 1 and "combinedJob" not in route
    cyclotron.combined_poll_override = None
    go(table, store, cyclotron, now=3000)
    ids = [c[2]["requestId"] for c in cyclotron.combined_calls if c[0] == "POST" and c[2]["payload"]["item"]["id"] == "hn-101"]
    assert len(ids) == 2 and ids[0] != ids[1]


def test_combined_pending_job_is_resumed_by_polling_only(table):
    store, cyclotron = combined_setup(table)
    cyclotron.pending_polls = 10_000
    state = {"t": 0}
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    ticking = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http,
                              sleep=lambda s: state.__setitem__("t", state["t"] + s), clock=lambda: state["t"])
    result = run_router(store, "hn", now=2000, cyclotron=ticking, appsync=lambda e: object(), deliver=Delivery(),
                        context_receipt=lambda c, p: {})
    assert result["status"] == "awaiting" and routing_of(table)["DISC#101#000001"] == "collected"
    assert table.items[("MONITOR#hn", "ROUTE#101#000001")]["combinedJob"]["jobId"] == "cjob-0"
    cyclotron.pending_polls = 0
    go(table, store, cyclotron, now=2600)
    assert len([c for c in cyclotron.combined_calls if c[0] == "POST"]) == 1
    assert routing_of(table)["DISC#101#000001"] == "routed"


def test_a_pending_publication_inside_a_completed_receipt_is_parked_and_the_others_decided(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_entry_override["threat-intelligence"] = {"status": 409, "detail": "publication criteria are pending"}
    result = go(table, store, cyclotron)
    assert result["status"] == "complete" and result["waitingForClassifier"] == ["threat-intelligence"]
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert set(route["decision"]["publications"]) == {"anth-us", "p-apyr-us"} and "threat-intelligence" in route["notReady"]
    assert routing_of(table)["DISC#101#000001"] == "routed"


def test_a_typed_criteria_pending_entry_is_also_not_ready(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_entry_override["anth-us"] = {"error": {"code": "criteria_pending"}}
    assert go(table, store, cyclotron)["waitingForClassifier"] == ["anth-us"]


def test_a_source_refusal_inside_the_receipt_refuses_the_story_and_keeps_the_other_receipts(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_entry_override["p-apyr-us"] = {"status": 409, "code": "source_refused"}
    go(table, store, cyclotron)
    assert routing_of(table)["DISC#101#000001"] == "refused"
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert route["final"]["reason"] == "source_refused" and "combinedJob" not in route
    assert {p for p, j in route["jobs"].items() if j.get("checked")} == {"anth-us", "threat-intelligence"}


def test_a_stop_code_inside_the_receipt_stops_the_sweep(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_entry_override["anth-us"] = {"status": 429, "code": "request_ceiling_reached"}
    result = go(table, store, cyclotron)
    assert result["stoppedBy"] == "request_ceiling_reached" and set(routing_of(table).values()) == {"collected"}
    assert table.items[("MONITOR#hn", "ROUTE#101#000001")]["attempt"] == 1


def test_a_receipt_that_leaves_a_publication_out_is_completed_per_publication(table):
    store, cyclotron = combined_setup(table)
    original = cyclotron.combined

    def drop(method, path, data):
        status, body = original(method, path, data)
        if method == "GET" and status == 200:
            body["decisions"].pop("anth-us")
        return status, body
    cyclotron.combined = drop
    go(table, store, cyclotron)
    assert routing_of(table)["DISC#101#000001"] == "routed"
    assert [c[1].split("/")[3] for c in cyclotron.posts()] == ["anth-us"]


def test_combined_response_for_another_account_is_an_error(table):
    store, cyclotron = combined_setup(table)
    original = cyclotron.combined

    def foreign(method, path, data):
        status, body = original(method, path, data)
        return status, {**body, "accountId": "other"} if method == "GET" and status == 200 else body
    cyclotron.combined = foreign
    go(table, store, cyclotron)
    assert routing_of(table)["DISC#101#000001"] == "error"


def test_dry_run_records_the_combined_request_the_live_run_sends(table):
    store, cyclotron = combined_setup(table, mode="dry-run")
    go(table, store, None)
    dry = table.items[("MONITOR#hn", "ROUTE#101#000001")]["dryRun"]["combined"]
    assert dry["path"] == "/machine/decisions" and dry["requestId"] == dry["body"]["requestId"]
    table.put_item(router_config("live"))
    go(table, store, cyclotron, now=3000)
    assert [c[2]["requestId"] for c in cyclotron.combined_calls if c[0] == "POST"] == [dry["requestId"]]


# --- post first, then collect --------------------------------------------------------------------------

def ticking_client(table, cyclotron):
    state = {"t": 0}
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    return CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http,
                           sleep=lambda s: state.__setitem__("t", state["t"] + s), clock=lambda: state["t"])


def run_with(table, store, cyclotron, now=2000, deliver=None, **kwargs):
    return run_router(store, "hn", now=now, cyclotron=ticking_client(table, cyclotron), appsync=lambda e: object(),
                      deliver=deliver or Delivery(), context_receipt=lambda c, p: {}, **kwargs)


def combined_posts(cyclotron):
    return [c for c in cyclotron.combined_calls if c[0] == "POST"]


def test_slow_jobs_for_several_stories_are_all_posted_in_one_run(table3):
    store, cyclotron = combined_setup(table3)
    cyclotron.polls_needed = 10_000
    result = run_with(table3, store, cyclotron)
    assert len(combined_posts(cyclotron)) == 3
    assert result["status"] == "awaiting" and result["stoppedBy"] == "awaiting" and result["counts"]["awaiting"] == 3
    assert result["counts"]["examined"] == 3 and result["counts"]["routed"] == 0
    assert set(routing_of(table3).values()) == {"collected"}
    for n in (101, 102, 103):
        assert table3.items[("MONITOR#hn", f"ROUTE#{n}#000001")]["combinedJob"]["jobId"]
    receipt = next(v for k, v in table3.items.items() if k[1].startswith("ROUTERUN#"))
    assert receipt["stoppedBy"] == "awaiting" and receipt["counts"]["awaiting"] == 3


def test_jobs_that_finish_inside_the_collect_window_are_delivered_in_the_same_run(table3):
    store, cyclotron = combined_setup(table3)
    table3.items[("MONITOR#hn", "CONFIG#router")]["cyclotron"]["maxRequestsPerSecond"] = 1000   # pacing would eat the 10 s window
    cyclotron.polls_needed = 3          # running for the first check and the first two collect rounds
    delivery = Delivery()
    result = run_with(table3, store, cyclotron, deliver=delivery)
    assert result["status"] == "complete" and result["stoppedBy"] is None and result["counts"]["awaiting"] == 0
    assert set(routing_of(table3).values()) == {"routed"} and result["counts"]["routed"] == 3
    assert len(delivery.calls) == 9 and len(combined_posts(cyclotron)) == 3


def test_the_collect_window_is_bounded_by_poll_seconds(table):
    store, cyclotron = combined_setup(table)
    cyclotron.polls_needed = 10_000
    run_with(table, store, cyclotron)
    gets = [c for c in cyclotron.combined_calls if c[0] == "GET"]
    assert 1 < len(gets) <= 6           # pollSeconds is 10: a few backed-off rounds, not a busy wait


def test_a_job_still_running_at_run_end_is_resumed_by_the_collector_without_a_second_post(table3):
    store, cyclotron = combined_setup(table3)
    cyclotron.polls_needed = 10_000
    run_with(table3, store, cyclotron)
    assert len(combined_posts(cyclotron)) == 3 and set(routing_of(table3).values()) == {"collected"}
    cyclotron.polls_needed = 0
    delivery = Delivery()
    result = run_with(table3, store, cyclotron, now=LATE + 20, task="collect", deliver=delivery)
    assert result["status"] == "complete" and result["counts"]["routed"] == 3
    assert set(routing_of(table3).values()) == {"routed"}
    assert len(delivery.calls) == 9
    assert len(combined_posts(cyclotron)) == 3 and result["feedback"] == {"status": "skipped"}


def test_the_collector_never_posts_a_story_that_has_no_job(table3):
    store, cyclotron = combined_setup(table3)
    cyclotron.polls_needed = 10_000
    cyclotron.combined_busy_after = 1          # the lab takes the first story's job and refuses the rest
    run_with(table3, store, cyclotron)
    cyclotron.polls_needed = 0
    result = run_with(table3, store, cyclotron, now=LATE + 20, task="collect")
    assert result["counts"]["examined"] == 1
    assert len(cyclotron.combined_jobs) == 1
    assert routing_of(table3)["DISC#102#000001"] == "collected" and "combinedJob" not in table3.items.get(("MONITOR#hn", "ROUTE#102#000001"), {})


def test_the_collector_reports_jobs_that_are_still_running(table):
    store, cyclotron = combined_setup(table)
    cyclotron.polls_needed = 10_000
    run_with(table, store, cyclotron)
    result = run_with(table, store, cyclotron, now=LATE + 20, task="collect")
    assert result["status"] == "awaiting" and result["counts"]["awaiting"] == 1 and result["counts"]["routed"] == 0


def test_the_collector_and_the_route_run_share_the_per_monitor_lock(table):
    store, cyclotron = combined_setup(table)
    assert store.acquire_router_lock("hn", "route-run", 2000)
    assert run_with(table, store, cyclotron, now=2010, task="collect")["status"] == "locked"
    assert cyclotron.combined_calls == [] and cyclotron.calls == []
    store.release_router_lock("hn", "route-run")
    cyclotron.polls_needed = 10_000
    assert store.acquire_router_lock("hn", "collector", 2020)
    assert run_with(table, store, cyclotron, now=2030)["status"] == "locked"
    assert cyclotron.combined_calls == []
    store.release_router_lock("hn", "collector")


def test_the_per_publication_path_posts_all_bindings_before_it_waits(table):
    store, cyclotron = setup_router(table)     # no combined endpoint
    cyclotron.polls_needed = 10_000
    result = run_with(table, store, cyclotron)
    assert len(cyclotron.posts()) == 3 and result["status"] == "awaiting" and result["counts"]["awaiting"] == 1
    cyclotron.polls_needed = 0
    delivery = Delivery()
    result = run_with(table, store, cyclotron, now=LATE + 20, task="collect", deliver=delivery)
    assert len(cyclotron.posts()) == 3 and routing_of(table)["DISC#101#000001"] == "routed"
    assert len(delivery.calls) == 3


def test_a_stop_from_cyclotron_still_stops_the_run_and_is_not_reported_as_awaiting(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_post_override = (409, {"code": "run_busy"})
    result = run_with(table, store, cyclotron)
    assert result["status"] == "stopped" and result["stoppedBy"] == "run_busy"


def test_the_template_schedules_the_collector_on_the_router_function_without_new_permissions():
    resources = _template()["Resources"]
    schedule = resources["RouterCollectSchedule"]["Properties"]
    assert schedule["ScheduleExpression"] == "rate(2 minutes)" and schedule["State"] == ("Ref", "DecisionCollectionState")
    assert schedule["Target"]["Arn"] == resources["RouteSchedule"]["Properties"]["Target"]["Arn"]
    assert schedule["Target"]["RoleArn"] == resources["RouteSchedule"]["Properties"]["Target"]["RoleArn"]
    assert json.loads(schedule["Target"]["Input"]) == {"monitorId": "hn", "task": "collect"}


# --- decision-ready doorbell --------------------------------------------------------------------

def decision_event(**detail):
    base = {"contractVersion": mr.CONTRACT_VERSION, "accountId": "acct-1", "runId": "run-1", "jobId": "job-1",
            "requestId": "req-1", "itemId": "hn-101", "bindings": [], "status": "complete"}
    return {"source": "cyclotron.lab", "detail-type": "Decision Ready", "detail": base | detail}


def enrol(table, *ids):
    """What `monitors create` and `monitors migrate` do: a roster row (``MONITORS`` / ``MONITOR#<id>``) for each monitor, by default every one that has a router config in the table."""
    for monitor_id in ids or sorted({k[0].removeprefix("MONITOR#") for k in table.items if k[1] == mr.ROUTER_CONFIG_SK}):
        table.put_item({"pk": "MONITORS", "sk": f"MONITOR#{monitor_id}", "sourceType": "feed"})


def ring(table, event, collected=None):
    enrol(table)
    calls = []
    outcome = mr.handle_decision_ready(mr.RouterStore(table), event, lambda m, job=None: calls.append(m) or {"status": "checked"})
    return outcome, calls


def test_doorbell_rings_every_configured_monitor_for_the_run(table):
    table.put_item(router_config())
    table.put_item(router_config() | {"pk": "MONITOR#ttab"})
    outcome, calls = ring(table, decision_event())
    assert calls == ["hn", "ttab"] and outcome["status"] == "delivered"


def test_a_doorbell_for_a_job_posted_under_the_publication_contract_still_rings(table):
    table.put_item(router_config())
    detail = {k: v for k, v in decision_event()["detail"].items() if k != "bindings"}
    event = {"source": "cyclotron.lab", "detail-type": "Decision Ready",
             "detail": detail | {"contractVersion": mr.LEGACY_CONTRACT_VERSION, "publications": ["anth-us"]}}
    outcome, calls = ring(table, event)
    assert calls == ["hn"] and outcome["status"] == "delivered"


def test_doorbell_ignores_an_old_run_or_other_account(table):
    table.put_item(router_config())
    assert ring(table, decision_event(runId="run-0"))[1] == []
    outcome, calls = ring(table, decision_event(accountId="acct-2"))
    assert calls == [] and outcome["status"] == "ignored" and outcome["ignoredMonitors"] == 1


@pytest.mark.parametrize("event", [
    None, {}, {"source": "other", "detail-type": "Decision Ready", "detail": {}},
    {"source": "cyclotron.lab", "detail-type": "Other", "detail": {}},
    {"source": "cyclotron.lab", "detail-type": "Decision Ready", "detail": "x"},
    decision_event(runId=""), decision_event(jobId=5), decision_event(status="weird"),
    decision_event(contractVersion="v0"), decision_event(bindings="x"),
    {"source": "cyclotron.lab", "detail-type": "Decision Ready", "detail": {**decision_event()["detail"], "bindings": None,
                                                                         "contractVersion": mr.LEGACY_CONTRACT_VERSION, "publications": "x"}},
    {k: v for k, v in decision_event().items() if k != "detail"}])
def test_doorbell_drops_a_malformed_event_without_raising(table, event):
    table.put_item(router_config())
    outcome, calls = ring(table, event)
    assert outcome["status"] == "malformed" and calls == []


def test_doorbell_survives_a_failing_delivery(table):
    table.put_item(router_config())
    def boom(m, job=None):
        raise RuntimeError("down")
    enrol(table)
    assert mr.handle_decision_ready(mr.RouterStore(table), decision_event(), boom)["collected"] == {"hn": "error"}


def bell(table, store, cyclotron, job_id, now=2200, deliver=None):
    """The Lambda's wiring: a Decision Ready event for `job_id` delivers that one route."""
    enrol(table)
    return mr.handle_decision_ready(store, decision_event(jobId=job_id), lambda monitor, job: run_with(
        table, store, cyclotron, now=now, deliver=deliver, task="doorbell", job_id=job))


def posted_three(table3):
    store, cyclotron = combined_setup(table3)
    cyclotron.polls_needed = 10_000
    run_with(table3, store, cyclotron)
    cyclotron.polls_needed = 0
    cyclotron.combined_calls.clear()
    return store, cyclotron


def jobs_asked(cyclotron):
    return [c[1].rsplit("/", 1)[1] for c in cyclotron.combined_calls if c[0] == "GET"]


def test_posting_a_job_writes_a_pointer_to_its_route(table3):
    posted_three(table3)
    pointers = {k[1]: v for k, v in table3.items.items() if k[1].startswith("JOB#")}
    assert sorted(pointers) == ["JOB#cjob-0", "JOB#cjob-1", "JOB#cjob-2"]
    first = pointers["JOB#cjob-0"]
    assert table3.items[("MONITOR#hn", first["routeSk"])]["combinedJob"]["jobId"] == "cjob-0" and set(first) == {
        "pk", "sk", "jobId", "routeSk", "sourceId", "revision", "ttl", "nextPollAt", "pollBackoffs", "gsi1pk", "gsi1sk"}
    assert first["nextPollAt"] == 2000 + mr.DECISION_OVERDUE_SECONDS and first["gsi1pk"] == "ROUTING#hn#job-polls"   # due when it becomes overdue


def test_a_bell_during_a_running_pass_delivers_its_one_job_without_the_pass_lock(table3):
    store, cyclotron = posted_three(table3)
    assert store.acquire_router_lock("hn", "collect-pass", 2000)   # a collect pass is still running, holding LOCK#router
    delivery = Delivery()
    outcome = bell(table3, store, cyclotron, "cjob-1", deliver=delivery)
    assert outcome["collected"] == {"hn": "checked"} and outcome["status"] == "delivered"
    assert jobs_asked(cyclotron) == ["cjob-1"]   # the lab was asked about that job only
    assert routing_of(table3) == {"DISC#101#000001": "collected", "DISC#102#000001": "routed", "DISC#103#000001": "collected"}
    assert sorted({call[1] for call in delivery.calls}) == ["102"] and len(delivery.calls) == 3
    assert table3.items[("MONITOR#hn", "LOCK#router")]["owner"] == "collect-pass"   # the pass's lock was never touched
    assert not [k for k in table3.items if k[1].startswith("LOCK#route#")]   # and the route claim is released


def test_a_bell_for_a_job_nobody_points_at_is_ignored_with_one_log_line(table3, capsys):
    store, cyclotron = posted_three(table3)
    outcome = bell(table3, store, cyclotron, "web-job-from-a-held-monitor")
    assert outcome["status"] == "ignored" and outcome["collected"] == {"hn": "unknown_job"}
    assert cyclotron.combined_calls == [] and cyclotron.calls == []
    assert set(routing_of(table3).values()) == {"collected"}
    assert len([line for line in capsys.readouterr().out.splitlines() if '"doorbell"' in line]) == 1


def test_a_duplicate_bell_is_harmless(table3):
    store, cyclotron = posted_three(table3)
    delivery = Delivery()
    first = bell(table3, store, cyclotron, "cjob-0", deliver=delivery)
    second = bell(table3, store, cyclotron, "cjob-0", deliver=delivery)
    assert first["collected"] == {"hn": "checked"} and second["collected"] == {"hn": "settled"} and second["status"] == "ignored"
    assert jobs_asked(cyclotron) == ["cjob-0"] and len(delivery.calls) == 3


def test_a_bell_for_a_route_another_writer_holds_changes_nothing(table3):
    store, cyclotron = posted_three(table3)
    assert store.acquire_router_lock("hn", "another-writer", 2000, sk="LOCK#route#ROUTE#101#000001")
    outcome = bell(table3, store, cyclotron, "cjob-0")
    assert outcome["collected"] == {"hn": "busy"} and cyclotron.combined_calls == []
    assert routing_of(table3)["DISC#101#000001"] == "collected"


def test_the_collector_and_route_pass_leave_a_route_a_bell_holds_awaiting(table3):
    store, cyclotron = posted_three(table3)
    assert store.acquire_router_lock("hn", "bell", LATE, sk="LOCK#route#ROUTE#101#000001")
    result = run_with(table3, store, cyclotron, now=LATE, task="collect")
    assert result["counts"]["awaiting"] == 1 and "cjob-0" not in jobs_asked(cyclotron)
    assert routing_of(table3)["DISC#101#000001"] == "collected" and routing_of(table3)["DISC#102#000001"] == "routed"


def test_a_bell_posts_nothing_and_a_failed_job_is_dropped_for_the_next_route_pass(table3):
    store, cyclotron = posted_three(table3)
    cyclotron.combined_poll_queue = [(409, {"status": "failed", "code": "provider_failed"})]
    bell(table3, store, cyclotron, "cjob-0")
    route = table3.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert "combinedJob" not in route and route["attempt"] == 1
    assert [c for c in cyclotron.combined_calls if c[0] == "POST"] == []


def test_the_pointer_backfill_covers_jobs_posted_before_pointers_and_a_second_run_changes_nothing(table3):
    store, cyclotron = posted_three(table3)
    for key in [k for k in table3.items if k[1].startswith("JOB#")]:
        del table3.items[key]   # as if the jobs were posted by the code before pointers existed
    assert bell(table3, store, cyclotron, "cjob-0")["collected"] == {"hn": "unknown_job"}
    first = run_with(table3, store, cyclotron, task="backfill-job-pointers")
    assert first["status"] == "complete" and first["written"] == 3 and first["alreadyThere"] == 0
    before = deepcopy(table3.items)
    second = run_with(table3, store, cyclotron, task="backfill-job-pointers")
    assert second["written"] == 0 and second["alreadyThere"] == 3 and table3.items == before
    assert bell(table3, store, cyclotron, "cjob-0")["collected"] == {"hn": "checked"}
    assert routing_of(table3)["DISC#101#000001"] == "routed"


FAILED_RECEIPT = (409, {"status": "failed", "code": "provider_failed"})


def test_a_failed_receipt_clears_the_job_and_collect_does_not_ask_again(table):
    store, cyclotron = combined_setup(table)
    old = stale_combined_job(table, store, cyclotron)
    cyclotron.combined_poll_override = FAILED_RECEIPT
    first = run_with(table, store, cyclotron, now=LATE, task="collect")
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert "combinedJob" not in route and route["attempt"] == 1 and "refusals" not in route and "nextAttemptAt" not in route
    assert post_ids(cyclotron) == [] and first["counts"]["backedOff"] == 0 and routing_of(table)["DISC#101#000001"] == "collected"
    cyclotron.combined_calls.clear()
    run_with(table, store, cyclotron, now=LATE + 100, task="collect")
    assert cyclotron.combined_calls == []   # nothing to poll: the dead job is gone
    cyclotron.combined_poll_override = None
    result = run_with(table, store, cyclotron, now=LATE + 200)   # the next route sweep posts it again under a new request id
    ids = post_ids(cyclotron)
    assert len(ids) == 1 and ids[0] != "stale-request-id-0" and old not in [c[1].rsplit("/", 1)[1] for c in cyclotron.combined_calls[1:] if c[0] == "GET"]
    assert result["status"] == "complete" and routing_of(table)["DISC#101#000001"] == "routed"


def test_a_failed_receipt_on_a_single_publication_job_clears_it_too(table):
    store, cyclotron = setup_router(table)
    cyclotron.poll_override["p-apyr-us"] = FAILED_RECEIPT
    go(table, store, cyclotron)
    ids = [c[2]["requestId"] for c in cyclotron.calls if c[0] == "POST" and "/p-apyr-us/" in c[1]]
    assert len(ids) == 2 and ids[0] != ids[1]   # failed once, re-posted once under a new id, then backed off like a repeat
    cyclotron.calls.clear()
    run_with(table, store, cyclotron, now=LATE, task="collect")
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert not [c for c in cyclotron.calls if "/p-apyr-us/" in c[1] and c[0] == "GET"] or "jobId" not in route["jobs"].get("p-apyr-us", {})


@pytest.mark.parametrize("code", ["run_busy", "provider_key_unavailable"])
def test_a_stop_code_on_a_job_poll_is_not_a_failed_job(table, code):
    store, cyclotron = combined_setup(table)
    stale_combined_job(table, store, cyclotron)
    cyclotron.combined_poll_override = (409, {"status": "failed", "code": code})
    result = run_with(table, store, cyclotron, now=LATE, task="collect")
    assert result["status"] == "stopped" and result["stoppedBy"] == code
    assert post_ids(cyclotron) == []


def test_doorbell_task_needs_a_job_id(table):
    store, cyclotron = combined_setup(table)
    assert run_with(table, store, cyclotron, task="doorbell")["status"] == "error"


def test_scheduled_events_are_not_decision_events():
    assert not mr.is_decision_event({"monitorId": "hn", "task": "collect"}) and not mr.is_decision_event({})
    assert mr.is_decision_event(decision_event())


def test_template_bus_policy_names_only_the_cyclotron_worker_and_source():
    template, parameters = _template()["Resources"], _template()["Parameters"]
    policy = template["CyclotronDecisionsBusPolicy"]["Properties"]["Statement"]
    assert policy["Principal"] == {"AWS": ("Ref", "CyclotronWorkerRoleArn")}
    assert policy["Action"] == "events:PutEvents" and policy["Effect"] == "Allow"
    assert policy["Condition"] == {"StringEquals": {"events:source": "cyclotron.lab"}}
    assert parameters["CyclotronWorkerRoleArn"]["Default"] == "arn:aws:iam::682849160744:role/cyclotron-console-worker-runtime"
    assert template["CyclotronDecisionsBus"]["Properties"]["Name"] == "papyrus-cyclotron-decisions"


def test_template_rule_targets_the_router_with_a_permission_scoped_to_it():
    template = _template()["Resources"]
    rule = template["DecisionReadyRule"]["Properties"]
    assert rule["EventPattern"] == {"source": ["cyclotron.lab"], "detail-type": ["Decision Ready"]}
    target = rule["Targets"][0]
    assert target["Arn"] == ("GetAtt", "RouterFunction.Arn") and "Input" not in target and "InputTransformer" not in target
    assert target["DeadLetterConfig"]["Arn"] == ("GetAtt", "RouterDeadLetterQueue.Arn") and target["RetryPolicy"]
    permission = template["DecisionReadyInvokePermission"]["Properties"]
    assert permission["Principal"] == "events.amazonaws.com" and permission["SourceArn"] == ("GetAtt", "DecisionReadyRule.Arn")


SUB = "-".join(["1" * 8, "2" * 4, "3" * 4, "4" * 4, "5" * 12])   # placeholder Cognito sub


def test_feedback_is_sent_for_ui_editor_actors_with_a_non_pii_subject(table):
    store, cyclotron = delivered_table(table)
    references = {"reference-anth-us-101": ref("accepted", "Editor@Example.test"),
                  "reference-p-apyr-us-101": ref("rejected", "google_1234567890"),
                  "reference-threat-intelligence-101": ref("accepted", SUB)}
    result = feedback_run(table, store, cyclotron, references)
    assert result["feedback"]["sent"] == 3
    from hashlib import sha256
    sent = {c[1].split("/")[3]: c[2]["payload"] for c in cyclotron.posts() if c[2]["operation"] == "feedback"}
    digest = sha256(b"anth-us:editor@example.test").hexdigest()[:32]
    assert (sent["anth-us"]["caller"], sent["anth-us"]["reviewer"]) == ("anth-us.example", f"editor:{digest}")
    assert sent["p-apyr-us"]["reviewer"].startswith("editor:")
    assert sent["threat-intelligence"]["reviewer"] == f"cognito:{SUB}"
    assert all("@" not in e["reviewer"] for e in sent.values())


def test_feedback_skips_machine_and_missing_actors(table):
    store, cyclotron = delivered_table(table)
    references = {"reference-anth-us-101": ref("accepted", "auto:rule", kind="agent"),
                  "reference-p-apyr-us-101": ref("accepted", "papyrus-monitoring-worker", kind=None),
                  "reference-threat-intelligence-101": ref("accepted", "papyrus-monitoring-worker", kind="agent")}
    result = feedback_run(table, store, cyclotron, references)
    assert result["feedback"]["sent"] == 0 and result["feedback"]["skipped"] == 0   # machines' acceptances are not votes: never candidates
    assert not [c for c in cyclotron.posts() if c[2]["operation"] == "feedback"]
    for actor in ("", "user:", "system:monitor", "worker:abc", "papyrus-relevance", "demo-import", "behave-x"):
        assert not mr.link_decider_is_person(actor)


def test_run_busy_during_posting_still_collects_the_jobs_already_posted(table3):
    store, cyclotron = combined_setup(table3)
    cyclotron.combined_busy_after = 1
    result = go(table3, store, cyclotron)
    assert result["status"] == "stopped" and result["stoppedBy"] == "run_busy"
    assert sorted(routing_of(table3).values()).count("routed") == 1     # the posted story was collected and delivered
    refused = [k for k, v in table3.items.items() if k[1].startswith("ROUTE#") and "combinedJob" not in v]
    assert len(refused) == 2 and result["counts"]["error"] == 0       # refused posts store no job and are not errors


def test_old_ceilings_and_batch_size_load_ignored_with_one_log_line(capsys):
    configured = validate_router_config({**router_config(), "ceilings": {"decisionsTotal": 300}, "maxItemsPerRun": 1})
    assert "ceilings" not in configured and "maxItemsPerRun" not in configured
    lines = [l for l in capsys.readouterr().out.splitlines() if "ignored_retired_config" in l]
    assert len(lines) == 1 and "ceilings" in lines[0] and "maxItemsPerRun" in lines[0]
    validate_router_config(router_config())
    assert "ignored_retired_config" not in capsys.readouterr().out


def test_a_run_posts_every_ready_story_and_pages_through_the_partition(table3):
    table3.page_size = 1                       # the partition comes back one row per page
    store, cyclotron = combined_setup(table3)
    result = go(table3, store, cyclotron)
    assert result["status"] == "complete" and result["stoppedBy"] is None and result["counts"]["routed"] == 3
    assert len(combined_posts(cyclotron)) == 3


def test_no_run_stops_for_a_ceiling_of_its_own(table3):
    store, cyclotron = combined_setup(table3)
    table3.put_item(router_config(ceilings={"decisionsTotal": 1, "decisionsPerDay": 1, "items": 1}))
    result = go(table3, store, cyclotron)
    assert result["stoppedBy"] is None and result["counts"]["routed"] == 3


# --- backing off from the lab ------------------------------------------------------------------------------

BACKOFF_KEY = ("MONITOR#hn", "STATE#labBackoff")


def lab_gets(cyclotron):
    return [c for c in cyclotron.combined_calls if c[0] == "GET"]


def waiting_jobs(table3, polls=10_000):
    """Three stories posted and still running at the lab; returns the store and the fake lab."""
    store, cyclotron = combined_setup(table3)
    cyclotron.polls_needed = polls
    run_with(table3, store, cyclotron, now=2000)
    return store, cyclotron


def test_parse_retry_after_reads_seconds_and_http_dates_and_ignores_junk():
    assert mr.parse_retry_after("90") == 90 and mr.parse_retry_after(7) == 7
    assert mr.parse_retry_after(None) is None and mr.parse_retry_after("soon") is None and mr.parse_retry_after("0") is None
    assert 3500 < mr.parse_retry_after("Fri, 01 Jan 2100 00:00:00 GMT") and mr.parse_retry_after(True) is None


def test_a_429_with_retry_after_pauses_every_lab_call_until_then(table3):
    store, cyclotron = waiting_jobs(table3)
    cyclotron.combined_poll_override = (429, {"retryAfter": 90})
    result = run_with(table3, store, cyclotron, now=3000, task="collect")
    assert result["stoppedBy"] == "http_429"
    assert table3.items[BACKOFF_KEY]["until"] == 3090 and table3.items[BACKOFF_KEY]["retryAfter"] == 90
    calls = len(cyclotron.combined_calls) + len(cyclotron.calls)
    for task in ("collect", "route"):
        paused = run_with(table3, store, cyclotron, now=3060, task=task)
        assert paused["status"] == "stopped" and paused["stoppedBy"] == "lab_backoff"
    assert len(cyclotron.combined_calls) + len(cyclotron.calls) == calls      # not one call while paused
    cyclotron.combined_poll_override = None
    cyclotron.polls_needed = 0
    done = run_with(table3, store, cyclotron, now=3091, task="collect")
    assert done["status"] == "complete" and BACKOFF_KEY not in table3.items   # the lab answered: the pause is cleared


def test_a_503_without_retry_after_backs_off_exponentially_and_a_clean_run_resets_it(table3):
    store, cyclotron = waiting_jobs(table3)
    cyclotron.combined_poll_override = (503, {})
    run_with(table3, store, cyclotron, now=3000, task="collect")
    assert table3.items[BACKOFF_KEY]["until"] == 3060 and table3.items[BACKOFF_KEY]["strikes"] == 1
    run_with(table3, store, cyclotron, now=3061, task="collect")
    assert table3.items[BACKOFF_KEY]["until"] == 3061 + 120 and table3.items[BACKOFF_KEY]["strikes"] == 2
    run_with(table3, store, cyclotron, now=3200, task="collect")
    assert table3.items[BACKOFF_KEY]["until"] == 3200 + 240
    cyclotron.combined_poll_override = None
    run_with(table3, store, cyclotron, now=3500, task="collect")
    assert BACKOFF_KEY not in table3.items
    cyclotron.combined_poll_override = (503, {})
    run_with(table3, store, cyclotron, now=4200, task="collect")   # the clean run at 3500 pushed each job's next check out to 4100
    assert table3.items[BACKOFF_KEY]["until"] == 4260     # back to the first step


def test_the_pause_is_capped_so_it_never_grows_without_bound(table3):
    store, cyclotron = waiting_jobs(table3)
    cyclotron.combined_poll_override = (503, {})
    now, waits = 3000, []
    for _ in range(12):
        run_with(table3, store, cyclotron, now=now, task="collect")
        waits.append(int(table3.items[BACKOFF_KEY]["until"]) - now)
        now = int(table3.items[BACKOFF_KEY]["until"]) + 1
    assert waits[:6] == [60, 120, 240, 480, 960, 1800] and set(waits[5:]) == {mr.LAB_BACKOFF_MAX}


def test_the_collector_stops_at_the_first_429_having_asked_about_the_oldest_job_first(table3):
    store, cyclotron = waiting_jobs(table3)
    cyclotron.combined_poll_override = (429, {"retryAfter": 30})
    seen = len(lab_gets(cyclotron))
    result = run_with(table3, store, cyclotron, now=3000, task="collect")
    assert result["status"] == "stopped" and len(lab_gets(cyclotron)) == seen + 1     # one question, then the pass stops
    jobs = [table3.items[("MONITOR#hn", f"ROUTE#{n}#000001")]["combinedJob"] for n in (101, 102, 103)]
    assert lab_gets(cyclotron)[-1][1].endswith(min(jobs, key=lambda job: (job["postedAt"], job["jobId"]))["jobId"])
    assert all("combinedJob" in table3.items[("MONITOR#hn", f"ROUTE#{n}#000001")] for n in (101, 102, 103))   # no job dropped


def pointer_of(table, job):
    return table.items[("MONITOR#hn", f"JOB#{job}")]


def test_a_job_that_is_still_running_waits_longer_each_time_and_is_not_asked_inside_its_wait(table3):
    store, cyclotron = waiting_jobs(table3)
    first = 2000 + mr.DECISION_OVERDUE_SECONDS
    route = lambda: table3.items[("MONITOR#hn", "ROUTE#101#000001")]
    before = len(lab_gets(cyclotron))
    run_with(table3, store, cyclotron, now=first - 1, task="collect")
    assert len(lab_gets(cyclotron)) == before                                    # not overdue yet: the collect asks nothing
    run_with(table3, store, cyclotron, now=first, task="collect")
    assert len(lab_gets(cyclotron)) == before + 3                                # each overdue job asked once
    pointer = pointer_of(table3, "cjob-0")
    assert pointer["nextPollAt"] == first + mr.POLL_BACKOFF_FIRST and pointer["pollBackoffs"] == 1
    assert "nextPollAt" not in route()["combinedJob"]                            # the wait is on the pointer, not the 36 KB route
    run_with(table3, store, cyclotron, now=first + 10, task="collect")
    assert len(lab_gets(cyclotron)) == before + 3                                # inside its wait: no calls at all
    second = first + mr.POLL_BACKOFF_FIRST
    run_with(table3, store, cyclotron, now=second, task="collect")
    assert pointer_of(table3, "cjob-0")["nextPollAt"] == second + 2 * mr.POLL_BACKOFF_FIRST and pointer_of(table3, "cjob-0")["pollBackoffs"] == 2
    now = second
    for _ in range(12):
        now = int(pointer_of(table3, "cjob-0")["nextPollAt"])
        run_with(table3, store, cyclotron, now=now, task="collect")
    assert int(pointer_of(table3, "cjob-0")["nextPollAt"]) - now == mr.POLL_BACKOFF_MAX          # grows to the cap, never past it


def test_a_completed_job_is_delivered_and_its_pointer_leaves_the_due_index(table3):
    store, cyclotron = waiting_jobs(table3)
    run_with(table3, store, cyclotron, now=LATE, task="collect")
    cyclotron.polls_needed = 0
    run_with(table3, store, cyclotron, now=LATE + 10_000, task="collect")
    assert set(routing_of(table3).values()) == {"routed"}
    for n, job in ((101, "cjob-0"), (102, "cjob-1"), (103, "cjob-2")):
        row = table3.items[("MONITOR#hn", f"ROUTE#{n}#000001")]
        assert "combinedJob" not in row
        assert all("nextPollAt" not in job and "pollBackoffs" not in job for job in row["jobs"].values())
        assert "gsi1pk" not in pointer_of(table3, job) and "nextPollAt" not in pointer_of(table3, job)   # the pointer stays for a late bell, out of the index


def test_a_decision_ready_doorbell_bypasses_the_wait_of_the_job_it_names(table3):
    store, cyclotron = waiting_jobs(table3)
    run_with(table3, store, cyclotron, now=LATE, task="collect")
    job = table3.items[("MONITOR#hn", "ROUTE#101#000001")]["combinedJob"]["jobId"]
    seen = len(lab_gets(cyclotron))
    run_with(table3, store, cyclotron, now=LATE + 5, task="collect")
    assert len(lab_gets(cyclotron)) == seen                                      # the collect leaves a job inside its wait alone
    bell(table3, store, cyclotron, job, now=LATE + 5)
    assert [c[1].rsplit("/", 1)[1] for c in lab_gets(cyclotron)[seen:]] == [job]   # the bell asks at once


def test_the_per_publication_path_backs_off_the_same_way(table):
    store, cyclotron = setup_router(table)
    cyclotron.pending_polls = 10_000
    go(table, store, cyclotron, now=2000)
    run_with(table, store, cyclotron, now=LATE, task="collect")
    job_id = table.items[("MONITOR#hn", "ROUTE#101#000001")]["jobs"]["anth-us"]["jobId"]
    assert pointer_of(table, job_id)["nextPollAt"] == LATE + mr.POLL_BACKOFF_FIRST
    seen = len(cyclotron.calls)
    run_with(table, store, cyclotron, now=LATE + 10, task="collect")
    assert len(cyclotron.calls) == seen


def test_feedback_posts_wait_for_the_pause_too(table):
    store, cyclotron = setup_router(table)
    table.put_item({"pk": "MONITOR#hn", "sk": "STATE#labBackoff", "until": 6000, "strikes": 1})
    result = feedback_run(table, store, cyclotron, {}, now=5000)
    assert result["feedback"]["status"] == "stopped" and result["feedback"]["stoppedBy"] == "lab_backoff"
    assert cyclotron.calls == []


def combined_ids(cyclotron):
    return [c[2]["requestId"] for c in cyclotron.combined_calls if c[0] == "POST"]


def test_same_content_gets_the_same_combined_id_across_runs(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_post_override = (409, {"code": "run_busy"})
    go(table, store, cyclotron)
    cyclotron.combined_post_override = None
    go(table, store, cyclotron, now=3000)
    ids = combined_ids(cyclotron)
    assert len(ids) == 2 and ids[0] == ids[1]


def test_changed_bindings_do_not_repost_a_stored_job_under_the_old_id(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_poll_override = (202, {"status": "running"})
    go(table, store, cyclotron)
    route = table.items[("MONITOR#hn", "ROUTE#101#000001")]
    old_job = route["combinedJob"]["jobId"]
    cyclotron.combined_poll_override = None
    table.put_item({**table.items[("MONITOR#hn", "CONFIG#router")], "publications": [
        p for p in table.items[("MONITOR#hn", "CONFIG#router")]["publications"] if p["publicationId"] != "p-apyr-us"]})
    go(table, store, cyclotron, now=3000)
    assert len(combined_ids(cyclotron)) == 1
    assert any(c[0] == "GET" and c[1].endswith(old_job) for c in cyclotron.combined_calls)
    assert routing_of(table)["DISC#101#000001"] == "routed"


def test_a_request_conflict_discards_the_job_and_reposts_once_under_a_new_id(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_post_queue = [(409, {"code": "request_conflict", "detail": "command identity has different content"})]
    result = go(table, store, cyclotron)
    ids = combined_ids(cyclotron)
    assert len(ids) == 2 and ids[0] != ids[1]
    assert routing_of(table)["DISC#101#000001"] == "routed" and result["stoppedBy"] is None


def test_a_second_request_conflict_is_not_reposted_again(table):
    store, cyclotron = combined_setup(table)
    cyclotron.combined_post_override = (409, {"code": "request_conflict"})
    go(table, store, cyclotron)
    assert len(combined_ids(cyclotron)) == 2
    assert "combinedJob" not in table.items[("MONITOR#hn", "ROUTE#101#000001")]
    assert routing_of(table)["DISC#101#000001"] == "collected"


def test_a_per_publication_request_conflict_reposts_once_under_a_new_id(table):
    store, cyclotron = setup_router(table)
    real = cyclotron.http
    seen = {"n": 0}

    def http(method, url, headers, body, timeout):
        if method == "POST" and "/anth-us/operations" in url and seen["n"] == 0:
            seen["n"] += 1
            cyclotron.calls.append((method, url.split("amazonaws.com", 1)[1], json.loads(body)))
            return 409, {"code": "request_conflict"}
        return real(method, url, headers, body, timeout)
    cyclotron.http = http
    go(table, store, cyclotron)
    ids = [c[2]["requestId"] for c in cyclotron.calls if c[0] == "POST" and "/anth-us/" in c[1] and c[2]["payload"]["item"]["id"] == "hn-101"]
    assert len(ids) == 2 and ids[0] != ids[1]
    assert routing_of(table)["DISC#101#000001"] == "routed"


def test_a_failed_single_publication_job_is_reposted_once_and_a_repeat_backs_off(table):
    store, cyclotron = setup_router(table)
    cyclotron.poll_override["p-apyr-us"] = (200, {"status": "failed"})
    go(table, store, cyclotron)
    ids = [c[2]["requestId"] for c in cyclotron.calls if c[0] == "POST" and "/p-apyr-us/" in c[1] and c[2]["payload"]["item"]["id"] == "hn-101"]
    assert len(ids) == 2 and ids[0] != ids[1]
    assert routing_of(table)["DISC#101#000001"] == "collected"
    assert table.items[("MONITOR#hn", "ROUTE#101#000001")]["refusals"] == 1


# --- pacing under the API Gateway stage limit ------------------------------------------------------------

class Clocked:
    """A fake clock: sleep advances it, and every call the lab receives is stamped with the time it arrived."""

    def __init__(self):
        self.t, self.arrivals = 0.0, []

    def sleep(self, seconds):
        self.t += seconds

    def clock(self):
        return self.t


def paced_client(table, cyclotron, fake, **overrides):
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])

    def http(method, url, headers, body, timeout):
        fake.arrivals.append(fake.t)
        return cyclotron.http(method, url, headers, body, timeout)
    return CyclotronClient(config, sign=lambda m, u, b: {}, http=http, sleep=fake.sleep, clock=fake.clock,
                           jitter=lambda lo, hi: lo, **overrides)


def test_the_default_pacing_is_four_requests_a_second_and_is_configurable(table3):
    assert validate_router_config(router_config())["cyclotron"]["maxRequestsPerSecond"] == 4
    raw = router_config()
    raw["cyclotron"]["maxRequestsPerSecond"] = 2
    assert validate_router_config(raw)["cyclotron"]["maxRequestsPerSecond"] == 2
    raw["cyclotron"]["maxRequestsPerSecond"] = 0
    with pytest.raises(ValueError):
        validate_router_config(raw)


def test_lab_calls_leave_at_most_four_a_second_whatever_their_kind(table3):
    store, cyclotron = combined_setup(table3)
    fake = Clocked()
    client = paced_client(table3, cyclotron, fake)
    cyclotron.polls_needed = 10_000
    for _ in range(3):
        client.post_combined({"payload": {"bindings": ["anth-us"], "item": {"id": "x"}}})
    for _ in range(5):
        try:
            client.poll_combined("cjob-0", wait=False)
        except Exception:
            pass
    gaps = [round(b - a, 6) for a, b in zip(fake.arrivals, fake.arrivals[1:])]
    assert len(fake.arrivals) == 8 and min(gaps) >= 0.25
    assert all(second_count <= 4 for second_count in
               [sum(1 for t in fake.arrivals if start <= t < start + 1) for start in fake.arrivals])


def test_a_bare_429_is_retried_after_a_short_wait_without_pausing_the_monitor(table3):
    store, cyclotron = combined_setup(table3)
    fake = Clocked()
    cyclotron.combined_poll_queue = [(429, {"message": "Too Many Requests"}), (429, {"message": "Too Many Requests"})]
    client = paced_client(table3, cyclotron, fake)
    cyclotron.polls_needed = 0
    run_router(store, "hn", now=2000, cyclotron=client, appsync=lambda e: object(), deliver=Delivery(),
               context_receipt=lambda c, p: {})
    assert client.throttled == 2 and client.rate_limited is None
    assert BACKOFF_KEY not in table3.items
    assert set(routing_of(table3).values()) == {"routed"}          # the run carried on and delivered
    assert fake.t >= 2.0                                            # it waited 1 s (jitter fixed at the low end) per bare 429
    assert client.interval > 0.25                                   # and kept slowing the pacing for the rest of the run


def test_a_bare_429_that_never_clears_stops_the_run_without_a_monitor_pause(table3):
    store, cyclotron = waiting_jobs(table3)
    cyclotron.combined_poll_override = (429, {"message": "Too Many Requests"})
    result = run_with(table3, store, cyclotron, now=3000, task="collect")
    assert result["status"] == "stopped" and BACKOFF_KEY not in table3.items


def test_a_503_with_retry_after_pauses_until_then(table3):
    store, cyclotron = waiting_jobs(table3)
    cyclotron.combined_poll_override = (503, {"retryAfter": 45})
    run_with(table3, store, cyclotron, now=3000, task="collect")
    assert table3.items[BACKOFF_KEY]["until"] == 3045 and table3.items[BACKOFF_KEY]["status"] == 503


def test_an_old_429_pause_without_retry_after_is_cleared_on_the_next_run(table3):
    store, cyclotron = waiting_jobs(table3)
    table3.put_item({"pk": "MONITOR#hn", "sk": "STATE#labBackoff", "until": 9000, "strikes": 4, "status": 429, "retryAfter": None})
    seen = len(lab_gets(cyclotron))
    result = run_with(table3, store, cyclotron, now=3000, task="collect")
    assert result["stoppedBy"] != "lab_backoff" and len(lab_gets(cyclotron)) > seen
    assert BACKOFF_KEY not in table3.items


# --- criteria fingerprint ------------------------------------------------------------------------

def fingerprint_row(table, pub="anth-us", ref_id="reference-anth-us-101"):
    return table.items[("MONITOR#hn", f"DELIV#{pub}#{ref_id}")]


def test_decision_stores_the_criteria_fingerprint_and_remembers_the_latest_per_publication(table):
    store, cyclotron = setup_router(table)
    cyclotron.output_extra = {"anth-us": {"criteriaFingerprint": "c-1"}}
    go(table, store, cyclotron, deliver=Delivery())
    assert fingerprint_row(table)["criteriaFingerprint"] == "c-1"
    assert table.items[("MONITOR#hn", "CRIT#anth-us")]["criteriaFingerprint"] == "c-1"
    assert "criteriaFingerprint" not in fingerprint_row(table, "p-apyr-us", "reference-p-apyr-us-101")
    assert ("MONITOR#hn", "CRIT#p-apyr-us") not in table.items


def test_criteria_fingerprint_falls_back_to_sha256_of_the_question():
    from hashlib import sha256
    fp = mr.criteria_fingerprint({"outputs": [{"id": "o", "question": "Is it relevant?"}]}, "o")
    assert fp == sha256(b"Is it relevant?").hexdigest()
    assert mr.criteria_fingerprint({"outputs": [{"id": "o", "question": "q", "criteriaFingerprint": "given"}]}, "o") == "given"
    assert mr.criteria_fingerprint({"outputs": [{"id": "o"}]}, "o") is None
    assert mr.criteria_fingerprint({"outputs": [{"id": "x", "criteriaFingerprint": "z"}]}, "o") is None


def set_fingerprints(table, voted, current):
    if voted:
        fingerprint_row(table)["criteriaFingerprint"] = voted
    if current:
        table.items[("MONITOR#hn", "CRIT#anth-us")] = {"pk": "MONITOR#hn", "sk": "CRIT#anth-us", "criteriaFingerprint": current}


def test_feedback_is_sent_when_the_fingerprint_matches_even_if_criteria_since_says_changed(table):
    store, cyclotron = delivered_table(table)
    rebind(table, "4", since="4")
    set_fingerprints(table, "c-1", "c-1")
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    assert feedback_run(table, store, cyclotron, refs)["feedback"]["sent"] == 1


def test_feedback_is_stale_when_the_fingerprint_differs_even_if_criteria_since_says_unchanged(table):
    store, cyclotron = delivered_table(table)
    rebind(table, "4", since="1")
    set_fingerprints(table, "c-1", "c-2")
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    assert feedback_run(table, store, cyclotron, refs)["feedback"]["skipped"] == 1
    assert fingerprint_row(table)["feedback"] == "stale"
    outcome = [v for k, v in table.items.items() if k[1].startswith("FB#") and v["publicationId"] == "anth-us"][0]
    assert outcome["outcome"] == "stale" and outcome["votedFingerprint"] == "c-1" and outcome["currentFingerprint"] == "c-2"


def test_feedback_falls_back_to_criteria_since_when_a_fingerprint_is_unknown(table):
    store, cyclotron = delivered_table(table)
    rebind(table, "4", since="4")
    set_fingerprints(table, None, "c-2")           # a vote stored before fingerprints existed
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    assert feedback_run(table, store, cyclotron, refs)["feedback"]["skipped"] == 1


def test_auto_accept_grant_covers_every_publication_api_including_distinctive():
    # Rule acceptance (TTAB on Distinctive) and model acceptance both update the Reference; every publication's API needs the two fields.
    policy = _template()["Resources"]["RouterAutoAcceptPolicy"]["Properties"]
    assert policy["Roles"] == [("Ref", "RouterRole")]
    (statement,) = policy["PolicyDocument"]["Statement"]
    resources = [r[1] for r in statement["Resource"]]
    apis = {"${AnthUsApiId}", "${PapyrusApiId}", "${ThreatIntelApiId}", "${DataParadeApiId}", "${PilobolusApiId}", "${ShippedApiId}", "${DistinctiveApiId}", "${MachinesOnMachinesApiId}"}
    assert {r.split("apis/")[1].split("/")[0] for r in resources} == apis
    assert {r.rsplit("/", 1)[1] for r in resources} == {"listReferencesByCurationStatusKeyAndUpdatedAt", "updateReference"}
    assert len(resources) == 2 * len(apis) and "*" not in "".join(resources)


def test_router_can_deliver_to_every_configured_publication_api():
    """Every *ApiId parameter of the stack is a routed publication: the router needs the intake, enrichment read-back, decision-relation, auto-accept
    and monitor-stories grants on it, and the vector index and storage bucket parameters of the same site. Adding a publication means adding it to all of them."""
    template = _template()
    parameters = template["Parameters"]
    apis = sorted(name for name in parameters if name.endswith("ApiId"))
    assert "MachinesOnMachinesApiId" in apis and "PapyrusApiId" in apis          # the old backend keeps its grants until it is retired
    assert parameters["MachinesOnMachinesApiId"]["Default"] == "lxyzo2l2pjftjdha7egy73wndu"
    granted = {}
    inline = template["Resources"]["RouterRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    statements = list(inline)
    for resource in template["Resources"].values():
        props = resource.get("Properties") or {}
        if resource["Type"] == "AWS::IAM::ManagedPolicy" and ("Ref", "RouterRole") in (props.get("Roles") or []):
            statements += props["PolicyDocument"]["Statement"]
    for statement in statements:
        entries = statement["Resource"] if isinstance(statement.get("Resource"), list) else [statement.get("Resource")]
        for entry in entries:
            text = str(entry[1] if isinstance(entry, tuple) else entry)
            match = re.search(r"apis/\$\{(\w+ApiId)\}/types/(Query|Mutation)/fields/(\w+)$", text)
            if match:
                granted.setdefault(match.group(1), set()).add((match.group(2), match.group(3)))
    required = {("Mutation", "createReference"), ("Mutation", "createSemanticRelation"), ("Mutation", "createModelAttachmentDownload"),
                ("Query", "getSemanticNode"), ("Mutation", "createSemanticNode"), ("Mutation", "updateSemanticRelation"), ("Mutation", "updateReference"),
                ("Query", "listReferencesByCurationStatusKeyAndUpdatedAt")}
    assert set(apis) <= set(granted), sorted(set(apis) - set(granted))
    for api in apis:
        assert required <= granted[api], (api, sorted(required - granted[api]))
    text = TEMPLATE.read_text()
    for api in apis:
        site = api[: -len("ApiId")]
        for suffix in ("VectorIndexArn", "StorageBucketName"):
            if site + suffix in parameters or api == "MachinesOnMachinesApiId":
                assert f"{site}{suffix}" in parameters and text.count(f"${{{site}{suffix}}}") + text.count(f"!Ref {site}{suffix}") >= 1, site + suffix


# --- the read-only cyclotron-status task ---------------------------------------------------------------

def status_run(table, store, cyclotron, **kwargs):
    return go(table, store, cyclotron, task="cyclotron-status", **kwargs)


def status_rows(table):
    return {k[1].removeprefix("CYCLOTRONSTATUS#"): v for k, v in table.items.items() if k[1].startswith("CYCLOTRONSTATUS#")}


def test_the_status_task_keeps_one_row_per_publication_in_the_monitors_own_partition(table):
    store, cyclotron = setup_router(table)
    result = status_run(table, store, cyclotron)
    assert result["status"] == "complete" and {r["status"] for r in result["publications"].values()} == {"written"}
    rows = status_rows(table)
    assert sorted(rows) == sorted(PUBS)
    for pub, row in rows.items():
        assert row["pk"] == "MONITOR#hn" and row["publicationId"] == pub and row["output"] == f"{pub}-relevance"
        assert row["status"]["cyclotron"]["id"] == f"{pub}-relevance"   # this publication's snapshot, nobody else's
        assert row["asOf"] == "2026-11-02T10:00:00.000Z" and row["checkedAt"]


def test_the_status_task_sends_the_contract_status_and_report_bodies_with_no_request_id_and_nothing_else(table):
    store, cyclotron = setup_router(table)
    status_run(table, store, cyclotron)
    assert len(cyclotron.calls) == 6
    for method, path, body in cyclotron.calls:
        assert method == "POST" and path.startswith("/machine/bindings/") and path.endswith("/operations")
        assert body in ({"contractVersion": mr.CONTRACT_VERSION, "operation": "status", "payload": {}},
                        {"contractVersion": mr.CONTRACT_VERSION, "operation": "report", "payload": {}})
        assert "requestId" not in body
        mr.validate_request(body)   # the same check every machine-API body passes
    assert sorted(b["operation"] for _, _, b in cyclotron.calls) == ["report"] * 3 + ["status"] * 3


def test_the_request_check_knows_report_and_refuses_a_request_id_or_a_payload_on_a_read():
    read = {"contractVersion": mr.CONTRACT_VERSION, "operation": "report", "payload": {}}
    mr.validate_request(read)
    for bad in ({**read, "requestId": "req-12345678"}, {**read, "payload": {"x": 1}}, {**read, "operation": "other"}):
        with pytest.raises(ValueError):
            mr.validate_request(bad)
    with pytest.raises(ValueError):
        mr.validate_request({**read, "operation": "status", "requestId": "req-12345678"})


def test_the_report_is_stored_with_the_status_in_the_same_row_under_its_own_attributes(table):
    store, cyclotron = setup_router(table)
    result = status_run(table, store, cyclotron)
    assert {r["status"] for r in result["reports"].values()} == {"written"} and {r["status"] for r in result["publications"].values()} == {"written"}
    rows = status_rows(table)
    assert sorted(rows) == sorted(PUBS) and len([k for k in table.items if k[1].startswith("CYCLOTRONSTATUS#")]) == 3   # no new row, no new table
    for pub, row in rows.items():
        assert row["status"]["cyclotron"]["id"] == f"{pub}-relevance" and row["asOf"] == "2026-11-02T10:00:00.000Z" and row["checkedAt"]
        report = row["report"]
        assert report["schema"] == "cyclotron-classifier-report/v1" and report["generatedAt"] == "2026-11-03T18:00:00.000000+00:00"
        assert report["classifier"]["id"] == f"{pub}-relevance"   # this publication's output, whole and as the lab sent it
        assert report["agreementWithEditors"] == report_answer(pub)["outputs"][f"{pub}-relevance"]["agreementWithEditors"]
        assert report["heldOut"]["accuracy"] is None and report["model"]["weights"] is None and row["reportCheckedAt"]
        assert "outputs" not in report and "bindingId" not in report   # the envelope is not stored


def test_a_report_with_floats_is_stored_and_read_back(table):
    store, cyclotron = setup_router(table)
    cyclotron.report_answers["anth-us"] = (200, report_answer("anth-us", heldOut={"accuracy": 0.8125, "reason": None},
                                                              model={"features": ["a"], "weights": [0.25], "reason": None}))
    status_run(table, store, cyclotron)
    row = store.get_any("hn", mr.status_row_sk("anth-us"))
    assert row["report"]["heldOut"]["accuracy"] == 0.8125 and row["report"]["model"]["weights"] == [0.25]


def test_a_report_is_kept_even_when_status_is_503_and_the_row_holds_only_the_report(table):
    store, cyclotron = setup_router(table)
    cyclotron.status_answers["anth-us"] = (503, {"detail": "no verified publication status snapshot yet"})
    before = report_answer("anth-us", learning={"state": "not_active", "reason": "r", "version": None, "refits": None, "lastChange": None, "asOf": None,
                                               "unavailableReason": "no decision has completed for this binding yet"})
    cyclotron.report_answers["anth-us"] = (200, before)
    result = status_run(table, store, cyclotron)
    assert result["publications"]["anth-us"] == {"status": "no_snapshot"} and result["reports"]["anth-us"] == {"status": "written"}
    row = status_rows(table)["anth-us"]
    assert "status" not in row and "asOf" not in row and row["report"]["learning"]["unavailableReason"] and row["reportCheckedAt"]
    assert ("MONITOR#hn", mr.LAB_BACKOFF_SK) not in table.items


def test_a_failed_report_keeps_the_last_report_and_a_failed_status_keeps_the_last_status(table):
    store, cyclotron = setup_router(table)
    status_run(table, store, cyclotron)
    first = deepcopy(status_rows(table)["anth-us"])
    first_other = deepcopy(status_rows(table)["p-apyr-us"])
    cyclotron.report_answers["anth-us"] = (500, {"detail": "boom"})
    cyclotron.status_answers["anth-us"] = (200, status_answer("anth-us", as_of="2026-11-03T12:00:00.000Z", refits=1))
    cyclotron.report_answers["p-apyr-us"] = (200, {"pendingOutputs": ["x"]})   # not a report: nothing is stored from it
    cyclotron.status_answers["p-apyr-us"] = (500, {"detail": "boom"})
    result = status_run(table, store, cyclotron, now=3000)
    assert result["reports"]["anth-us"]["status"] == "unavailable" and result["reports"]["p-apyr-us"] == {"status": "unavailable", "reason": "not a classifier report"}
    rows = status_rows(table)
    assert rows["anth-us"]["report"] == first["report"] and rows["anth-us"]["reportCheckedAt"] == first["reportCheckedAt"]   # the last report, not relabelled as fresh
    assert rows["anth-us"]["status"]["cyclotron"]["refits"] == 1 and rows["anth-us"]["asOf"] == "2026-11-03T12:00:00.000Z"
    assert rows["p-apyr-us"] == first_other   # both reads failed: the row is exactly as it was
    # and the other way round
    cyclotron.report_answers["anth-us"] = (200, report_answer("anth-us", heldOut={"accuracy": 0.5, "reason": None}))
    cyclotron.status_answers["anth-us"] = (500, {"detail": "boom"})
    status_run(table, store, cyclotron, now=4000)
    row = status_rows(table)["anth-us"]
    assert row["report"]["heldOut"]["accuracy"] == 0.5 and row["status"]["cyclotron"]["refits"] == 1 and row["asOf"] == "2026-11-03T12:00:00.000Z"


def test_a_report_that_cannot_be_reached_or_fails_to_be_a_report_stores_nothing_and_stops_nothing(table):
    store, cyclotron = setup_router(table)
    cyclotron.status_answers = {p: (503, {"detail": "no snapshot"}) for p in PUBS}
    cyclotron.report_answers["anth-us"] = (500, {"detail": "boom"})
    cyclotron.report_answers["p-apyr-us"] = (200, {"schema": "cyclotron-classifier-report/v2", "outputs": {"p-apyr-us-relevance": {}}})
    result = status_run(table, store, cyclotron)
    assert result["reports"]["anth-us"]["status"] == "unavailable" and result["reports"]["p-apyr-us"]["reason"] == "not a classifier report"
    assert result["reports"]["threat-intelligence"] == {"status": "written"} and sorted(status_rows(table)) == ["threat-intelligence"]


def test_a_503_report_is_an_ordinary_failed_read_and_sets_no_lab_pause(table):
    store, cyclotron = setup_router(table)
    cyclotron.report_answers = {p: (503, {"detail": "busy"}) for p in PUBS}
    result = status_run(table, store, cyclotron)
    assert {r["status"] for r in result["reports"].values()} == {"unavailable"} and {r["status"] for r in result["publications"].values()} == {"written"}
    assert ("MONITOR#hn", mr.LAB_BACKOFF_SK) not in table.items
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    mr.run_cyclotron_status(store, config, client, monitor_id="hn", now=5000)
    assert client.rate_limited is None and client.refusals == []   # no lab-wide pause was asked for, and no refusal was logged as the lab's
    assert all("report" not in row for row in status_rows(table).values())   # the status rows are unchanged by it
    swept = go(table, store, cyclotron, now=2100)
    assert swept["status"] != "stopped" and len(cyclotron.posts()) > 3


def test_a_report_for_another_output_is_never_stored(table):
    store, cyclotron = setup_router(table)
    answer = report_answer("anth-us")
    answer["outputs"]["p-apyr-us-relevance"] = report_answer("p-apyr-us")["outputs"]["p-apyr-us-relevance"]
    cyclotron.report_answers["anth-us"] = (200, answer)
    status_run(table, store, cyclotron)
    assert status_rows(table)["anth-us"]["report"]["classifier"]["id"] == "anth-us-relevance"
    cyclotron.report_answers["anth-us"] = (200, {**answer, "outputs": {"p-apyr-us-relevance": answer["outputs"]["p-apyr-us-relevance"]}})
    result = status_run(table, store, cyclotron, now=3000)
    assert result["reports"]["anth-us"] == {"status": "unavailable", "reason": "not a classifier report"}
    mislabelled = report_answer("anth-us")
    mislabelled["outputs"]["anth-us-relevance"]["classifier"]["id"] = "p-apyr-us-relevance"   # an entry under this output that is another classifier's
    cyclotron.report_answers["anth-us"] = (200, mislabelled)
    assert status_run(table, store, cyclotron, now=4000)["reports"]["anth-us"]["status"] == "unavailable"
    assert status_rows(table)["anth-us"]["report"]["classifier"]["id"] == "anth-us-relevance"


def test_a_report_too_large_for_the_row_is_cut_down_and_says_so(table):
    store, cyclotron = setup_router(table)
    big = {f"feature {n}": 0.5 for n in range(20000)}
    days = [{"day": f"2020-{n // 28 % 12 + 1:02d}-{n % 28 + 1:02d}-{n}", "votes": 1, "compared": 1, "agreed": 1} for n in range(9000)]
    section = report_answer("anth-us", model={"features": list(big), "weights": big, "reason": None})
    section["outputs"]["anth-us-relevance"]["agreementWithEditors"]["byDay"] = days
    cyclotron.report_answers["anth-us"] = (200, section)
    result = status_run(table, store, cyclotron)
    assert result["reports"]["anth-us"] == {"status": "written", "trimmed": ["model", "byDay"]}
    stored = status_rows(table)["anth-us"]["report"]
    assert stored["trimmed"] == ["model", "byDay"] and stored["model"]["weights"] is None and "too large" in stored["model"]["reason"]
    kept = stored["agreementWithEditors"]["byDay"]
    assert 0 < len(kept) < 9000 and kept[-1] == days[-1]   # the oldest days go first
    assert len(json.dumps(stored, default=str).encode()) <= mr.REPORT_ROW_LIMIT_BYTES < 400 * 1024
    small, cut = mr.fit_report(report_answer("anth-us")["outputs"]["anth-us-relevance"])
    assert cut == [] and "trimmed" not in small


def test_the_report_read_honours_the_time_budget_and_a_status_only_row_stays_as_it_was(table):
    store, cyclotron = setup_router(table)
    left = iter([1e9, 10] + [1e9] * 10)   # time runs out between the first publication's status and its report
    result = status_run(table, store, cyclotron, time_left=lambda: next(left))
    assert result["reports"]["anth-us"] == {"status": "skipped", "reason": "time budget"} and result["publications"]["anth-us"]["status"] == "written"
    assert "report" not in status_rows(table)["anth-us"] and "report" in status_rows(table)["p-apyr-us"]


def test_a_503_is_no_snapshot_yet_for_that_publication_and_never_a_lab_pause_or_a_stopped_sweep(table):
    store, cyclotron = setup_router(table)
    cyclotron.status_answers["anth-us"] = (503, {"detail": "no verified publication status snapshot yet"})
    cyclotron.report_answers["anth-us"] = (503, {"detail": "busy"})   # no report either: nothing at all is stored for it
    result = status_run(table, store, cyclotron)
    assert result["publications"]["anth-us"] == {"status": "no_snapshot"}
    assert sorted(status_rows(table)) == ["p-apyr-us", "threat-intelligence"]
    assert ("MONITOR#hn", mr.LAB_BACKOFF_SK) not in table.items
    swept = go(table, store, cyclotron, now=2100)   # the deciding sweep that follows is not paused
    assert swept["status"] != "stopped" and len(cyclotron.posts()) > 3


def test_a_status_refusal_or_a_reply_that_is_not_a_snapshot_is_recorded_for_that_publication_and_stops_nothing(table):
    store, cyclotron = setup_router(table)
    cyclotron.status_answers["anth-us"] = (500, {"detail": "boom"})
    cyclotron.status_answers["p-apyr-us"] = (200, {"pendingOutputs": ["x"]})
    cyclotron.status_answers["threat-intelligence"] = (200, status_snapshot("threat-intelligence"))   # a bare snapshot is not the lab's answer
    cyclotron.report_answers = {p: (503, {"detail": "busy"}) for p in PUBS}   # and no report: a row needs one of the two
    result = status_run(table, store, cyclotron)
    assert result["publications"]["anth-us"]["status"] == "unavailable"
    assert result["publications"]["p-apyr-us"] == {"status": "unavailable", "reason": "not a status snapshot"}
    assert result["publications"]["threat-intelligence"] == {"status": "unavailable", "reason": "not a status snapshot"}
    assert status_rows(table) == {}


def test_the_status_task_keeps_only_this_publications_output_from_the_answer(table):
    store, cyclotron = setup_router(table)
    answer = status_answer("anth-us")
    answer["classifiers"]["p-apyr-us-relevance"] = status_snapshot("p-apyr-us")
    cyclotron.status_answers["anth-us"] = (200, answer)
    status_run(table, store, cyclotron)
    assert status_rows(table)["anth-us"]["status"]["cyclotron"]["id"] == "anth-us-relevance"
    cyclotron.status_answers["anth-us"] = (200, {**answer, "classifiers": {"p-apyr-us-relevance": status_snapshot("p-apyr-us")}})
    assert status_run(table, store, cyclotron, now=3000)["publications"]["anth-us"] == {"status": "unavailable", "reason": "not a status snapshot"}


def test_a_newer_snapshot_replaces_the_row_and_the_old_one_is_kept_when_the_lab_has_no_snapshot(table):
    store, cyclotron = setup_router(table)
    status_run(table, store, cyclotron)
    cyclotron.status_answers["anth-us"] = (200, status_answer("anth-us", as_of="2026-11-02T12:00:00.000Z", refits=1, labels=12))
    cyclotron.status_answers["p-apyr-us"] = (503, {"detail": "no verified publication status snapshot yet"})
    status_run(table, store, cyclotron, now=3000)
    rows = status_rows(table)
    assert rows["anth-us"]["asOf"] == "2026-11-02T12:00:00.000Z" and rows["anth-us"]["status"]["cyclotron"]["refits"] == 1
    assert rows["p-apyr-us"]["asOf"] == "2026-11-02T10:00:00.000Z"   # still the last real snapshot, with its own asOf, never relabelled as fresh


def test_the_status_task_honours_a_pause_the_lab_already_asked_for_and_does_not_call_it(table):
    store, cyclotron = setup_router(table)
    table.put_item({"pk": "MONITOR#hn", "sk": mr.LAB_BACKOFF_SK, "until": 9999, "strikes": 1, "status": 503, "retryAfter": 60})
    result = status_run(table, store, cyclotron)
    assert result["status"] == "skipped" and result["reason"] == "lab_backoff" and cyclotron.calls == [] and status_rows(table) == {}


def test_the_status_task_has_its_own_lock_so_a_sweep_and_a_status_read_never_wait_for_each_other(table):
    store, cyclotron = setup_router(table)
    assert store.acquire_router_lock("hn", "sweep", now=2000)   # a routing sweep is running
    result = status_run(table, store, cyclotron)
    assert result["status"] == "complete" and len(status_rows(table)) == 3
    assert store.acquire_router_lock("hn", "status", now=2000, sk=mr.CYCLOTRON_STATUS_LOCK_SK)   # released after the run


def test_the_status_task_takes_no_decision_and_writes_no_receipt(table):
    store, cyclotron = setup_router(table)
    before = set(table.items)
    status_run(table, store, cyclotron)
    added = {k[1].split("#")[0] for k in set(table.items) - before}
    assert added == {"CYCLOTRONSTATUS"}


def test_the_stack_schedules_the_status_task_hourly_for_hn_and_distinctive_without_retries():
    resources = _template()["Resources"]
    inputs = {name: r["Properties"]["Target"]["Input"] for name, r in resources.items() if r["Type"] == "AWS::Scheduler::Schedule"}
    found = {json.loads(inputs[name])["monitorId"]: resources[name]["Properties"] for name in inputs
             if isinstance(inputs[name], str) and json.loads(inputs[name]).get("task") == "cyclotron-status"}
    assert sorted(found) == ["hn", "web-distinctive"]
    for properties in found.values():
        assert properties["ScheduleExpression"].endswith(" * * ? *)") and properties["Target"]["RetryPolicy"]["MaximumRetryAttempts"] == 0


# --- a held monitor settles the jobs it already posted ----------------------------------------------------

def hold_after_posting(table):
    """The 2026-12-02 switch: the stored config now says decisions hold, and still carries its cyclotron block."""
    table.items[("MONITOR#hn", "CONFIG#router")]["decisions"] = "hold"


def test_hold_validation_with_a_cyclotron_block_means_settle_only():
    parsed = validate_router_config(router_config(decisions="hold"))
    assert parsed["decisions"] == "hold" and parsed["holdDecisions"] is True and parsed["feedback"] is False
    assert parsed["cyclotron"] == validate_router_config(router_config())["cyclotron"]


def test_hold_validation_without_a_cyclotron_block_has_no_cyclotron_at_all():
    raw = router_config(decisions="hold")
    del raw["cyclotron"]
    parsed = validate_router_config(raw)
    assert parsed["cyclotron"] is None and parsed["holdDecisions"] is True and parsed["feedback"] is False


@pytest.mark.parametrize("bad", [{"endpoint": "https://example.org"}, {"roleArn": ""}, {"accountId": ""}, {"pollSeconds": 1}])
def test_hold_validation_checks_a_present_cyclotron_block_like_a_cyclotron_monitors(bad):
    with pytest.raises(ValueError):
        validate_router_config(router_config(decisions="hold", cyclotron={**router_config()["cyclotron"], **bad}))


def test_a_held_monitor_delivers_the_decisions_on_jobs_it_posted_before_the_hold(table3):
    store, cyclotron = posted_three(table3)
    hold_after_posting(table3)
    delivery = Delivery()
    result = run_with(table3, store, cyclotron, now=LATE + 200, deliver=delivery, task="collect")
    assert result["status"] == "complete" and result["counts"]["routed"] == 3
    assert set(routing_of(table3).values()) == {"routed"}
    assert sorted({call[1] for call in delivery.calls}) == ["101", "102", "103"] and len(delivery.calls) == 9
    assert combined_posts(cyclotron) == []


def test_a_held_monitor_posts_nothing_even_when_asked_to_route_or_overridden(table3):
    store, cyclotron = combined_setup(table3, decisions="hold")
    for kwargs in ({}, {"hold_override": True}, {"task": "collect"}):
        run_with(table3, store, cyclotron, **kwargs)
    assert cyclotron.calls == [] and cyclotron.combined_calls == []
    assert set(routing_of(table3).values()) == {"collected"}
    assert not [k for k in table3.items if k[1].startswith("JOB#")]


def test_a_held_route_pass_settles_what_was_posted_and_never_posts_the_rest(table3):
    store, cyclotron = posted_three(table3)
    hold_after_posting(table3)
    del table3.items[("MONITOR#hn", "ROUTE#103#000001")]["combinedJob"]   # one story was never posted
    result = run_with(table3, store, cyclotron, now=LATE + 200, hold_override=True)
    assert routing_of(table3) == {"DISC#101#000001": "routed", "DISC#102#000001": "routed", "DISC#103#000001": "collected"}
    assert combined_posts(cyclotron) == [] and cyclotron.calls == []   # no decide POST and no feedback POST
    assert result["stoppedBy"] in ("decisions_held", "awaiting")


def test_a_held_monitors_delivery_leaves_feedback_off(table3):
    store, cyclotron = posted_three(table3)
    hold_after_posting(table3)
    run_with(table3, store, cyclotron, now=LATE + 200, task="collect")
    delivered = [v for k, v in table3.items.items() if k[1].startswith("DELIV#")]
    assert len(delivered) == 9 and not any("gsi1pk" in row for row in delivered)
    assert [c for c in cyclotron.combined_calls if c[0] == "POST"] == [] and cyclotron.calls == []


def test_a_bell_for_a_held_monitors_job_delivers_it(table3):
    store, cyclotron = posted_three(table3)
    hold_after_posting(table3)
    delivery = Delivery()
    outcome = bell(table3, store, cyclotron, "cjob-1", deliver=delivery)
    assert outcome["collected"]["hn"] == "checked" and jobs_asked(cyclotron) == ["cjob-1"]
    assert routing_of(table3) == {"DISC#101#000001": "collected", "DISC#102#000001": "routed", "DISC#103#000001": "collected"}
    assert combined_posts(cyclotron) == []


def test_the_doorbell_rings_every_monitor_that_can_hold_a_router_config_including_held_ones(table):
    for monitor in ("web-shipped", "papers-arxiv-security", "web-distinctive"):
        table.put_item(router_config(decisions="hold") | {"pk": f"MONITOR#{monitor}"})
    outcome, calls = ring(table, decision_event())
    assert sorted(calls) == ["papers-arxiv-security", "web-distinctive", "web-shipped"]
    assert outcome["status"] == "delivered"


def test_the_roster_is_the_monitors_records_in_the_table_and_the_doorbell_rings_only_those(table):
    table.put_item(router_config())
    table.put_item(router_config() | {"pk": "MONITOR#ttab"})
    table.put_item(router_config() | {"pk": "MONITOR#not-on-the-roster"})
    enrol(table, "hn", "ttab")
    assert mr.monitor_roster(mr.RouterStore(table)) == ("hn", "ttab")
    calls = []
    mr.handle_decision_ready(mr.RouterStore(table), decision_event(), lambda m, job=None: calls.append(m) or {"status": "checked"})
    assert calls == ["hn", "ttab"]


def test_the_due_job_collect_looks_only_at_the_rostered_monitors(table):
    table.put_item(router_config() | {"mode": "live"})
    store = mr.RouterStore(table)
    store.has_due_job = lambda monitor_id, now: True
    assert mr.monitors_with_due_jobs(store, 0) == []
    enrol(table, "hn")
    assert mr.monitors_with_due_jobs(store, 0) == ["hn"]


def test_no_router_config_file_is_read_or_shipped():
    root = Path(__file__).resolve().parents[3]
    sys.path.insert(0, str(root / "infra" / "monitoring"))
    import build
    assert not hasattr(build, "ROUTER_CONFIG") and "monitoring_router_config" not in build.ROUTER_ROOTS
    assert not (root / "infra" / "monitoring" / "router-config").exists() and not (root / "src" / "papyrus_content" / "monitoring_router_config.py").exists()
    template = (root / "infra" / "monitoring" / "papyrus-monitoring.yaml").read_text()
    assert "RouterConfigApplier" not in template and "BookmarkMonitorConfig" not in template and "PAPYRUS_BOOKMARK_MONITORS" not in template
    assert not re.search(r"web-(anth-us|shipped|distinctive)", Path(mr.__file__).read_text())   # the code names no site's monitor: the roster rows do


def test_web_distinctive_with_no_cyclotron_is_unchanged_by_the_settle_path(table3):
    raw = router_config(decisions="hold") | {"pk": "MONITOR#web-distinctive"}
    del raw["cyclotron"]
    table3.put_item(raw)
    built, statuses = [], {}
    for task in ("collect", None, "doorbell"):
        statuses[task] = run_router(RouterStore(table3), "web-distinctive", now=2000, task=task, job_id="x", appsync=lambda e: object(),
                                    deliver=Delivery(), context_receipt=lambda c, p: {},
                                    cyclotron_factory=lambda c: built.append(c))["status"]
    assert built == []   # no client was ever built: there is no Cyclotron
    assert statuses["collect"] == "complete" and statuses["doorbell"] == "ignored", statuses
    assert not [k for k in table3.items if k[1].startswith("JOB#")]   # and it posted nothing
    outcome, calls = ring(table3, decision_event())
    assert "web-distinctive" not in calls


def test_the_pointer_backfill_covers_a_held_monitors_jobs(table3):
    store, cyclotron = posted_three(table3)
    for key in [k for k in table3.items if k[1].startswith("JOB#")]:
        del table3.items[key]
    hold_after_posting(table3)
    assert bell(table3, store, cyclotron, "cjob-0")["collected"]["hn"] == "unknown_job"
    first = run_with(table3, store, cyclotron, task="backfill-job-pointers")
    assert first["status"] == "complete" and first["written"] == 3
    assert bell(table3, store, cyclotron, "cjob-0")["collected"]["hn"] == "checked"


def test_the_safety_net_schedule_starts_one_collect_per_live_cyclotron_monitor_with_a_job_due(monkeypatch, table):
    started = []
    for monitor in ("web-shipped", "papers-arxiv-security", "web-anth-us"):
        table.put_item(router_config(decisions="hold" if monitor == "web-shipped" else "cyclotron") | {"pk": f"MONITOR#{monitor}"})
    blockless = router_config(decisions="hold") | {"pk": "MONITOR#web-distinctive"}
    del blockless["cyclotron"]
    table.put_item(blockless)
    enrol(table)
    for monitor in ("web-shipped", "papers-arxiv-security", "web-distinctive"):   # one overdue job each; web-anth-us has nothing due
        table.put_item(mr.job_pointer(monitor, f"job-{monitor}", {"sourceId": "1", "revision": 1}, 0, next_poll_at=1000))
    table.put_item(mr.job_pointer("web-anth-us", "job-later", {"sourceId": "2", "revision": 1}, 0, next_poll_at=4_000_000_000))
    monkeypatch.setattr(mr, "invoke_self", lambda context, payload: started.append(payload))
    real_store = mr.RouterStore(table)
    monkeypatch.setattr(mr, "RouterStore", lambda t: real_store)
    monkeypatch.setitem(sys.modules, "boto3", type("B", (), {"resource": staticmethod(lambda n: type("R", (), {"Table": staticmethod(lambda t: None)})()),
                                                              "client": staticmethod(lambda n: None)}))
    monkeypatch.setenv("TABLE_NAME", "t")
    monkeypatch.setattr(mr.agent_wakes, "wake_sender", lambda: None)
    out = mr.handler({"task": "collect", "allMonitors": True}, None)
    # held or not, a live Cyclotron monitor with a job due is collected; web-anth-us (nothing due) and web-distinctive (no block) are not invoked
    assert started == [{"task": "collect", "monitorId": "papers-arxiv-security"}, {"task": "collect", "monitorId": "web-shipped"}]
    assert out["status"] == "fanned-out"
    template = (Path(__file__).resolve().parents[3] / "infra" / "monitoring" / "papyrus-monitoring.yaml").read_text()
    schedule = template.split("  HeldRouterCollectSchedule:")[1].split("\n\n")[0]
    assert "State: !Ref DecisionCollectionState" in schedule and '"allMonitors":true' in schedule


def test_only_a_409_asking_for_the_same_request_id_is_repeated():
    asks = CyclotronClient.asks_same_request
    assert asks(409, {"detail": "catalog changed; retry the same request id"})
    assert not asks(409, {"detail": "publication binding changed"})
    assert not asks(503, {"detail": "outcome uncertain; retry the same request id"})   # a 503 pauses the monitor instead
    assert not asks(409, {"code": "request_conflict"})


def test_a_combined_request_carries_each_sites_context_and_validates(table):
    config = validate_router_config(router_config())
    disc = table.items[("MONITOR#hn", "DISC#101#000001")]
    built = mr.build_combined_request(config, config["publications"], disc, contexts={"context_anth-us": "nearest cluster: A"})
    assert built["body"]["payload"]["item"]["values"]["context_anth-us"] == "nearest cluster: A"
    mr.validate_combined_request(built["body"])
    assert built["body"]["requestId"] != mr.build_combined_request(config, config["publications"], disc)["body"]["requestId"]


def test_the_router_config_lists_the_publications_that_read_cluster_context():
    raw = router_config()
    raw["cyclotron"]["contextPublications"] = ["anth-us"]
    assert validate_router_config(raw)["cyclotron"]["contextPublications"] == ["anth-us"]
    raw["cyclotron"]["contextPublications"] = ["Bad Name"]
    with pytest.raises(ValueError, match="contextPublications"):
        validate_router_config(raw)


# --- priming each site's classifier with a rubric written from its editorial texts -----------------------------------------------

RUBRIC_WRITTEN_BY_TEST = "Synthetic rubric for tests."


LAB_FILLED_ANSWER = {"revision": 4, "status": "saved", "outcome": "filled", "liveDecisionsChanged": False}


def priming_run(table, store, cyclotron, *, rubrics=None, switched_on=True, now=6000, monitor_id="hn"):
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    return mr.run_rubric_priming(store, config, client, monitor_id=monitor_id, now=now,
                                 write_rubric=lambda publication: (rubrics or {}).get(publication["publicationId"], RUBRIC_WRITTEN_BY_TEST),
                                 switched_on=lambda: switched_on)


def lab_accepts_rubrics(cyclotron):
    for publication_id in PUBS:
        cyclotron.prime_rubric_answers[publication_id] = (200, LAB_FILLED_ANSWER)


def test_nothing_is_sent_while_the_switch_is_off(table):
    store, cyclotron = setup_router(table)
    assert priming_run(table, store, cyclotron, switched_on=False) == {"status": "disabled"}
    assert cyclotron.prime_rubric_bodies == []


def test_a_sites_own_routing_entry_switch_primes_only_that_site(table):
    store, cyclotron = setup_router(table)
    lab_accepts_rubrics(cyclotron)
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    assert all("primeCyclotronRubric" not in publication for publication in config["publications"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    options = dict(monitor_id="hn", now=1, write_rubric=lambda p: RUBRIC_WRITTEN_BY_TEST, switched_on=lambda: False)
    assert mr.run_rubric_priming(store, config, client, **options) == {"status": "disabled"}
    config["publications"][0]["primeCyclotronRubric"] = True
    result = mr.run_rubric_priming(store, config, client, **options)
    states = {pub: outcome["state"] for pub, outcome in result["publications"].items()}
    assert states[config["publications"][0]["publicationId"]] == "sent" and list(states.values()).count("disabled") == len(PUBS) - 1


def test_the_routing_entry_switch_survives_validation_and_the_old_policy_switch_is_gone():
    entry = {"publicationId": "example-site", "site": "example.test", "appsyncEndpoint": "https://abc.appsync-api.us-east-1.amazonaws.com/graphql"}
    assert validate_router_publications({"publications": [{**entry, "primeCyclotronRubric": True}]})[0]["primeCyclotronRubric"] is True
    assert validate_router_publications({"publications": [{**entry, "primeCyclotronRubric": False}]})[0]["primeCyclotronRubric"] is False
    assert "primeCyclotronRubric" not in validate_router_publications({"publications": [entry]})[0]
    assert "sendPolicyToCyclotron" not in validate_router_publications({"publications": [{**entry, "sendPolicyToCyclotron": True}]})[0]
    with pytest.raises(ValueError, match="primeCyclotronRubric must be true or false"):
        validate_router_publications({"publications": [{**entry, "primeCyclotronRubric": "yes"}]})


def test_a_lab_without_the_operation_is_not_available_yet_and_leaves_no_record_or_failure(table):
    store, cyclotron = setup_router(table)
    result = priming_run(table, store, cyclotron)
    assert {outcome["state"] for outcome in result["publications"].values()} == {"not_available"}
    assert not [key for key in table.items if key[1].startswith("RUBRIC#")]


def test_a_rubric_is_primed_once_with_exactly_the_contract_payload_and_sent_again_only_when_it_changes(table):
    store, cyclotron = setup_router(table)
    lab_accepts_rubrics(cyclotron)
    first = priming_run(table, store, cyclotron)
    assert {outcome["state"] for outcome in first["publications"].values()} == {"sent"}
    for pub, body in cyclotron.prime_rubric_bodies:
        assert body["payload"] == {"output": f"{pub}-relevance", "rubric": RUBRIC_WRITTEN_BY_TEST} and body["operation"] == "primeRubric"
    again = priming_run(table, store, cyclotron, now=7000)
    assert {outcome["state"] for outcome in again["publications"].values()} == {"unchanged"} and len(cyclotron.prime_rubric_bodies) == len(PUBS)
    changed = priming_run(table, store, cyclotron, rubrics={pub: "A changed synthetic rubric." for pub in PUBS}, now=8000)
    assert {outcome["state"] for outcome in changed["publications"].values()} == {"sent"} and len(cyclotron.prime_rubric_bodies) == 2 * len(PUBS)


def test_the_stored_row_keeps_the_revision_outcome_and_live_decisions_flag_for_the_report_to_cyclotron(table):
    store, cyclotron = setup_router(table)
    lab_accepts_rubrics(cyclotron)
    priming_run(table, store, cyclotron)
    row = table.items[("MONITOR#hn", "RUBRIC#anth-us")]
    assert (row["revision"], row["labStatus"], row["labOutcome"], row["liveDecisionsChanged"]) == (4, "saved", "filled", False)


def test_a_hint_answer_is_shown_as_learned_and_a_failure_is_not_made_of_it(table):
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (200, {"revision": 9, "status": "saved", "outcome": "hint", "liveDecisionsChanged": False})
    outcome = priming_run(table, store, cyclotron)["publications"]["anth-us"]
    assert outcome["state"] == "rubric_learned" and outcome["revision"] == 9 and outcome["labOutcome"] == "hint"


def test_a_retry_after_a_503_sends_the_same_request_id(table):
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (503, {"detail": "busy"})
    priming_run(table, store, cyclotron)
    cyclotron.prime_rubric_answers["anth-us"] = (200, LAB_FILLED_ANSWER)
    priming_run(table, store, cyclotron, now=7000)
    anth_us_ids = [body["requestId"] for pub, body in cyclotron.prime_rubric_bodies if pub == "anth-us"]
    assert len(anth_us_ids) >= 2 and len(set(anth_us_ids)) == 1


def test_every_error_the_lab_documents_is_shown_as_a_failure_that_is_retried(table):
    store, cyclotron = setup_router(table)
    for status, detail in ((400, "bad payload"), (403, "output outside the binding"), (409, "no such classifier")):
        cyclotron.prime_rubric_answers["anth-us"] = (status, {"detail": detail})
        outcome = priming_run(table, store, cyclotron, now=7000 + status)["publications"]["anth-us"]
        assert outcome["state"] == "failed" and str(status) in outcome["reason"] and detail in outcome["reason"]
    assert "primedFingerprint" not in table.items[("MONITOR#hn", "RUBRIC#anth-us")]


def test_a_rubric_over_the_limit_is_never_sent(table):
    store, cyclotron = setup_router(table)
    lab_accepts_rubrics(cyclotron)
    outcome = priming_run(table, store, cyclotron, rubrics={"anth-us": "x" * 200_001})["publications"]["anth-us"]
    assert outcome["state"] == "failed" and "200000" in outcome["reason"] and all(pub != "anth-us" for pub, _ in cyclotron.prime_rubric_bodies)


def test_a_failed_send_is_shown_kept_for_retry_and_never_marks_the_rubric_as_primed(table):
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (503, {"detail": "busy"})
    first = priming_run(table, store, cyclotron)
    assert first["publications"]["anth-us"]["state"] == "failed" and "503" in first["publications"]["anth-us"]["reason"]
    row = table.items[("MONITOR#hn", "RUBRIC#anth-us")]
    assert "primedFingerprint" not in row and row["lastFailureAt"]
    cyclotron.prime_rubric_answers["anth-us"] = (200, LAB_FILLED_ANSWER)
    assert priming_run(table, store, cyclotron, now=7000)["publications"]["anth-us"]["state"] == "sent"


def test_any_other_400_is_a_failure_and_not_a_missing_operation(table):
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (400, {"detail": "rubric is not valid"})
    outcome = priming_run(table, store, cyclotron)["publications"]["anth-us"]
    assert outcome["state"] == "failed" and "rubric is not valid" in outcome["reason"]


def test_an_empty_rubric_is_never_sent(table):
    store, cyclotron = setup_router(table)
    lab_accepts_rubrics(cyclotron)
    assert priming_run(table, store, cyclotron, rubrics={"anth-us": ""})["publications"]["anth-us"]["state"] == "no_rubric"
    assert all(pub != "anth-us" for pub, _ in cyclotron.prime_rubric_bodies)


def test_a_rubric_send_names_pending_criteria_apart_from_a_failure_and_retries_next_run(table):
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (409, {"detail": "publication criteria are pending"})
    first = priming_run(table, store, cyclotron)
    assert first["publications"]["anth-us"] == {"state": "criteria_pending"} and ("MONITOR#hn", "RUBRIC#anth-us") not in table.items
    cyclotron.prime_rubric_answers["anth-us"] = (409, {"detail": "something else"})
    other = priming_run(table, store, cyclotron, now=6500)
    assert other["publications"]["anth-us"]["state"] == "failed" and "409" in other["publications"]["anth-us"]["reason"]
    cyclotron.prime_rubric_answers["anth-us"] = (200, LAB_FILLED_ANSWER)
    assert priming_run(table, store, cyclotron, now=7000)["publications"]["anth-us"]["state"] == "sent"


# --- sending fuller captured text of delivered References ---------------------------------------------------------------------


def delivered(store, publication_id, reference_id, item_id):
    store.put_any("hn", {"pk": "MONITOR#hn", "sk": f"DELIV#{publication_id}#{reference_id}", "publicationId": publication_id,
                         "referenceId": reference_id, "itemId": item_id, "output": f"{publication_id}-relevance"})


def text_run(table, store, cyclotron, *, texts, switched_on=True, dry_run=False, limit=200, now=6000, publication_id=None, only_item_ids=frozenset(), only_reference_ids=frozenset()):
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    return mr.run_item_text_send(store, config, client, monitor_id="hn", now=now, dry_run=dry_run, limit=limit, publication_id=publication_id,
                                 read_item_text=lambda publication, reference_id: texts.get(reference_id, ""), switched_on=lambda: switched_on,
                                 only_item_ids=only_item_ids, only_reference_ids=only_reference_ids)


def test_no_text_is_sent_while_both_switches_are_off(table):
    store, cyclotron = setup_router(table)
    delivered(store, "anth-us", "ref-1", "hn-1")
    result = text_run(table, store, cyclotron, texts={"ref-1": "Full text."}, switched_on=False)
    assert {outcome["state"] for outcome in result["publications"].values()} == {"disabled"} and cyclotron.set_item_text_bodies == []


def test_a_site_switch_sends_that_sites_delivered_text_once_and_not_again_until_it_changes(table):
    store, cyclotron = setup_router(table)
    cyclotron.set_item_text_answers["anth-us"] = (200, {"status": "saved", "itemRevision": 2})
    delivered(store, "anth-us", "ref-1", "hn-1")
    first = text_run(table, store, cyclotron, texts={"ref-1": "Full text."}, publication_id="anth-us")
    assert first["counts"]["sent"] == 1 and cyclotron.set_item_text_bodies[0][1]["payload"] == {"itemId": "hn-1", "text": "Full text."}
    assert text_run(table, store, cyclotron, texts={"ref-1": "Full text."}, publication_id="anth-us")["counts"]["unchanged"] == 1
    assert len(cyclotron.set_item_text_bodies) == 1
    assert text_run(table, store, cyclotron, texts={"ref-1": "Full text, longer."}, publication_id="anth-us")["counts"]["sent"] == 1


def test_a_dry_run_counts_what_it_would_send_and_the_limit_bounds_a_run(table):
    store, cyclotron = setup_router(table)
    cyclotron.set_item_text_answers["anth-us"] = (200, {"status": "saved", "itemRevision": 2})
    for number in range(3):
        delivered(store, "anth-us", f"ref-{number}", f"hn-{number}")
    texts = {f"ref-{number}": "Full text." for number in range(3)}
    dry = text_run(table, store, cyclotron, texts=texts, dry_run=True, publication_id="anth-us")
    assert dry["counts"]["would_send"] == 3 and cyclotron.set_item_text_bodies == [] and not [k for k in table.items if k[1].startswith("ITEMTEXT#")]
    limited = text_run(table, store, cyclotron, texts=texts, limit=2, publication_id="anth-us")
    assert limited["counts"]["sent"] == 2 and len(cyclotron.set_item_text_bodies) == 2


def test_a_lab_without_the_operation_stops_the_publication_quietly_and_stores_nothing(table):
    store, cyclotron = setup_router(table)
    delivered(store, "anth-us", "ref-1", "hn-1")
    delivered(store, "anth-us", "ref-2", "hn-2")
    result = text_run(table, store, cyclotron, texts={"ref-1": "A.", "ref-2": "B."}, publication_id="anth-us")
    assert result["publications"]["anth-us"] == {"state": "not_available"} and len(cyclotron.set_item_text_bodies) == 1
    assert not [k for k in table.items if k[1].startswith("ITEMTEXT#")]


def test_an_item_the_lab_never_received_is_counted_and_not_retried_as_a_failure(table):
    store, cyclotron = setup_router(table)
    cyclotron.set_item_text_answers["anth-us"] = (409, {"detail": "source was never submitted to this run"})
    delivered(store, "anth-us", "ref-1", "hn-1")
    assert text_run(table, store, cyclotron, texts={"ref-1": "A."}, publication_id="anth-us")["counts"]["item_not_received"] == 1


def test_a_409_is_an_item_the_lab_never_received_only_when_the_lab_says_so(table):
    store, cyclotron = setup_router(table)
    delivered(store, "anth-us", "ref-0", "hn-0")
    delivered(store, "anth-us", "ref-1", "hn-1")
    cyclotron.set_item_text_answers["anth-us"] = (409, {"detail": "source was never submitted to this run"})
    first = text_run(table, store, cyclotron, texts={"ref-0": "A."}, publication_id="anth-us", only_item_ids=frozenset({"hn-0"}))
    assert first["counts"] == {"looked_at": 1, "item_not_received": 1}
    cyclotron.set_item_text_answers["anth-us"] = (409, {"detail": "storage limit reached for this run"})
    other = text_run(table, store, cyclotron, texts={"ref-1": "B."}, publication_id="anth-us", only_item_ids=frozenset({"hn-1"}))
    assert other["counts"] == {"looked_at": 1, "refused": 1}
    row = table.items[("MONITOR#hn", "ITEMTEXT#hn-1")]
    assert "fingerprint" not in row and "storage limit" in row["lastFailure"]
    assert ("MONITOR#hn", "ITEMTEXT#hn-0") not in table.items


def test_pending_criteria_or_different_text_fields_stop_the_publication_and_are_never_recorded_as_sent(table):
    store, cyclotron = setup_router(table)
    for number in range(3):
        delivered(store, "anth-us", f"ref-{number}", f"hn-{number}")
    texts = {f"ref-{number}": "Full text." for number in range(3)}
    for detail, state in (("publication criteria are pending", "criteria_pending"), ("this run's outputs read different text fields", "text_fields_differ")):
        cyclotron.set_item_text_bodies.clear()
        cyclotron.set_item_text_answers["anth-us"] = (409, {"detail": detail})
        result = text_run(table, store, cyclotron, texts=texts, publication_id="anth-us")
        assert result["publications"]["anth-us"] == {"state": state} and result["counts"] == {"looked_at": 1, state: 1}
        assert len(cyclotron.set_item_text_bodies) == 1 and not [k for k in table.items if k[1].startswith("ITEMTEXT#")]
        assert ("MONITOR#hn", "ITEMTEXTCURSOR#anth-us") not in table.items or not table.items[("MONITOR#hn", "ITEMTEXTCURSOR#anth-us")].get("after")
    cyclotron.set_item_text_answers["anth-us"] = (200, {"status": "saved", "itemRevision": 2})
    assert text_run(table, store, cyclotron, texts=texts, publication_id="anth-us", now=7000)["counts"]["sent"] == 3


def test_a_reference_with_no_text_is_not_sent_and_the_routing_switch_must_be_true_or_false():
    entry = {"publicationId": "example-site", "site": "example.test", "appsyncEndpoint": "https://abc.appsync-api.us-east-1.amazonaws.com/graphql"}
    assert validate_router_publications({"publications": [{**entry, "sendTextToCyclotron": True}]})[0]["sendTextToCyclotron"] is True
    with pytest.raises(ValueError, match="sendTextToCyclotron must be true or false"):
        validate_router_publications({"publications": [{**entry, "sendTextToCyclotron": "yes"}]})


def test_the_pass_keeps_its_place_so_failing_items_never_hide_the_rest_and_it_wraps_at_the_end(table):
    store, cyclotron = setup_router(table)
    cyclotron.set_item_text_answers["anth-us"] = (409, {"detail": "source was never submitted to this run"})
    for number in range(5):
        delivered(store, "anth-us", f"ref-{number}", f"hn-{number}")
    texts = {f"ref-{number}": "Full text." for number in range(5)}
    first = text_run(table, store, cyclotron, texts=texts, limit=2, publication_id="anth-us")
    second = text_run(table, store, cyclotron, texts=texts, limit=2, publication_id="anth-us", now=7000)
    third = text_run(table, store, cyclotron, texts=texts, limit=2, publication_id="anth-us", now=8000)
    assert [call[1]["payload"]["itemId"] for call in cyclotron.set_item_text_bodies] == ["hn-0", "hn-1", "hn-2", "hn-3", "hn-4"]
    assert (first["counts"]["looked_at"], second["counts"]["looked_at"], third["counts"]["looked_at"]) == (2, 2, 1)
    fourth = text_run(table, store, cyclotron, texts=texts, limit=2, publication_id="anth-us", now=9000)
    assert [call[1]["payload"]["itemId"] for call in cyclotron.set_item_text_bodies[-2:]] == ["hn-0", "hn-1"] and fourth["counts"]["item_not_received"] == 2


def test_a_dry_run_does_not_move_the_place(table):
    store, cyclotron = setup_router(table)
    for number in range(3):
        delivered(store, "anth-us", f"ref-{number}", f"hn-{number}")
    text_run(table, store, cyclotron, texts={f"ref-{number}": "T." for number in range(3)}, limit=2, dry_run=True, publication_id="anth-us")
    assert not [key for key in table.items if key[1].startswith("ITEMTEXTCURSOR#")]


def test_a_run_that_names_items_sends_only_those_and_leaves_the_hourly_cursor_alone(table):
    store, cyclotron = setup_router(table)
    cyclotron.set_item_text_answers["anth-us"] = (200, {"status": "saved", "itemRevision": 2})
    for number in range(4):
        delivered(store, "anth-us", f"ref-{number}", f"hn-{number}")
    texts = {f"ref-{number}": "Full text." for number in range(4)}
    dry = text_run(table, store, cyclotron, texts=texts, dry_run=True, publication_id="anth-us", only_item_ids=frozenset({"hn-1"}), only_reference_ids=frozenset({"ref-3"}))
    assert dry["counts"]["would_send"] == 2 and cyclotron.set_item_text_bodies == []
    named = text_run(table, store, cyclotron, texts=texts, publication_id="anth-us", only_item_ids=frozenset({"hn-1"}), only_reference_ids=frozenset({"ref-3"}))
    assert named["counts"]["sent"] == 2 and sorted(body["payload"]["itemId"] for _, body in cyclotron.set_item_text_bodies) == ["hn-1", "hn-3"]
    assert not [key for key in table.items if key[1].startswith("ITEMTEXTCURSOR#")]

# --- the feedback pass in an invocation of its own ---------------------------------------------------------------------------


def two_votes():
    return {"reference-anth-us-101": ref("accepted", "user:sub-1"), "reference-p-apyr-us-101": ref("rejected", "user:sub-2")}


def scheduled_run(table, store, cyclotron, references, *, start_feedback, time_left=lambda: 600, now=5000):
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    return run_router(store, "hn", now=now, cyclotron=client, appsync=lambda e: FakeAppSync(references), deliver=Delivery(),
                      start_feedback=start_feedback, time_left=time_left)


def feedback_posts(cyclotron):
    return [call for call in cyclotron.posts() if call[2]["operation"] == "feedback"]


def test_a_scheduled_run_starts_feedback_once_in_its_own_invocation_and_does_not_send_votes_itself(table):
    store, cyclotron = delivered_table(table)
    started = []
    result = scheduled_run(table, store, cyclotron, two_votes(), start_feedback=lambda: started.append(1))
    assert started == [1] and result["feedback"] == {"status": "dispatched"} and feedback_posts(cyclotron) == []


def test_a_route_pass_that_uses_all_its_time_still_leads_to_a_complete_feedback_pass(table):
    store, cyclotron = delivered_table(table)
    started = []
    scheduled_run(table, store, cyclotron, two_votes(), start_feedback=lambda: started.append(1), time_left=lambda: 0)
    assert started == [1] and feedback_posts(cyclotron) == []
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    own_invocation = run_router(store, "hn", now=5100, task="feedback", cyclotron=client, appsync=lambda e: FakeAppSync(two_votes()), deliver=Delivery(), time_left=lambda: 600)
    assert own_invocation["feedback"]["sent"] == 2 and own_invocation["feedback"]["stoppedBy"] is None


def test_feedback_is_started_even_when_the_route_pass_fails(table, monkeypatch):
    store, cyclotron = delivered_table(table)
    started = []
    monkeypatch.setattr(mr.Router, "sweep", lambda self: (_ for _ in ()).throw(RuntimeError("route pass failed")))
    with pytest.raises(RuntimeError):
        scheduled_run(table, store, cyclotron, two_votes(), start_feedback=lambda: started.append(1))
    assert started == [1]


def test_when_the_start_fails_the_run_does_the_feedback_pass_itself_once(table):
    store, cyclotron = delivered_table(table)

    def refuse():
        raise OSError("cannot invoke")

    result = scheduled_run(table, store, cyclotron, two_votes(), start_feedback=refuse)
    assert result["feedback"]["sent"] == 2 and len(feedback_posts(cyclotron)) == 2


def test_a_run_by_hand_without_a_starter_does_the_feedback_pass_itself_as_before(table):
    store, cyclotron = delivered_table(table)
    result = scheduled_run(table, store, cyclotron, two_votes(), start_feedback=None)
    assert result["feedback"]["sent"] == 2


def test_two_feedback_passes_of_one_monitor_never_overlap(table):
    store, cyclotron = delivered_table(table)
    assert store.acquire_router_lock("hn", "another-pass", 5000, sk=mr.FEEDBACK_LOCK_SK)
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    second = run_router(store, "hn", now=5001, task="feedback", cyclotron=client, appsync=lambda e: FakeAppSync(two_votes()), deliver=Delivery())
    assert second["status"] == "locked" and feedback_posts(cyclotron) == []
    inline = scheduled_run(table, store, cyclotron, two_votes(), start_feedback=None, now=5002)
    assert inline["feedback"] == {"status": "locked"} and feedback_posts(cyclotron) == []


def test_the_feedback_pass_does_not_hold_the_route_lock(table):
    store, cyclotron = delivered_table(table)
    assert store.acquire_router_lock("hn", "feedback-pass", 5000, sk=mr.FEEDBACK_LOCK_SK)
    result = scheduled_run(table, store, cyclotron, two_votes(), start_feedback=lambda: None, now=5001)
    assert result["status"] != "locked"


def run_feedback_task(table, store, cyclotron, references):
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    return run_router(store, "hn", now=5100, task="feedback", cyclotron=client, appsync=lambda e: FakeAppSync(references), deliver=Delivery(), time_left=lambda: 600)["feedback"]


def test_a_vote_on_a_reference_nobody_delivered_is_counted_by_reason_and_not_hidden(table):
    store, cyclotron = delivered_table(table)
    references = {**two_votes(), "reference-anth-us-777": ref("accepted", "user:sub-3")}
    feedback = run_feedback_task(table, store, cyclotron, references)
    assert feedback["sent"] == 2 and feedback["skippedByReason"]["no_delivery_row"] >= 1 and set(feedback["skippedByReason"]) == {"no_delivery_row"}


def test_a_vote_whose_delivery_has_no_item_revision_is_counted_and_the_pass_is_partial_not_complete(table):
    store, cyclotron = delivered_table(table)
    key = next(key for key in table.items if key[1] == "DELIV#anth-us#reference-anth-us-101")
    table.items[key] = {**table.items[key], "source": {"revision": None}}
    feedback = run_feedback_task(table, store, cyclotron, two_votes())
    assert feedback["skippedByReason"]["no_item_revision"] == 1
    assert feedback["sent"] == 1 and feedback["status"] == "partial"


def test_a_publication_whose_votes_cannot_be_read_makes_the_pass_partial_and_the_others_still_send(table):
    store, cyclotron = delivered_table(table)

    class UnreadableForOneSite(FakeAppSync):
        reads = 0

        def list_by_index(self, index, key, *args, **kwargs):
            UnreadableForOneSite.reads += 1
            if UnreadableForOneSite.reads == 1:
                raise OSError("read failed")
            return super().list_by_index(index, key, *args, **kwargs)

    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    feedback = run_router(store, "hn", now=5100, task="feedback", cyclotron=client, appsync=lambda e: UnreadableForOneSite(two_votes()), deliver=Delivery(), time_left=lambda: 600)["feedback"]
    assert feedback["status"] == "partial" and feedback["failed"] == 1 and feedback["skippedByReason"]["votes_unreadable"] == 1

def test_the_feedback_pass_reads_only_the_vote_columns_of_the_corpus_not_whole_references(table):
    store, cyclotron = delivered_table(table)
    asked = []

    class RecordingAppSync(FakeAppSync):
        def list_by_index(self, index, key, fields=None):
            asked.append(fields)
            return super().list_by_index(index, key)

    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    run_router(store, "hn", now=5000, task="feedback", cyclotron=client, appsync=lambda e: RecordingAppSync(refs), deliver=Delivery())
    assert asked and all(fields == mr.FEEDBACK_VOTE_FIELDS for fields in asked)
    assert "discoveryDetails" not in mr.FEEDBACK_VOTE_FIELDS and "curationDelegation" in mr.FEEDBACK_VOTE_FIELDS


def test_a_paused_site_is_not_tried_again_and_its_waiting_deliveries_carry_on_when_it_resumes(table):
    store, cyclotron = setup_router(table)
    failing = Delivery()
    failing.fail = {"threat-intelligence"}
    go(table, store, cyclotron, now=2000, deliver=failing)
    tried_before_pause = [call for call in failing.calls if call[0] == "threat-intelligence"]
    assert tried_before_pause
    routed_before = {key: value.get("routing") for key, value in table.items.items() if key[1].startswith("DISC#")}

    def set_paused(value):
        stored = table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"]
        stored["publications"][2]["paused"] = value
        table.put_item(stored)

    set_paused(True)
    failing.calls.clear()
    for later in (3000, 4000, 5000):
        go(table, store, cyclotron, now=later, deliver=failing)
        go(table, store, cyclotron, now=later + 1, deliver=failing, task="collect")
    assert [call for call in failing.calls if call[0] == "threat-intelligence"] == []
    assert not [key for key in table.items if key[1].startswith("DELIV#threat-intelligence#")]
    assert {key: value.get("routing") for key, value in table.items.items() if key[1].startswith("DISC#")} == routed_before

    set_paused(False)
    failing.fail = set()
    go(table, store, cyclotron, now=6000, deliver=failing)
    go(table, store, cyclotron, now=6100, deliver=failing, task="collect")
    assert [key for key in table.items if key[1].startswith("DELIV#threat-intelligence#")]


def prepare(table, store, cyclotron, *, send, publication_id="anth-us", rubric=RUBRIC_WRITTEN_BY_TEST, now=6000):
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    return mr.prepare_rubric_for_publication(store, config, client, monitor_id="hn", publication_id=publication_id, send=send, now=now, write_rubric=lambda publication: rubric)


def test_a_preview_shows_the_exact_text_its_length_and_fingerprint_and_calls_cyclotron_never(table):
    from papyrus_content.cyclotron_rubric import text_fingerprint
    store, cyclotron = setup_router(table)
    calls_before = len(cyclotron.calls) if hasattr(cyclotron, "calls") else 0
    answer = prepare(table, store, cyclotron, send=False)
    assert answer == {"rubric": RUBRIC_WRITTEN_BY_TEST, "characters": len(RUBRIC_WRITTEN_BY_TEST), "fingerprint": text_fingerprint(RUBRIC_WRITTEN_BY_TEST),
                      "wouldSend": True, "state": "ready"}
    assert cyclotron.prime_rubric_bodies == [] and (not hasattr(cyclotron, "calls") or len(cyclotron.calls) == calls_before)


def test_a_send_sends_one_publication_the_exact_previewed_text_once_and_ignores_the_hourly_switch(table):
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (200, LAB_FILLED_ANSWER)
    previewed = prepare(table, store, cyclotron, send=False)
    sent = prepare(table, store, cyclotron, send=True)
    assert [pub for pub, _ in cyclotron.prime_rubric_bodies] == ["anth-us"]
    assert cyclotron.prime_rubric_bodies[0][1]["payload"] == {"output": "anth-us-relevance", "rubric": previewed["rubric"]}
    assert sent["state"] == "sent" and sent["revision"] == 4 and sent["outcome"] == "filled"
    again = prepare(table, store, cyclotron, send=False, now=7000)
    assert again["state"] == "unchanged" and again["wouldSend"] is False


def test_a_publication_the_monitor_does_not_route_to_is_refused_without_a_call(table):
    store, cyclotron = setup_router(table)
    assert "error" in prepare(table, store, cyclotron, send=True, publication_id="another-site") and cyclotron.prime_rubric_bodies == []


def test_the_narrow_handler_answers_for_the_one_publication_and_nothing_else(table, monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("TABLE_NAME", "unused")
    store, cyclotron = setup_router(table)
    monkeypatch.setattr(mr, "RouterStore", lambda _table: store)
    assert mr.prime_rubric_handler({"monitorId": "hn"}, None) == {"error": "monitorId and publicationId are needed"}
    assert mr.prime_rubric_handler({"monitorId": "missing", "publicationId": "anth-us"}, None)["error"].startswith("there is no router config")


class FakeRubricSpend:
    def __init__(self, stop=None):
        self.stop, self.counted = stop, []

    def stop_before_paid_work(self, publication, client, responsibility):
        self.responsibility = responsibility
        return self.stop, ("site" if self.stop is None else None)

    def count(self, client, site, spend):
        self.counted.append(spend)


class StopForTest:
    reason_code, reason = "budget_reached", "the budget is reached"


def stored_writer(table, store, monkeypatch, *, sources, answers, spend=None, transport_available=True):
    monkeypatch.setattr(mr, "make_appsync_client", lambda endpoint, tenant=None: object())
    calls = []

    def transport(url, headers, payload):
        calls.append(payload)
        return {"status": "completed", "output_text": answers.pop(0), "usage": {"input_tokens": 1000, "output_tokens": 100}}
    spend = spend or FakeRubricSpend()
    writer = mr.stored_model_rubric_writer(store, "hn", now=6000, read_sources=lambda publication: sources(), transport_factory=lambda: transport if transport_available else None,
                                           spend_factory=lambda: spend)
    return writer, calls, spend


SOURCES_FOR_TEST = {"purpose": ["Synthetic purpose about harbour lamps."], "rules": ["Prefer primary maintenance logs over rumours."]}
REWRITTEN_FOR_TEST = "Relevant: items on how harbour lamps work or fail, with maintenance evidence.\nNot relevant: advertising."


def test_the_model_writes_once_per_source_change_stores_the_text_and_counts_the_cost(table, monkeypatch):
    store, cyclotron = setup_router(table)
    sources = dict(SOURCES_FOR_TEST)
    writer, calls, spend = stored_writer(table, store, monkeypatch, sources=lambda: sources, answers=[REWRITTEN_FOR_TEST, "Relevant: a second synthetic rubric about lamps."])
    publication = {"publicationId": "anth-us", "appsyncEndpoint": "https://x"}
    assert writer(publication) == REWRITTEN_FOR_TEST and writer(publication) == REWRITTEN_FOR_TEST and len(calls) == 1
    assert len(spend.counted) == 1 and spend.counted[0].calls == 1 and spend.counted[0].cost_usd > 0 and spend.responsibility == "cyclotron_rubric"
    assert table.items[("MONITOR#hn", "RUBRICTEXT#anth-us")]["rubric"] == REWRITTEN_FOR_TEST
    sources["rules"] = ["A changed rule about lens cleaning."]
    assert writer(publication) == "Relevant: a second synthetic rubric about lamps." and len(calls) == 2


def test_a_site_with_no_texts_has_an_empty_rubric_and_costs_nothing(table, monkeypatch):
    store, cyclotron = setup_router(table)
    writer, calls, spend = stored_writer(table, store, monkeypatch, sources=lambda: {}, answers=[])
    assert writer({"publicationId": "anth-us", "appsyncEndpoint": "https://x"}) == "" and calls == [] and spend.counted == []


def test_a_budget_stop_a_missing_key_and_a_copied_answer_store_and_send_nothing(table, monkeypatch):
    store, cyclotron = setup_router(table)
    publication = {"publicationId": "anth-us", "appsyncEndpoint": "https://x"}
    stopped, calls, _ = stored_writer(table, store, monkeypatch, sources=lambda: SOURCES_FOR_TEST, answers=[REWRITTEN_FOR_TEST], spend=FakeRubricSpend(StopForTest()))
    with pytest.raises(mr.RubricNotWritten, match="budget"):
        stopped(publication)
    assert calls == []
    keyless, _, _ = stored_writer(table, store, monkeypatch, sources=lambda: SOURCES_FOR_TEST, answers=[], transport_available=False)
    with pytest.raises(mr.RubricNotWritten, match="no model key"):
        keyless(publication)


def test_the_preview_and_the_send_use_the_same_saved_text_and_request_id(table, monkeypatch):
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (200, LAB_FILLED_ANSWER)
    writer, calls, _ = stored_writer(table, store, monkeypatch, sources=lambda: SOURCES_FOR_TEST, answers=[REWRITTEN_FOR_TEST])
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    previewed = mr.prepare_rubric_for_publication(store, config, client, monitor_id="hn", publication_id="anth-us", send=False, now=6000, write_rubric=writer)
    sent = mr.prepare_rubric_for_publication(store, config, client, monitor_id="hn", publication_id="anth-us", send=True, now=6001, write_rubric=writer)
    assert previewed["rubric"] == REWRITTEN_FOR_TEST == cyclotron.prime_rubric_bodies[0][1]["payload"]["rubric"] and len(calls) == 1 and sent["state"] == "sent"


def test_a_rubric_that_could_not_be_written_is_a_shown_preview_error_and_the_hourly_failure(table, monkeypatch):
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (200, LAB_FILLED_ANSWER)
    keyless, _, _ = stored_writer(table, store, monkeypatch, sources=lambda: SOURCES_FOR_TEST, answers=[], transport_available=False)
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    answer = mr.prepare_rubric_for_publication(store, config, client, monitor_id="hn", publication_id="anth-us", send=False, now=6000, write_rubric=keyless)
    assert "no model key" in answer["error"]
    hourly = mr.run_rubric_priming(store, config, client, monitor_id="hn", now=6000, write_rubric=keyless, switched_on=lambda: True)
    assert {outcome["state"] for outcome in hourly["publications"].values()} == {"failed"} and "no model key" in hourly["publications"]["anth-us"]["reason"]


COPIED_FOR_TEST = "Relevant: Prefer primary maintenance logs over rumours."


def test_a_copied_answer_gets_one_retry_that_says_what_was_copied_and_a_good_second_answer_is_kept(table, monkeypatch):
    store, cyclotron = setup_router(table)
    writer, calls, spend = stored_writer(table, store, monkeypatch, sources=lambda: SOURCES_FOR_TEST, answers=[COPIED_FOR_TEST, REWRITTEN_FOR_TEST])
    assert writer({"publicationId": "anth-us", "appsyncEndpoint": "https://x"}) == REWRITTEN_FOR_TEST and len(calls) == 2
    assert "yourLastAnswerWasRefused" not in calls[0]["input"] and "yourLastAnswerWasRefused" in calls[1]["input"] and "prefer primary maintenance logs" in calls[1]["input"]
    assert len(spend.counted) == 1 and spend.counted[0].calls == 2


def test_two_refusals_stop_store_the_refusal_and_the_hourly_pass_does_not_try_again_but_a_preview_does(table, monkeypatch):
    store, cyclotron = setup_router(table)
    publication = {"publicationId": "anth-us", "appsyncEndpoint": "https://x"}
    writer, calls, spend = stored_writer(table, store, monkeypatch, sources=lambda: SOURCES_FOR_TEST, answers=[COPIED_FOR_TEST, COPIED_FOR_TEST])
    with pytest.raises(mr.RubricNotWritten, match="repeats wording"):
        writer(publication)
    assert len(calls) == 2 and spend.counted[0].calls == 2 and "rubric" not in table.items[("MONITOR#hn", "RUBRICTEXT#anth-us")]
    with pytest.raises(mr.RubricNotWritten, match="not tried again"):
        writer(publication)
    assert len(calls) == 2
    previewing = mr.stored_model_rubric_writer(store, "hn", now=7000, read_sources=lambda p: SOURCES_FOR_TEST, transport_factory=lambda: lambda u, h, p: calls.append(p) or {
        "status": "completed", "output_text": REWRITTEN_FOR_TEST, "usage": {"input_tokens": 10, "output_tokens": 10}}, spend_factory=lambda: spend, retry_refused=True)
    assert previewing(publication) == REWRITTEN_FOR_TEST and len(calls) == 3
FEEDBACK_CONFLICT = (409, {"detail": "feedback identity has different content"})


def test_a_vote_the_lab_holds_with_other_content_is_recorded_once_as_a_conflict_and_not_asked_again(table, capsys):
    store, cyclotron = delivered_table(table)
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    cyclotron.feedback_override = FEEDBACK_CONFLICT
    first = feedback_run(table, store, cyclotron, refs)["feedback"]
    assert first["conflict"] == 1 and first["sent"] == 0 and first["failed"] == 0 and first["sites"]["anth-us"]["conflict"] == 1
    receipts = [value for key, value in table.items.items() if key[1].startswith("FB#")]
    assert [receipt["outcome"] for receipt in receipts] == ["conflict"] and "different content" in receipts[0]["code"]
    posts = len(feedback_posts(cyclotron))
    again = feedback_run(table, store, cyclotron, refs, now=5100)["feedback"]
    assert again["unchanged"] == 1 and again["conflict"] == 0 and len(feedback_posts(cyclotron)) == posts
    assert again["sites"]["anth-us"]["conflict"] == 1
    assert any('"feedback": "conflict"' in line for line in capsys.readouterr().out.splitlines())


def test_a_conflict_receipt_says_what_the_earlier_vote_was(table):
    store, cyclotron = delivered_table(table)
    first = feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "user:s")})["feedback"]
    assert first["sent"] == 1
    cyclotron.feedback_override = FEEDBACK_CONFLICT
    changed = {"reference-anth-us-101": ref("rejected", "user:s", at="2026-10-22T01:00:00Z")}
    again = feedback_run(table, store, cyclotron, changed, now=5100)["feedback"]
    assert again["conflict"] == 1
    receipt = next(value for key, value in table.items.items() if key[1].startswith("FB#") and value["outcome"] == "conflict")
    assert receipt["earlier"]["label"] != receipt["label"] and receipt["earlier"]["sentAt"]


def test_each_site_reports_its_own_counts_and_keeps_a_waiting_snapshot(table, capsys):
    store, cyclotron = delivered_table(table)
    refs = {"reference-anth-us-101": ref("accepted", "user:s"), "reference-p-apyr-us-101": ref("rejected", "user:t")}
    capsys.readouterr()
    feedback_run(table, store, cyclotron, refs)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{") and '"feedback": "site"' in line]
    anth = next(line for line in lines if line["publicationId"] == "anth-us")
    assert anth["sent"] == 1 and anth["waiting"] == 0 and anth["leftOver"] == 0 and anth["skipped"]["no_delivery_row"] == 1
    snapshot = table.items[("MONITOR#hn", "FBWAITING#anth-us")]
    assert snapshot["waiting"] == 0 and snapshot["complete"] is True and snapshot["noDeliveryRow"] == 1 and snapshot["asOf"]


def test_votes_that_could_not_be_sent_stay_in_the_waiting_count(table):
    store, cyclotron = delivered_table(table)
    cyclotron.feedback_override = (503, {"code": "provider_key_unavailable"})
    feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "user:s")})
    assert table.items[("MONITOR#hn", "FBWAITING#anth-us")]["waiting"] == 1


def test_the_site_looked_at_longest_ago_goes_first_and_a_big_site_leaves_time_for_the_others(table):
    store, cyclotron = delivered_table(table)
    for pub, when in (("anth-us", "2026-12-25T10:00:00Z"), ("p-apyr-us", "2026-12-25T08:00:00Z"), ("threat-intelligence", "2026-12-25T09:00:00Z")):
        store.put_any("hn", {"pk": "MONITOR#hn", "sk": f"FBWAITING#{pub}", "publicationId": pub, "asOf": when, "waiting": 0})
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    router = mr.Router(store, config, monitor_id="hn", now=5000, run_id="r", cyclotron=client, appsync=lambda e: FakeAppSync({}), deliver=Delivery(), time_left=lambda: 600)
    assert [publication["publicationId"] for publication in router.feedback_site_order()] == ["p-apyr-us", "threat-intelligence", "anth-us"]


def test_a_site_with_many_votes_stops_at_its_share_so_the_next_site_is_reached(table):
    store, cyclotron = delivered_table(table)
    refs = {"reference-p-apyr-us-101": ref("accepted", "user:t")}
    for number in range(200, 260):
        refs[f"reference-anth-us-{number}"] = ref("accepted", "user:s")
        delivered(store, "anth-us", f"reference-anth-us-{number}", f"hn-big-{number}")
        table.items[("MONITOR#hn", f"DELIV#anth-us#reference-anth-us-{number}")].update(source={"revision": 1}, bindingRevision="1")
    ticks = iter(range(10**6))
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    result = run_router(store, "hn", now=5000, task="feedback", cyclotron=client, appsync=lambda e: FakeAppSync(refs), deliver=Delivery(),
                        time_left=lambda: 600 - next(ticks) * 2.0)["feedback"]
    sites = result["sites"]
    assert sites["anth-us"]["leftOver"] > 0 and sites["anth-us"]["stoppedBy"] == "site_share"
    assert sites["p-apyr-us"]["sent"] == 1 and result["status"] in ("partial", "stopped")


def test_a_changed_label_the_lab_holds_otherwise_is_sent_again_as_a_correction_under_an_id_derived_from_the_new_vote(table):
    from papyrus_content.monitoring_router import correction_request_id
    store, cyclotron = delivered_table(table)
    assert feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "user:s")})["feedback"]["sent"] == 1
    changed = {"reference-anth-us-101": ref("rejected", "user:s", at="2026-10-22T01:00:00Z")}
    cyclotron.feedback_conflicts_next = 1
    corrected = feedback_run(table, store, cyclotron, changed, now=5100)["feedback"]
    assert corrected["sent"] == 1 and corrected["conflict"] == 0 and corrected["sites"]["anth-us"]["corrected"] == 1
    refused, correction = feedback_posts(cyclotron)[-2][2], feedback_posts(cyclotron)[-1][2]
    assert correction["requestId"] == correction_request_id(refused["requestId"], correction["payload"]["label"], None)
    assert correction["requestId"] != refused["requestId"] and correction["payload"]["label"] == refused["payload"]["label"]
    receipts = {value["requestId"]: value for key, value in table.items.items() if key[1].startswith("FB#")}
    assert receipts[refused["requestId"]]["outcome"] == "conflict" and receipts[refused["requestId"]]["correctedBy"] == correction["requestId"]
    assert receipts[correction["requestId"]]["outcome"] == "sent" and receipts[correction["requestId"]]["correctionOf"] == refused["requestId"]
    posts = len(feedback_posts(cyclotron))
    again = feedback_run(table, store, cyclotron, changed, now=5200)["feedback"]
    assert again["sent"] == 0 and again["unchanged"] == 1 and len(feedback_posts(cyclotron)) == posts


def test_a_vote_whose_only_difference_is_a_revision_is_one_conflict_and_never_sent_again_as_a_correction(table):
    store, cyclotron = delivered_table(table)
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    assert feedback_run(table, store, cyclotron, refs)["feedback"]["sent"] == 1
    request_id = feedback_posts(cyclotron)[0][2]["requestId"]
    cyclotron.feedback_conflict_request_ids.add(request_id)
    receipt_key = next(key for key in table.items if key[1] == f"FB#{request_id}")
    table.items[receipt_key] = {**table.items[receipt_key], "outcome": "pending", "itemRevision": 99}
    result = feedback_run(table, store, cyclotron, refs, now=5100)["feedback"]
    assert result["conflict"] == 1 and result["sent"] == 0 and result["sites"]["anth-us"]["corrected"] == 0
    assert len(feedback_posts(cyclotron)) == 2
    assert table.items[receipt_key]["outcome"] == "conflict" and table.items[receipt_key]["changed"]["itemRevision"] is True
    assert table.items[receipt_key]["changed"]["label"] is False and table.items[receipt_key]["changed"]["comment"] is False


def test_every_retry_of_an_unrecorded_vote_sends_exactly_the_same_body_even_after_the_item_text_was_resent(table):
    store, cyclotron = delivered_table(table)
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    cyclotron.feedback_override = (500, {})
    assert feedback_run(table, store, cyclotron, refs, now=6000)["feedback"]["pending"] == 1
    assert any(key[1].startswith("DELIV#anth-us#") for key in table.items)
    cyclotron.feedback_override = None
    assert feedback_run(table, store, cyclotron, refs, now=7000)["feedback"]["sent"] == 1
    bodies = [call[2] for call in feedback_posts(cyclotron)]
    assert len(bodies) == 2 and bodies[0] == bodies[1]


LEGACY_IDENTITY = ["reference-anth-us-101", "accepted", "2026-10-21T01:00:00Z"]


def legacy_receipt_key():
    from hashlib import sha256
    return ("MONITOR#hn", f"FB#{sha256(chr(10).join(LEGACY_IDENTITY).encode()).hexdigest()}")


def test_a_vote_sent_under_the_id_without_the_item_is_not_sent_again(table):
    store, cyclotron = delivered_table(table)
    key = legacy_receipt_key()
    table.items[key] = {"pk": key[0], "sk": key[1], "requestId": key[1][3:], "publicationId": "anth-us", "referenceId": "reference-anth-us-101", "outcome": "sent", "label": "include"}
    result = feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "user:s")})["feedback"]
    assert result["sent"] == 0 and result["unchanged"] == 1 and result["sites"]["anth-us"]["alreadySent"] == 1 and not feedback_posts(cyclotron)


def test_a_vote_refused_because_another_monitors_item_held_its_id_goes_once_under_the_id_naming_its_own_item(table):
    store, cyclotron = delivered_table(table)
    key = legacy_receipt_key()
    table.items[key] = {"pk": key[0], "sk": key[1], "requestId": key[1][3:], "publicationId": "anth-us", "referenceId": "reference-anth-us-101", "outcome": "invalid",
                        "code": "409: feedback identity has different content"}
    refs = {"reference-anth-us-101": ref("accepted", "user:s")}
    result = feedback_run(table, store, cyclotron, refs)["feedback"]
    assert result["sent"] == 1 and result["conflict"] == 0 and result["invalid"] == 0
    request_id = feedback_posts(cyclotron)[0][2]["requestId"]
    assert request_id != key[1][3:] and table.items[("MONITOR#hn", f"FB#{request_id}")]["outcome"] == "sent"
    again = feedback_run(table, store, cyclotron, refs, now=5100)["feedback"]
    assert again["sent"] == 0 and again["unchanged"] == 1 and len(feedback_posts(cyclotron)) == 1


def test_the_waiting_count_leaves_out_a_refused_vote_that_has_not_been_sent_under_its_new_id_yet(table):
    store, cyclotron = delivered_table(table)
    key = legacy_receipt_key()
    table.items[key] = {"pk": key[0], "sk": key[1], "requestId": key[1][3:], "publicationId": "anth-us", "referenceId": "reference-anth-us-101", "outcome": "invalid",
                        "code": "409: feedback identity has different content"}
    cyclotron.feedback_override = (500, {})
    result = feedback_run(table, store, cyclotron, {"reference-anth-us-101": ref("accepted", "user:s")})["feedback"]
    assert result["pending"] == 1
    snapshot = table.items[("MONITOR#hn", "FBWAITING#anth-us")]
    assert snapshot["waiting"] == 1 and snapshot["alreadySent"] == 0


class SiteLikeClient:
    """A site whose records are stamped with a tenant: list_by_index answers its mission and policy records and its sections, as the live site does."""

    def __init__(self, tenant_id):
        self.tenant_id = tenant_id

    def list_by_index(self, index, value):
        stamped = {"tenantId": "site-tenant", "versionState": "current", "type": "doctrine", "status": "private"}
        if index == "knowledgeCorporaByRoleAndName":
            return [{"id": "site-tenant.knowledge-corpus-example-site", "role": "canonical", "name": "Example site"}]
        if index == "itemBySlug":
            return [{**stamped, "id": f"{value}-v1", "bodyMarkus": "Synthetic purpose text." if value.endswith("mission") else "Synthetic rule text."}]
        if index == "newsroomSectionsByEnabledStatus":
            return [{"id": "b", "title": "Second", "sortOrder": "1.5", "editorialMission": "m", "editorialPolicy": "p"},
                    {"id": "a", "title": "First", "sortOrder": None, "editorialMission": "m", "editorialPolicy": "p"},
                    {"id": "c", "title": "Off", "enabled": False, "editorialMission": "m", "editorialPolicy": "p"}]
        return []

    def get_record(self, model, record_id):
        return None


def test_the_sources_of_a_tenant_stamped_site_are_read_with_the_publications_tenant_and_odd_sort_orders_do_not_break_it(monkeypatch):
    seen = []
    monkeypatch.setattr(mr, "make_appsync_client", lambda endpoint, tenant_id=None: seen.append(tenant_id) or SiteLikeClient(tenant_id))
    monkeypatch.setenv("PAPYRUS_SHARED_STACK", "0")
    publication = {"publicationId": "example-site", "appsyncEndpoint": "https://x", "corpusKey": "example-site", "tenantId": "site-tenant"}
    bundle = mr.read_rubric_sources_from_site(publication)
    assert seen == ["site-tenant"] and bundle["purpose"] == ["Synthetic purpose text."] and bundle["rules"] == ["Synthetic rule text."]
    assert [category["name"] for category in bundle["categories"]] == ["First", "Second"]


def test_a_failure_reading_the_sites_texts_is_shown_with_its_type_and_message_in_the_preview_and_the_hourly_pass(table, monkeypatch):
    store, cyclotron = setup_router(table)

    def unreadable(publication):
        raise ValueError("Requested publication example does not match the hosted canonical corpus other")
    monkeypatch.setattr(mr, "make_appsync_client", lambda endpoint, tenant_id=None: object())
    writer = mr.stored_model_rubric_writer(store, "hn", now=6000, read_sources=unreadable, transport_factory=lambda: None, spend_factory=lambda: FakeRubricSpend())
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    shown = mr.prepare_rubric_for_publication(store, config, client, monitor_id="hn", publication_id="anth-us", send=False, now=6000, write_rubric=writer)
    assert "ValueError: Requested publication example does not match" in shown["error"] and "could not be read" in shown["error"]
    hourly = mr.run_rubric_priming(store, config, client, monitor_id="hn", now=6000, write_rubric=writer, switched_on=lambda: True)
    assert "ValueError: Requested publication" in hourly["publications"]["anth-us"]["reason"]


def test_an_unexpected_failure_anywhere_in_the_narrow_handler_is_an_error_answer_with_its_message(table, monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("TABLE_NAME", "unused")
    store, cyclotron = setup_router(table)
    monkeypatch.setattr(mr, "RouterStore", lambda _table: store)
    monkeypatch.setattr(mr, "validate_router_config", lambda raw: (_ for _ in ()).throw(ValueError("router publication example is invalid")))
    answer = mr.prime_rubric_handler({"monitorId": "hn", "publicationId": "anth-us"}, None)
    assert "ValueError: router publication example is invalid" in answer["error"]


def test_a_preview_reads_only_and_says_when_a_background_write_is_needed_and_never_calls_the_model(table, monkeypatch):
    store, cyclotron = setup_router(table)
    writer, calls, spend = stored_writer(table, store, monkeypatch, sources=lambda: SOURCES_FOR_TEST, answers=[REWRITTEN_FOR_TEST])
    reading = mr.stored_model_rubric_writer(store, "hn", now=6000, read_sources=lambda p: SOURCES_FOR_TEST, transport_factory=lambda: writer, spend_factory=lambda: spend, allow_model=False)
    publication = {"publicationId": "anth-us", "appsyncEndpoint": "https://x"}
    with pytest.raises(mr.RubricNeedsWriting):
        reading(publication)
    assert calls == []
    writer(publication)
    assert reading(publication) == REWRITTEN_FOR_TEST


def test_a_second_ask_while_one_is_being_written_starts_no_second_paid_write(table, monkeypatch):
    store, cyclotron = setup_router(table)
    publication = {"publicationId": "anth-us", "appsyncEndpoint": "https://x"}
    assert store.acquire_router_lock("hn", "another-writer", 6000, lease=180, sk="LOCK#rubric#anth-us")
    writer, calls, spend = stored_writer(table, store, monkeypatch, sources=lambda: SOURCES_FOR_TEST, answers=[REWRITTEN_FOR_TEST])
    with pytest.raises(mr.RubricBeingWritten):
        writer(publication)
    reading = mr.stored_model_rubric_writer(store, "hn", now=6010, read_sources=lambda p: SOURCES_FOR_TEST, spend_factory=lambda: spend, allow_model=False)
    with pytest.raises(mr.RubricBeingWritten):
        reading(publication)
    assert calls == []


def test_a_failed_write_shows_its_reason_once_in_the_next_preview_then_the_preview_asks_again(table, monkeypatch):
    store, cyclotron = setup_router(table)
    publication = {"publicationId": "anth-us", "appsyncEndpoint": "https://x"}
    keyless, _, spend = stored_writer(table, store, monkeypatch, sources=lambda: SOURCES_FOR_TEST, answers=[], transport_available=False)
    with pytest.raises(mr.RubricNotWritten):
        keyless(publication)
    assert ("MONITOR#hn", "LOCK#rubric#anth-us") not in table.items
    reading = mr.stored_model_rubric_writer(store, "hn", now=7000, read_sources=lambda p: SOURCES_FOR_TEST, spend_factory=lambda: spend, allow_model=False)
    with pytest.raises(mr.RubricNotWritten, match="last attempt to write it failed: no model key"):
        reading(publication)
    with pytest.raises(mr.RubricNeedsWriting):
        reading(publication)


def test_the_narrow_handlers_preview_answers_needs_writing_working_or_the_saved_text(table, monkeypatch):
    store, cyclotron = setup_router(table)
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])

    def reader(allow_model):
        return mr.stored_model_rubric_writer(store, "hn", now=6000, read_sources=lambda p: SOURCES_FOR_TEST, allow_model=allow_model, spend_factory=lambda: FakeRubricSpend())
    ask = lambda: mr.prepare_rubric_for_publication(store, config, None, monitor_id="hn", publication_id="anth-us", send=False, now=6000, write_rubric=reader(False))
    assert ask() == {"state": "needs_writing"}
    store.acquire_router_lock("hn", "w", 6000, lease=180, sk="LOCK#rubric#anth-us")
    assert ask() == {"state": "working"}


def test_a_send_with_no_saved_rubric_sends_nothing_and_says_to_preview_first(table, monkeypatch):
    store, cyclotron = setup_router(table)
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    reading = mr.stored_model_rubric_writer(store, "hn", now=6000, read_sources=lambda p: SOURCES_FOR_TEST, allow_model=False, spend_factory=lambda: FakeRubricSpend())
    answer = mr.prepare_rubric_for_publication(store, config, client, monitor_id="hn", publication_id="anth-us", send=True, now=6000, write_rubric=reading)
    assert "run `papyrus monitors prime-rubric hn` first" in answer["error"] and cyclotron.prime_rubric_bodies == []


SUPPLIED_RUBRIC_TEXT = "Only shipped things count.\n\nNot relevant: a plan that cannot be used today.\n"


def test_a_supplied_text_is_previewed_and_sent_exactly_with_no_model_and_no_reading_of_the_sites_texts(table):
    from papyrus_content.cyclotron_rubric import text_fingerprint
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (200, LAB_FILLED_ANSWER)
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    never_read = lambda publication: (_ for _ in ()).throw(AssertionError("the site's texts must not be read"))
    ask = lambda send: mr.prepare_rubric_for_publication(store, config, client, monitor_id="hn", publication_id="anth-us", send=send, now=6000,
                                                         write_rubric=never_read, supplied_rubric=SUPPLIED_RUBRIC_TEXT)
    previewed = ask(False)
    assert previewed["rubric"] == SUPPLIED_RUBRIC_TEXT and previewed["fingerprint"] == text_fingerprint(SUPPLIED_RUBRIC_TEXT) and cyclotron.prime_rubric_bodies == []
    sent = ask(True)
    assert cyclotron.prime_rubric_bodies[0][1]["payload"] == {"output": "anth-us-relevance", "rubric": SUPPLIED_RUBRIC_TEXT}
    assert sent["state"] == "sent" and sent["outcome"] == "filled"


def test_a_supplied_text_replaces_only_the_rubric_papyrus_last_sent_when_the_caller_names_it(table):
    from papyrus_content.cyclotron_rubric import text_fingerprint
    store, cyclotron = setup_router(table)
    cyclotron.prime_rubric_answers["anth-us"] = (200, LAB_FILLED_ANSWER)
    prepare(table, store, cyclotron, send=True)
    config = validate_router_config(table.get_item({"pk": "MONITOR#hn", "sk": "CONFIG#router"})["Item"])
    client = CyclotronClient(config, sign=lambda m, u, b: {}, http=cyclotron.http, sleep=lambda s: None, clock=lambda: 0)
    ask = lambda expected: mr.prepare_rubric_for_publication(store, config, client, monitor_id="hn", publication_id="anth-us", send=True, now=7000,
                                                             supplied_rubric=SUPPLIED_RUBRIC_TEXT, expected_replaced_fingerprint=expected)
    sends_before = len(cyclotron.prime_rubric_bodies)
    refused = ask("0" * 64)
    assert "not the " + "0" * 64 in refused["error"] and text_fingerprint(RUBRIC_WRITTEN_BY_TEST) in refused["error"] and len(cyclotron.prime_rubric_bodies) == sends_before
    accepted = ask(text_fingerprint(RUBRIC_WRITTEN_BY_TEST))
    assert accepted["state"] in ("sent", "unchanged") and len(cyclotron.prime_rubric_bodies) == sends_before + 1
