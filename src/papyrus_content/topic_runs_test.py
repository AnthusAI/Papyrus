import json

import pytest

from . import topic_analysis, topic_runs
from .topic_runs import Store


class Bucket:
    def __init__(self):
        self.objects, self.puts = {}, []

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise Exception("NoSuchKey")
        body = self.objects[Key]
        return {"Body": type("Body", (), {"read": lambda _: body})()}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.puts.append(Key)
        self.objects[Key] = Body


SAMPLE = {"versions": [{"id": "r1", "lineageId": "l1", "versionNumber": 1, "sourcePublishedAt": "2026-04-01"}]}


def ask(store, **more):
    args = dict(site="s", scope="Section security", section_id="security", first="2026-04-01", last="2026-06-30", period="quarter", requested_sample=2000, seed="seed", sample=SAMPLE,
                ready_in_scope=1, asked_by="editor-1")
    return topic_runs.request_run(store, **{**args, **more})


def test_a_new_request_records_a_pending_run_and_its_saved_sample():
    store = Store(Bucket(), "b")
    started = ask(store)
    assert started["stored"] is False and started["run"]["status"] == "pending" and started["run"]["runId"].startswith("topics-")
    assert store.get(topic_runs.run_key(started["run"]["runId"], "sample.json")) == SAMPLE


def test_the_same_request_is_the_stored_run_and_writes_nothing_more():
    bucket = Bucket()
    store = Store(bucket, "b")
    first = ask(store)
    writes = len(bucket.puts)
    again = ask(store)
    assert again["stored"] is True and again["run"]["runId"] == first["run"]["runId"] and len(bucket.puts) == writes


def test_a_different_sample_size_or_a_changed_sample_is_another_run():
    store = Store(Bucket(), "b")
    base = ask(store)["run"]["runId"]
    assert ask(store, requested_sample=500)["run"]["runId"] != base
    assert ask(store, sample={"versions": SAMPLE["versions"] + [{"id": "r2", "lineageId": "l2", "versionNumber": 1, "sourcePublishedAt": "2026-04-02"}]})["run"]["runId"] != base


def test_a_finished_run_is_found_by_its_parameters_and_a_failed_one_is_asked_again():
    store = Store(Bucket(), "b")
    run = ask(store)["run"]
    topic_runs.fail_run(store, run, "boom")
    assert ask(store)["stored"] is False   # the failed run left no analysis: the same request starts again
    done = topic_runs.finish_run(store, run, {"outcome": "ok", "topics": []}, usage={"costUsd": 0.01})
    assert done["status"] == "finished" and topic_runs.read_analysis(store, run["runId"]) == {"outcome": "ok", "topics": []}
    digest = topic_runs.params_digest(site="s", scope="Section security", first="2026-04-01", last="2026-06-30", sample=2000, seed="seed")
    assert topic_runs.latest_run_id(store, digest) == run["runId"]
    assert topic_runs.latest_run_id(store, "other") is None
