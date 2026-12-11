"""Steps for features_backend/search/tenant-search-document.feature: one search document per tenant on a shared stack (PPY-a1861c).

An in-memory bucket, the real stream consumer, reader, search commands and rebuild command; the last scenario synthesises the shared staging backend
after its first deploy (scripts/synth-backend-with-options.mts, no bundling, no deploy) and measures it.
"""
from __future__ import annotations

import gzip
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from behave import given, then, when

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from papyrus_content.command_runner import Principal, StaffReads, run_command  # noqa: E402
from papyrus_content.hosted_commands import hosted_commands  # noqa: E402
from papyrus_content.search_document import BUCKET_ENV, store  # noqa: E402
from papyrus_content.search_document import stream as stream_module  # noqa: E402
from papyrus_content.search_document.fakes import FakeS3, record, reference_row, story_row  # noqa: E402
from papyrus_content.tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE, TENANT_ID_ENVIRONMENT_VARIABLE  # noqa: E402
from papyrus_content.tenant_context import TenantContextRefusal, acting_for, build_tenant_context  # noqa: E402

BUCKET = "shared-search-bucket"
EDITOR = Principal("staff", "editor", is_agent=True)
BUDGET = 3500
SHARED_STAGING = {"brandId": "papyrus-shared-staging", "productionAppId": "", "tenancy": {"mode": "shared", "tier": "staging"},
                  "publication": {"kind": "s3-projection", "reprojectOnDeploy": False},
                  "features": {"inboundEmail": False, "slack": False, "storageBackups": False, "cliRemoteLogin": False, "cliOnFederationClient": False}}


class _TenantClient:
    """The site's API as search needs it, for one tenant: its primary language and its sections (none)."""

    endpoint = "https://shared.example/graphql"

    def __init__(self, tenant: str):
        self.tenant_id = tenant

    def primary_language(self) -> str:
        return "en"

    def get_record(self, model, record_id):
        return None


def _environment(context, values: dict[str, str | None]) -> None:
    patcher = mock.patch.dict(os.environ, {name: value for name, value in values.items() if value is not None})
    patcher.start()
    context.add_cleanup(patcher.stop)
    for name, value in values.items():
        if value is None:
            os.environ.pop(name, None)


def _shared(context) -> None:
    _environment(context, {TENANCY_MODE_ENVIRONMENT_VARIABLE: "shared", TENANT_ID_ENVIRONMENT_VARIABLE: None, BUCKET_ENV: BUCKET})
    stream_module._MARKED.clear()
    readers = mock.patch.dict(store._READERS, clear=True)
    readers.start()
    context.add_cleanup(readers.stop)


def _stream(context, *records) -> dict:
    context.sequence = getattr(context, "sequence", 0)
    numbered = []
    for table, row in records:
        context.sequence += 1
        numbered.append(record(table, None, row, str(context.sequence)))
    return stream_module.stream_handler({"Records": numbered}, writer=context.writer, text_reader=lambda row: "school news text")


def _tenant_reference(lineage: str, tenant: str, **fields) -> dict:
    corpus = f"{tenant}.knowledge-corpus-news"
    return reference_row(lineage, corpusId=corpus, feedStateKey=f"{corpus}#unrated", title=f"School report {lineage}", **fields)


def _document(s3: FakeS3, prefix: str) -> set[str]:
    """Every lineage held under one document prefix."""
    held: set[str] = set()
    for (_, key), (body, _, _) in s3.objects.items():
        if key.startswith(prefix) and key.endswith(".json.gz"):
            held |= set(json.loads(gzip.decompress(body)).get("entries") or {})
    return held


@given('a shared stack whose stream has carried Stories and References of the tenants "{first}" and "{second}"')
def _(context, first, second):
    _shared(context)
    context.s3 = FakeS3()
    context.writer = store.SearchDocumentWriter(context.s3, BUCKET, sleep=lambda seconds: None)
    answer = _stream(context, *[("Item", story_row(f"{tenant}-story", title=f"School board of {tenant}", tenantId=tenant)) for tenant in (first, second)],
                     *[("Reference", _tenant_reference(f"{tenant}-ref", tenant)) for tenant in (first, second)])
    assert answer == {"batchItemFailures": []}, answer


