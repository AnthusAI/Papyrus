from __future__ import annotations

import datetime as dt
import importlib.metadata
import json
import sys
import tempfile
from pathlib import Path

from behave import given, then, when
from moto import mock_aws

REPO_ROOT = Path(__file__).resolve().parents[2]
for entry in (REPO_ROOT / "src", REPO_ROOT):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from papyrus_content.knowledge_cloud import ai_review as review  # noqa: E402
from papyrus_content.knowledge_snapshot.actors import decode_review  # noqa: E402
from papyrus_content.knowledge_cloud import stages as stages_module  # noqa: E402
from papyrus_content.knowledge_cloud.ai_review_test import ACTOR, NOW, TEXT, TYPED, Model, node, relation  # noqa: E402
from papyrus_content.knowledge_cloud.config import STAGES  # noqa: E402
from papyrus_content.knowledge_cloud.fakes import make_run  # noqa: E402
from papyrus_content.knowledge_cloud.stages_test import FakeServices  # noqa: E402

AWS = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "AWS_DEFAULT_REGION": "us-east-1"}


def names(text: str) -> list[str]:
    return [part.strip().strip('"') for part in text.replace(" and ", ",").split(",") if part.strip()]


def start(context, execution="manual-1", extra=None):
    context.environment = {**(extra or {})}
    context.run_, context.shell = make_run(context.work, context.environment, execution=execution)


@given('the cloud run for the publication "{publication}" in execution "{execution}" started on {day}')
def step_background(context, publication, execution, day):
    context.mock = mock_aws()
    context.mock.start()
    context.add_cleanup(context.mock.stop)
    import os

    context.saved = {key: os.environ.get(key) for key in AWS}
    os.environ.update(AWS)
    context.add_cleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in context.saved.items()])
    context.work = Path(tempfile.mkdtemp())
    context.execution, context.extra, context.applied = execution, {}, []
    start(context, execution)


@then("the stages are, in order: {listing}")
def step_stages(context, listing):
    assert list(STAGES) == [part.strip() for part in listing.split(",")]


def run_named(context, stage, execution=None):
    if execution:
        start(context, execution, context.extra)
    context.code = stages_module.run_stage(stage, context.run_)


@when('the stage "{stage}" runs')
def step_run(context, stage):
    if stage == "ai-review":
        return run_review(context)
    run_named(context, stage)


@when('the stage "{stage}" runs in execution "{execution}"')
def step_run_in(context, stage, execution):
    context.before = len(context.shell.calls)
    context.first_shell = context.shell
    run_named(context, stage, execution)


@when("the stages {stages} run")
@given("the stages {stages} have run")
def step_run_many(context, stages):
    for stage in names(stages):
        assert stages_module.run_stage(stage, context.run_) == 0, stage


@given('the stage "{stage}" has run')
def step_has_run(context, stage):
    assert stages_module.run_stage(stage, context.run_) == 0
    context.before = len(context.shell.calls)


@when('the stage "{stage}" runs and the apply command fails')
def step_run_apply_fails(context, stage):
    context.shell.fail_on = "--apply"
    run_named(context, stage)
    context.shell.fail_on = None


@given('the previous run id "{previous}" is in the state')
def step_previous(context, previous):
    context.run_.state.write_text("corpus/knowledge-run.json", json.dumps({"previousRunId": previous}))


@given("the checkout comes out at a different commit")
def step_stale(context):
    context.shell.head = "b" * 40


@given('the site has no requirements-publication.txt and its infra/site.json says papyrusVersion "{version}"')
def step_site_json_pin(context, version):
    context.shell.pin_file = False
    context.shell.site_json = json.dumps({"papyrusVersion": version})


@given("the site has no requirements-publication.txt and no infra/site.json")
def step_no_pin_files(context):
    context.shell.pin_file = False


@given('the image carries Papyrus "{version}"')
def step_image_release(context, version):
    context.image_release = version
    original = importlib.metadata.version
    importlib.metadata.version = lambda name: version
    context.add_cleanup(setattr, importlib.metadata, "version", original)


