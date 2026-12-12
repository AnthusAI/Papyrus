import pytest

from . import topic_runs
from .topic_dry_run import vector_key
from .topic_runs_test import Bucket, SAMPLE, ask
from .topics_commands import fit_run, vector_rows

VERSIONS = [{"id": f"r{n}", "lineageId": f"l{n}", "versionNumber": 1, "sourcePublishedAt": f"2026-04-0{n}"} for n in range(1, 4)]


def read(keys):
    table = {vector_key("l1"): {"key": vector_key("l1"), "data": {"float32": [1.0, 0.0]}, "metadata": {"referenceSummary": "About agents", "title": "One", "sourceUri": "https://e.org/1"}},
             vector_key("l2"): {"key": vector_key("l2"), "data": {"float32": [0.0, 1.0]}, "metadata": {"summary": "   "}}}
    return [table[key] for key in keys if key in table]


def test_documents_with_no_vector_or_no_text_are_dropped_and_counted():
    documents, vectors, dropped = vector_rows(read, VERSIONS)
    assert [row["id"] for row in documents] == ["l1"] and vectors == {"l1": [1.0, 0.0]} and dropped == {"no vector": 1, "no text": 1}
    assert documents[0]["title"] == "One" and documents[0]["url"] == "https://e.org/1"


def fake_fit(documents, vectors, *, sample, work_dir):
    return {"topics": [{"topic_id": 0, "label": "Agents", "label_source": "llm", "keywords": [{"keyword": "agent", "score": 1}], "document_count": len(documents), "document_ids": [d["id"] for d in documents]}],
            "representation_model": {"model": "gpt-6-luna", "calls": 2, "input_tokens": 1000, "output_tokens": 100, "cached_input_tokens": 0, "tokens_known": True}}


def test_a_recorded_run_is_fitted_once_and_its_usage_and_cost_are_recorded():
    store = topic_runs.Store(Bucket(), "b")
    sample = {"versions": [VERSIONS[0]]}
    run = ask(store, sample=sample, first="2026-04-01", last="2026-04-30")["run"]
    done = fit_run(store, run["runId"], read_vectors=read, fit=fake_fit)
    assert done["status"] == "finished" and done["usage"]["dropped"] == {} and done["usage"]["staleChecked"] is False
    assert done["usage"]["labelModel"]["calls"] == 2 and done["usage"]["costUsd"] > 0
    analysis = topic_runs.read_analysis(store, run["runId"])
    assert analysis["topics"][0]["label"] == "Agents" and analysis["outcome"] in ("ok", "not enough to cluster")
    with pytest.raises(ValueError, match="fitted once"):
        fit_run(store, run["runId"], read_vectors=read, fit=fake_fit)


def test_a_fit_that_fails_leaves_a_failed_run_and_no_analysis():
    store = topic_runs.Store(Bucket(), "b")
    run = ask(store, sample={"versions": [VERSIONS[0]]})["run"]

    def broken(documents, vectors, *, sample, work_dir):
        raise RuntimeError("no memory")

    with pytest.raises(RuntimeError):
        fit_run(store, run["runId"], read_vectors=read, fit=broken)
    assert topic_runs.read_run(store, run["runId"])["status"] == "failed" and topic_runs.read_analysis(store, run["runId"]) is None
    with pytest.raises(ValueError, match="was not found"):
        fit_run(store, "topics-none", read_vectors=read, fit=fake_fit)


def test_paid_work_that_may_not_start_leaves_the_run_pending_and_fits_nothing():
    from .topics_commands import PaidWorkWaits

    store = topic_runs.Store(Bucket(), "b")
    run = ask(store, sample={"versions": [VERSIONS[0]]})["run"]
    called = []
    with pytest.raises(PaidWorkWaits, match="budget_reached"):
        fit_run(store, run["runId"], read_vectors=read, fit=lambda *a, **k: called.append(1), before=lambda: "budget_reached: the site's budget is reached")
    assert called == [] and topic_runs.read_run(store, run["runId"])["status"] == "pending"


def test_the_label_calls_and_cost_are_counted_in_the_ledger_once_after_the_fit():
    store = topic_runs.Store(Bucket(), "b")
    run = ask(store, sample={"versions": [VERSIONS[0]]}, first="2026-04-01", last="2026-04-30")["run"]
    counted = []
    fit_run(store, run["runId"], read_vectors=read, fit=fake_fit, before=lambda: None, count=lambda *args: counted.append(args))
    assert len(counted) == 1 and counted[0][0] == run["runId"] and counted[0][1] == 2 and counted[0][2] > 0 and counted[0][3] == 0