@when('an editor of "{tenant}" searches the Stories and the References for "{word}"')
def _(context, tenant, word):
    acting = build_tenant_context({"claims": {"papyrus_tenant_editor": tenant}})   # the session's claim, as the hosted tools function builds it
    with acting_for(acting), mock.patch("boto3.client", return_value=context.s3):
        reader = store.reader_from_environment()
        staff = StaffReads(_TenantClient(acting.tenant_id), single_publication=False)
        staff.search_store, staff.groups = reader, frozenset(acting.roles)
        staff.available_commands = hosted_commands(os.environ, tenant=acting.tenant_id, single_publication=False)
        context.stories = [row["lineageId"] for row in run_command(EDITOR, "stories search", {"query": word}, staff=staff)["stories"]]
        context.references = [row["lineageId"] for row in run_command(EDITOR, "references search", {"query": word}, staff=staff)["references"]]


@then('they see only the Stories "{stories}" and the References "{references}"')
def _(context, stories, references):
    assert context.stories == stories.split(", "), context.stories
    assert context.references == references.split(", "), context.references


@then("search is offered to an editor of either tenant")
def _(context):
    for tenant in ("alpha", "beta"):
        offered = hosted_commands(os.environ, tenant=tenant, single_publication=False)
        assert {"stories search", "references search"} <= offered, tenant


@when('the stream carries a Story of "{tenant}", a Story with no tenant and a Reference whose feed key and tenant disagree')
def _(context, tenant):
    context.s3.puts.clear()
    context.new_story = f"{tenant}-new"
    answer = _stream(context, ("Item", story_row(context.new_story, title="School", tenantId=tenant)), ("Item", story_row("orphan", title="School")),
                     ("Reference", _tenant_reference("ambiguous", tenant, tenantId="beta" if tenant != "beta" else "alpha")))
    assert answer == {"batchItemFailures": []}, answer


@then('the Story of "{tenant}" is in the document of "{tenant_again}" only')
def _(context, tenant, tenant_again):
    assert context.new_story in _document(context.s3, f"search/v1/{tenant}/stories/")
    others = {"alpha", "beta"} - {tenant}
    assert all(context.new_story not in _document(context.s3, f"search/v1/{other}/stories/") for other in others)


@then("the record with no tenant and the ambiguous Reference are skipped and written to no document")
def _(context):
    for lineage in ("orphan", "ambiguous"):
        for (_, key), (body, _, _) in context.s3.objects.items():
            if key.endswith(".json.gz"):
                assert lineage not in (json.loads(gzip.decompress(body)).get("entries") or {}), (lineage, key)


@then("nothing is written to a document that names no tenant")
def _(context):
    assert not [key for (_, key) in context.s3.objects if key.startswith(("search/v1/stories/", "search/v1/references/")) or key == "search/v1/built.json"]


@when("a session with no tenant claim asks for the search document")
def _(context):
    context.gets_before, context.refusals = len(context.s3.gets), []
    try:
        build_tenant_context({"claims": {"cognito:groups": ["editor"]}})
    except TenantContextRefusal as error:
        context.refusals.append(error.reason)
    with mock.patch("boto3.client", return_value=context.s3):
        try:
            store.reader_from_environment()   # no tenant context at all
        except TenantContextRefusal as error:
            context.refusals.append(error.reason)


@then("it is refused before any document is read")
def _(context):
    assert context.refusals == ["no_tenant_claim", "unsupported_identity"], context.refusals
    assert len(context.s3.gets) == context.gets_before