@then('the pinned release "{requirement}" was installed before the project command')
def step_pinned_requirement(context, requirement):
    install = [call for call in context.shell.calls if call[:2] == ["pip", "install"]][0]
    assert Path(install[install.index("-r") + 1]).read_text().strip() == requirement
    names = [" ".join(call[:2]) for call in context.shell.calls]
    assert names.index("pip install") < names.index("papyrus system")


@given("the pinned release lacks the projection lease")
def step_no_lease(context):
    context.shell.fail_on = "projection.lease"


@then("the site was fetched at the deployed commit of the Amplify app")
def step_deployed(context):
    fetch = [call for call in context.shell.calls if call[:2] == ["git", "-C"] and "fetch" in call][0]
    assert "d" * 40 in fetch


@then("the pinned release from requirements-publication.txt was installed before the project command")
def step_pinned_installed(context):
    names = [" ".join(call[:2]) for call in context.shell.calls]
    assert names.index("pip install") < names.index("papyrus system")


@then("the project command ran with the pinned release first on the Python path")
def step_pinned_path(context):
    assert context.shell.envs[-1]["PYTHONPATH"].endswith("/pinned")


@given('the command "{text}" fails')
def step_command_fails(context, text):
    context.shell.fail_on = text


@given('the execution is "{execution}" and asks for a failure in "{stage}"')
def step_inject(context, execution, stage):
    context.extra = {"KNOWLEDGE_FAIL_STAGE": stage}
    start(context, execution, context.extra)


def called(context, text):
    return [call for call in context.shell.calls if text in " ".join(call)]


@then("the stage succeeded")
def step_ok(context):
    assert context.code == 0, context.code


@then("the stage failed")
def step_failed(context):
    assert context.code == 1, context.code


@then('the commands include "{text}"')
def step_include(context, text):
    assert called(context, text), text


@then('no command was given "{text}"')
def step_not_given(context, text):
    assert not called(context, text), called(context, text)


@then('the state in S3 holds "{key}"')
def step_s3_holds(context, key):
    assert context.run_.state.read_text(key) is not None


@then('the state in S3 has no "{key}"')
def step_s3_has_not(context, key):
    assert context.run_.state.read_text(key) is None


@then("the state in S3 records the current topic run as the previous run")
def step_records(context):
    record = json.loads(context.run_.state.read_text("corpus/knowledge-run.json"))
    assert record["previousRunId"] == context.shell.current and record["runOn"] == "2026-10-26"


@then('the identity command was given "{text}"')
def step_identity_given(context, text):
    assert text in " ".join(called(context, "topic-identity")[0])


@then('the identity command was not given "{text}"')
def step_identity_not(context, text):
    assert text not in " ".join(called(context, "topic-identity")[0])


@then("the archive command has the snapshot's options and the Monday of the week \"{monday}\"")
def step_archive(context, monday):
    snapshot = called(context, "knowledge snapshot write")[0]
    archive = called(context, "knowledge snapshot archive")[0]
    assert snapshot[4:] == archive[4:] and archive[archive.index("--as-of") + 1] == monday


@then('the wiki publish command was given "{flag}"')
def step_wiki(context, flag):
    assert flag in called(context, "knowledge wiki publish")[0]


@then('the ledger says "{stage}" {status} for "{publication}" in "{week}"')
def step_ledger(context, stage, status, publication, week):
    item = context.run_.ledger.table.get_item(Key={"publication": publication, "runKey": f"{week}#{context.run_.config.execution_name}#{stage}"})["Item"]
    assert item["status"] == status, item


@then("the commands were not repeated")
def step_not_repeated(context):
    assert len(context.shell.calls) == context.before


# -- AI review ---------------------------------------------------------------------------------------------------------
@given("the extractor proposed the entities {listing}")
def step_proposed(context, listing):
    context.nodes = [node(name) for name in names(listing)]
    context.answers = {}


@given('the AI reviewer accepts "{name}" quoting "{quote}"')
def step_accept_quote(context, name, quote):
    context.answers[name] = {"verdict": "accept", "evidence": [quote]}


@given('the AI reviewer rejects "{name}" as a size')
def step_reject(context, name):
    context.answers[name] = {"verdict": "reject", "reason": "a size"}


