"""Steps for features_backend/knowledge/parity-b09-corpora.feature: the real verbs through run_command, against the admin door's real frame and operations on an in-memory bucket. No network, login or AWS."""
import json
import tempfile
from pathlib import Path
from unittest import mock

import boto3
from behave import given, then, when

from papyrus_content.command_runner import InvalidArgument, StaffReads, ToolForbidden, run_command
from papyrus_content.door_ops import b09
from papyrus_content.door_ops.b09_test import BUCKET, FakeStorage
from papyrus_content.door_ops.door_fakes import DoorWorld
from papyrus_content.parity import B09_corpora
from papyrus_content.parity.B09_corpora_test import (
    ADMIN_AGENT, ADMIN_PERSON, BOOTSTRAP, CATALOG, CHECK, EDITOR_PERSON, FROM, INSTRUCTION, NO_GROUP_PERSON, TO, SiteWithTheRealAdminDoor,
)

CALLERS = {"editor": EDITOR_PERSON, "account with no group": NO_GROUP_PERSON}
HELD_BEFORE = "the B09 storage holds only what it held before"


def _until_the_scenario_ends(context, patch):
    patch.start()
    context.add_cleanup(patch.stop)


def _site(context):
    storage = FakeStorage()
    storage.world = DoorWorld()
    folder = tempfile.TemporaryDirectory()
    context.add_cleanup(folder.cleanup)
    root = Path(folder.name)
    storage.folder = root / "corpora" / "mom"
    storage.config = str(root / "steering.yml")
    Path(storage.config).write_text(f"schemaVersion: 1\ncanonicalTopicSet: {{corpusKey: mom, classifierId: c}}\ncorpora:\n  - key: mom\n    path: {storage.folder}\n    s3Prefix: s3://{BUCKET}/corpora/mom/\n")

    def put(address, headers, source):
        body = source if isinstance(source, bytes) else source.read_bytes()
        storage.add(address.split("signed.example.test/")[1], body, hash_recorded=True)

    for name in ("client", "resource", "Session"):
        _until_the_scenario_ends(context, mock.patch.object(boto3, name, side_effect=AssertionError("A moved verb reached AWS.")))
    _until_the_scenario_ends(context, mock.patch.dict("os.environ", {"PAPYRUS_DOOR_AUDIT_BUCKET": BUCKET}))
    _until_the_scenario_ends(context, mock.patch.object(b09, "corpus_store", lambda: storage))
    _until_the_scenario_ends(context, mock.patch.object(B09_corpora, "put_to_signed_link", put))
    _until_the_scenario_ends(context, mock.patch.object(B09_corpora, "get_from_signed_link", lambda address: storage.objects[address.split("signed.example.test/")[1]]["body"]))
    context.b09_storage, context.b09_answer, context.b09_refusal = storage, None, None
    context.b09_before = {}


def _write_local(storage, path, text):
    target = storage.folder / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)


def _remember(context):
    context.b09_before = {key: entry["body"] for key, entry in context.b09_storage.objects.items()}


def _call(context, words, *, principal=ADMIN_PERSON, through=None, site_admin=True, **arguments):
    staff = StaffReads(SiteWithTheRealAdminDoor(context.b09_storage))
    staff.site_admin = site_admin
    staff.available_commands = frozenset({words})
    if through:
        staff.through = through
    context.b09_answer = context.b09_refusal = None
    try:
        context.b09_answer = run_command(principal, words, arguments, staff=staff)
    except (ToolForbidden, InvalidArgument, ValueError) as error:
        context.b09_refusal = str(error)


@given("a B09 corpus with a new file, a changed file and an unchanged file")
def step_three_files(context):
    _site(context)
    storage = context.b09_storage
    storage.add("corpora/mom/changed.md", b"old")
    storage.add("corpora/mom/same.md", b"alpha")
    storage.add("corpora/mom/only-in-storage.md", b"kept")
    for path, text in (("new.md", "fresh"), ("changed.md", "new text"), ("same.md", "alpha")):
        _write_local(storage, path, text)
    _remember(context)


@given("a B09 empty corpus in storage")
def step_empty(context):
    _site(context)
    _remember(context)


@given("a B09 corpus in storage with a file that differs from the local one")
def step_differs(context):
    _site(context)
    context.b09_storage.add("corpora/mom/changed.md", b"theirs")
    _write_local(context.b09_storage, "changed.md", "mine")
    _remember(context)


@given("a B09 corpus whose catalog is in storage and in the local folder")
def step_catalog(context):
    _site(context)
    _write_local(context.b09_storage, "metadata/catalog.json", CATALOG)
    context.b09_storage.add("corpora/mom/metadata/catalog.json", CATALOG.encode())


