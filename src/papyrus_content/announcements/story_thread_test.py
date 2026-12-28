"""The X thread a person writes with the article (PPY-0459bb): one Announcement and one live X Delivery for a Story, in every order of events.

The behaviour is features_backend/announcements/announcement-story-thread.feature; these are the record-level parts over the same records the specs use. No network, no AWS.
"""
from __future__ import annotations

import json

import pytest

from papyrus_content.announcements import delivery_text, edit_handlers, public_paths, story_thread, thread
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries, Plan
from papyrus_content.announcements.delivery_versions import Versions
from papyrus_content.announcements.fakes import StoryRecordsBackend
from papyrus_content.announcements.link_reads import StoryRef
from papyrus_content.announcements.records import announcement_id, story_published_key
from papyrus_content.announcements.eligibility import load_story
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles
from papyrus_content.announcements.review_policy import ReviewChoice
from papyrus_content import story_address
from papyrus_content.images.handlers import Caller, execute

NOW, LATER = "2026-12-09T10:00:00Z", "2026-12-14T14:00:00Z"
ORIGIN = "https://machines.example"
#: The site's URL settings as the deploy hands them over (``SITE_URLS_JSON``): clean addresses at the root, so the Story "live" is at /live.
URLS = json.dumps({"style": "clean"})
BODY = """## One

::image{src="assets/a/one.png" alt="A box with a secret inside"}

## Two

::image{src="assets/a/two.png" alt="Two boxes joined by an arrow"}
"""
PERSON = Caller(kind="person", subject="ellie", is_admin=False)
AGENT = Caller(kind="agent", subject="announce")
LEAD_PICTURE = {"source": "assets/a/two.png", "sourceDark": None, "alt": "Two boxes joined by an arrow", "caption": ""}
WRITTEN = [{"text": "A box can keep a secret.", "kind": "lead", "picture": dict(LEAD_PICTURE)},
           {"text": "Inside the box.", "kind": "illustration", "picture": {"source": "assets/a/one.png", "sourceDark": None, "alt": "A box with a secret inside", "caption": ""}},
           {"text": "Read it:\n\n{link}", "kind": "link", "picture": None}]


class World:
    def __init__(self, monkeypatch, *, published=False, stars=5):
        monkeypatch.setattr(edit_handlers, "_publication", lambda client: "publication")
        monkeypatch.setattr(public_paths, "_cache", {})
        self.backend = StoryRecordsBackend()
        self.files = MemoryDeliveryFiles(self.backend)
        self.deliveries = Deliveries(self.backend, self.files)
        self.announcements = Announcements(self.backend, self.deliveries)
        self.backend.add_story("live", stars=stars, published=published, body=BODY, summary="A secret.")
        self.environ = {"SITE_ORIGIN": ORIGIN, "SITE_URLS_JSON": URLS}
        self.handlers = edit_handlers.signed_in_handlers(client_factory=lambda: self.backend, files=self.files, clock=lambda: NOW,
                                                         stories=lambda client, lineage: load_story(client, lineage, addresses=story_address.from_environment(self.environ)))
        self.handlers["announcements_thread_start"] = lambda arguments, caller: edit_handlers.thread_start(self.backend, arguments, caller, None, self.files, NOW, account=lambda client: "mom",
                                                                                                           environ=self.environ)

    def start(self, **arguments):
        return execute("announcements_thread_start", {"story": "live", **arguments}, PERSON, self.handlers)

    def machine_post(self, state="ready"):
        plan = Plan(channel="x", account_id="mom", approval="soft", approval_policy="test", text="A machine's post.", state=state if state in ("drafted", "ready") else "ready")
        made = self.announcements.announce(dedupe_key=story_published_key("live"), kind="story_published", stories=[StoryRef("live", "live-v1", 1)], plans=[plan], created_by="announce",
                                           trigger="test", release_at=NOW, now=NOW)
        row = made.deliveries[0]
        if state not in ("drafted", "ready"):
            row = self.deliveries.finish(row, state, by="worker", note=state, now=NOW)
        return row

    def x_rows(self):
        return [row for row in self.deliveries.for_announcement(announcement_id(story_published_key("live"))) if row["channel"] == "x"]

    def live(self):
        return [row for row in self.x_rows() if row["state"] != "superseded"]


def made(world, **arguments):
    answer = world.start(**arguments)
    assert answer["ok"], answer
    return answer["result"]


def test_a_thread_written_before_publish_is_the_stories_one_announcement_and_one_x_delivery(monkeypatch):
    world = World(monkeypatch)
    answer = made(world)
    rows = world.x_rows()
    assert [row["id"] for row in rows] == [answer["id"]] and rows[0]["state"] == "drafted" and rows[0]["draftedBy"] == "human"
    assert world.announcements.by_dedupe_key(story_published_key("live"))["id"] == answer["announcement"]
    assert thread.is_thread(rows[0]) and answer["link"].startswith(ORIGIN + "/") and answer["replaced"] is None
    assert world.announcements.for_story("live")[0]["deliveries"][0]["id"] == answer["id"]


