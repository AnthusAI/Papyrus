"""The guideline operations: the table they are generated from, the handlers, the door and the command line (features_backend/guidelines/guidelines-door.feature and
guidelines-cli.feature have the narrative). A fake backend and in-memory files; no network, no AWS."""
from __future__ import annotations

import io
import json
import re
from dataclasses import replace

import pytest

from papyrus_content.images import cli as images_cli
from papyrus_content.guidelines import register_kind, unregister_kind, KindSpec, Field
from papyrus_content.guidelines.document import PROSE, texts
from papyrus_content.guidelines.fakes import FakeBackend, FakeFiles
from papyrus_content.guidelines.handlers import GUIDELINE_HANDLERS, with_client
from papyrus_content.guidelines.s3_files import PAYLOAD_PREFIX, S3DocumentFiles
from papyrus_content.image_service import handle
from papyrus_content.images import generate
from papyrus_content.images.cli_generated import COMMANDS as ALL_COMMANDS
from papyrus_content.images.handlers import Caller, Outcome, execute
from papyrus_content.images.operations import BY_NAME, OPERATIONS
from papyrus_content.images.profile_fakes import FakeBackend as ImageBackend, profile_copy

GUIDELINES = [item for item in OPERATIONS if item.group == "guidelines"]
NAMES = [item.name for item in GUIDELINES]
COMMANDS = [entry for entry in ALL_COMMANDS if entry["group"] == "guidelines"]

EDITOR = {"claims": {"name": "Edie Editor"}, "groups": ["editor"], "username": "edie"}
ADMIN = {"claims": {"name": "Ada Admin"}, "groups": ["admin"], "username": "ada"}
READER = {"claims": {"name": "Rae Reader"}, "groups": [], "username": "rae"}
WRITING = {"schemaVersion": 2, "audience": "General readers", "tone": ["Warm and plain."], "constraints": [{"id": "no-hype", "text": "No hype."}], "locked": ["headline"]}
VIDEO = {"schemaVersion": 1, "bodyMarkus": "Show the screen, not the speaker."}


def world(*, saved=True):
    backend = FakeBackend(publication="ours")
    files = FakeFiles(backend)
    if saved:
        door(backend, "guidelinesWrite", ADMIN, "guidelines_save", requestId="seed", input={"kind": "writing", "document": WRITING, "reason": "First", "expectedCurrentVersionId": "none"})
    return backend, files


def door(backend, name, identity, op, **arguments):
    if "input" in arguments and not isinstance(arguments["input"], str):
        arguments["input"] = json.dumps(arguments["input"])
    return handle({"fieldName": name, "identity": identity, "arguments": {"op": op, **arguments}}, client_factory=lambda: backend,
                  files_factory=lambda client: getattr(backend, "document_files", None) or FakeFiles(backend))


def read(backend, identity=EDITOR, **input):
    return door(backend, "guidelinesRead", identity, "guidelines_get", input={"kind": "writing", **input})


def created(backend):
    return len([write for write in backend.writes if write[0] == "create"])


def save(backend, identity, document, *, reason="Change", kind="writing", section=None, request="r", guard=None, **extra):
    guard = guard or read(backend, kind=kind, **({"section": section} if section else {}))["result"]["expectedCurrentVersionId"]
    body = {"kind": kind, "document": document, "reason": reason, "expectedCurrentVersionId": guard, **({"section": section} if section else {})}
    return door(backend, "guidelinesWrite", identity, "guidelines_save", requestId=request, input=body, **extra)


# --- the table ---------------------------------------------------------------------------------------------------------------------------------

def test_the_table_has_the_five_guideline_operations_and_they_are_staff_operations_of_the_guidelines_group():
    assert NAMES == ["guidelines_get", "guidelines_resolve", "guidelines_diff", "guidelines_save", "guidelines_history"]
    assert [item.command for item in GUIDELINES] == [f"papyrus guidelines {word}" for word in ("show", "resolve", "versions diff", "save-revision", "versions list")]
    assert [item.effect for item in GUIDELINES] == ["read", "read", "read", "write", "read"]
    assert all(item.audience == "staff" and item.agent_allowed and item.summary.endswith(".") for item in GUIDELINES)
    assert set(GUIDELINE_HANDLERS) == set(NAMES)