@given("a shared stack and an operator with AWS credentials who names no tenant")
def _(context):
    from papyrus_content import graphql_authoring, operator_errors, reference_feed_backfill

    _shared(context)
    context.s3, context.clients, context.rebuilt = FakeS3(), [], []
    for target, attribute, new in (
        (graphql_authoring, "create_authoring_client", lambda *args, **kwargs: context.clients.append(args) or (object(), {})),
        (operator_errors, "require_operator_lane", lambda *args, **kwargs: None),
        (reference_feed_backfill, "corpus_ids_for", lambda *args, **kwargs: ["alpha.knowledge-corpus-news", "beta.knowledge-corpus-news"]),
        (store.SearchDocumentWriter, "available", classmethod(lambda cls, tenant=None: store.SearchDocumentWriter(context.s3, BUCKET, tenant=tenant))),
    ):
        patcher = mock.patch.object(target, attribute, new)
        patcher.start()
        context.add_cleanup(patcher.stop)
    for name, new in (("papyrus_content.tenancy.configured_tenant_id", lambda endpoint=None: None),
                      ("papyrus_content.search_document.backfill.rebuild", lambda client, writer, **kwargs: context.rebuilt.append((writer.prefix, kwargs["corpus_ids"])) or {})):
        patcher = mock.patch(name, new)
        patcher.start()
        context.add_cleanup(patcher.stop)


def _rebuild(context, words: str) -> None:
    import contextlib
    import io

    from papyrus_content.search_document import cli

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        context.status = cli.command(words.split())
    context.out = out.getvalue()


@when("the operator runs papyrus system search-document rebuild --write")
def _(context):
    _rebuild(context, "rebuild --write")


@then("the rebuild is refused, asking for --tenant, and nothing is read or written")
def _(context):
    assert context.status == 2 and "--tenant" in context.out, context.out
    assert context.clients == [] and context.rebuilt == [] and context.s3.puts == [] and context.s3.gets == []


@when("the operator runs papyrus system search-document rebuild --tenant {tenant} --write")
def _(context, tenant):
    _rebuild(context, f"rebuild --tenant {tenant} --write")


@then('only the document of "{tenant}" is rebuilt, from the corpora of "{tenant_again}"')
def _(context, tenant, tenant_again):
    assert context.status == 0, context.out
    assert context.clients == [(tenant,)], context.clients
    assert context.rebuilt == [(f"search/v1/{tenant}/", [f"{tenant}.knowledge-corpus-news"])], context.rebuilt


@given('a dedicated site with the fixed tenant "{tenant}"')
def _(context, tenant):
    _environment(context, {TENANCY_MODE_ENVIRONMENT_VARIABLE: None, TENANT_ID_ENVIRONMENT_VARIABLE: tenant})
    context.tenant, context.s3 = tenant, FakeS3()
    context.writer = store.SearchDocumentWriter(context.s3, BUCKET, sleep=lambda seconds: None)


@when('the stream carries a Story of "{tenant}" and the rebuild marks the document built')
def _(context, tenant):
    answer = _stream(context, ("Item", story_row("site-story", title="School", tenantId=tenant)))
    assert answer == {"batchItemFailures": []}, answer
    context.writer.write_built_marker({"stories": 1})


@then("the Story's shard and the marker are written under search/v1/ with no tenant in the key")
def _(context):
    from papyrus_content.search_document.entries import shard_of

    assert context.s3.puts == [store.shard_key("stories", shard_of("stories", "site-story")), store.BUILT_KEY], context.s3.puts
    assert all(key.startswith("search/v1/") and context.tenant not in key for key in context.s3.puts)
    assert store.SearchDocumentReader(context.s3, BUCKET, tenant=context.tenant).prefix == "search/v1/"


@then('a rebuild naming the tenant "{other}" is refused and one naming "{own}" is not')
def _(context, other, own):
    from papyrus_content import graphql_authoring, operator_errors
    from papyrus_content.search_document import cli

    context.rebuilt = []
    with mock.patch.object(graphql_authoring, "create_authoring_client", lambda *args, **kwargs: (object(), {})), \
            mock.patch.object(operator_errors, "require_operator_lane", lambda *args, **kwargs: None), \
            mock.patch.object(store.SearchDocumentWriter, "available", classmethod(lambda cls, tenant=None: context.writer)), \
            mock.patch("papyrus_content.search_document.backfill.rebuild", lambda client, writer, **kwargs: context.rebuilt.append(writer.prefix) or {}):
        _rebuild(context, f"rebuild --tenant {other} --kind stories --write")
        assert context.status == 2 and "fixed tenant" in context.out and context.rebuilt == [], context.out
        _rebuild(context, f"rebuild --tenant {own} --kind stories --write")
        assert context.status == 0 and context.rebuilt == ["search/v1/"], (context.out, context.rebuilt)