def test_a_thread_given_with_its_posts_is_validated_and_saved_as_given(monkeypatch):
    world = World(monkeypatch)
    link = made(World(monkeypatch))["link"]
    posts = [{**post, "text": post["text"].replace("{link}", link)} for post in WRITTEN]
    refused = world.start(posts=posts[:1])
    assert refused["ok"] is False and refused["error"]["code"] == "constraint_conflict" and "Nothing was saved" in refused["error"]["message"] and world.x_rows() == []
    answer = made(world, posts=posts)
    row = world.deliveries.get(answer["id"])
    assert [post.text for post in thread.posts_in(row, delivery_text.head_entry(row), world.deliveries.text(row))] == [post["text"] for post in posts]


def test_an_agent_starts_a_thread_for_the_person_it_acts_for_and_it_is_recorded_as_their_agent(monkeypatch):
    world = World(monkeypatch)
    answer = execute("announcements_thread_start", {"story": "live", "agent": "Claude"}, Caller(kind="agent", subject="ellie"), world.handlers)
    assert answer["ok"], answer
    row = world.deliveries.get(answer["result"]["id"])
    assert row["state"] == "drafted"
    assert "ellie via cli (Claude)" in json.dumps(row["history"]) and len(world.x_rows()) == 1


def test_an_agent_with_no_person_behind_it_cannot_start_a_thread(monkeypatch):
    world = World(monkeypatch)
    answer = execute("announcements_thread_start", {"story": "live"}, Caller(kind="agent", subject=""), world.handlers)
    assert answer["ok"] is False and answer["error"]["code"] == "not_authorized" and world.x_rows() == []


def test_a_thread_replaces_a_single_post_that_has_not_gone_and_that_post_can_no_longer_send(monkeypatch):
    world = World(monkeypatch, published=True)
    single = world.machine_post("ready")
    answer = made(world)
    assert answer["replaced"] == single["id"]
    old = world.deliveries.get(single["id"])
    assert old["state"] == "superseded" and old["supersededBy"] == answer["id"]
    assert [row["id"] for row in world.live()] == [answer["id"]]
    assert world.deliveries.releasable(old, "2030-01-01T00:00:00Z")[0] is False


def test_a_story_already_announced_on_x_refuses_a_thread_naming_the_post(monkeypatch):
    world = World(monkeypatch, published=True)
    single = world.machine_post("ready")
    sent = world.deliveries.finish(single, "sent", by="worker", note="sent", now=NOW)
    world.deliveries.record_result(sent, "https://x.com/mom/status/1", by="worker", now=NOW)
    answer = world.start()
    assert answer["ok"] is False and answer["error"]["code"] == "constraint_conflict"
    assert "already announced on X at https://x.com/mom/status/1" in answer["error"]["message"] and "second announcement" in answer["error"]["message"]
    assert [row["id"] for row in world.x_rows()] == [single["id"]]


def test_a_withdrawn_announcement_is_not_started_again_by_a_thread(monkeypatch):
    world = World(monkeypatch, published=True)
    single = world.machine_post("withdrawn")
    answer = world.start()
    assert answer["ok"] is False and "withdrawn" in answer["error"]["message"]
    assert [row["id"] for row in world.x_rows()] == [single["id"]]


def test_a_second_thread_is_the_first_ones_to_edit_never_another_delivery(monkeypatch):
    world = World(monkeypatch)
    first = made(world)
    again = world.start()
    assert again["ok"] is False and first["id"] in again["error"]["message"] and len(world.x_rows()) == 1


def test_the_thread_is_released_when_its_story_publishes_whatever_the_rating(monkeypatch):
    world = World(monkeypatch, stars=3)
    answer = made(world)
    posts = [thread.Post(thread.LEAD, "A box can keep a secret.", dict(LEAD_PICTURE)), thread.Post(thread.LINK_POST, f"Read it:\n\n{answer['link']}")]
    Versions(world.deliveries).save_thread(answer["id"], replaces=1, posts=[post.record() for post in posts], available=thread.illustrations(BODY), by="ellie", now=NOW)
    row = world.deliveries.get(answer["id"])
    choice = ReviewChoice("soft", "publish_soft", "publication", None, 1)
    ready, why = story_thread.release(world.deliveries, row, choice=choice, text=world.deliveries.text(row), by="announce", now=LATER)
    assert why is None and ready["state"] == "ready" and ready["approval"] == "soft"
    again, nothing = story_thread.release(world.deliveries, ready, choice=choice, text=world.deliveries.text(ready), by="announce", now=LATER)
    assert nothing is None and again["state"] == "ready" and again["revision"] == ready["revision"]


def test_an_unfinished_thread_is_not_released_and_says_why(monkeypatch):
    world = World(monkeypatch)
    row = world.deliveries.get(made(world)["id"])
    held, why = story_thread.release(world.deliveries, row, choice=None, text=world.deliveries.text(row), by="announce", now=LATER)
    assert held["state"] == "drafted" and "not finished" in why and "at least two posts" in why