def test_the_kind_is_any_registered_kind_not_a_fixed_pair():
    for item in GUIDELINES:
        assert "enum" not in item.input["properties"]["kind"]
    envelope = execute("guidelines_get", {"kind": "poetry"}, Caller(), with_client(FakeBackend(publication="ours"), None))
    assert envelope["error"]["code"] == "unknown_kind" and {"image", "video", "writing"} <= set(envelope["error"]["details"]["kinds"])


def test_the_command_spec_and_the_typescript_client_are_generated_from_the_same_entries():
    assert [entry["op"] for entry in COMMANDS] == NAMES
    assert all(entry["group"] == "guidelines" for entry in COMMANDS)
    ts = generate.TS_TYPES.read_text(encoding="utf-8")
    assert re.findall(r"^  (guidelines_[a-z_]+): \{ input:", ts, re.M) == NAMES
    assert re.findall(r"^  (guidelines_[a-z_]+): \{ effect: [^\n]*group: \"guidelines\"", ts, re.M) == NAMES
    assert generate.stale() == []
    for item in GUIDELINES:
        flags = {entry["field"] for entry in next(c for c in COMMANDS if c["op"] == item.name)["flags"]} | set(next(c for c in COMMANDS if c["op"] == item.name)["positional"])
        assert flags | ({item.file_field} if item.file_field else set()) <= set(item.input["properties"])


def test_every_guideline_operation_has_a_grammar_verb_that_runs_it():
    from papyrus_content.command_registry import BY_PATH

    for entry in COMMANDS:
        assert ("guidelines", *entry["words"]) in BY_PATH, entry["words"]
    assert {entry["words"][0] for entry in COMMANDS} == {"show", "resolve", "versions", "save-revision"}


def argv_for(item, arguments, tmp_path):
    spec = next(entry for entry in COMMANDS if entry["op"] == item.name)
    argv, left = list(spec["words"]), dict(arguments)
    if spec["file"] in left:
        path = tmp_path / "document.json"
        path.write_text(json.dumps(left.pop(spec["file"])), encoding="utf-8")
        argv += ["--file", str(path)]
    for entry in spec["flags"]:
        if entry["field"] in left:
            argv += [entry["flag"], str(left.pop(entry["field"]))]
    assert not left, left
    return argv


@pytest.mark.parametrize("item", GUIDELINES, ids=NAMES)
def test_every_example_fits_its_schemas_and_the_cli_and_the_mcp_tool_give_identical_json(item, tmp_path):
    from papyrus_content.images.handlers import check

    example = item.examples[0]
    assert check(item.input, example.input) is None and check(item.result, example.result) is None
    handlers = {item.name: lambda arguments, caller: (arguments == example.input or pytest.fail(str(arguments))) and Outcome(example.result, "ours")}
    out = io.StringIO()
    status = images_cli.command(argv_for(item, example.input, tmp_path), group="guidelines", handlers=handlers, environ={}, stdout=out)
    from_mcp = execute(item.name, example.input, Caller(), handlers)
    assert status == 0 and json.loads(out.getvalue()) == from_mcp == {"ok": True, "op": item.name, "publication": "ours", "result": example.result, "warnings": []}


# --- the handlers -----------------------------------------------------------------------------------------------------------------------------

def test_an_admin_saves_writing_guidelines_and_the_text_goes_to_the_files_not_the_row():
    backend, _ = world(saved=False)
    first = door(backend, "guidelinesWrite", ADMIN, "guidelines_save", requestId="r1",
                 input={"kind": "writing", "document": WRITING, "reason": "First", "expectedCurrentVersionId": "none"})
    assert first["ok"] and first["result"]["versionNumber"] == 1 and first["publication"] == "ours"
    assert backend.items[0]["bodyMarkus"] == "" and backend.items[0]["versionCreatedBy"] == "Ada Admin" and len(backend.bodies) == len(WRITING) - 1
    shown = read(backend)["result"]
    assert shown["document"] == WRITING and shown["isCurrent"] is True and shown["expectedCurrentVersionId"] == first["result"]["itemId"]
    second = save(backend, ADMIN, {**WRITING, "audience": "Engineers"}, reason="Narrowed", request="r2")
    assert second["result"]["versionNumber"] == 2
    history = door(backend, "guidelinesRead", EDITOR, "guidelines_history", input={"kind": "writing"})["result"]["versions"]
    assert [(v["versionNumber"], v["by"], v["byKind"], v["reason"], v["isCurrent"]) for v in history] == [(2, "Ada Admin", "human", "Narrowed", True), (1, "Ada Admin", "human", "First", False)]
    assert read(backend, version=1)["result"]["document"]["audience"] == "General readers"


