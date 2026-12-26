from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import boto3
import pytest
from botocore.exceptions import ClientError

from . import b09
from .door import ADMIN_DOOR, STAFF_DOOR, run_door
from .door_fakes import DoorWorld, door_event, person, set_shared_stack
from ..tenant_context import build_event_tenant_context

ADMIN_PERSON, EDITOR_PERSON = person("ada", "admin"), person("edie", "editor")
AGENT = {"actorKind": "agent", "onInstructionOf": "Ada", "quote": "Send the corpus"}
BUCKET = "example-media-bucket"


def digest(body: bytes) -> dict:
    return {"sha256": hashlib.sha256(body).hexdigest(), "md5": hashlib.md5(body).hexdigest(), "size": len(body)}


class FakeStorage:
    """The door's own S3 client: a bucket in memory that keeps every call it is asked, and a presigner that signs nothing."""

    def __init__(self):
        self.objects: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.links: list[dict] = []

    def add(self, key, body: bytes, *, hash_recorded=False, multipart=False):
        self.objects[key] = {"body": body, "metadata": {"sha256": hashlib.sha256(body).hexdigest()} if hash_recorded else {}, "etag": "abc-2" if multipart else hashlib.md5(body).hexdigest()}

    def list_objects_v2(self, *, Bucket, Prefix, MaxKeys=1000, StartAfter=""):
        self.calls.append(("list", Bucket, Prefix))
        keys = sorted(key for key in self.objects if key.startswith(Prefix) and key > StartAfter)
        return {"Contents": [{"Key": key, "Size": len(self.objects[key]["body"]), "ETag": f'"{self.objects[key]["etag"]}"'} for key in keys[:MaxKeys]], "IsTruncated": len(keys) > MaxKeys}

    def head_object(self, *, Bucket, Key):
        self.calls.append(("head", Bucket, Key))
        return {"Metadata": self.objects[Key]["metadata"]}

    def get_object(self, *, Bucket, Key):
        self.calls.append(("get", Bucket, Key))
        return {"Body": SimpleNamespace(read=lambda: self.objects[Key]["body"])}

    def put_object(self, *, Bucket, Key, Body, Metadata, IfNoneMatch=None):
        self.calls.append(("put", Bucket, Key))
        if IfNoneMatch and Key in self.objects:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        self.add(Key, Body, hash_recorded=True)

    def generate_presigned_url(self, ClientMethod, *, Params, ExpiresIn, HttpMethod=None):
        self.links.append({"method": ClientMethod, "params": Params, "seconds": ExpiresIn})
        return f"https://signed.example.test/{Params['Key']}"