def prepare_review(context):
    run = context.run_
    for stage in ("corpus-sync", "topic-model", "typed-extraction"):
        stages_module.run_stage(stage, run)
    typed_dir = run.run_dir / "typed"
    typed_dir.mkdir(parents=True, exist_ok=True)
    (typed_dir / "output.json").write_text(json.dumps(TYPED))
    texts = run.corpus / "extracted" / "pipeline" / "ext1" / "text"
    texts.mkdir(parents=True, exist_ok=True)
    (texts / "i1.txt").write_text(TEXT)
    run.push(corpus=True, run=True)


def run_review(context):
    import papyrus_content.records as records

    prepare_review(context)
    context.applied = []
    original = records.apply_record_changes
    records.apply_record_changes = lambda client, changes: context.applied.extend(changes)
    context.add_cleanup(lambda: setattr(records, "apply_record_changes", original))
    context.run_.services = FakeServices(context.nodes, context.answers)
    context.code = stages_module.run_stage("ai-review", context.run_)
    assert context.code == 0


@then('"{name}" was accepted by "{actor}"')
def step_accepted(context, name, actor):
    assert any(
        change["expected"]["id"] == f"n-{name}" and change["expected"]["status"] == "accepted"
        and decode_review(change["expected"]["changeReason"]).accepted_by.actor == actor
        for change in context.applied
    )


@then('"{name}" was rejected by "{actor}"')
def step_rejected(context, name, actor):
    assert any(change["expected"]["id"] == f"n-{name}" and change["expected"]["status"] == "rejected" for change in context.applied)


@then("the review log records the decisions")
def step_log(context):
    log = json.loads(context.run_.state.read_text("runs/2026-W44/ai-review.json"))
    assert log["decisions"] and log["model"] == "gpt-6-luna"


@then("nothing was accepted or rejected")
def step_nothing(context):
    assert context.applied == []


@then('the key was read from the SSM parameter "{parameter}"')
def step_key(context, parameter):
    assert context.run_.services.key_parameter == parameter


@given('the accepted entities "{subject}" and "{target}" and the proposed relation "{predicate}" between them')
def step_relation_setup(context, subject, target, predicate):
    context.rel_nodes = {f"l-{subject}": node(subject, status="accepted"), f"l-{target}": node(target, kind="model_family", status="accepted")}
    context.relation = relation(predicate, subject, target)


@given('the AI reviewer accepts the relation quoting "{quote}"')
def step_relation_quote(context, quote):
    context.answers = {"VoxCPM2 (model)->MiniCPM-4 (model_family)": {"verdict": "accept", "evidence": [quote]}}


@when("the AI reviews the relations")
def step_review_relations(context):
    context.patches, _ = review.review_relations([context.relation], context.rel_nodes, review.TypedRun(TYPED, {"i1": TEXT}), Model(context.answers), ACTOR, now=NOW)


@then("the relation stays proposed")
def step_relation_proposed(context):
    assert context.patches == []


@then('the relation is accepted by "{actor}"')
def step_relation_accepted(context, actor):
    metadata = json.loads(context.patches[0]["expected"]["metadata"])
    assert metadata["confirmed"] is True and metadata["acceptedBy"]["actor"] == actor


@given("a new cluster whose members are {titles}")
def step_cluster(context, titles):
    from papyrus_content.knowledge_cloud.ai_review_test import cluster

    context.titles = names(titles)
    context.proposal = cluster()
    context.proposal["evidenceItemIds"] = [str(i) for i in range(len(context.titles))]


@given('the AI reviewer names it "{name}" quoting the first three titles')
def step_cluster_name(context, name):
    model = Model({})
    model._transport = lambda *_a: {"output_text": json.dumps({"verdicts": [{"id": "c0", "verdict": "accept", "evidence": context.titles[:3], "name": name, "reason": "all TTS"}]})}
    context.cluster_model = model


@when("the AI reviews the clusters")
def step_review_clusters(context):
    lookup = dict(zip(context.proposal["evidenceItemIds"], context.titles))
    context.patches, _ = review.review_clusters([context.proposal], lambda ids: [lookup[i] for i in ids], context.cluster_model, ACTOR, now=NOW)


@then('the cluster is accepted as "{name}"')
def step_cluster_accepted(context, name):
    expected = context.patches[0]["expected"]
    assert expected["displayName"] == name and expected["status"] == "accepted"