def test_nothing_stored_is_not_found_and_says_what_the_first_save_passes():
    backend, _ = world(saved=False)
    answer = read(backend)
    assert answer["error"]["code"] == "not_found" and answer["error"]["details"]["expectedCurrentVersionId"] == "none"
    assert door(backend, "guidelinesRead", EDITOR, "guidelines_history", input={"kind": "writing"})["result"]["versions"] == []


def test_an_editor_can_read_but_not_save_and_nothing_is_stored():
    backend, _ = world()
    before = created(backend)
    assert read(backend, EDITOR)["ok"]
    denied = save(backend, EDITOR, {**WRITING, "audience": "Engineers"}, request="e1")
    assert denied["error"]["code"] == "not_authorized" and created(backend) == before


def test_an_agent_cannot_change_a_binding_constraint_even_with_an_admins_session():
    backend, _ = world()
    before = created(backend)
    for change in ([], [{"id": "no-hype", "text": "Less hype."}], [{"id": "no-hype", "text": "No hype."}, {"id": "no-jargon", "text": "No jargon."}]):
        answer = save(backend, ADMIN, {**WRITING, "constraints": change}, request=f"a{len(change)}", actorKind="agent")
        assert answer["error"]["code"] == "human_required", change
    assert created(backend) == before
    allowed = save(backend, ADMIN, {**WRITING, "tone": ["Plain."]}, request="a-ok", actorKind="agent")   # an agent may change what is not a binding rule
    assert allowed["ok"] and allowed["result"]["versionNumber"] == 2
    assert door(backend, "guidelinesRead", EDITOR, "guidelines_history", input={"kind": "writing"})["result"]["versions"][0]["byKind"] == "agent"
    person = save(backend, ADMIN, {**WRITING, "tone": ["Plain."], "constraints": []}, request="p1")
    assert person["ok"] and person["result"]["versionNumber"] == 3


def test_a_write_repeated_with_the_same_request_id_gets_the_first_answer():
    backend, _ = world()
    guard = read(backend)["result"]["expectedCurrentVersionId"]
    document = {**WRITING, "audience": "Engineers"}
    first = save(backend, ADMIN, document, guard=guard, request="same")
    second = save(backend, ADMIN, document, guard=guard, request="same")
    assert first["result"]["versionNumber"] == 2 == second["result"]["versionNumber"] and second["result"]["repeated"] is True and created(backend) == 2
    assert save(backend, ADMIN, document, guard=guard, request="different")["error"]["code"] == "stale_version"
    assert save(backend, EDITOR, document, guard=guard, request="same")["error"]["code"] == "not_authorized"


def test_a_stale_version_an_invalid_document_and_an_unchanged_document_save_nothing():
    backend, _ = world()
    before = created(backend)
    assert save(backend, ADMIN, {**WRITING, "audience": "X"}, guard="item-editorial-doctrine-writing-v0", request="s1")["error"]["code"] == "stale_version"
    bad = save(backend, ADMIN, {"schemaVersion": 2, "tone": ["ok", ""], "mystery": 1}, request="s2")
    assert bad["error"]["code"] == "invalid_input" and {p["path"] for p in bad["error"]["details"]["problems"]} == {"tone", "mystery"}
    same = save(backend, ADMIN, WRITING, request="s3")
    assert same["ok"] and same["result"]["unchanged"] is True and same["result"]["versionNumber"] == 1
    assert created(backend) == before


