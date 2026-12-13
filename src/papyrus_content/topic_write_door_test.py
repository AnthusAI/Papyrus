"""The topicsWrite door (PPY-39cc01): what a signed-in session may write under topics/, and the command line's store that writes through it."""
import json

import pytest

from . import topic_runs, topic_write_door
from .command_runner import Unavailable
from .image_service import handle as door
from .topic_runs_test import SAMPLE, Bucket, ask
from .topic_runs import Store

EDITOR = {"claims": {"name": "Edie Editor", "cognito:groups": ["editor"]}, "groups": ["editor"], "username": "edie"}
READER = {"claims": {}, "groups": [], "username": "rae"}
RUN = "topics-0123456789abcdef"


class Signer(Bucket):
    def generate_presigned_url(self, method, Params, ExpiresIn):
        assert method == "put_object" and Params["ContentType"] == "application/json" and ExpiresIn <= 300
        return f"https://upload.example/{Params['Bucket']}/{Params['Key']}"


def slot(s3, key, run_id=None):
    return topic_write_door.handle({"key": key, "runId": run_id}, {}, s3=s3, bucket="b")


def test_a_new_run_may_be_recorded_and_the_address_is_for_that_one_object():
    answer = slot(Signer(), f"topics/runs/{RUN}/run.json")
    assert answer["ok"] and answer["result"]["url"] == f"https://upload.example/b/topics/runs/{RUN}/run.json"


def test_a_recorded_or_finished_run_is_never_written_again_but_a_failed_one_is_replaced():
    s3 = Signer()
    store = Store(s3, "b")
    started = ask(store)["run"]
    key = topic_runs.run_key(started["runId"], "run.json")
    assert slot(s3, key)["error"]["code"] == "not_authorized"
    topic_runs.fail_run(store, started, "boom")
    assert slot(s3, key)["ok"] is True


@pytest.mark.parametrize("key", [f"topics/runs/{RUN}/analysis.json", "topics/latest/abc.json", "media/assets/x.json", f"topics/runs/{RUN}/../x/run.json", "topics/runs/other/run.json"])
def test_the_fits_own_objects_and_every_other_key_are_never_offered(key):
    assert slot(Signer(), key)["ok"] is False


def test_a_placement_is_offered_only_for_a_finished_run():
    s3 = Signer()
    store = Store(s3, "b")
    run = ask(store)["run"]
    context = f"topics/context/{run['runId']}.json"
    assert slot(s3, context)["ok"] is False and slot(s3, "topics/context/latest/publication.json", run["runId"])["ok"] is False
    topic_runs.finish_run(store, run, {"outcome": "ok"}, usage={})
    assert slot(s3, context)["ok"] is True and slot(s3, "topics/context/latest/publication.json", run["runId"])["ok"] is True
    assert slot(s3, "topics/context/latest/publication.json")["ok"] is False   # a pointer must name its run


def test_the_door_is_for_staff_and_serves_only_its_one_operation(monkeypatch):
    monkeypatch.setattr(topic_write_door, "handle", lambda payload, env, **k: {"ok": True, "result": {"key": payload["key"]}})
    ask_for = lambda identity, op="topics_write_slot": door({"fieldName": "topicsWrite", "identity": identity, "arguments": {"op": op, "requestId": "r1", "input": json.dumps({"key": "topics/x"})}}, env={})
    assert ask_for(READER)["error"]["code"] == "not_authorized"
    assert ask_for(EDITOR)["ok"] is True
    assert ask_for(EDITOR, op="image_profile_get")["error"]["code"] == "invalid_input"


class Client:
    def __init__(self, answer):
        self.answer, self.sent = answer, []

    def graphql(self, query, variables):
        self.sent.append(variables)
        return {"topicsWrite": json.dumps(self.answer)}


def test_the_command_lines_store_reads_directly_and_writes_through_the_door():
    s3, uploaded = Signer(), []
    client = Client({"ok": True, "result": {"key": "k", "url": "https://upload.example/x", "contentType": "application/json"}})
    store = topic_write_door.DoorStore(s3, "b", client, upload=lambda url, body, kind: uploaded.append((url, json.loads(body), kind)))
    started = ask(store)
    assert started["stored"] is False and s3.puts == []   # nothing went to the bucket with the person's own credentials
    assert [json.loads(call["input"])["key"] for call in client.sent] == [f"topics/runs/{started['run']['runId']}/sample.json", f"topics/runs/{started['run']['runId']}/run.json"]
    assert uploaded[0][1] == SAMPLE and uploaded[1][1]["status"] == "pending"
    s3.objects[f"topics/context/latest/publication.json"] = b"{}"
    store.put("topics/context/latest/publication.json", {"runId": RUN})
    assert json.loads(client.sent[-1]["input"])["runId"] == RUN


def test_a_refused_write_says_why_and_uploads_nothing():
    uploaded = []
    client = Client({"ok": False, "error": {"code": "not_authorized", "message": "Run topics-x is finished."}})
    store = topic_write_door.DoorStore(Signer(), "b", client, upload=lambda *a: uploaded.append(a))
    with pytest.raises(Unavailable, match="finished"):
        store.put("topics/runs/topics-0123456789abcdef/run.json", {})
    assert uploaded == []