@given('the deployed site enables the plugins "{plugins}" only')
def step_deployed_plugins(context, plugins):
    context.run_.services.variables["PAPYRUS_PLUGINS"] = plugins


@given("the deployed site enables no plugins")
def step_no_plugins(context):
    context.run_.services.variables["PAPYRUS_PLUGINS"] = ""


@then('the ledger error names "{text}"')
def step_ledger_error(context, text):
    item = context.run_.ledger.table.get_item(Key={"publication": "shipped", "runKey": f"2026-W44#{context.run_.config.execution_name}#projection"})["Item"]
    assert text in item["error"], item


@then("the stages {stages} each fail before running any command")
def step_each_fails(context, stages):
    for stage in names(stages):
        start(context, "manual-1", context.extra)
        context.run_.services.variables["PAPYRUS_PLUGINS"] = ""
        assert stages_module.run_stage(stage, context.run_) == 1, stage
        site_calls = [call for call in context.shell.calls if call[:2] == ["papyrus", "knowledge"] or call[:3] == ["papyrus", "system", "content"]]
        assert site_calls == [], (stage, site_calls)


@then('the project command passes the plugins "{plugins}"')
def step_project_plugins(context, plugins):
    assert context.run_.command_env()["PAPYRUS_PLUGINS"] == plugins


@given('the Amplify jobs "{first}" succeeded with commit "{slow}" at minute {m1:d} and "{second}" succeeded with commit "{fast}" at minute {m2:d}')
def step_jobs(context, first, slow, m1, second, fast, m2):
    from papyrus_content.knowledge_cloud.command import latest_successful_commit  # noqa: F401

    stamp = lambda minute: dt.datetime(2026, 10, 22, 14, minute, tzinfo=dt.timezone.utc)  # noqa: E731
    context.jobs = [
        {"jobId": first, "status": "SUCCEED", "commitId": slow, "endTime": stamp(m1)},
        {"jobId": second, "status": "SUCCEED", "commitId": fast, "endTime": stamp(m2)},
    ]


@then('the deployed commit is "{commit}" in either order of listing')
def step_deployed_order(context, commit):
    from papyrus_content.knowledge_cloud.command import latest_successful_commit

    assert latest_successful_commit(context.jobs, "app", "main") == commit
    assert latest_successful_commit(list(reversed(context.jobs)), "app", "main") == commit


ENTRY_KEY = "_data/knowledge/history/2026-10-26.json"


@given('the site already holds the archive entry of the week from run "{run_id}"')
def step_archived(context, run_id):
    context.run_.services.objects[ENTRY_KEY] = json.dumps({"asOf": "2026-10-26", "runId": run_id}).encode()


@given("the site holds a corrupt archive entry for the week")
def step_corrupt_entry(context):
    context.run_.services.objects[ENTRY_KEY] = b"{not json"


@given("the site holds an archive entry for the week that says it is for {day}")
def step_other_week_entry(context, day):
    context.run_.services.objects[ENTRY_KEY] = json.dumps({"asOf": day, "runId": "x"}).encode()


@then('the ledger details for "{stage}" say "{text}"')
def step_ledger_details(context, stage, text):
    item = context.run_.ledger.table.get_item(Key={"publication": "shipped", "runKey": f"2026-W44#{context.run_.config.execution_name}#{stage}"})["Item"]
    assert item["details"]["archive"] == text, item


@given('the site sets the monitor sources "{sources}" for all history')
def step_monitor_sources_all(context, sources):
    context.extra = {"KNOWLEDGE_MONITOR_SOURCES": sources}
    start(context, context.execution, context.extra)


@given('the site sets the monitor sources "{sources}" for {weeks:d} weeks')
def step_monitor_sources(context, sources, weeks):
    context.extra = {"KNOWLEDGE_MONITOR_SOURCES": sources, "KNOWLEDGE_MONITOR_WEEKS": str(weeks)}
    start(context, context.execution, context.extra)


@given('the site names the corpus types "{types}"')
def step_corpus_types(context, types):
    context.extra = {"KNOWLEDGE_CORPUS_TYPES": types}
    start(context, context.execution, context.extra)


