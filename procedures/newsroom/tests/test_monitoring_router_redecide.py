"""The router's redecide task: a decision sent again to one publication under the current run, leaving the story's route as it is."""
from copy import deepcopy

from test_monitoring_router import (  # noqa: F401 - table is a fixture
    Delivery, FakeAppSync, FakeCyclotron, PUBS, ONE_FEED, collected_table, delivered_table, feedback_run, go, ref, router_config, setup_router, table)

from papyrus_content import monitoring_router as mr

ROUTE = ("MONITOR#hn", "ROUTE#101#000001")


def new_run(table, run_id="run-2"):
    config = router_config()
    config["cyclotron"] = {**config["cyclotron"], "runId": run_id}
    table.put_item(config)


def redecide(table, store, cyclotron, **kwargs):
    kwargs.setdefault("publication_id", "anth-us")
    kwargs.setdefault("source_ids", ["101"])
    return go(table, store, cyclotron, now=4000, task="redecide", **kwargs)


def decide_posts(cyclotron, pub):
    return [c for c in cyclotron.posts() if c[2]["operation"] == "decide" and c[1].split("/")[3] == pub]


def test_redecide_sends_one_decide_to_one_publication_under_the_current_run_and_leaves_the_route_alone(table):
    store, cyclotron = delivered_table(table)
    route_before, deliv_before = deepcopy(table.items[ROUTE]), deepcopy(table.items[("MONITOR#hn", "DELIV#anth-us#reference-anth-us-101")])
    new_run(table)
    result = redecide(table, store, cyclotron)
    assert result["status"] == "complete" and result["decided"] == 1 and result["posted"] == 1
    posts = decide_posts(cyclotron, "anth-us")
    assert len(posts) == 2 and len(decide_posts(cyclotron, "p-apyr-us")) == 1   # the first decision and the new one; no other publication was asked again
    config = mr.validate_router_config(table.items[("MONITOR#hn", "CONFIG#router")])
    disc = table.items[("MONITOR#hn", "DISC#101#000001")]
    built = mr.build_decide_request(config, next(p for p in config["publications"] if p["publicationId"] == "anth-us"), disc)
    assert posts[-1][2]["requestId"] == built["body"]["requestId"] and posts[0][2]["requestId"] != posts[-1][2]["requestId"]
    assert table.items[ROUTE] == route_before   # jobs, decision, delivery and curation untouched
    row = table.items[("MONITOR#hn", "REDECIDE#anth-us#run-2#1#101#000001")]
    assert row["jobs"]["anth-us"]["checked"]["decisionId"] == "dec-hn-101" and row["jobs"]["anth-us"]["runId"] == "run-2"
    marked = table.items[("MONITOR#hn", "DELIV#anth-us#reference-anth-us-101")]
    assert marked["redecidedRunId"] == "run-2" and {k: v for k, v in marked.items() if not k.startswith("redecided")} == deliv_before


def test_redecide_is_idempotent_and_never_delivers(table):
    store, cyclotron = delivered_table(table)
    new_run(table)
    delivery = Delivery()
    redecide(table, store, cyclotron, deliver=delivery)
    again = redecide(table, store, cyclotron, deliver=delivery)
    assert again["decided"] == 1 and len(decide_posts(cyclotron, "anth-us")) == 2   # a repeat sends nothing: the stored receipt answers
    assert delivery.calls == []


def test_redecide_skips_a_story_already_decided_under_the_current_run(table):
    store, cyclotron = delivered_table(table)
    result = redecide(table, store, cyclotron)
    assert result["alreadyHeld"] == 1 and result["decided"] == 0 and len(decide_posts(cyclotron, "anth-us")) == 1


def test_redecide_reports_a_story_the_monitor_has_no_decided_route_for(table):
    store, cyclotron = delivered_table(table)
    new_run(table)
    result = redecide(table, store, cyclotron, source_ids=["999"])
    assert result["notFound"] == ["999"] and result["decided"] == 0


def test_redecide_needs_a_publication_of_the_monitor_and_valid_source_ids(table):
    store, cyclotron = delivered_table(table)
    new_run(table)
    for kwargs in ({"publication_id": "nope"}, {"source_ids": []}, {"source_ids": ["bad id"]}, {"source_ids": None}):
        assert redecide(table, store, cyclotron, **kwargs)["status"] == "error"
    assert len(cyclotron.posts()) == 3


def test_redecide_is_refused_while_decisions_are_held(table):
    store, cyclotron = delivered_table(table)
    new_run(table)
    table.put_item({**table.items[("MONITOR#hn", "CONFIG#router")], "decisions": "hold"})
    assert redecide(table, store, cyclotron)["status"] == "error"
    assert len(cyclotron.posts()) == 3


def test_a_vote_is_sent_again_against_the_new_decision_and_an_unmarked_vote_keeps_its_id(table):
    store, cyclotron = delivered_table(table)
    references = {"reference-anth-us-101": ref("accepted", "user:sub-1"), "reference-p-apyr-us-101": ref("rejected", "user:sub-2")}
    feedback_run(table, store, cyclotron, references)
    sent = lambda: [c[2] for c in cyclotron.posts() if c[2]["operation"] == "feedback"]
    first = {s["requestId"] for s in sent()}
    new_run(table)
    redecide(table, store, cyclotron)
    again = feedback_run(table, store, cyclotron, references, now=6000)
    assert again["feedback"]["sent"] == 1 and again["feedback"]["unchanged"] == 1   # only the marked vote goes again
    new = [s for s in sent() if s["requestId"] not in first]
    assert len(new) == 1 and new[0]["payload"]["itemId"] == "hn-101" and new[0]["payload"]["output"] == "anth-us-relevance"
    assert feedback_run(table, store, cyclotron, references, now=7000)["feedback"]["sent"] == 0   # and only once