def test_video_guidelines_work_through_the_same_operations_and_a_new_kind_needs_nothing_here():
    backend, _ = world(saved=False)
    first = save(backend, ADMIN, VIDEO, kind="video", guard="none", request="v1")
    assert first["ok"] and first["result"]["kind"] == "video"
    assert read(backend, kind="video")["result"]["document"] == VIDEO
    assert backend.items[0]["slug"] == "editorial-doctrine-video"
    register_kind(KindSpec("podcast", "podcast", 1, {"bodyMarkus": Field(lambda v: None if isinstance(v, str) else "must be text", PROSE), "tone": Field(texts, PROSE)}))
    try:
        answer = save(backend, ADMIN, {"schemaVersion": 1, "tone": ["Chatty."]}, kind="podcast", guard="none", request="p1")
        assert answer["ok"] and backend.items[-1]["slug"] == "editorial-doctrine-podcast"
        assert door(backend, "guidelinesRead", EDITOR, "guidelines_resolve", input={"kind": "podcast"})["result"]["document"] == {"tone": ["Chatty."]}
    finally:
        unregister_kind("podcast")
    assert read(backend, kind="podcast")["error"]["code"] == "unknown_kind"


def test_resolve_prints_each_field_with_where_it_came_from_and_a_missing_site_is_a_warning():
    backend, _ = world()
    save(backend, ADMIN, {"schemaVersion": 2, "tone": ["Dry."], "audience": "Specialists"}, section="security", guard="none", request="sec")
    answer = door(backend, "guidelinesRead", EDITOR, "guidelines_resolve", input={"kind": "writing", "section": "security"})
    result = answer["result"]
    assert result["found"] and result["section"] == "security" and result["document"]["tone"] == ["Warm and plain.", "Dry."]
    assert result["fieldSources"]["tone"] != result["fieldSources"]["constraints"] and len(result["layers"]) == 2 and answer["warnings"] == []
    empty, _ = world(saved=False)
    missing = door(empty, "guidelinesRead", EDITOR, "guidelines_resolve", input={"kind": "writing"})
    assert missing["ok"] and missing["result"]["found"] is False and missing["warnings"][0]["code"] == "writing_guidelines_missing"


def test_diff_shows_the_change_and_binding_rule_changes_and_stores_nothing():
    backend, _ = world()
    before, reads = created(backend), len(backend.writes)
    answer = door(backend, "guidelinesRead", EDITOR, "guidelines_diff",
                  input={"kind": "writing", "document": {**WRITING, "audience": "Engineers", "constraints": []}})["result"]
    assert {c["path"] for c in answer["changes"]} == {"audience", "constraints"} and answer["constraintChanges"][0]["change"] == "removed" and answer["wouldCreateVersion"] == 2
    unchanged = door(backend, "guidelinesRead", EDITOR, "guidelines_diff", input={"kind": "writing", "document": WRITING})["result"]
    assert unchanged["changes"] == [] and unchanged["wouldCreateVersion"] == 1
    assert door(backend, "guidelinesRead", EDITOR, "guidelines_diff", input={"kind": "writing", "document": {"schemaVersion": 2, "x": 1}})["error"]["code"] == "invalid_input"
    assert created(backend) == before and len(backend.writes) == reads


def test_the_image_kind_runs_the_image_profile_operations_and_resolves_elsewhere():
    backend = ImageBackend("ours", profile=profile_copy())
    handlers = with_client(backend, backend.document_files)
    got = execute("guidelines_get", {"kind": "image"}, Caller(), handlers)
    assert got["ok"] and got["result"]["kind"] == "image" and got["result"]["document"]["schemaVersion"] == 2
    assert execute("guidelines_history", {"kind": "image"}, Caller(), handlers)["result"]["versions"][0]["versionNumber"] == 1
    assert execute("guidelines_diff", {"kind": "image", "document": {"identity": {"mood": ["calm"]}}}, Caller(), handlers)["ok"]
    resolved = execute("guidelines_resolve", {"kind": "image"}, Caller(), handlers)
    assert resolved["ok"] and resolved["result"]["found"] and resolved["result"]["document"]["schemaVersion"] == 2
    assert execute("guidelines_get", {"kind": "image", "section": "news"}, Caller(), handlers)["error"]["code"] == "not_found"
    guard = got["result"]["itemId"]
    save_input = {"kind": "image", "document": {"identity": {"mood": ["calm", "dry"]}}, "reason": "Mood", "expectedCurrentVersionId": guard}
    assert execute("guidelines_save", save_input, Caller(subject="Edie"), handlers)["error"]["code"] == "not_authorized"
    saved = execute("guidelines_save", save_input, Caller(subject="Ada", is_admin=True), handlers)
    assert saved["ok"] and saved["result"]["versionNumber"] == 2


