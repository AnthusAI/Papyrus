"""Steps for features_backend/references/topic-signed-in-write.feature. In memory: no network, no AWS."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content import topic_runs, topic_write_door  # noqa: E402

SAMPLE = {"versions": [{"id": "r1", "lineageId": "l1", "versionNumber": 1, "sourcePublishedAt": "2026-04-01"}]}


class Bucket:
    """The site's bucket: what the editor's own credentials wrote (``own_puts``) and what the signed upload addresses wrote."""

    def __init__(self):
        self.objects, self.own_puts, self.signed = {}, [], []

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise Exception("NoSuchKey")
        body = self.objects[Key]
        return {"Body": type("Body", (), {"read": lambda _: body})()}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.own_puts.append(Key)
        self.objects[Key] = Body

    def generate_presigned_url(self, method, Params, ExpiresIn):
        self.signed.append(Params["Key"])
        return f"signed://{Params['Key']}"


class Site:
    """The data API's topicsWrite door, running the real handler over the in-memory bucket."""

    def __init__(self, bucket):
        self.bucket = bucket

    def graphql(self, query, variables):
        return {"topicsWrite": json.dumps(topic_write_door.handle(json.loads(variables["input"]), {}, s3=self.bucket, bucket="b"))}


def ask(context):
    return topic_runs.request_run(context.store, site="s", scope="Section security", section_id="security", first="2026-04-01", last="2026-06-30", period="quarter", requested_sample=2000,
                                  seed="seed", sample=SAMPLE, ready_in_scope=1, asked_by="editor-1")


@given("a signed-in command line with a site that signs upload addresses")
def _(context):
    context.bucket = Bucket()
    context.store = topic_write_door.DoorStore(context.bucket, "b", Site(context.bucket), upload=lambda url, body, kind: context.bucket.objects.__setitem__(url.removeprefix("signed://"), body))
    context.refusal = context.slot = None


@given("a pending run")
def _(context):
    context.run = topic_runs.read_run(context.store, ask(context)["run"]["runId"])


@given("a finished run")
def _(context):
    run = ask(context)["run"]
    context.bucket.objects[topic_runs.run_key(run["runId"], "run.json")] = json.dumps({**run, "status": topic_runs.FINISHED}).encode()
    context.run = {**run, "status": topic_runs.FINISHED}


@when("the editor starts an analysis of a Section for a quarter")
def _(context):
    context.first = ask(context)


@when("the editor starts the same analysis again")
def _(context):
    context.signed_before = len(context.bucket.signed)
    context.second = ask(context)


def want(context, key, run_id=None):
    answer = topic_write_door.handle({"key": key, "runId": run_id}, {}, s3=context.bucket, bucket="b")
    context.slot, context.refusal = (answer["result"], None) if answer["ok"] else (None, answer["error"]["message"])


@when("the editor asks the site for an address to write that run's request again")
def _(context):
    want(context, topic_runs.run_key(context.run["runId"], "run.json"))


@when("the editor asks the site for an address to write that run's analysis")
def _(context):
    want(context, topic_runs.run_key(context.run["runId"], "analysis.json"))


@when("the editor asks the site for an address to write that run's placement")
def _(context):
    want(context, f"topics/context/{context.run['runId']}.json")


@then("the run is recorded as pending with its saved sample")
def _(context):
    run = context.first["run"]
    assert context.first["stored"] is False and run["status"] == "pending"
    assert json.loads(context.bucket.objects[topic_runs.run_key(run["runId"], "sample.json")]) == SAMPLE


@then('the editor\'s own credentials wrote no object under "topics/"')
def _(context):
    assert context.bucket.own_puts == [], context.bucket.own_puts


@then("the second answer is the stored run and the site signed no second address")
def _(context):
    assert context.second["stored"] is True and len(context.bucket.signed) == context.signed_before


@then("the site refuses and says the run is finished")
def _(context):
    assert context.slot is None and "finished" in context.refusal, context.refusal


@then("the site refuses and says a session writes only a request and a placement")
def _(context):
    assert context.slot is None and "only a run's request and its placement" in context.refusal, context.refusal


@then("the site refuses and says the run is not finished")
def _(context):
    assert context.slot is None and "is not finished" in context.refusal, context.refusal


@then("the site signs an address for exactly that one object")
def _(context):
    assert context.refusal is None and context.slot["key"] == f"topics/context/{context.run['runId']}.json" and context.slot["url"] == f"signed://{context.slot['key']}"
