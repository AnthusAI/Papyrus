import json

import boto3
import pytest

from .. import references_thumbnails, story_images
from ..command_registry import BY_PATH, BY_ROUTE
from ..command_runner import InvalidArgument, Principal, StaffReads, run_command
from ..door_ops import b07_thumbnails
from ..door_ops.b07_thumbnails_test import YOUTUBE_PICTURE, Platforms, jpeg
from ..door_ops.door import STAFF_DOOR, run_door
from ..door_ops.door_fakes import DoorWorld, door_event, person
from ..images.safe_fetch import HostAnsweredWithStatus
from ..reference_curation_store import CurationError, correct_reference_capture
from ..reference_thumbnails import SOURCE_PATH, read_picture
from ..tenant_context import build_event_tenant_context
from . import B07
from .audit import audit_captured
from .roles import EDITOR
from ..tenancy import TENANCY_MODE_ENVIRONMENT_VARIABLE

WORDS = B07.CAPTURE_THUMBNAILS_WORDS
CORPUS = "knowledge-corpus-papers"
EDITOR_PERSON = Principal("staff", "ed@example.test")
EDITOR_AGENT = Principal("staff", "agent-1", is_agent=True, delegated_by="ed@example.test")
OPERATOR = Principal("staff", "arn:operator", is_operator=True)


def video(number, **fields):
    address = "https://www.youtube.com/watch?v=" + ("dQw4w9WgXcQ" if number == 1 else f"{number:011d}")
    return {"id": f"reference-{number}-v1", "lineageId": f"reference-{number}", "title": f"Talk {number}", "sourceUri": address, "medium": "video",
            "feedArrivalAt": f"2026-12-{29 - number:02d}T00:00:00Z", "mediumFeedKey": f"{CORPUS}#video#accepted", **fields}


class SiteWithVideosAndAStaffDoor:
    """A fake site that holds video References, answers ``correctReferenceCapture`` with the real rules, and runs ``staffOperation`` through the real door frame."""

    endpoint = "https://api.example.test/graphql"
    tenant_id = None

    def __init__(self, *rows):
        self.rows = {row["id"]: row for row in rows}
        self.door = DoorWorld()
        self.platforms = Platforms()
        self.platforms.pictures.update({YOUTUBE_PICTURE.replace("dQw4w9WgXcQ", f"{number:011d}"): jpeg() for number in range(30)})
        self.stored, self.door_calls, self.recorded = [], [], []

    def iterate_newest_first(self, index_name, key_value, **_):
        assert index_name == "referencesByMediumFeedAndArrival"
        return iter(sorted((dict(row) for row in self.rows.values() if row["mediumFeedKey"] == key_value), key=lambda row: row["feedArrivalAt"], reverse=True))

    def get_record(self, model, record_id):
        return dict(self.rows[record_id]) if model == "Reference" else None

    def update_record(self, model, payload):
        self.rows[payload["id"]].update(payload)

    def graphql(self, query, variables=None):
        if "staffOperation(" in query:
            self.door_calls.append(variables)
            arguments = {name: value for name, value in variables.items() if name not in ("op", "input", "requestId")}
            event = door_event(STAFF_DOOR, variables["op"], variables["input"], identity=person("ed", "editor"), request_id=variables["requestId"], **arguments)
            return {"staffOperation": json.dumps(run_door(STAFF_DOOR, event, build_event_tenant_context(event), services=self.door.services, log=self.door.logged.append))}
        assert "correctReferenceCapture(" in query, query
        payload = json.loads(variables["input"])
        self.recorded.append(payload)
        try:
            answer = correct_reference_capture(self, payload, {"username": "ed"})
        except CurationError as error:
            answer = {"ok": False, "errors": [{"message": str(error)}]}
        return {"correctReferenceCapture": json.dumps(answer)}


def run(principal, fake_site, *, through=None, **arguments):
    staff = StaffReads(fake_site)
    staff.site_admin = False
    staff.available_commands = frozenset({WORDS})
    if through:
        staff.through = through
    return run_command(principal, WORDS, {"corpusKey": "papers", "pace": 0, **arguments}, staff=staff)