def test_the_other_family_s_operations_and_the_wrong_door_are_refused_in_plain_words():
    backend, _ = world()
    wrong = door(backend, "guidelinesRead", EDITOR, "guidelines_save", input={})
    assert wrong["error"]["code"] == "invalid_input" and "guidelinesWrite" in wrong["error"]["message"]
    wrong = door(backend, "guidelinesWrite", ADMIN, "guidelines_get", requestId="r", input={"kind": "writing"})
    assert wrong["error"]["code"] == "invalid_input" and "guidelinesRead" in wrong["error"]["message"]
    wrong = door(backend, "imageRead", EDITOR, "guidelines_get", input={"kind": "writing"})
    assert wrong["error"]["code"] == "invalid_input" and "guidelinesRead" in wrong["error"]["message"]
    wrong = door(backend, "guidelinesRead", EDITOR, "image_profile_get")
    assert wrong["error"]["code"] == "invalid_input" and "imageRead" in wrong["error"]["message"]
    assert door(backend, "guidelinesRead", READER, "guidelines_get", input={"kind": "writing"})["error"]["code"] == "not_authorized"
    assert door(backend, "guidelinesWrite", {}, "guidelines_save", requestId="r", input={})["error"]["code"] == "not_authorized"


def test_identity_comes_from_the_token_never_from_the_input():
    backend, _ = world()
    spoof = door(backend, "guidelinesWrite", EDITOR, "guidelines_save", requestId="x",
                 input={"kind": "writing", "document": WRITING, "reason": "x", "expectedCurrentVersionId": "none", "isAdmin": True})
    assert spoof["error"]["code"] == "invalid_input"   # the input has no such property


def test_an_unexpected_failure_is_a_state_and_the_cause_is_not_returned():
    def broken():
        raise RuntimeError("secret detail")

    answer = handle({"fieldName": "guidelinesRead", "identity": EDITOR, "arguments": {"op": "guidelines_get", "input": json.dumps({"kind": "writing"})}}, client_factory=broken)
    assert answer["error"]["code"] == "service_unavailable" and "secret" not in json.dumps(answer)


# --- the command line -------------------------------------------------------------------------------------------------------------------------

def run(backend, files, argv, *, admin=True, environ=None):
    """Run one ``papyrus guidelines ...`` command line through the grammar CLI against the fake backend; ``(exit code, the --json envelope)``. ``environ`` is the shell's
    environment (``PAPYRUS_ACTOR_KIND=agent`` makes an agent's session)."""
    import os
    from unittest import mock

    from papyrus_content import grammar_cli
    from papyrus_content.command_runner import StaffReads

    out, err = io.StringIO(), io.StringIO()
    with mock.patch.dict(os.environ, {"PAPYRUS_SITE": "", **(environ or {})}), mock.patch.object(StaffReads, "document_files", files), \
            mock.patch("papyrus_content.actor_identity.terminal_is_interactive", lambda: True), \
            mock.patch.object(grammar_cli, "_signed_in_admin", lambda client: admin):
        status = grammar_cli.run(["guidelines", *argv, "--json"], client=backend, out=out, err=err)
    return status, json.loads(out.getvalue())


@pytest.fixture(autouse=True)
def a_person_at_a_terminal(monkeypatch):
    monkeypatch.setattr("papyrus_content.actor_identity.terminal_is_interactive", lambda: True)


def staff(backend, files, *, admin=True):
    """The staff adapter the command line and the hosted tools share, bound to the fake backend and its files."""
    from papyrus_content.command_runner import StaffReads

    adapter = StaffReads(backend)
    adapter.site_admin = admin
    adapter._bound = lambda: with_client(backend, files)
    return adapter


def principal(*, agent=False):
    from papyrus_content.command_runner import Principal

    return Principal("staff", "Ada Admin", is_agent=agent)