@pytest.mark.parametrize("state", ["drafted", "ready", "blocked", "failed", "dry_run"])
def test_every_state_a_single_post_has_not_gone_in_can_be_replaced(monkeypatch, state):
    world = World(monkeypatch, published=True)
    world.machine_post(state)
    made(world)
    assert len(world.live()) == 1 and world.live()[0]["draftedBy"] == "human"


def test_the_write_door_says_when_it_cannot_read_the_publications_review():
    """A thread of a published Story is released under the site's policy, read from the site store; a function not told where it is says so (PPY-e05b8a)."""
    from papyrus_content.images.handlers import ImageOperationError

    for environ in ({}, {"PAPYRUS_SITE_BUCKET": "bucket"}, {"PAPYRUS_TENANT_ID": "tenant"}):
        with pytest.raises(ImageOperationError, match="cannot be read here"):
            edit_handlers._publication_policy(object(), environ)


def _thread_with_link(world, link):
    answer = {"id": world.x_rows()[0]["id"]}
    posts = [thread.Post(thread.LEAD, "A box can keep a secret.", dict(LEAD_PICTURE)).record(), thread.Post(thread.LINK_POST, f"Read it:\n\n{link}").record()]
    Versions(world.deliveries).save_thread(answer["id"], replaces=1, posts=posts, available=thread.illustrations(BODY), by="ellie", now=NOW, link=link)
    return answer["id"], world.deliveries.get(answer["id"])


def _carried(world, row):
    return thread.canonical_link(Versions(world.deliveries).thread_posts(row))


CHOICE = ReviewChoice("soft", "publish_soft", "publication", None, 1)
CANONICAL = ORIGIN + "/articles/f8741197/live/?utm_source=x&utm_medium=social&utm_campaign=announcement"


def test_a_thread_written_with_the_rebuilt_address_is_relinked_to_the_canonical_one_when_its_story_publishes(monkeypatch):
    world = World(monkeypatch)
    wrong = made(world)["link"]
    delivery_id, row = _thread_with_link(world, wrong)
    version_before = int(row["version"])
    ready, why = story_thread.release(world.deliveries, row, choice=CHOICE, text=world.deliveries.text(row), by="announce", now=LATER,
                                      canonical_link=lambda: CANONICAL, rebuilt_link=wrong)
    assert why is None and ready["state"] == "ready"
    assert int(ready["version"]) == version_before + 1 and _carried(world, ready) == CANONICAL
    newest = delivery_text.head_entry(ready)
    assert newest["owner"] == "machine" and newest["by"] == "announce"
    first_post = thread.posts_in(ready, newest, world.deliveries.text(ready))[0]
    assert first_post.text == "A box can keep a secret."


def test_a_thread_that_already_carries_the_canonical_address_is_not_given_another_version(monkeypatch):
    world = World(monkeypatch)
    made(world)
    delivery_id, row = _thread_with_link(world, CANONICAL)
    ready, why = story_thread.release(world.deliveries, row, choice=CHOICE, text=world.deliveries.text(row), by="announce", now=LATER,
                                      canonical_link=lambda: CANONICAL, rebuilt_link="https://other.example/live")
    assert why is None and ready["state"] == "ready" and int(ready["version"]) == int(row["version"])


def test_a_thread_with_the_wrong_address_waits_in_words_while_the_sitemap_does_not_list_the_page(monkeypatch):
    world = World(monkeypatch)
    wrong = made(world)["link"]
    delivery_id, row = _thread_with_link(world, wrong)
    held, why = story_thread.release(world.deliveries, row, choice=CHOICE, text=world.deliveries.text(row), by="announce", now=LATER,
                                     canonical_link=lambda: None, rebuilt_link="https://elsewhere.example/live")
    assert held["state"] == "drafted" and int(held["version"]) == int(row["version"]) and "sitemap does not list the published page yet" in why
    released, nothing = story_thread.release(world.deliveries, row, choice=CHOICE, text=world.deliveries.text(row), by="announce", now=LATER,
                                             canonical_link=lambda: None, rebuilt_link=wrong)
    assert nothing is None and released["state"] == "ready" and _carried(world, released) == wrong


def test_a_pinned_link_post_keeps_its_pin_when_it_is_relinked(monkeypatch):
    world = World(monkeypatch)
    wrong = made(world)["link"]
    delivery_id, row = _thread_with_link(world, wrong)
    ready, why = story_thread.release(world.deliveries, row, choice=CHOICE, text=world.deliveries.text(row), by="announce", now=LATER,
                                      canonical_link=lambda: CANONICAL, rebuilt_link=wrong)
    before, after = delivery_text.head_entry(row)["blocks"], delivery_text.head_entry(ready)["blocks"]
    assert [block["pinned"] for block in after] == [block["pinned"] for block in before]
