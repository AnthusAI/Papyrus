import hashlib
import json

import boto3
import pytest

from ..command_registry import BY_PATH, BY_ROUTE, PARITY
from ..command_runner import InvalidArgument, Principal, StaffReads, ToolForbidden, run_command
from ..door_ops import b09
from ..door_ops.b09_test import AGENT, BUCKET, FakeStorage
from ..door_ops.door import ADMIN_DOOR, run_door
from ..door_ops.door_fakes import DoorWorld, door_event, person
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE
from ..tenant_context import build_event_tenant_context
from . import B09_corpora
from .audit import audit_captured

ADMIN_PERSON = Principal("staff", "ada@example.test")
EDITOR_PERSON = Principal("staff", "edie@example.test")
NO_GROUP_PERSON = Principal("staff", "noah@example.test")
ADMIN_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ada@example.test")
INSTRUCTION = {"onInstructionOf": "Ada", "quote": "Send the corpus"}
TO, FROM = "system corpora sync-to-cloud", "system corpora sync-from-cloud"
CHECK, BOOTSTRAP = "system corpora check-local", "system corpora bootstrap-worker"
CATALOG = json.dumps({"items": [{"id": 1}]})


class SiteWithTheRealAdminDoor:
    """A site whose token reaches ``adminOperation`` and the real frame and operations behind it, over an in-memory bucket."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, storage, identity=None):
        self.storage, self.identity, self.door_calls = storage, identity or person("ada", "admin"), []

    def list_records(self, model):
        return []

    def graphql(self, query, variables=None):
        assert "adminOperation(" in query, query
        self.door_calls.append(dict(variables))
        given = dict(variables)
        event = door_event(ADMIN_DOOR, given.pop("op"), given.pop("input"), identity=self.identity, request_id=given.pop("requestId"), **given)
        return {"adminOperation": json.dumps(run_door(ADMIN_DOOR, event, build_event_tenant_context(event), services=self.storage.world.services, log=self.storage.world.logged.append))}


@pytest.fixture(autouse=True)
def storage(monkeypatch, tmp_path):
    def refuse(*args, **kwargs):
        raise AssertionError("A moved verb reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PAPYRUS_DOOR_AUDIT_BUCKET", BUCKET)
    made = FakeStorage()
    made.world = DoorWorld()
    monkeypatch.setattr(b09, "corpus_store", lambda: made)

    def put(address, headers, source):
        key = address.split("signed.example.test/")[1]
        body = source if isinstance(source, bytes) else source.read_bytes()
        assert headers["x-amz-meta-sha256"] == hashlib.sha256(body).hexdigest()
        assert not ("If-None-Match" in headers and key in made.objects), "a new file's signed write would replace an object"
        made.add(key, body, hash_recorded=True)
        made.uploaded = [*getattr(made, "uploaded", []), key]

    monkeypatch.setattr(B09_corpora, "put_to_signed_link", put)
    monkeypatch.setattr(B09_corpora, "get_from_signed_link", lambda address: made.objects[address.split("signed.example.test/")[1]]["body"])
    made.folder = tmp_path / "corpora" / "mom"
    (tmp_path / "steering.yml").write_text(f"schemaVersion: 1\ncanonicalTopicSet: {{corpusKey: mom, classifierId: c}}\ncorpora:\n  - key: mom\n    path: {made.folder}\n"
                                           f"    s3Prefix: s3://{BUCKET}/corpora/mom/\n")
    made.config = str(tmp_path / "steering.yml")
    made.tmp = tmp_path
    return made


def write_local(storage, **files):
    for path, text in files.items():
        target = storage.folder / path.replace("__", "/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)


def run(principal, storage, words, *, through=None, site_admin=True, door_site=None, local_inputs=None, **arguments):
    staff = StaffReads(door_site or SiteWithTheRealAdminDoor(storage))
    staff.site_admin = site_admin
    staff.available_commands = frozenset({words})
    if through:
        staff.through = through
    if local_inputs:
        staff.local_inputs = local_inputs
    return run_command(principal, words, arguments, staff=staff)


def cli_to(storage, **arguments):
    return run(ADMIN_PERSON, storage, TO, through="cli", corpusKey="mom", config=storage.config, **arguments)


def hosted_to(storage, files, **arguments):
    return run(ADMIN_PERSON, storage, TO, corpusKey="mom", filesText=json.dumps(files), **arguments)


def test_the_four_verbs_are_admin_verbs_on_the_callers_token_with_the_flags_the_owner_named():
    for words, writes in ((TO, "writes"), (FROM, "writes"), (CHECK, "reads"), (BOOTSTRAP, "reads")):
        command = BY_ROUTE[BY_PATH[tuple(words.split())].route]
        assert command.writes == writes and PARITY.declarations[words].least_role == "admin" and PARITY.declarations[words].offered_on_shared_stack is False
    assert {"apply", "overwriteChanged", "filesText", "includeAnalysis"} <= set(BY_ROUTE[BY_PATH[tuple(TO.split())].route].optional)
    for words in (TO, FROM):
        optional = set(BY_ROUTE[BY_PATH[tuple(words.split())].route].optional)
        assert not optional & {"delete", "force", "bucket", "amplifyOutputs", "profile"}


@pytest.mark.parametrize("surface", ["cli", "hosted"])
def test_a_dry_run_is_the_default_lists_what_it_would_add_and_overwrite_and_writes_nothing(storage, surface):
    storage.add("corpora/mom/changed.md", b"old")
    storage.add("corpora/mom/same.md", b"alpha")
    files = {"new.md": "fresh", "changed.md": "new text", "same.md": "alpha"}
    write_local(storage, **files)
    answer = cli_to(storage, overwriteChanged=True) if surface == "cli" else hosted_to(storage, files, overwriteChanged=True)
    assert answer["text"].splitlines() == ["corpora\tsync-to-cloud\tcorpus\tmom", "corpora\tsync-to-cloud\tmode\tdry-run", "corpora\tsync-to-cloud\twould-add\tnew.md",
                                          "corpora\tsync-to-cloud\twould-overwrite\tchanged.md", "corpora\tsync-to-cloud\tunchanged\t1"] or "would-add\tnew.md" in answer["text"]
    assert "would-overwrite\tchanged.md" in answer["text"] and "\tdry-run\n" in answer["text"]
    assert set(storage.objects) == {"corpora/mom/changed.md", "corpora/mom/same.md"} and storage.links == [] and storage.objects["corpora/mom/changed.md"]["body"] == b"old"
    assert not [entry for entry in storage.calls if entry[0] == "put"]


def test_apply_adds_the_new_files_through_signed_links_from_the_folder_on_the_command_line(storage):
    write_local(storage, new__a="alpha", b="beta")
    storage.add("corpora/mom/remote-only.md", b"stays")
    answer = cli_to(storage, apply=True)
    assert "added\tb" in answer["text"] and "added\tnew/a" in answer["text"]
    assert storage.objects["corpora/mom/new/a"]["body"] == b"alpha" and storage.objects["corpora/mom/remote-only.md"]["body"] == b"stays"
    assert [link["seconds"] for link in storage.links] == [300, 300] and all(link["method"] == "put_object" for link in storage.links)


def test_apply_from_the_hosted_tools_sends_the_text_inline(storage):
    answer = hosted_to(storage, {"raw/a.md": "alpha"}, apply=True)
    assert "added\traw/a.md" in answer["text"] and storage.objects["corpora/mom/raw/a.md"]["body"] == b"alpha" and storage.links == []


@pytest.mark.parametrize("surface", ["cli", "hosted"])
def test_a_changed_file_stops_the_sync_before_anything_is_written_unless_the_flag_is_given(storage, surface):
    storage.add("corpora/mom/changed.md", b"old")
    files = {"new.md": "fresh", "changed.md": "new text"}
    write_local(storage, **files)
    send = (lambda **extra: cli_to(storage, apply=True, **extra)) if surface == "cli" else (lambda **extra: hosted_to(storage, files, apply=True, **extra))
    with pytest.raises((ValueError, InvalidArgument), match="differs.*nothing was written|content differs"):
        send()
    assert set(storage.objects) == {"corpora/mom/changed.md"} and storage.objects["corpora/mom/changed.md"]["body"] == b"old" and storage.links == []
    send(overwriteChanged=True)
    assert storage.objects["corpora/mom/changed.md"]["body"] == b"new text" and storage.objects["corpora/mom/new.md"]["body"] == b"fresh"


def test_a_sync_never_deletes_in_either_direction(storage):
    write_local(storage, **{"local-only.md": "mine"})
    storage.add("corpora/mom/remote-only.md", b"theirs")
    cli_to(storage, apply=True)
    run(ADMIN_PERSON, storage, FROM, through="cli", corpusKey="mom", config=storage.config, apply=True)
    assert storage.objects["corpora/mom/remote-only.md"]["body"] == b"theirs" and (storage.folder / "local-only.md").read_text() == "mine"
    assert (storage.folder / "remote-only.md").read_text() == "theirs" and storage.objects["corpora/mom/local-only.md"]["body"] == b"mine"


def test_the_analysis_folder_and_dot_ds_store_are_left_out_unless_asked(storage):
    write_local(storage, **{"analysis__x.json": "{}", "a.md": "alpha", ".DS_Store": "junk"})
    cli_to(storage, apply=True)
    assert set(storage.objects) == {"corpora/mom/a.md"}
    cli_to(storage, apply=True, includeAnalysis=True)
    assert set(storage.objects) == {"corpora/mom/a.md", "corpora/mom/analysis/x.json"}


def test_a_local_name_the_door_would_refuse_is_skipped_and_named(storage):
    write_local(storage, **{"fine.md": "ok", "has space.md": "no"})
    answer = cli_to(storage, apply=True)
    assert "skipped-name\thas space.md" in answer["text"] and set(storage.objects) == {"corpora/mom/fine.md"}


@pytest.mark.parametrize("path", ["../outside.md", "raw/../../x", "/abs.md", "a//b.md", "./a.md"])
def test_the_hosted_tools_cannot_name_a_path_outside_the_corpus_folder(storage, path):
    with pytest.raises(InvalidArgument, match="plain names"):
        hosted_to(storage, {path: "x"}, apply=True)
    assert storage.objects == {}


@pytest.mark.parametrize("flag, value", [("bucket", "elsewhere"), ("tenant", "other"), ("auth", "iam"), ("delete", True), ("force", True), ("site", "another"), ("prefix", "corpora/other/")])
def test_a_caller_cannot_name_a_bucket_a_tenant_a_prefix_or_ask_for_a_delete(storage, flag, value):
    with pytest.raises(InvalidArgument, match=f"Unknown argument: '{flag}'"):
        hosted_to(storage, {"a.md": "x"}, apply=True, **{flag: value})
    assert storage.objects == {}


@pytest.mark.parametrize("corpus_key", ["../other", "mom/../other", "a/b"])
def test_a_corpus_key_with_slashes_or_dots_is_made_a_plain_folder_name_and_never_leaves_the_corpus_folder(storage, corpus_key):
    run(ADMIN_PERSON, storage, TO, corpusKey=corpus_key, filesText=json.dumps({"a.md": "x"}), apply=True)
    [key] = storage.objects
    assert key.startswith("corpora/") and key.count("/") == 2 and ".." not in key and key.endswith("/a.md")


def test_the_command_line_files_flag_and_the_hosted_text_flag_send_the_same_files(storage):
    (storage.tmp / "files.json").write_text(json.dumps({"a.md": "alpha"}))
    run(ADMIN_PERSON, storage, TO, through="cli", corpusKey="mom", apply=True, local_inputs={"files": str(storage.tmp / "files.json")})
    assert storage.objects["corpora/mom/a.md"]["body"] == b"alpha"


def test_a_hosted_call_with_no_files_or_with_a_config_path_is_refused(storage):
    with pytest.raises(InvalidArgument, match="no folder to read"):
        run(ADMIN_PERSON, storage, TO, corpusKey="mom")
    with pytest.raises(InvalidArgument, match="--config is a file on your machine"):
        run(ADMIN_PERSON, storage, FROM, corpusKey="mom", config="/etc/steering.yml")


def test_apply_and_dry_run_together_are_refused(storage):
    with pytest.raises(ValueError, match="cannot be given together"):
        cli_to(storage, apply=True, dryRun=True)


def test_from_cloud_on_the_command_line_adds_the_missing_files_and_refuses_a_changed_local_one(storage):
    storage.add("corpora/mom/new.md", b"fresh")
    storage.add("corpora/mom/changed.md", b"theirs")
    write_local(storage, **{"changed.md": "mine"})
    args = dict(through="cli", corpusKey="mom", config=storage.config)
    dry = run(ADMIN_PERSON, storage, FROM, **args)
    assert "would-add\tnew.md" in dry["text"] and "changed-refused\tchanged.md" in dry["text"] and not (storage.folder / "new.md").exists()
    with pytest.raises(ValueError, match="content differs"):
        run(ADMIN_PERSON, storage, FROM, apply=True, **args)
    assert not (storage.folder / "new.md").exists() and (storage.folder / "changed.md").read_text() == "mine"
    run(ADMIN_PERSON, storage, FROM, apply=True, overwriteChanged=True, **args)
    assert (storage.folder / "new.md").read_text() == "fresh" and (storage.folder / "changed.md").read_text() == "theirs"


def test_from_cloud_on_the_hosted_tools_lists_and_then_gives_signed_links_and_small_text(storage):
    for number in range(30):
        storage.add(f"corpora/mom/f{number:02}.md", f"text {number}".encode())
    dry = run(ADMIN_PERSON, storage, FROM, corpusKey="mom")
    assert dry["text"].count("would-fetch") == 30 and storage.links == []
    answer = run(ADMIN_PERSON, storage, FROM, corpusKey="mom", apply=True, json=True)["json"]
    assert len(answer["files"]) == B09_corpora.HOSTED_FILES_PER_CALL and answer["next"] == "f24.md"
    assert answer["files"][0]["text"] == "text 0" and answer["files"][0]["url"].startswith("https://signed.example.test/") and {link["seconds"] for link in storage.links} == {300}
    following = run(ADMIN_PERSON, storage, FROM, corpusKey="mom", apply=True, json=True, after="f24.md")["json"]
    assert [entry["path"] for entry in following["files"]] == [f"f{number:02}.md" for number in range(25, 30)] and following["next"] is None


@pytest.mark.parametrize("principal", [EDITOR_PERSON, NO_GROUP_PERSON])
@pytest.mark.parametrize("words, arguments", [(TO, {"filesText": "{}"}), (FROM, {}), (CHECK, {}), (BOOTSTRAP, {})])
def test_an_editor_and_an_account_in_no_group_are_refused_and_nothing_is_touched(storage, principal, words, arguments):
    with pytest.raises(ToolForbidden, match="admin group"):
        run(principal, storage, words, site_admin=False, corpusKey="mom", **({"apply": True} if words in (TO, FROM) else {}), **arguments)
    assert storage.calls == [] and storage.objects == {}


def test_the_door_itself_refuses_an_editors_token_even_when_the_gate_is_passed(storage):
    site = SiteWithTheRealAdminDoor(storage, person("edie", "editor"))
    with pytest.raises(ToolForbidden, match="Only a site's editors and admins|not authorized|admin"):
        run(ADMIN_PERSON, storage, TO, door_site=site, corpusKey="mom", filesText=json.dumps({"a.md": "x"}), apply=True)
    assert storage.objects == {} and storage.calls == []


def test_an_agent_quotes_whose_instruction_it_followed_and_the_record_names_the_person_and_the_agent(storage):
    with pytest.raises(InvalidArgument, match="quotes whose instruction"):
        run(ADMIN_AGENT, storage, TO, corpusKey="mom", filesText=json.dumps({"a.md": "x"}), apply=True)
    assert storage.objects == {}
    with audit_captured() as records:
        run(ADMIN_AGENT, storage, TO, corpusKey="mom", filesText=json.dumps({"a.md": "x"}), apply=True, **INSTRUCTION)
    [record] = records
    assert (record["person"], record["agentSubject"], record["onInstructionOf"], record["outcome"]) == ("ada@example.test", "agent-1", "Ada", "done")
    started = next(entry for key, entry in storage.world.records.items() if key.endswith("/started.json") and entry["operation"] == "corpora.put_inline")
    assert (started["callerLabel"], started["actorKind"], started["quote"]) == ("ada@example.test", "agent", "Send the corpus")


def write_catalog(storage, body=CATALOG):
    write_local(storage, **{"metadata__catalog.json": body})
    storage.add("corpora/mom/metadata/catalog.json", body.encode())


@pytest.mark.parametrize("words", [CHECK, BOOTSTRAP])
def test_the_checks_read_the_catalog_in_storage_through_the_door_and_the_local_folder_on_the_command_line(storage, words):
    write_catalog(storage)
    answer = run(ADMIN_PERSON, storage, words, through="cli", local_inputs={"config": storage.config}, json=True)["json"]
    status = answer["corpora"][0]
    assert status["s3"]["exists"] and status["s3"]["items"] == 1 and status["local"]["exists"] and status["local"]["sha256"] == status["s3"]["sha256"]
    assert status["target"] == {"endpoint": "https://api.example.test/graphql", "expectedBucket": BUCKET, "configuredBucket": BUCKET, "ok": True}
    assert "local_not_synced_to_s3" not in status["issues"] and "missing_local_catalog" not in status["issues"]


@pytest.mark.parametrize("words", [CHECK, BOOTSTRAP])
def test_the_hosted_checks_judge_storage_and_say_the_local_folder_was_not_checked(storage, words):
    write_catalog(storage)
    status = run(ADMIN_PERSON, storage, words, corpusKey="mom", json=True)["json"]["corpora"][0]
    assert status["local"]["checked"] is False and "not checked" in status["local"]["path"] and status["s3"]["items"] == 1
    assert "missing_local_catalog" not in status["issues"]
    text = run(ADMIN_PERSON, storage, words, corpusKey="mom", configText=open(storage.config).read())["text"]
    assert "not checked" in text and "mom" in text


def test_a_bucket_in_the_config_that_is_not_the_sites_is_reported_as_a_mismatch_and_changes_nothing(storage):
    write_catalog(storage)
    text = open(storage.config).read().replace(BUCKET, "another-bucket")
    (storage.tmp / "other.yml").write_text(text)
    status = run(ADMIN_PERSON, storage, CHECK, through="cli", local_inputs={"config": str(storage.tmp / "other.yml")}, json=True)["json"]["corpora"][0]
    assert status["target"]["ok"] is False and "wrong_bucket_for_endpoint" in status["issues"]
    assert not [entry for entry in storage.calls if entry[0] == "put"]


def test_a_missing_catalog_is_reported_the_way_it_always_was(storage):
    status = run(ADMIN_PERSON, storage, CHECK, corpusKey="mom", json=True)["json"]["corpora"][0]
    assert status["s3"]["exists"] is False and "missing_s3_catalog" in status["issues"]


def test_a_backend_without_the_admin_door_is_named_plainly(storage):
    from ..command_runner import ToolError
    from ..operator_errors import GraphQLRequestError

    class SiteWithoutTheDoor(SiteWithTheRealAdminDoor):
        def graphql(self, query, variables=None):
            raise GraphQLRequestError("Validation error of type FieldUndefined: Field 'adminOperation' in type 'Mutation' is undefined")

    with pytest.raises(ToolError, match="does not have the admin door yet"):
        run(ADMIN_PERSON, storage, TO, door_site=SiteWithoutTheDoor(storage), corpusKey="mom", filesText=json.dumps({"a.md": "x"}))