def test_save_version_writes_and_diff_shows_the_change_and_stores_nothing():
    backend, files = world()
    adapter = staff(backend, files)
    document = "audience: Engineers\nschemaVersion: 2\ntone: [Warm and plain.]\nconstraints:\n  - {id: no-hype, text: No hype.}\nlocked: [headline]\n"
    guard = read(backend)["result"]["expectedCurrentVersionId"]
    before = created(backend)
    shown = adapter.guideline_diff(principal(), kind="writing", body=document)
    assert shown["changes"] == [{"path": "audience", "from": "General readers", "to": "Engineers"}] and created(backend) == before
    written = adapter.guideline_save_version(principal(), kind="writing", body=document, reason="Narrowed", expectedCurrentVersionId=guard)
    assert written["versionNumber"] == 2 and created(backend) == before + 1
    assert adapter.guideline_show(principal(), kind="writing")["document"]["audience"] == "Engineers"


def test_an_editor_and_an_agent_are_refused_a_rule_change():
    from papyrus_content.command_runner import ToolForbidden

    backend, files = world()
    guard = read(backend)["result"]["expectedCurrentVersionId"]
    arguments = {"kind": "writing", "body": json.dumps({**WRITING, "constraints": []}), "reason": "Drop", "expectedCurrentVersionId": guard}
    with pytest.raises(ToolForbidden, match="admin|person|authorized"):
        staff(backend, files, admin=False).guideline_save_version(principal(), **arguments)
    with pytest.raises(ToolForbidden, match="needs a person"):
        staff(backend, files).guideline_save_version(principal(agent=True), **arguments)
    assert created(backend) == 1
    assert staff(backend, files).guideline_save_version(principal(), **arguments)["versionNumber"] == 2


def test_diff_resolve_and_list_versions_send_no_writes():
    backend, files = world()
    adapter = staff(backend, files)
    writes = len(backend.writes)
    assert adapter.guideline_diff(principal(), kind="writing", body=json.dumps({**WRITING, "tone": ["Brisk."]}))["changes"][0]["path"] == "tone"
    assert adapter.guideline_resolve(principal(), kind="writing")["fieldSources"]
    assert adapter.guideline_list_versions(principal(), kind="writing")["versions"][0]["versionNumber"] == 1
    assert len(backend.writes) == writes


def test_a_missing_or_doubled_document_and_an_unknown_kind_are_plain_errors():
    from papyrus_content.command_runner import InvalidArgument, ToolError

    backend, files = world()
    adapter = staff(backend, files)
    with pytest.raises(InvalidArgument, match="body or --files"):
        adapter.guideline_diff(principal(), kind="writing")
    with pytest.raises(InvalidArgument, match="body or --files"):
        adapter.guideline_diff(principal(), kind="writing", body="a: 1", files={"x": "y"})
    with pytest.raises(InvalidArgument, match="YAML or JSON object"):
        adapter.guideline_diff(principal(), kind="writing", body="- a\n- b")
    with pytest.raises(ToolError) as unknown:
        adapter.guideline_show(principal(), kind="poetry")
    assert unknown.value.code == "unknown_kind"


# --- the S3 files of the door -----------------------------------------------------------------------------------------------------------------

class FakeS3:
    def __init__(self):
        self.objects, self.calls = {}, []

    def put_object(self, **kwargs):
        self.calls.append(("put", kwargs["Key"]))
        self.objects[kwargs["Key"]] = kwargs["Body"]

    def get_object(self, **kwargs):
        self.calls.append(("get", kwargs["Key"]))
        if kwargs["Key"] not in self.objects:
            raise type("NoSuchKey", (Exception,), {})()
        body = self.objects[kwargs["Key"]]
        return {"Body": type("Body", (), {"read": lambda self: body})()}


def test_the_door_s_files_write_the_object_then_the_attachment_row_and_stay_under_the_item_prefix():
    backend = FakeBackend(publication="ours")
    created_models = []
    backend.create_record = lambda model, record: created_models.append((model, record["storagePath"]))
    s3 = FakeS3()
    files = S3DocumentFiles(backend, bucket="b", s3=s3)
    attachment = {"id": "a", "storagePath": PAYLOAD_PREFIX + "item-x/doctrine-document/guidelines.json", "mediaType": "application/json"}
    assert files.put(attachment, b"{}") == attachment
    assert s3.calls == [("put", attachment["storagePath"])] and created_models == [("ModelAttachment", attachment["storagePath"])]
    assert files.get(attachment) == b"{}" and files.get({**attachment, "storagePath": PAYLOAD_PREFIX + "missing.json"}) is None
    for outside in ("newsroom/payloads/reference/x.json", PAYLOAD_PREFIX + "../story/x.json", ""):
        with pytest.raises(ValueError):
            files.put({**attachment, "storagePath": outside}, b"{}")
        with pytest.raises(ValueError):
            files.get({**attachment, "storagePath": outside})


