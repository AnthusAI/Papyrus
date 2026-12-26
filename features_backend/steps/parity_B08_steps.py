"""Steps for features_backend/site/parity-b08.feature: the B08 verbs through run_command with a fake site that enforces the group rules. No network, login or AWS."""
import json
import tempfile
from pathlib import Path
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient
from papyrus_content.markus_import import DirMediaStore
from papyrus_content.parity import B08
from papyrus_content.parity.audit import AUDIT_SINKS
from procedures.newsroom.tests.test_tenancy import InMemoryGraphQLBackend

ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_PERSON = Principal("staff", "ed@example.test")
NO_GROUP_PERSON = Principal("staff", "noah@example.test")
VERB_WORDS = frozenset({B08.START_REBUILD_WORDS, B08.IMPORT_MARKUS_WORDS, B08.EXPORT_PUBLISHED_WORDS})


class ItemsBackend(InMemoryGraphQLBackend):
    def _read(self, field, variables):
        if field == "listItems":
            return {"items": [dict(row) for row in self.tables.get("Item", {}).values()], "nextToken": None}
        return super()._read(field, variables)


class SiteThatEnforcesTheGroupRules(PapyrusGraphQLAuthoringClient):
    def __init__(self, groups):
        super().__init__(endpoint="https://api.example.test/graphql", header_factory=lambda payload: {}, tenant_id="alpha")
        self.backend, self.groups, self.builds = ItemsBackend(), groups, 0

    def graphql(self, query, variables=None):
        if "requestStagingBuild(" in query:
            self.builds += 1
            return {"requestStagingBuild": json.dumps({"ok": True, "build": {"started": True, "jobId": "7"}})}
        return self.backend(query, variables)


def _site(context, groups):
    context.b08_site = SiteThatEnforcesTheGroupRules(groups)
    context.b08_records, context.b08_refusal = [], None
    folder = Path(tempfile.mkdtemp())
    context.b08_folder = folder
    AUDIT_SINKS.append(context.b08_records.append)
    context.add_cleanup(lambda: AUDIT_SINKS.remove(context.b08_records.append))
    patches = [mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS.")) for name in ("client", "resource", "Session")]
    patches += [mock.patch.object(B08, "media_store_for_the_caller", lambda bucket: DirMediaStore(folder / "bucket")),
                mock.patch.dict("os.environ", {"PAPYRUS_GRAPHQL_AUTH": "user", "PAPYRUS_MEDIA_BUCKET": "example-media"})]
    for patch in patches:
        patch.start()
        context.add_cleanup(patch.stop)


def _run(context, principal, words, *, through=None, **arguments):
    staff = StaffReads(context.b08_site)
    staff.site_admin = "admin" in context.b08_site.groups
    staff.available_commands = VERB_WORDS
    if through:
        staff.through = through
    try:
        return run_command(principal, words, arguments, staff=staff)
    except (ToolForbidden, InvalidArgument) as error:
        context.b08_refusal = str(error)


def _folder(context, title):
    content = context.b08_folder / "content"
    (content / "articles").mkdir(parents=True, exist_ok=True)
    (content / "articles" / "hello.md").write_text(f"---\ntitle: {title}\n---\nBody of the hello article.\n", encoding="utf-8")
    return str(content)


@given("a B08 site with an admin signed in")
def step_admin(context):
    _site(context, ["admin"])


@given("a B08 site with an editor signed in")
def step_editor(context):
    _site(context, ["editor"])


@given("a B08 site with an account in no group signed in")
def step_no_group(context):
    _site(context, [])


@when("a B08 admin starts the staging build from the command line and from the hosted tools")
def step_start_both(context):
    context.b08_answers = [_run(context, ADMIN_PERSON, B08.START_REBUILD_WORDS, through=through, staging=True) for through in ("cli", None)]


@when("a B08 editor starts the staging build from the hosted tools")
def step_editor_start(context):
    _run(context, EDITOR_PERSON, B08.START_REBUILD_WORDS, staging=True)


@when("a B08 account in no group imports a folder from the command line")
def step_no_group_import(context):
    _run(context, NO_GROUP_PERSON, B08.IMPORT_MARKUS_WORDS, through="cli", contentDir=_folder(context, "First"))


@when('a B08 admin imports a folder titled "{first}", then the same Story titled "{second}" without replace')
def step_import_twice(context, first, second):
    for title in (first, second):
        _run(context, ADMIN_PERSON, B08.IMPORT_MARKUS_WORDS, through="cli", contentDir=_folder(context, title))


@when("a B08 admin imports a folder from the hosted tools")
def step_hosted_import(context):
    _run(context, ADMIN_PERSON, B08.IMPORT_MARKUS_WORDS, contentDir=_folder(context, "First"), bundleText=json.dumps({"files": {"a.md": "x"}}))


@when('a B08 admin imports the files of a folder titled "{title}" as bundle text from the hosted tools')
def step_hosted_bundle_import(context, title):
    files = {"articles/hello.md": f"---\ntitle: {title}\n---\nBody of the hello article.\n"}
    _run(context, ADMIN_PERSON, B08.IMPORT_MARKUS_WORDS, bundleText=json.dumps({"files": files}))


@when('a B08 admin imports a folder titled "{title}" from the command line')
def step_cli_import(context, title):
    _run(context, ADMIN_PERSON, B08.IMPORT_MARKUS_WORDS, through="cli", contentDir=_folder(context, title))


@when("a B08 admin exports the items from the hosted tools")
def step_hosted_export(context):
    context.b08_export = _run(context, ADMIN_PERSON, B08.EXPORT_PUBLISHED_WORDS, drafts=True)


@then('the B08 export answer carries "{path}" with the text "{text}"')
def step_export_carries(context, path, text):
    files = json.loads(context.b08_export["bundle"])["files"]
    assert text in files[path], files


@then('both B08 answers are the same and name the job "{job}"')
def step_same(context, job):
    first, second = context.b08_answers
    assert first == second and json.loads(first["text"])["jobId"] == job, context.b08_answers


@then('the B08 site started a build twice and the audit record names "{person}"')
def step_twice(context, person):
    assert context.b08_site.builds == 2 and context.b08_records[-1]["person"] == person and context.b08_records[-1]["outcome"] == "done", context.b08_records


@then("the B08 site started no build")
def step_none(context):
    assert context.b08_site.builds == 0


@then('the B08 call is refused mentioning "{text}"')
def step_refused(context, text):
    assert context.b08_refusal and text in context.b08_refusal, context.b08_refusal


@then('the B08 site holds the Story titled "{title}"')
def step_holds(context, title):
    titles = [row.get("title") for row in context.b08_site.backend.tables["Item"].values() if row.get("slug") == "hello"]
    assert titles == [title], titles