# --- the synthesised shared staging backend after its first deploy ---


def _tsx(*arguments: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["npx", "tsx", *arguments], cwd=REPO_ROOT, capture_output=True, text=True, timeout=1500, env={**os.environ, **(env or {})})


def _functions(context):
    for name, template in context.templates.items():
        for key, resource in (template.get("Resources") or {}).items():
            if resource["Type"] == "AWS::Lambda::Function":
                yield name, key, resource["Properties"], (resource["Properties"].get("Environment") or {}).get("Variables") or {}


@given("the shared staging backend is synthesised after its first deploy")
def _(context):
    folder = tempfile.TemporaryDirectory(prefix="papyrus-shared-search-")
    context.add_cleanup(folder.cleanup)
    environment = {name: value for name, value in os.environ.items() if name != "PAPYRUS_BOOTSTRAP_STAGE"}
    result = subprocess.run(["npx", "tsx", "scripts/synth-backend-with-options.mts", folder.name, json.dumps(SHARED_STAGING)], cwd=REPO_ROOT, capture_output=True, text=True,
                            timeout=1500, env=environment)
    assert result.returncode == 0, f"the shared staging backend did not synthesise: {result.stderr[-3000:]}"
    context.synth_dir = Path(folder.name)
    context.templates = {path.name: json.loads(path.read_text()) for path in context.synth_dir.glob("*.template.json")}


@then('the search document consumer reads the Item stream and knows the bucket and the tenancy mode "{mode}"')
def _(context, mode):
    consumers = [(name, properties, variables) for name, _, properties, variables in _functions(context)
                 if "search document" in str(properties.get("Description", "")) and "Item and Reference streams" in str(properties.get("Description", ""))]
    assert len(consumers) == 1, [name for name, _, _ in consumers]
    name, _, variables = consumers[0]
    assert variables.get(BUCKET_ENV) and variables.get(TENANCY_MODE_ENVIRONMENT_VARIABLE) == mode, variables
    assert variables.get(TENANT_ID_ENVIRONMENT_VARIABLE, "") == "", "a shared stack's consumer acts for no one tenant: each record names its own"
    mappings = [resource["Properties"] for resource in context.templates[name]["Resources"].values() if resource["Type"] == "AWS::Lambda::EventSourceMapping"]
    assert len(mappings) == 1 and mappings[0]["FunctionResponseTypes"] == ["ReportBatchItemFailures"], mappings
    assert "TableStreamArn" in json.dumps(mappings[0]["EventSourceArn"]) or "Item" in json.dumps(mappings[0]["EventSourceArn"]), mappings[0]["EventSourceArn"]


@then("the word index's consumer hands Reference batches to the consumer by its deployed name")
def _(context):
    carriers = [variables for _, _, _, variables in _functions(context) if "PAPYRUS_SEARCH_DOCUMENT_FUNCTION" in variables]
    assert len(carriers) == 1, len(carriers)
    named = carriers[0]["PAPYRUS_SEARCH_DOCUMENT_FUNCTION"]
    assert not isinstance(named, str), f"the shared tier renames every function, so a literal name ({named}) would name no function"


@then("content-actions gains no search document setting and no post-deploy build")
def _(context):
    holders = [key for _, key, properties, variables in _functions(context) if BUCKET_ENV in variables and "Item and Reference streams" not in str(properties.get("Description", ""))]
    assert holders == [], holders
    ensures = [key for template in context.templates.values() for key, resource in (template.get("Resources") or {}).items()
               if resource["Type"] == "AWS::CloudFormation::CustomResource" and resource["Properties"].get("Task") == "search-document-ensure"]
    assert ensures == [], ensures


@then("every function's environment is under the 3,500-byte budget")
def _(context):
    result = _tsx("scripts/lambda-environment-budget-probe.mts", "--templates", str(context.synth_dir))
    assert result.returncode == 0, result.stderr[-2000:]
    measured = json.loads([line for line in result.stdout.splitlines() if line.startswith("[")][-1])
    assert measured, "no function measured"
    over = [(entry["function"], entry["total"]) for entry in measured if entry["total"] > BUDGET]
    assert over == [], over