def test_the_bucket_comes_from_the_functions_environment():
    assert S3DocumentFiles(None, env={"papyrusMedia_BUCKET_NAME": "site-bucket"}).bucket == "site-bucket"
    with pytest.raises(RuntimeError):
        S3DocumentFiles(None, env={}).bucket


# --- an agent saves for an admin (PPY-fa569a) ------------------------------------------------------------------------------------------------------------

def _saved_by(backend, kind="writing"):
    from papyrus_content.guidelines.store import saved_by_of

    rows = [write[2] for write in backend.writes if write[0] == "create" and isinstance(write[2], dict) and saved_by_of(write[2])]
    return saved_by_of(rows[-1])


def _agent_arguments(backend, **extra):
    guard = read(backend)["result"]["expectedCurrentVersionId"]
    return {"kind": "writing", "body": json.dumps({**WRITING, "tone": ["Plain."]}), "reason": "Tone", "expectedCurrentVersionId": guard, **extra}


def test_an_agent_in_an_admins_session_saves_and_history_says_an_agent_did():
    backend, files = world()
    written = staff(backend, files).guideline_save_version(principal(agent=True), **_agent_arguments(backend))
    assert written["versionNumber"] == 2
    newest = staff(backend, files).guideline_list_versions(principal(), kind="writing")["versions"][0]
    assert newest["byKind"] == "agent" and newest["by"] == "Ada Admin"


def test_an_agent_naming_the_admin_whose_session_it_runs_in_records_the_person_and_their_words():
    backend, files = world()
    staff(backend, files).guideline_save_version(principal(agent=True), **_agent_arguments(backend, onInstructionOf="Ada Admin", quote="Make the tone plain.", agent="Claude"))
    note = _saved_by(backend)
    assert note["kind"] == "agent" and note["delegatedBy"] == "Ada Admin" and note["instruction"] == "Make the tone plain." and note["sub"].endswith("(Claude)")
    newest = staff(backend, files).guideline_list_versions(principal(), kind="writing")["versions"][0]
    assert newest["byKind"] == "agent" and newest["delegatedBy"] == "Ada Admin"


def test_an_agent_cannot_act_for_someone_whose_session_it_does_not_run_in():
    from papyrus_content.command_runner import ToolForbidden

    backend, files = world()
    with pytest.raises(ToolForbidden, match="belongs to Ada Admin, not Bob"):
        staff(backend, files).guideline_save_version(principal(agent=True), **_agent_arguments(backend, onInstructionOf="Bob", quote="Do it.", agent="Claude"))
    assert created(backend) == 1


def test_on_the_operator_lane_an_agent_saves_for_the_person_it_names(monkeypatch):
    monkeypatch.setattr("papyrus_content.user_auth_mode.iam_requested", lambda: True)
    backend, files = world()
    adapter = staff(backend, files, admin=False)
    written = adapter.guideline_save_version(principal(agent=True), **_agent_arguments(backend, onInstructionOf="ryan@example.test", quote="Set the tone plain.", agent="Claude"))
    assert written["versionNumber"] == 2
    note = _saved_by(backend)
    assert note["kind"] == "agent" and note["delegatedBy"] == "ryan@example.test" and note["instruction"] == "Set the tone plain." and "operator credentials (Claude)" in note["sub"]
    newest = adapter.guideline_list_versions(principal(), kind="writing")["versions"][0]
    assert newest["byKind"] == "agent" and newest["delegatedBy"] == "ryan@example.test"