@pytest.fixture()
def storage(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("The caller's process reached AWS.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in ("PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    set_shared_stack(monkeypatch, False)
    monkeypatch.setenv("PAPYRUS_DOOR_AUDIT_BUCKET", BUCKET)
    made = FakeStorage()
    made.world = DoorWorld()
    monkeypatch.setattr(b09, "corpus_store", lambda: made)
    return made


def call(storage, operation, fields, *, identity=ADMIN_PERSON, door=ADMIN_DOOR, request="request-0001", **arguments):
    arguments.setdefault("actorKind", "person")
    event = door_event(door, operation, fields, identity=identity, request_id=request, **arguments)
    return run_door(door, event, build_event_tenant_context(event), services=storage.world.services, log=storage.world.logged.append)


def manifest(**files: bytes) -> str:
    return json.dumps({path: digest(body) for path, body in files.items()})


def test_a_listing_names_the_corpus_files_by_their_path_inside_the_corpus(storage):
    storage.add("corpora/mom/raw/a.md", b"alpha")
    storage.add("corpora/mom/metadata/catalog.json", b"{}")
    storage.add("corpora/other/raw/b.md", b"beta")
    answer = call(storage, "corpora.list", {"corpusKey": "mom"})
    assert [entry["path"] for entry in answer["result"]["files"]] == ["metadata/catalog.json", "raw/a.md"] and answer["result"]["truncated"] is False
    assert {entry[1] for entry in storage.calls} == {BUCKET}


def test_the_bucket_and_the_tenant_prefix_are_never_the_callers(storage):
    storage.add("corpora/mom/raw/a.md", b"alpha")
    for field in ("bucket", "tenantId", "prefix", "key"):
        answer = call(storage, "corpora.list", {"corpusKey": "mom", field: "elsewhere"}, request=f"request-{field}")
        assert answer["error"] == "invalid_input"
    assert storage.calls == []


@pytest.mark.parametrize("corpus_key", ["../mom", "mom/..", "a/b", ".hidden", "a..b", "", "x" * 101])
def test_a_corpus_key_that_could_name_another_folder_is_refused(storage, corpus_key):
    assert call(storage, "corpora.list", {"corpusKey": corpus_key})["ok"] is False
    assert storage.calls == []


@pytest.mark.parametrize("path", ["../outside.md", "raw/../../x", "/raw/a.md", "raw//a.md", "./a.md", "raw/./a.md", "raw\\a.md", "a/" * 11 + "b", "..", ".hidden", "raw/a md", "x" * 501, "raw/%2e%2e/a"])
def test_a_path_with_dot_segments_or_odd_characters_is_refused_everywhere(storage, path):
    storage.add("corpora/mom/raw/a.md", b"alpha")
    body = b"new"
    for operation, fields in (("corpora.compare", {"files": manifest(**{path: body})}), ("corpora.upload_links", {"files": manifest(**{path: body})}),
                              ("corpora.put_inline", {"files": json.dumps({path: "text"})}), ("corpora.download", {"paths": json.dumps([path])}), ("corpora.list", {"after": path})):
        answer = call(storage, operation, {"corpusKey": "mom", **fields}, request=f"request-{operation}", **AGENT)
        assert answer["error"] == "invalid_input", operation
    assert not any(entry[0] in ("put", "get", "head") for entry in storage.calls) and storage.links == []


def test_compare_says_absent_same_or_different_without_reading_what_an_equal_etag_proves(storage):
    storage.add("corpora/mom/same.md", b"alpha")
    storage.add("corpora/mom/different.md", b"alpha")
    answer = call(storage, "corpora.compare", {"corpusKey": "mom", "files": manifest(**{"same.md": b"alpha", "different.md": b"gammas", "absent.md": b"x"})})
    assert answer["result"]["results"] == {"same.md": "same", "different.md": "different", "absent.md": "absent"}
    assert [entry for entry in storage.calls if entry[0] in ("get", "head")] == []


def test_compare_uses_the_recorded_hash_then_a_small_read_and_otherwise_says_unknown(storage):
    storage.add("corpora/mom/recorded.md", b"alpha", hash_recorded=True, multipart=True)
    storage.add("corpora/mom/legacy.md", b"alpha", multipart=True)
    storage.add("corpora/mom/huge.md", b"a" * (b09.HASH_READ_FILE_BYTES + 1), multipart=True)
    wanted = {"recorded.md": b"alpha", "legacy.md": b"alpha", "huge.md": b"a" * (b09.HASH_READ_FILE_BYTES + 1)}
    answer = call(storage, "corpora.compare", {"corpusKey": "mom", "files": manifest(**wanted)})
    assert answer["result"]["results"] == {"recorded.md": "same", "legacy.md": "same", "huge.md": "unknown"}
    assert ("get", BUCKET, "corpora/mom/recorded.md") not in storage.calls and ("get", BUCKET, "corpora/mom/legacy.md") in storage.calls


def test_the_catalog_of_a_corpus_is_read_whole_and_summed_up(storage):
    body = json.dumps({"items": [{"id": 1}, {"id": 2}]}).encode()
    storage.add("corpora/mom/metadata/catalog.json", body)
    answer = call(storage, "corpora.catalog", {"corpusKey": "mom"})["result"]
    assert (answer["exists"], answer["items"], answer["bytes"], answer["sha256"], answer["bucket"]) == (True, 2, len(body), hashlib.sha256(body).hexdigest(), BUCKET)
    assert call(storage, "corpora.catalog", {"corpusKey": "none"}, request="request-0002")["result"]["exists"] is False


def test_a_download_gives_one_signed_link_of_five_minutes_for_each_file_and_small_text_inline_on_request(storage):
    storage.add("corpora/mom/raw/a.md", b"alpha")
    storage.add("corpora/mom/raw/big.bin", b"x" * (b09.INLINE_FILE_BYTES + 1))
    answer = call(storage, "corpora.download", {"corpusKey": "mom", "paths": json.dumps(["raw/a.md", "raw/big.bin", "raw/none.md"]), "inline": "yes"})["result"]
    assert answer["files"]["raw/a.md"]["text"] == "alpha" and "text" not in answer["files"]["raw/big.bin"] and answer["files"]["raw/none.md"] == {"state": "absent"}
    assert [(link["method"], link["params"]["Key"], link["seconds"]) for link in storage.links] == [("get_object", "corpora/mom/raw/a.md", 300), ("get_object", "corpora/mom/raw/big.bin", 300)]
    plain = call(storage, "corpora.download", {"corpusKey": "mom", "paths": json.dumps(["raw/a.md"])}, request="request-0002")["result"]
    assert "text" not in plain["files"]["raw/a.md"]


def test_upload_links_are_given_for_new_files_only_and_a_changed_file_is_refused_without_the_flag(storage):
    storage.add("corpora/mom/changed.md", b"old")
    storage.add("corpora/mom/same.md", b"alpha")
    files = manifest(**{"new.md": b"fresh", "changed.md": b"new text", "same.md": b"alpha"})
    answer = call(storage, "corpora.upload_links", {"corpusKey": "mom", "files": files}, **AGENT)["result"]["files"]
    assert {path: entry["state"] for path, entry in answer.items()} == {"new.md": "new", "changed.md": "changed", "same.md": "unchanged"}
    assert [(link["method"], link["params"]["Key"], link["seconds"], link["params"]["IfNoneMatch"]) for link in storage.links] == [("put_object", "corpora/mom/new.md", 300, "*")]
    assert answer["new.md"]["headers"]["If-None-Match"] == "*" and "url" not in answer["changed.md"] and storage.objects["corpora/mom/changed.md"]["body"] == b"old"


def test_the_flag_allows_a_changed_file_and_an_unverifiable_one_counts_as_changed_without_it(storage):
    storage.add("corpora/mom/huge.md", b"a" * (b09.HASH_READ_FILE_BYTES + 1), multipart=True)
    files = manifest(**{"huge.md": b"a" * (b09.HASH_READ_FILE_BYTES + 1)})
    refused = call(storage, "corpora.upload_links", {"corpusKey": "mom", "files": files}, **AGENT)["result"]["files"]["huge.md"]
    assert refused["state"] == "unverified" and storage.links == []
    allowed = call(storage, "corpora.upload_links", {"corpusKey": "mom", "files": files, "overwriteChanged": "yes"}, request="request-0002", **AGENT)["result"]["files"]["huge.md"]
    assert allowed["state"] == "overwrite" and "IfNoneMatch" not in storage.links[0]["params"]


def test_inline_files_are_added_never_replaced_and_the_audit_names_the_agent(storage):
    storage.add("corpora/mom/changed.md", b"old")
    answer = call(storage, "corpora.put_inline", {"corpusKey": "mom", "files": json.dumps({"new.md": "fresh", "changed.md": "new text"})}, **AGENT)["result"]["files"]
    assert {path: entry["state"] for path, entry in answer.items()} == {"new.md": "new", "changed.md": "changed"}
    assert storage.objects["corpora/mom/new.md"]["body"] == b"fresh" and storage.objects["corpora/mom/changed.md"]["body"] == b"old"
    started = next(record for key, record in storage.world.records.items() if key.endswith("/started.json"))
    assert (started["actorKind"], started["onInstructionOf"], started["quote"], started["effect"]) == ("agent", "Ada", "Send the corpus", "write")
    assert "fresh" not in json.dumps(storage.world.records)
    again = call(storage, "corpora.put_inline", {"corpusKey": "mom", "files": json.dumps({"changed.md": "new text"}), "overwriteChanged": "yes"}, request="request-0002", **AGENT)
    assert again["result"]["files"]["changed.md"]["state"] == "overwrite" and storage.objects["corpora/mom/changed.md"]["body"] == b"new text"


def test_a_file_that_appears_between_the_check_and_the_write_is_not_replaced(storage, monkeypatch):
    monkeypatch.setattr(b09, "write_decision", lambda *arguments: (storage.add("corpora/mom/race.md", b"theirs"), "new")[1])
    answer = call(storage, "corpora.put_inline", {"corpusKey": "mom", "files": json.dumps({"race.md": "mine"})}, **AGENT)
    assert answer["result"]["files"]["race.md"]["state"] == "changed" and storage.objects["corpora/mom/race.md"]["body"] == b"theirs"


def test_inline_limits_are_stated_and_kept(storage):
    too_big = {"a.md": "x" * (b09.INLINE_UPLOAD_FILE_BYTES + 1)}
    assert call(storage, "corpora.put_inline", {"corpusKey": "mom", "files": json.dumps(too_big)}, **AGENT)["error"] == "invalid_input"
    many = {f"f{number}.md": "x" for number in range(b09.MAXIMUM_INLINE_FILES_PER_CALL + 1)}
    assert call(storage, "corpora.put_inline", {"corpusKey": "mom", "files": json.dumps(many)}, request="request-0002", **AGENT)["error"] == "invalid_input"
    assert storage.objects == {}


def test_no_operation_deletes_and_the_function_holds_only_the_approved_calls(storage):
    storage.add("corpora/mom/a.md", b"alpha")
    for operation, fields in (("corpora.list", {}), ("corpora.catalog", {}), ("corpora.upload_links", {"files": manifest(**{"b.md": b"x"})}), ("corpora.put_inline", {"files": json.dumps({"c.md": "x"})})):
        call(storage, operation, {"corpusKey": "mom", **fields}, request=f"request-{operation}", **AGENT)
    assert {entry[0] for entry in storage.calls} <= {"list", "head", "get", "put"}
    assert "corpora/mom/a.md" in storage.objects


@pytest.mark.parametrize("identity", [EDITOR_PERSON, person("noah")])
def test_an_editor_and_an_account_in_no_group_are_refused_and_nothing_is_touched(storage, identity):
    assert call(storage, "corpora.list", {"corpusKey": "mom"}, identity=identity)["error"] == "not_authorized"
    assert call(storage, "corpora.put_inline", {"corpusKey": "mom", "files": json.dumps({"a.md": "x"})}, identity=identity, request="request-0002", **AGENT)["error"] == "not_authorized"
    assert storage.calls == [] and storage.objects == {}


def test_the_operations_are_not_on_the_staff_door(storage):
    assert call(storage, "corpora.list", {"corpusKey": "mom"}, door=STAFF_DOOR)["error"] == "unknown_operation"


def test_an_agent_writing_must_quote_the_instruction(storage):
    answer = call(storage, "corpora.put_inline", {"corpusKey": "mom", "files": json.dumps({"a.md": "x"})}, actorKind="agent")
    assert answer["error"] == "invalid_input" and storage.objects == {}


def test_on_a_shared_stack_the_operations_are_not_offered_and_the_folder_is_the_tokens_tenants(storage, monkeypatch):
    from ..door_ops.door import DoorCall, DoorCaller
    from ..tenant_context import TenantContext

    set_shared_stack(monkeypatch, True)
    event = door_event(ADMIN_DOOR, "corpora.list", {"corpusKey": "mom"}, identity=person("ada", "admin", papyrus_tenant_admin="alpha"))
    assert run_door(ADMIN_DOOR, event, build_event_tenant_context(event), services=storage.world.services, log=storage.world.logged.append)["error"] == "not_available"
    caller = DoorCaller("sub", "ada", "admin", "person", None, None)
    shared = DoorCall({"corpusKey": "mom"}, caller, TenantContext("alpha", ("admin",), "shared", False), lambda: None, "now")
    assert b09.corpus_base(shared) == "corpora/alpha/mom/"
    with pytest.raises(Exception, match="no tenant"):
        b09.corpus_base(DoorCall({"corpusKey": "mom"}, caller, TenantContext(None, ("admin",), "shared", False), lambda: None, "now"))


def test_a_storage_failure_is_a_plain_refusal_with_no_error_text(storage, monkeypatch):
    def fail(**arguments):
        raise ClientError({"Error": {"Code": "AccessDenied", "Message": "secret-detail"}}, "ListObjectsV2")

    monkeypatch.setattr(storage, "list_objects_v2", fail)
    answer = call(storage, "corpora.list", {"corpusKey": "mom"})
    assert answer["error"] == "not_reachable" and "secret-detail" not in json.dumps([answer, storage.world.logged])