@pytest.fixture(autouse=True)
def no_aws_and_no_waiting(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A hosted call reached AWS outside the door.")

    for name in ("client", "resource", "Session"):
        monkeypatch.setattr(boto3, name, refuse)
    for name in ("PAPYRUS_GRAPHQL_AUTH", "PAPYRUS_TENANT_ID", TENANCY_MODE_ENVIRONMENT_VARIABLE, "PAPYRUS_SINGLE_PUBLICATION_BACKEND"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def site(monkeypatch):
    made = SiteWithVideosAndAStaffDoor(video(1), video(2))
    connect_the_door(made, monkeypatch.setattr)
    return made


def connect_the_door(made, replace_attribute):
    replace_attribute(b07_thumbnails, "safe_fetcher", lambda: made.platforms)
    replace_attribute(b07_thumbnails, "put_in_site_bucket", lambda key, *_: made.stored.append(key))


@pytest.fixture()
def own_connection(monkeypatch):
    """The command line's own fetch and store, in memory; the store records the lane it was opened on."""
    from ..user_auth_mode import graphql_lane

    lanes, puts = [], []
    monkeypatch.setattr(references_thumbnails.Run.__init__, "__kwdefaults__", {**references_thumbnails.Run.__init__.__kwdefaults__,
                        "fetch": lambda address: read_picture(real_picture(), "youtube", address)})
    store = type("Store", (), {"put": lambda self, key, path, **_: puts.append(key)})()
    monkeypatch.setattr(story_images, "open_media_store", lambda bucket, pool: lanes.append((graphql_lane(), bucket, pool)) or store)
    return lanes, puts


def real_picture():
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (480, 360)).save(buffer, "JPEG")
    return buffer.getvalue()


def test_the_verb_is_for_editors_and_keeps_its_flags():
    assert B07.MOVED[WORDS].least_role == EDITOR
    command = BY_ROUTE[BY_PATH[tuple(WORDS.split())].route]
    assert set(command.optional) == {"corpusKey", "status", "limit", "pace", "bucket", "identityPoolId", "write"}


def test_the_preview_is_the_same_on_both_surfaces_and_asks_nobody(site):
    answers = [run(EDITOR_PERSON, site, through=through) for through in ("cli", None)]
    assert answers[0] == {name: value for name, value in answers[1].items() if name != "errorText"} and answers[0]["text"].count("\twould_fetch\t") == 2
    assert site.door_calls == [] and site.recorded == []


def test_a_hosted_write_fetches_through_the_door_and_records_as_the_caller(site):
    with audit_captured() as records:
        answer = run(EDITOR_AGENT, site, write=True)
    assert answer["exitCode"] == 0 and answer["text"].count("\tstored\t") == 2, answer
    assert all(SOURCE_PATH.match(row["thumbnailPath"]) for row in site.rows.values())
    assert sorted(site.stored) == sorted(f"media/{row['thumbnailPath']}" for row in site.rows.values())
    assert {(call["actorKind"], call["onInstructionOf"]) for call in site.door_calls} == {("agent", "ed@example.test")}
    assert (records[0]["person"], records[0]["agentSubject"]) == ("ed@example.test", "agent-1")
    assert "already_have 2" in run(EDITOR_PERSON, site, write=True)["text"] and len(site.door_calls) == 2


def test_a_platform_that_refuses_the_server_records_nothing_and_points_to_the_command_line(monkeypatch):
    refusing = SiteWithVideosAndAStaffDoor(*(video(number) for number in range(1, 5)))
    connect_the_door(refusing, monkeypatch.setattr)
    refusing.platforms.pictures = {address: HostAnsweredWithStatus(403, "no") for address in refusing.platforms.pictures}
    answer = run(EDITOR_PERSON, refusing, write=True)
    assert answer["exitCode"] == references_thumbnails.EXIT_BLOCKED and "not a cloud machine" in answer["errorText"]
    assert len(refusing.door_calls) == 3 and refusing.recorded == [] and refusing.stored == []


def test_a_video_with_no_picture_is_settled_as_none(site):
    site.platforms.pictures[YOUTUBE_PICTURE] = HostAnsweredWithStatus(404, "gone")
    run(EDITOR_PERSON, site, write=True, limit=1)
    assert site.rows["reference-1-v1"]["thumbnailPath"] == "none"


def test_a_door_that_is_closed_stops_the_run_with_its_own_words(site):
    site.door.hold = {"held": True, "since": None}
    answer = run(EDITOR_PERSON, site, write=True)
    assert answer["exitCode"] == 2 and "hold" in answer["errorText"].lower() and len(site.door_calls) == 1 and site.recorded == []


def test_a_hosted_call_is_bounded_and_chooses_no_storage(monkeypatch):
    many = SiteWithVideosAndAStaffDoor(*(video(number) for number in range(1, 9)))
    connect_the_door(many, monkeypatch.setattr)
    run(EDITOR_PERSON, many, write=True)
    assert len(many.door_calls) == B07.LONGEST_HOSTED_BATCH_OF_THUMBNAILS
    for refused in ({"write": True, "limit": 6}, {"bucket": "other"}, {"identityPoolId": "other"}, {"site": "other.example.test"}, {"auth": "iam"}):
        with pytest.raises(InvalidArgument):
            run(EDITOR_PERSON, many, **refused)


@pytest.mark.parametrize("lane, principal", [("user", EDITOR_PERSON), ("iam", OPERATOR)])
def test_the_command_line_fetches_and_stores_itself_on_the_lane_it_was_given(site, own_connection, monkeypatch, lane, principal):
    monkeypatch.setenv("PAPYRUS_GRAPHQL_AUTH", lane)
    lanes, puts = own_connection
    answer = run(principal, site, through="cli", write=True, bucket="site-bucket", identityPoolId="pool")
    assert answer["exitCode"] == 0 and answer["text"].count("\tstored\t") == 2 and site.door_calls == []
    assert lanes == [(lane, "site-bucket", "pool")] and len(puts) == 2 and len(site.recorded) == 2