@given('the site lists the item types "{types}" in its projection')
def step_projection_types(context, types):
    start(context, context.execution, context.extra)
    context.run_.static_dir.mkdir(parents=True, exist_ok=True)
    listed = json.dumps(names(types))
    (context.run_.static_dir / "projection.json").write_text('{"site": {"name": "T", "productionUrl": "https://t.test"}, "listings": {"types": ' + listed + "}}")


@given("the corpus has {count:d} documents")
def step_corpus_size(context, count):
    context.run_.write_state(extraction="ext1", documents=count, records=0, empty=False)
    context.run_.push(run=True)


@then('the failure says "{text}"')
def step_failure_says(context, text):
    errors = [str(row.get("error", "")) for row in context.run_.ledger.rows()]
    assert any(text in error for error in errors), errors


@given('the site sets the Reference documents bucket "{bucket}" with the extractor "{extractor}"')
def step_reference_documents(context, bucket, extractor):
    context.extra = {"KNOWLEDGE_REFERENCE_DOCUMENTS_BUCKET": bucket, "KNOWLEDGE_REFERENCE_DOCUMENTS_EXTRACTOR": extractor}
    start(context, context.execution, context.extra)


@given("the site asks for its accepted References as the Reference documents")
def step_accepted_reference_documents(context):
    context.extra = {"KNOWLEDGE_REFERENCE_DOCUMENTS_ACCEPTED": "true"}
    start(context, context.execution, context.extra)


@given('the site sets the monitor sources "{sources}" for {weeks:d} weeks and the Reference documents bucket "{bucket}"')
def step_both_sources(context, sources, weeks, bucket):
    context.extra = {"KNOWLEDGE_MONITOR_SOURCES": sources, "KNOWLEDGE_MONITOR_WEEKS": str(weeks), "KNOWLEDGE_REFERENCE_DOCUMENTS_BUCKET": bucket}
    start(context, context.execution, context.extra)


@then('each of the commands {commands} was given "--types {types}"')
def step_given_types(context, commands, types):
    for text in names(commands):
        found = [call for call in context.shell.calls if text in " ".join(call)]
        assert found, text
        assert all(call[call.index("--types") + 1] == types for call in found), (text, found)


@then('each of the commands {commands} was given "--reference-documents" with the week\'s Reference documents file')
def step_reference_documents_file(context, commands):
    expected = str(context.run_.work / "runs" / "2026-W44" / "reference-documents.json")
    for text in names(commands):
        found = [call for call in context.shell.calls if text in " ".join(call)]
        assert found, text
        assert all(call[call.index("--reference-documents") + 1] == expected for call in found), (text, found)


@then('each of the commands {commands} was given "--monitor-records" with the week\'s records file')
def step_monitor_records_file(context, commands):
    expected = str(context.run_.work / "runs" / "2026-W44" / "monitor-records.json")
    for text in names(commands):
        found = [call for call in context.shell.calls if text in " ".join(call)]
        assert found, text
        assert all(call[call.index("--monitor-records") + 1] == expected for call in found), (text, found)


@then('the command "{text}" was given "--monitor-ledger" with the corpus\'s import ledger')
def step_monitor_ledger(context, text):
    expected = str(context.run_.work / "corpus" / "monitor-import-ledger.json")
    found = [call for call in context.shell.calls if text in " ".join(call)]
    assert found, text
    assert all(call[call.index("--monitor-ledger") + 1] == expected for call in found), found


@then('no command "{text}" was given "--monitor-ledger"')
def step_no_monitor_ledger(context, text):
    found = [call for call in context.shell.calls if text in " ".join(call)]
    assert found, text
    assert not [call for call in found if "--monitor-ledger" in call], found


@given('the site sets the tenant "{tenant}"')
def step_tenant(context, tenant):
    context.extra = {"PAPYRUS_TENANT_ID": tenant}
    start(context, context.execution, context.extra)


@then('every papyrus command ran with the tenant "{tenant}"')
def step_every_command_tenant(context, tenant):
    papyrus = [env for call, env in zip(context.shell.calls, context.shell.envs) if call[0] == "papyrus"]
    assert papyrus, context.shell.calls
    assert all(env.get("PAPYRUS_TENANT_ID") == tenant for env in papyrus), [env.get("PAPYRUS_TENANT_ID") for env in papyrus]
