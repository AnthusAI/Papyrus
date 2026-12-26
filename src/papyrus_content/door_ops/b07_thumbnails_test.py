from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from papyrus_content.door_ops import b07_thumbnails
from papyrus_content.door_ops.door import STAFF_DOOR, run_door
from papyrus_content.door_ops.door_fakes import RUNNER_IDENTITY, DoorWorld, door_event, person
from papyrus_content.images.safe_fetch import Fetched, FetchRefused, HostAnsweredWithStatus, SafeFetcher
from papyrus_content.reference_thumbnails import MAXIMUM_BYTES, SOURCE_PATH
from papyrus_content.tenant_context import build_event_tenant_context
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

EDITOR_PERSON = person("edie", "editor")
YOUTUBE = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
YOUTUBE_PICTURE = "https://img.youtube.com/vi/dQw4w9WgXcQ/hqdefault.jpg"
VIMEO = "https://vimeo.com/76979871"
VIMEO_PICTURE = "https://i.vimeocdn.com/video/1_295x166"
SOURCE = Path(__file__).resolve().parents[2]


def jpeg(width=480, height=360):
    return b"\xff\xd8\xff\xc0\x00\x11\x08" + struct.pack(">HH", height, width) + b"\x03" + b"\x00" * 20


class Platforms:
    def __init__(self):
        self.pictures = {YOUTUBE_PICTURE: jpeg(), VIMEO_PICTURE: jpeg(295, 166)}
        self.oembed = json.dumps({"thumbnail_url": VIMEO_PICTURE}).encode()
        self.asked = []

    def _answer(self, address, answer):
        self.asked.append(address)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def fetch(self, address):
        return Fetched(self._answer(address, self.pictures[address]), "image/jpeg", address, address)

    def fetch_bytes(self, address, *, accept):
        return self._answer(address, self.oembed), address


@pytest.fixture()
def world(monkeypatch):
    for name in ("PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)
    made = DoorWorld()
    made.platforms, made.stored = Platforms(), []
    monkeypatch.setattr(b07_thumbnails, "safe_fetcher", lambda: made.platforms)
    monkeypatch.setattr(b07_thumbnails, "put_in_site_bucket", lambda *stored: made.stored.append(stored))
    return made


def capture(world, address=YOUTUBE, identity=EDITOR_PERSON, **fields):
    event = door_event(STAFF_DOOR, "reference.capture_thumbnail", {"lineageId": "reference-1", "videoAddress": address, **fields}, identity=identity, actorKind="person")
    return run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=world.services, log=world.logged.append)


def test_an_editor_gets_a_copy_named_for_the_lineage_and_the_pictures_hash(world):
    answer = capture(world)
    assert answer["ok"] is True, answer
    result = answer["result"]
    assert SOURCE_PATH.match(result["path"]) and (result["width"], result["height"], result["mediaType"]) == (480, 360, "image/jpeg")
    [(key, body, media_type, digest)] = world.stored
    assert key == f"media/{result['path']}" and body == jpeg() and media_type == "image/jpeg" and digest == result["sha256"]
    assert world.platforms.asked == [YOUTUBE_PICTURE]


def test_another_platform_is_asked_through_oembed(world):
    assert capture(world, VIMEO)["result"]["platform"] == "vimeo"
    assert world.platforms.asked[0].startswith("https://vimeo.com/api/oembed.json?") and world.platforms.asked[1:] == [VIMEO_PICTURE]


@pytest.mark.parametrize("answer", [HostAnsweredWithStatus(404, "gone"), jpeg(120, 90)])
def test_a_missing_picture_or_a_stand_in_is_a_settled_none(world, answer):
    world.platforms.pictures[YOUTUBE_PICTURE] = answer
    assert capture(world)["result"]["state"] == "none" and world.stored == []