@when("a B09 admin syncs to the cloud from the command line without --apply")
def step_dry_run(context):
    _call(context, TO, through="cli", corpusKey="mom", config=context.b09_storage.config)


@when("a B09 admin syncs to the cloud from the command line with --apply")
def step_apply(context):
    _call(context, TO, through="cli", corpusKey="mom", config=context.b09_storage.config, apply=True)


@when("a B09 admin syncs to the cloud from the command line with --apply and --overwrite-changed")
def step_overwrite(context):
    _call(context, TO, through="cli", corpusKey="mom", config=context.b09_storage.config, apply=True, overwriteChanged=True)


@when("a B09 admin syncs the text of one file to the cloud from the hosted tools with --apply")
def step_hosted_apply(context):
    _call(context, TO, corpusKey="mom", filesText=json.dumps({"raw/a.md": "alpha"}), apply=True)


@when('a B09 admin asks the hosted tools to sync a file named "{path}"')
def step_odd_path(context, path):
    _call(context, TO, corpusKey="mom", filesText=json.dumps({path: "x"}), apply=True)


@when("a B09 admin asks the hosted tools to sync naming a bucket")
def step_bucket(context):
    _call(context, TO, corpusKey="mom", filesText=json.dumps({"a.md": "x"}), apply=True, bucket="elsewhere")


@when("a B09 admin syncs from the cloud on the command line with --apply")
def step_from_cloud(context):
    _call(context, FROM, through="cli", corpusKey="mom", config=context.b09_storage.config, apply=True)


@when("a B09 non-admin {role} syncs the text of one file to the cloud from the hosted tools with --apply")
def step_non_admin(context, role):
    _call(context, TO, principal=CALLERS[role], site_admin=False, corpusKey="mom", filesText=json.dumps({"a.md": "x"}), apply=True)


@when("a B09 admin's agent syncs the text of one file without quoting anyone")
def step_agent(context):
    _call(context, TO, principal=ADMIN_AGENT, corpusKey="mom", filesText=json.dumps({"a.md": "x"}), apply=True)


@when("a B09 admin checks the corpus from the command line")
def step_check_cli(context):
    from papyrus_content.parity.B09_corpora_test import run

    context.b09_answer = run(ADMIN_PERSON, context.b09_storage, CHECK, through="cli", local_inputs={"config": context.b09_storage.config}, json=True)["json"]["corpora"][0]


@when("a B09 admin checks the corpus from the hosted tools")
def step_check_hosted(context):
    from papyrus_content.parity.B09_corpora_test import run

    context.b09_answer = run(ADMIN_PERSON, context.b09_storage, CHECK, corpusKey="mom", json=True)["json"]["corpora"][0]


@then("the B09 answer lists the new file as would-add and the changed file as refused")
def step_lists(context):
    text = context.b09_answer["text"]
    assert "would-add\tnew.md" in text and "changed-refused\tchanged.md" in text and "\tdry-run\n" in text, text


@then("the B09 storage holds only what it held before")
def step_unchanged(context):
    assert {key: entry["body"] for key, entry in context.b09_storage.objects.items()} == context.b09_before
    assert context.b09_storage.links == [] or context.b09_refusal is None


@then('the B09 call is refused with "{text}"')
def step_refused(context, text):
    assert context.b09_refusal and text in context.b09_refusal, context.b09_refusal


@then("the B09 storage holds the new text of the changed file and the new file")
def step_replaced(context):
    objects = context.b09_storage.objects
    assert objects["corpora/mom/changed.md"]["body"] == b"new text" and objects["corpora/mom/new.md"]["body"] == b"fresh"


@then("the B09 storage still holds the file that only it had")
def step_kept(context):
    assert context.b09_storage.objects["corpora/mom/only-in-storage.md"]["body"] == b"kept"


@then("the B09 storage holds that file")
def step_holds(context):
    assert context.b09_storage.objects["corpora/mom/raw/a.md"]["body"] == b"alpha"


@then("the B09 local file is unchanged")
def step_local_unchanged(context):
    assert (context.b09_storage.folder / "changed.md").read_text() == "mine"


@then("the B09 check says the catalog in storage has 1 item and the local folder matches")
def step_check_matches(context):
    status = context.b09_answer
    assert status["s3"]["items"] == 1 and status["local"]["exists"] and status["local"]["sha256"] == status["s3"]["sha256"] and "local_not_synced_to_s3" not in status["issues"]


@then("the B09 check says the catalog in storage has 1 item and the local folder was not checked")
def step_check_hosted_says(context):
    status = context.b09_answer
    assert status["s3"]["items"] == 1 and status["local"]["checked"] is False and "not checked" in status["local"]["path"]
