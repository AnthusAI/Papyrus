"""Steps for features_backend/stories/image-upload-candidates.feature.

The command line runs through ``grammar_cli.run`` and the hosted tools through the tools function's handler (``call_unified_tool`` underneath), both with the site's backend
replaced by an in-memory one that keeps the S3 side too: an upload slot, the bytes put to its address, the completion that checks the length and the SHA-256, and the deletion
the upload function does. Nothing here calls a handler directly.
"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import random
import shlex
import tempfile
from contextlib import redirect_stderr
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from behave import given, then, when
from PIL import Image

from features_backend.fixtures.tool_session import AGENT, PERSON, connection_arguments
from papyrus_content import grammar_cli, user_auth_mode
from papyrus_content.command_runner import StaffReads
from papyrus_content.images.candidate_store import ItemCandidateStore
from papyrus_content.images.generation import generation_handlers
from papyrus_content.images.profile_fakes import FakeBackend, profile_copy
from papyrus_content.images.uploads import upload_handlers
from papyrus_content.model_attachments import model_payload_storage_path
from papyrus_content.picture_limits import MAX_PICTURE_BYTES
from papyrus_content.upload_rules_fake import assert_owner_exists, assert_upload_accepted

ENVIRONMENT = ("PAPYRUS_GRAPHQL_ENDPOINT", "PAPYRUS_TENANT_ID", "PAPYRUS_SINGLE_PUBLICATION_BACKEND", "PAPYRUS_SITE_HOST")
STAMP = "2026-12-11T18:00:00Z"

class UploadBackend(FakeBackend):
    """The site's data API and storage as the upload function keeps them: slots, stored bytes, completion and deletion."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.slots, self.aborted, self.slot_requests = {}, [], 0

    def create_model_attachment_upload(self, attachment):
        assert_upload_accepted(attachment)
        assert_owner_exists(attachment, self.items)
        path = model_payload_storage_path(attachment["ownerKind"], attachment["ownerId"], attachment["role"], attachment["filename"])
        upload_id = "model-attachment-upload-" + hashlib.sha256(json.dumps([attachment[key] for key in ("ownerId", "role", "filename", "mediaType", "byteSize", "sha256")]).encode()).hexdigest()[:32]
        self.slots[upload_id] = {**attachment, "storagePath": path}
        self.slot_requests += 1
        return {"ok": True, "uploadId": upload_id, "uploadUrl": f"https://storage.example/{path}?signed", "storagePath": path, "method": "PUT",
                "expiresAt": (datetime.now(timezone.utc) + timedelta(seconds=600)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                "requiredHeaders": {"content-type": attachment["mediaType"], "content-length": str(attachment["byteSize"])}}

    def put(self, url, data, headers):
        """The caller's own HTTP PUT. The address is signed for the type and the length, so another one is refused by the storage service."""
        path = url.split("storage.example/", 1)[1].split("?", 1)[0]
        slot = next(item for item in self.slots.values() if item["storagePath"] == path)
        assert headers.get("content-type") == slot["mediaType"] and int(headers.get("content-length", -1)) == len(data) == slot["byteSize"], "the storage service refused the PUT"
        self.document_bodies[path] = bytes(data)

    def complete_model_attachment_upload(self, upload_id, attachment):
        slot = self.slots[upload_id]
        stored = self.document_bodies.get(slot["storagePath"])
        if stored is None:
            raise RuntimeError("GraphQL request failed: The specified key does not exist.")
        if len(stored) != slot["byteSize"]:
            raise RuntimeError(f"GraphQL request failed: Uploaded payload size mismatch: expected {slot['byteSize']}, got {len(stored)}.")
        if hashlib.sha256(stored).hexdigest() != slot["sha256"]:
            raise RuntimeError("GraphQL request failed: Uploaded payload checksum mismatch.")
        row = {**slot, "id": "model-attachment-" + slot["ownerId"] + "-" + slot["role"].replace("_", "-") + "-" + slot["sortKey"], "createdAt": STAMP, "updatedAt": STAMP}
        self.document_attachments = [item for item in self.document_attachments if item["id"] != row["id"]] + [row]
        self.attachments[row["id"]] = row
        return row

    def abort_model_attachment_upload(self, upload_id, attachment):
        self.document_bodies.pop(self.slots[upload_id]["storagePath"], None)
        self.aborted.append(upload_id)
        return {"ok": True, "uploadId": upload_id, "status": "aborted"}

    def create_model_attachment_download(self, attachment_id):
        return {"downloadUrl": f"https://storage.example/preview/{attachment_id}?signed"}

    def candidate_rows(self):
        return [row for row in self.items if row.get("type") == "image-candidate"]

    def file_rows(self):
        return [row for row in self.document_attachments if row.get("role") == "image_candidate_file" and row.get("status") != "deleted"]

def picture(width=160, height=90, *, noise=0, fmt="PNG", seed=1) -> bytes:
    """A picture's bytes: flat colour, or ``noise`` bytes of incompressible noise (a PNG of about that size)."""
    if noise:
        side = int((noise / 3) ** 0.5)
        image = Image.frombytes("RGB", (side, side), random.Random(seed).randbytes(side * side * 3))
    else:
        image = Image.new("RGB", (width, height), (30 + seed, 60, 90))
    buffer = io.BytesIO()
    image.save(buffer, fmt)
    return buffer.getvalue()

def _world(context):
    if getattr(context, "upload_world", None) is not None:
        return context.upload_world
    directory = tempfile.TemporaryDirectory()
    context.add_cleanup(directory.cleanup)
    world = type("World", (), {})()
    world.directory, world.out, world.err, world.status, world.answer = Path(directory.name), "", "", None, None
    world.backend = UploadBackend("ours", profile=profile_copy(), tenant_id="ours")
    world.store = ItemCandidateStore(world.backend, world.backend.document_files, now=lambda: STAMP)
    world.hosted_backend = None
    context.upload_world = world
    environment = {key: value for key, value in os.environ.items() if not key.startswith(("PAPYRUS_", "AWS_"))}
    environment["PAPYRUS_PROVENANCE"] = json.dumps(PERSON)
    patcher = patch.dict(os.environ, environment, clear=True)
    patcher.start()
    context.add_cleanup(patcher.stop)
    for target, name, value in ((user_auth_mode, "iam_requested", lambda: False),
                                (StaffReads, "_bound", lambda self: {**generation_handlers(self.client, world.store_for(self.client), {}, now=lambda: STAMP),
                                                                    **upload_handlers(self.client, world.store_for(self.client), guideline_files=self.client.document_files, now=lambda: STAMP)}),
                                (StaffReads, "put_picture", staticmethod(lambda url, data, headers: world.backend.put(url, data, headers)))):
        started = patch.object(target, name, value)
        started.start()
        context.add_cleanup(started.stop)
    world.callers = []
    from papyrus_content.staff_visuals import _Operations

    real_caller = _Operations._caller

    def recording_caller(self, principal):
        caller = real_caller(self, principal)
        world.callers.append((principal, caller))
        return caller
    started = patch.object(_Operations, "_caller", recording_caller)
    started.start()
    context.add_cleanup(started.stop)
    world.store_for = lambda client: world.store if client is world.backend else ItemCandidateStore(client, client.document_files, now=lambda: STAMP)
    return world

def _hosted_handler():
    path = Path(__file__).resolve().parents[2] / "amplify/functions/mcp-tools/handler.py"
    spec = importlib.util.spec_from_file_location("papyrus_mcp_handler_uploads", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def _hosted(context):
    """The tools function with this site's backend behind it; ``ask`` sends one command as the signed-in person."""
    world = _world(context)
    if getattr(world, "handler", None) is None:
        saved = {key: os.environ.get(key) for key in ENVIRONMENT}
        for key in ENVIRONMENT:
            os.environ.pop(key, None)
        os.environ.update({"PAPYRUS_GRAPHQL_ENDPOINT": "https://example.org/graphql", "PAPYRUS_SITE_HOST": "news.example"})
        context.add_cleanup(lambda: [os.environ.pop(key, None) if value is None else os.environ.__setitem__(key, value) for key, value in saved.items()])
        world.handler = _hosted_handler()
        world.handler.UserPoolClient = lambda endpoint, token, tenant: world.backend
    return world

def ask(context, tool, command, *, kind="staff"):
    world = _hosted(context)
    principal = {"kind": kind, "subject": "cli", "idToken": "token"} if kind == "staff" else {"kind": kind, "siteSubject": "ss1_" + "A" * 43}
    result = world.handler.handler({"operation": "call", "principal": principal, "name": tool, "arguments": connection_arguments({"command": command}, AGENT)}, None)
    world.answer = result["structuredContent"]
    return world.answer

def run_cli(context, line):
    world = _world(context)
    out, err = io.StringIO(), io.StringIO()
    here = os.getcwd()
    os.chdir(world.directory)
    try:
        with redirect_stderr(err):
            world.status = grammar_cli.run([*shlex.split(line)[1:], "--json"], client=world.backend, out=out, err=err)
    finally:
        os.chdir(here)
    world.out, world.err = out.getvalue(), err.getvalue()
    try:
        world.answer = json.loads(world.out)
    except ValueError:
        world.answer = {"ok": False, "error": {"message": world.err}}
    return world

def _write(world, name, data):
    (world.directory / name).write_bytes(data)
    return data




@given("I am signed in as an editor of the site and hold no AWS credentials")
def signed_in(context):
    _world(context)
    assert not [key for key in os.environ if key.startswith("AWS_")], "the specs run with no AWS credentials in the environment"


@given('a Story "{lineage}" of this site')
def story_of_site(context, lineage):
    _world(context).backend.add_story(lineage)


@given('a Story "{lineage}" of another site')
def story_of_other_site(context, lineage):
    world = _world(context)
    row = world.backend.add_story(lineage)
    row["tenantId"] = "theirs"




@given('a picture file "{name}" and its dark twin "{dark}"')
def picture_and_twin(context, name, dark):
    world = _world(context)
    _write(world, name, picture(160, 90, seed=1))
    _write(world, dark, picture(160, 90, seed=9))


@given('a picture file "{name}" of {megabytes:d} MB')
def picture_of_size(context, name, megabytes):
    world = _world(context)
    world.light_bytes = _write(world, name, picture(noise=megabytes * 1024 * 1024 - 20_000))


@given('a JPEG file "{name}"')
def jpeg_file(context, name):
    world = _world(context)
    world.light_bytes = _write(world, name, picture(120, 80, fmt="JPEG"))


@given("a PDF named cover.png")
def pdf_named_png(context):
    _write(_world(context), "cover.png", b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n")


@given("a picture over the limit")
def too_large(context):
    _write(_world(context), "cover.png", b"\x89PNG\r\n\x1a\n" + b"0" * (MAX_PICTURE_BYTES + 1))


@given("a dark twin of another shape")
def other_shape(context):
    world = _world(context)
    _write(world, "cover.png", picture(160, 90, seed=1))
    _write(world, "tall.png", picture(90, 160, seed=2))


@given('a figure record "{name}"')
def figure_record(context, name):
    (_world(context).directory / name).write_text(json.dumps({"audience": "Editors", "shows": "Which checks run before a picture is applied.", "complements": "The paragraph on review."}))




@when('the command line runs "{line}"')
def run_line(context, line):
    run_cli(context, line)


@when('I bring in the file with its dark twin "{dark}"')
def bring_in(context, dark):
    flags = f" --dark-file {dark}" if dark != "none" else ""
    run_cli(context, f"papyrus images candidates create --story story-1 --image-type cover-illustration --file cover.png{flags} --ours")

def _candidates(world):
    return [world.store.get_candidate(row["slug"].removeprefix("image-candidate-")) for row in world.backend.candidate_rows() if row.get("versionState") == "current"]


@then('a candidate with origin "{origin}" exists for {lineage} with a dark twin')
def candidate_with_twin(context, origin, lineage):
    world = _world(context)
    assert world.status == 0, (world.out, world.err)
    [candidate] = _candidates(world)
    assert candidate["origin"] == origin and candidate.get("darkFilePath") and candidate["darkSha256"], candidate
    assert world.store.get_round(candidate["roundId"])["target"] == {"kind": "story", "lineageId": lineage}


@then('both files are under the private candidate prefix and nothing was written under "{prefix}"')
def private_files(context, prefix):
    world = _world(context)
    paths = list(world.backend.document_bodies)
    pictures = [path for path in paths if "/image-candidate-file/" in path]
    assert len(pictures) == 2 and all(path.startswith("newsroom/payloads/") for path in paths) and not any(path.startswith(prefix) for path in paths), paths
    assert not world.backend.media_assets and not [write for write in world.backend.writes if write[1] == "MediaAsset"]


@then("the run was the signed-in editor's and not an operator's")
def editor_not_operator(context):
    world = _world(context)
    assert world.callers, "the run reached the image operations"
    for principal, caller in world.callers:
        assert principal.is_operator is False and caller.is_admin is False and caller.kind == "person", (principal, caller)
    [candidate] = _candidates(world)
    assert candidate["provenance"]["addedBy"] == world.callers[-1][1].subject == "cli", candidate["provenance"]


@then('the candidate records me, "{through}", the SHA-256 of each file and that it is ours')
def records_provenance(context, through):
    world = _world(context)
    [candidate] = _candidates(world)
    provenance = candidate["provenance"]
    assert provenance["addedBy"] == "cli" and provenance["addedByKind"] == "person" and provenance["through"] == through and provenance["ours"] is True, provenance
    assert provenance["sha256"] == hashlib.sha256((world.directory / "cover.png").read_bytes()).hexdigest()
    assert provenance["darkSha256"] == hashlib.sha256((world.directory / "cover.dark.png").read_bytes()).hexdigest()
    assert provenance["originalFilename"] == "cover.png" and provenance["darkOriginalFilename"] == "cover.dark.png" and provenance["addedAt"]

def _slot_command(world, name, data, media_type, story="story-1"):
    return (f"images uploads create --story {story} --filename {name} --media-type {media_type} --bytes {len(data)} --sha256 {hashlib.sha256(data).hexdigest()}")


@when('the hosted tools run "images uploads create" for the file "{name}"')
def hosted_slot(context, name):
    world = _hosted(context)
    ask(context, "papyrus_write", _slot_command(world, name, world.light_bytes, "image/png"))
    world.slot = world.answer["result"]


@then("the answer has an upload address that expires within ten minutes")
def address_expires(context):
    world = _world(context)
    slot = world.slot
    assert world.answer["ok"] and slot["uploadUrl"].startswith("https://storage.example/newsroom/payloads/"), world.answer
    expires = datetime.strptime(slot["expiresAt"], "%Y-%m-%dT%H:%M:%S.000Z").replace(tzinfo=timezone.utc)
    assert timedelta(0) < expires - datetime.now(timezone.utc) <= timedelta(minutes=10), slot["expiresAt"]
    assert slot["requiredHeaders"]["content-length"] == str(len(world.light_bytes))


@when('the bytes are put to that address and the hosted tools run "images candidates create --upload"')
def put_and_add(context):
    world = _world(context)
    world.backend.put(world.slot["uploadUrl"], world.light_bytes, world.slot["requiredHeaders"])
    ask(context, "papyrus_write", f"images candidates create --story story-1 --image-type cover-illustration --upload {world.slot['uploadId']} --ours")
    assert world.answer["ok"], world.answer
    [world.hosted_candidate] = _candidates(world)


@then('the candidate equals the one the command line makes for the same file, apart from ids, times and "{through}"')
def equals_command_line(context, through):
    world = _world(context)
    other = UploadBackend("ours", profile=profile_copy(), tenant_id="ours")
    other.add_story("story-1")
    cli_world = type("World", (), {})()
    cli_world.directory, cli_world.backend = world.directory, other
    cli_store = ItemCandidateStore(other, other.document_files, now=lambda: STAMP)
    from papyrus_content.images.generation import generation_handlers as generation
    with patch.object(StaffReads, "_bound", lambda self: {**generation(other, cli_store, {}, now=lambda: STAMP), **upload_handlers(other, cli_store, guideline_files=other.document_files, now=lambda: STAMP)}), \
            patch.object(StaffReads, "put_picture", staticmethod(lambda url, data, headers: other.put(url, data, headers))):
        out, err = io.StringIO(), io.StringIO()
        status = grammar_cli.run(["images", "candidates", "create", "--story", "story-1", "--image-type", "cover-illustration", "--file", str(world.directory / "cover.png"), "--ours", "--json"],
                                 client=other, out=out, err=err)
    assert status == 0, (out.getvalue(), err.getvalue())
    made = cli_store.get_candidate(world.hosted_candidate["id"])

    def comparable(candidate):
        copy = json.loads(json.dumps(candidate))
        copy.pop("createdAt", None)
        for name in ("addedAt", "addedBy", "addedByKind", "agent"):
            copy["provenance"].pop(name, None)
        return copy
    assert made["provenance"]["through"] == "cli" and world.hosted_candidate["provenance"]["through"] == through
    made["provenance"]["through"] = world.hosted_candidate["provenance"]["through"]
    assert comparable(made) == comparable(world.hosted_candidate), (made, world.hosted_candidate)


@when('I ask for a slot for "{media_type}" and put the JPEG there')
def slot_for_png_put_jpeg(context, media_type):
    world = _hosted(context)
    ask(context, "papyrus_write", _slot_command(world, "photo.jpg", world.light_bytes, media_type))
    world.slot = world.answer["result"]
    world.backend.put(world.slot["uploadUrl"], world.light_bytes, world.slot["requiredHeaders"])


@then('"images candidates create" is refused with "{code}" naming the type')
def refused_naming_type(context, code):
    world = _world(context)
    ask(context, "papyrus_write", f"images candidates create --story story-1 --image-type cover-illustration --upload {world.slot['uploadId']} --ours")
    error = world.answer["error"]
    assert not world.answer["ok"] and error["code"] == code and "image/jpeg" in error["message"] and "image/png" in error["message"], world.answer


@then("the file is deleted and no candidate exists")
def deleted_no_candidate(context):
    world = _world(context)
    pictures = [path for path in world.backend.document_bodies if "/image-candidate-file/" in path]
    assert not pictures and not world.backend.file_rows() and not _candidates(world) and world.backend.aborted, (pictures, world.backend.aborted)


@then("it is refused naming {reason} and no candidate exists")
def refused_naming(context, reason):
    world = _world(context)
    words = {"the type": "type", "the size limit": "size limit", "the shape": "shapes differ"}[reason]
    assert world.status != 0 and words in json.dumps(world.answer), (world.status, world.answer)
    assert not _candidates(world) and not world.backend.file_rows(), (world.answer, list(world.backend.document_bodies))


@when('I ask for a slot for the Story "{lineage}" on the hosted tools')
def slot_for_other_story(context, lineage):
    world = _hosted(context)
    ask(context, "papyrus_write", _slot_command(world, "cover.png", b"bytes", "image/png", story=lineage))


@then('the hosted tools answer "{code}" and issue no address')
def answer_and_no_address(context, code):
    world = _world(context)
    assert not world.answer["ok"] and world.answer["error"]["code"] == code and not world.backend.slots, world.answer


@when('a signed-in reader runs "images uploads create" on the hosted tools')
def reader_runs(context):
    world = _hosted(context)
    ask(context, "papyrus_write", _slot_command(world, "cover.png", b"bytes", "image/png"), kind="reader")


@then("the answer is refused as forbidden and no address is issued")
def refused_forbidden(context):
    world = _world(context)
    assert not world.answer.get("ok", False) and not world.backend.slots, world.answer
    assert "forbidden" in json.dumps(world.answer) or world.answer.get("error", {}).get("code") in ("forbidden", "not_authorized"), world.answer




@then('a candidate with origin "{origin}" exists and carries the figure\'s record')
def figure_candidate(context, origin):
    world = _world(context)
    assert world.status == 0, (world.out, world.err)
    [candidate] = _candidates(world)
    assert candidate["origin"] == origin and candidate["figure"]["shows"] == "Which checks run before a picture is applied." and candidate["provenance"]["ours"] is True, candidate
    assert candidate["darkFilePath"]


@then('it is refused because the image type takes no "{word}" and no candidate exists')
def refused_naming_word(context, word):
    world = _world(context)
    assert world.status != 0 and word in json.dumps(world.answer), (world.status, world.answer)
    assert not _candidates(world)


@then("it is refused saying a credit is needed and nothing was stored")
def credit_needed(context):
    world = _world(context)
    assert world.status != 0 and "credit" in json.dumps(world.answer) and "needs its credit" in json.dumps(world.answer), world.answer
    assert not _candidates(world) and world.backend.slot_requests == 0 and not [path for path in world.backend.document_bodies if "/image-candidate-file/" in path]


@then('the candidate records the credit "{credit}", the licence "{licence}" and the source "{source}" and that it is not ours')
def credited(context, credit, licence, source):
    world = _world(context)
    assert world.status == 0, (world.out, world.err)
    [candidate] = _candidates(world)
    provenance = candidate["provenance"]
    assert (provenance["credit"], provenance["licence"], provenance["sourceUrl"], provenance["ours"]) == (credit, licence, source, False), provenance


@then("there is one stored file and one candidate for {lineage}")
def one_and_one(context, lineage):
    world = _world(context)
    pictures = [path for path in world.backend.document_bodies if "/image-candidate-file/" in path]
    assert world.status == 0 and len(pictures) == 1 and len(world.backend.file_rows()) == 1 and len(_candidates(world)) == 1, (world.status, pictures)


@then("that candidate is ours with no credit, and keeps who added it and who said so")
def ours_now(context):
    [candidate] = _candidates(_world(context))
    provenance = candidate["provenance"]
    assert provenance["ours"] is True and not provenance["credit"], provenance
    assert provenance["addedBy"] == "cli" and provenance["ownerSaidBy"] == "cli" and provenance["ownerSaidThrough"] == "cli" and provenance["ownerSaidAt"], provenance


@then('the candidate records the credit "{credit}" and that it is not ours')
def credited_again(context, credit):
    [candidate] = _candidates(_world(context))
    assert (candidate["provenance"]["credit"], candidate["provenance"]["ours"]) == (credit, False), candidate["provenance"]


@when('an agent brings "{name}" in on the hosted tools and runs "images candidates show" for it')
def agent_brings_in(context, name):
    world = _hosted(context)
    ask(context, "papyrus_write", _slot_command(world, name, world.light_bytes, "image/png"))
    slot = world.answer["result"]
    world.backend.put(slot["uploadUrl"], world.light_bytes, slot["requiredHeaders"])
    ask(context, "papyrus_write", f"images candidates create --story story-1 --image-type cover-illustration --upload {slot['uploadId']} --credit 'The agency'")
    candidate_id = world.answer["result"]["candidateId"]
    ask(context, "papyrus", f"images candidates show {candidate_id}")


@then('the answer holds the provenance of an agent through "{through}" and a short-lived preview address and not the file path')
def shows_provenance(context, through):
    world = _world(context)
    result = world.answer["result"]
    provenance = result["candidate"]["provenance"]
    assert provenance["addedByKind"] == "agent" and provenance["through"] == through and provenance["agent"]["agentProduct"], provenance
    assert result["previewUrl"].startswith("https://storage.example/preview/") and "filePath" not in result["candidate"], result


@then("the picture size limit of the command line, the upload function and the newsroom is one number with its reason beside it")
def one_limit(context):
    import re

    from papyrus_content import picture_limits
    from papyrus_content.images import examples, generation
    from papyrus_content import story_images

    root = Path(__file__).resolve().parents[2]
    typescript = (root / "lib/images/picture-limits.ts").read_text()
    assert int(re.search(r"MAX_PICTURE_BYTES = (\d+) \* 1024 \* 1024", typescript).group(1)) * 1024 * 1024 == picture_limits.MAX_PICTURE_BYTES
    assert examples.MAX_EXAMPLE_BYTES == generation.MAX_PICTURE_BYTES == story_images.MAX_IMAGE_BYTES == picture_limits.MAX_PICTURE_BYTES
    assert "Why 10 MB" in typescript and "Why 10 MB" in (root / "src/papyrus_content/picture_limits.py").read_text()
    for path in ("lib/newsroom-media.ts", "amplify/functions/model-attachment-upload/rules.ts", "lib/images/visual-style-admin.ts"):
        assert "picture-limits" in (root / path).read_text(), path


def _file_rows(world):
    """The catalog rows of picture files (the Items an upload slot makes)."""
    return [row for row in world.backend.items if row.get("type") == "image-file"]


@then('it is refused naming the image type "{key}" and its choices')
def refused_naming_image_type(context, key):
    world = _world(context)
    answer = json.dumps(world.answer)
    assert world.status != 0 and key in answer and "cover-illustration" in answer, (world.status, world.answer)


@then("no upload slot was asked for and no catalog row was written")
def no_slot_no_row(context):
    world = _world(context)
    assert world.backend.slot_requests == 0 and not world.backend.slots, world.backend.slots
    assert not _file_rows(world) and not _candidates(world), _file_rows(world)
    assert not [path for path in world.backend.document_bodies if "/image-candidate-file/" in path]


@when('the hosted tools ask for a slot for "{name}" under the image type "{key}"')
def hosted_slot_with_type(context, name, key):
    world = _hosted(context)
    ask(context, "papyrus_write", _slot_command(world, name, world.light_bytes, "image/png") + f" --image-type {key}")


def _stamp_seconds():
    return int(datetime.strptime(STAMP, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())


@then("the slot's catalog row expires a day after it was issued and holds no file")
def row_expires_in_a_day(context):
    world = _world(context)
    assert world.answer["ok"], world.answer
    [row] = _file_rows(world)
    assert row["expiresAt"] == _stamp_seconds() + 24 * 60 * 60, row
    assert json.loads(row["metadata"])["waitingForUpload"] is True
    assert not [attachment for attachment in world.backend.document_attachments if attachment.get("ownerId") == row["id"]], "an unused slot stores no record or file"


@then("the site's Item table removes a row by itself once its expiry has passed")
def table_has_ttl(context):
    import subprocess

    root = Path(__file__).resolve().parents[2]
    done = subprocess.run([str(root / "node_modules/.bin/tsx"), str(root / "scripts/test-data-table-expiry.ts")], cwd=root, text=True, capture_output=True, check=False)
    assert done.returncode == 0 and "item expiry: ok" in done.stdout, (done.stdout, done.stderr)


@then("the slot's catalog row no longer expires")
def row_kept(context):
    world = _world(context)
    assert world.answer["ok"], world.answer
    [row] = _file_rows(world)
    assert row.get("expiresAt") is None and "waitingForUpload" not in json.loads(row["metadata"]), row


@then("the slot's catalog row expires at once")
def row_expires_now(context):
    world = _world(context)
    [row] = _file_rows(world)
    assert row["expiresAt"] == _stamp_seconds(), row


@when("the slot expires and the table removes its catalog row")
def slot_expires(context):
    world = _world(context)
    world.backend.items = [row for row in world.backend.items if row.get("type") != "image-file"]


@when('the bytes are put to that address and the hosted tools try "images candidates create --upload"')
def put_and_try(context):
    world = _world(context)
    world.backend.put(world.slot["uploadUrl"], world.light_bytes, world.slot["requiredHeaders"])
    ask(context, "papyrus_write", f"images candidates create --story story-1 --image-type cover-illustration --upload {world.slot['uploadId']} --ours")


@then('the hosted tools answer "{code}" saying the upload slot has expired')
def answer_expired(context, code):
    world = _world(context)
    assert not world.answer["ok"] and world.answer["error"]["code"] == code and "expired" in world.answer["error"]["message"], world.answer
    assert "images uploads create" in world.answer["error"]["message"]


@then("no candidate exists and no catalog row was written again")
def nothing_again(context):
    world = _world(context)
    assert not _candidates(world) and not _file_rows(world), _file_rows(world)