@pytest.mark.parametrize("answer", [HostAnsweredWithStatus(403, "no"), HostAnsweredWithStatus(429, "slow down"), HostAnsweredWithStatus(500, "oops"), FetchRefused("not a picture"), b"\xff\xd8\xff"])
def test_a_refusal_or_an_unreadable_answer_is_never_taken_for_no_thumbnail(world, answer):
    world.platforms.pictures[YOUTUBE_PICTURE] = answer
    refused = capture(world)
    assert refused["error"] == "not_reachable" and "dQw4w9WgXcQ" not in refused["message"] and world.stored == []


def test_an_oembed_host_that_refuses_the_server_is_not_a_settled_none(world):
    world.platforms.oembed = HostAnsweredWithStatus(403, "no")
    assert capture(world, VIMEO)["error"] == "not_reachable"
    world.platforms.oembed = HostAnsweredWithStatus(404, "gone")
    world.records.clear()
    assert capture(world, VIMEO)["result"]["state"] == "none"


@pytest.mark.parametrize("address", ["https://example.org/a.jpg", "https://169.254.169.254/latest/meta-data", "file:///etc/passwd", YOUTUBE_PICTURE])
def test_only_a_video_on_a_known_platform_is_fetched(world, address):
    assert capture(world, address)["error"] == "not_a_video" and world.platforms.asked == [] and world.stored == []


def test_the_caller_cannot_name_the_picture_or_its_place(world):
    assert capture(world, path="media/x.jpg")["error"] == "invalid_input"
    assert SOURCE_PATH.match(capture(world, lineageId="../../site/home")["result"]["path"])


def test_a_reader_and_a_role_are_refused_and_a_shared_stack_has_no_such_operation(world, monkeypatch):
    assert capture(world, identity=person("rita", "reader"))["error"] == "not_authorized"
    assert capture(world, identity=RUNNER_IDENTITY)["error"] == "not_authorized"
    monkeypatch.setenv(TENANCY_MODE_ENVIRONMENT_VARIABLE, "shared")
    assert capture(world, identity=person("ada", papyrus_tenant_admin="alpha"))["error"] == "not_available"
    assert world.platforms.asked == []


def test_the_fetcher_is_the_safe_one_with_the_thumbnails_size_cap():
    fetcher = b07_thumbnails.safe_fetcher()
    assert isinstance(fetcher, SafeFetcher) and fetcher.max_bytes == MAXIMUM_BYTES
    assert 2 * (fetcher.deadline_seconds + fetcher.socket_seconds) <= 25


def test_the_store_only_puts_in_the_sites_own_bucket(monkeypatch):
    import boto3

    sent = []
    monkeypatch.setenv("PAPYRUS_DOOR_AUDIT_BUCKET", "site-bucket")
    monkeypatch.setattr(boto3, "client", lambda service: type("Bucket", (), {"put_object": lambda self, **arguments: sent.append(arguments)})())
    b07_thumbnails.put_in_site_bucket("media/assets/reference-thumbnails/x.jpg", b"x", "image/jpeg", "digest")
    assert sent == [{"Bucket": "site-bucket", "Key": "media/assets/reference-thumbnails/x.jpg", "Body": b"x", "ContentType": "image/jpeg", "Metadata": {"sha256": "digest"}}]


def test_a_capture_needs_no_library_the_functions_bundle_lacks():
    program = f"""
import struct, sys
sys.path.insert(0, {str(SOURCE)!r})
allowed = set(sys.stdlib_module_names) | {{"papyrus_content"}}
class OnlyTheBundle:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] not in allowed and not name.startswith("_"):
            raise ModuleNotFoundError(name, name=name)
sys.meta_path.insert(0, OnlyTheBundle())
from papyrus_content.door_ops import b07_thumbnails as thumbnails
from papyrus_content.images.safe_fetch import Fetched
class Host:
    def fetch(self, address):
        return Fetched(bytes.fromhex({jpeg().hex()!r}), "image/jpeg", address, address)
print(thumbnails.fetch_video_thumbnail({YOUTUBE!r}, "youtube", Host()).width)
"""
    completed = subprocess.run([sys.executable, "-I", "-c", program], capture_output=True, text=True, timeout=60)
    assert completed.stdout.strip() == "480", completed.stderr