@pytest.mark.parametrize("missing", ["onInstructionOf", "quote", "agent"])
def test_on_the_operator_lane_an_agent_must_name_the_person_their_words_and_itself(monkeypatch, missing):
    from papyrus_content.command_runner import InvalidArgument, ToolForbidden

    monkeypatch.setattr("papyrus_content.user_auth_mode.iam_requested", lambda: True)
    backend, files = world()
    named = {"onInstructionOf": "ryan@example.test", "quote": "Set the tone plain.", "agent": "Claude"}
    named.pop(missing)
    with pytest.raises((InvalidArgument, ToolForbidden), match="named person|person, their words"):
        staff(backend, files, admin=False).guideline_save_version(principal(agent=True), **_agent_arguments(backend, **named))
    assert created(backend) == 1


def test_an_agent_with_no_admin_session_and_no_operator_credentials_is_refused_even_naming_a_person():
    from papyrus_content.command_runner import ToolForbidden

    backend, files = world()
    with pytest.raises(ToolForbidden, match="not an admin"):
        staff(backend, files, admin=False).guideline_save_version(principal(agent=True), **_agent_arguments(backend, onInstructionOf="Ada Admin", quote="Do it.", agent="Claude"))
    assert created(backend) == 1


def test_naming_a_person_never_lets_an_agent_change_a_binding_constraint(monkeypatch):
    from papyrus_content.command_runner import ToolForbidden

    monkeypatch.setattr("papyrus_content.user_auth_mode.iam_requested", lambda: True)
    backend, files = world()
    arguments = {**_agent_arguments(backend, onInstructionOf="ryan@example.test", quote="Drop it.", agent="Claude"), "body": json.dumps({**WRITING, "constraints": []})}
    with pytest.raises(ToolForbidden, match="needs a person"):
        staff(backend, files, admin=False).guideline_save_version(principal(agent=True), **arguments)
    assert created(backend) == 1


def test_an_agent_saves_the_image_guidelines_for_an_admin_on_the_operator_lane(monkeypatch):
    monkeypatch.setattr("papyrus_content.user_auth_mode.iam_requested", lambda: True)
    backend, files = world()
    adapter = staff(backend, files, admin=False)
    written = adapter.guideline_save_version(principal(agent=True), kind="image", body=json.dumps({"schemaVersion": 2, "imageReview": "after_the_fact"}), reason="Review after the fact",
                                             expectedCurrentVersionId="none", onInstructionOf="ryan@example.test", quote="Set image review to after the fact.", agent="Claude")
    assert written["versionNumber"] == 1
    note = _saved_by(backend)
    assert note["kind"] == "agent" and note["delegatedBy"] == "ryan@example.test" and note["instruction"] == "Set image review to after the fact."
    newest = adapter.guideline_list_versions(principal(), kind="image")["versions"][0]
    assert newest["byKind"] == "agent" and newest["delegatedBy"] == "ryan@example.test"


def test_the_papyrus_tools_read_diff_and_save_guidelines_for_an_admin_with_the_same_rules():
    from features_backend.fixtures.tool_session import call_tool

    backend, files = world()
    adapter = staff(backend, files)
    agent = principal(agent=True)
    provenance = {"actorKind": "agent", "executionMode": "interactive", "agentVendor": "Test", "agentProduct": "Client", "modelName": "Model", "modelVersionStatus": "unavailable"}
    guard = read(backend)["result"]["expectedCurrentVersionId"]
    shown = call_tool(agent, "papyrus", {"command": "guidelines show --kind writing"}, staff=adapter)
    assert "Warm and plain." in json.dumps(shown)
    listed = call_tool(agent, "papyrus", {"command": "guidelines versions list --kind writing"}, staff=adapter)
    assert "versionNumber" in json.dumps(listed)
    body = json.dumps({**WRITING, "tone": ["Plain."]})
    diffed = call_tool(agent, "papyrus", {"command": "guidelines versions diff --kind writing", "body": body}, staff=adapter)
    assert "tone" in json.dumps(diffed) and created(backend) == 1
    saved = call_tool(agent, "papyrus_write", {"command": "guidelines save-revision --kind writing --reason Tone --version-id " + guard + " --on-instruction-of 'Ada Admin' --quote 'Plain tone.' --agent Claude",
                                               "body": body, "provenance": provenance}, staff=adapter)
    assert "versionNumber" in json.dumps(saved) and created(backend) == 2
    assert _saved_by(backend)["delegatedBy"] == "Ada Admin"
