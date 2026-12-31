"""A thread as structured posts (PPY-6e1170): recorded on each version, saved whole by show-thread and save-thread, previewed post by post, and scheduled by a person.

The behaviour is features_backend/announcements/announcement-thread-posts.feature; these are the pure and handler-level parts, over the same records the specs use. No network, no AWS.
"""
from __future__ import annotations

import json

import pytest
import yaml

from papyrus_content.announcements import delivery_text as dt
from papyrus_content.announcements import edit_handlers, public_paths, thread
from papyrus_content.announcements.decisions import Announcements
from papyrus_content.announcements.deliveries import Deliveries, Plan
from papyrus_content.announcements.delivery_versions import Versions
from papyrus_content.announcements.fakes import StoryRecordsBackend
from papyrus_content.announcements.link_reads import StoryRef
from papyrus_content.announcements.eligibility import load_story
from papyrus_content.announcements.records_fakes import MemoryDeliveryFiles
from papyrus_content.story_address import SiteAddresses
from papyrus_content.images.handlers import Caller, execute

LINK = "https://machines.example/live?utm_source=x&utm_medium=social&utm_campaign=announcement"
#: The site's URL settings: clean addresses at the root, so the Story "live" is at /live.
ADDRESSES = SiteAddresses.from_urls({"style": "clean"})
NOW, LATER = "2026-12-09T10:00:00Z", "2026-12-14T14:00:00Z"
BODY = """## One

::image{src="assets/a/one.png" srcDark="assets/a/one.dark.png" alt="A box with a secret inside" caption="One"}

## Two

::image{src="assets/a/two.png" alt="Two boxes joined by an arrow"}

## Three

::image{src="assets/a/three.png" alt="Three layers"}
"""
PRICES = {"createPost": "0.015", "createPostWithUrl": "0.2", "mediaUpload": "0.005", "asOf": "2026-12-08"}
PERSON = Caller(kind="person", subject="ellie", is_admin=False)
AGENT = Caller(kind="agent", subject="announce")
AGENT_WITHOUT_PERSON = Caller(kind="agent", subject="")


def picture(name: str, alt: str, dark: str | None = None, caption: str = "") -> dict:
    return {"source": f"assets/a/{name}.png", "sourceDark": dark, "alt": alt, "caption": caption}


ONE = picture("one", "A box with a secret inside", "assets/a/one.dark.png", "One")
TWO = picture("two", "Two boxes joined by an arrow")
THREE = picture("three", "Three layers")


def drafted() -> list[thread.Post]:
    return [thread.Post(thread.LEAD, "A system can keep a secret from itself.", dict(THREE)), thread.Post(thread.ILLUSTRATION, "A box can hold a secret.", dict(ONE)),
            thread.Post(thread.ILLUSTRATION, "Information flows along channels.", dict(TWO)), thread.Post(thread.LINK_POST, f"The full essay:\n\n{LINK}")]


class World:
    def __init__(self, monkeypatch, *, settings=None):
        monkeypatch.setattr(edit_handlers, "_publication", lambda client: "publication")
        monkeypatch.setattr(public_paths, "_cache", {})
        self.backend = StoryRecordsBackend()
        self.files = MemoryDeliveryFiles(self.backend)
        self.deliveries = Deliveries(self.backend, self.files)
        self.versions = Versions(self.deliveries)
        self.backend.add_story("live", stars=5, body=BODY, summary="A secret.")
        self.announcements = Announcements(self.backend, self.deliveries)
        self.settings = settings if settings is not None else {"prices": PRICES, "spacing": {"x#mom": 60}}
        self.handlers = edit_handlers.signed_in_handlers(client_factory=lambda: self.backend, files=self.files, clock=lambda: NOW, settings=lambda client: self.settings,
                                                         rules=lambda client, section, language, channel: {"document": {"guidelineFiles": []}, "layers": []},
                                                         stories=lambda client, lineage: load_story(client, lineage, addresses=ADDRESSES))

    def thread(self, name="thread", posts=None, *, account="mom", release=LATER, approval="hard", structured=True) -> str:
        posts = posts or drafted()
        plan = Plan(channel="x", account_id=account, approval=approval, approval_policy="test", text=thread.words_of(posts), lock_at=release, posts=thread.structure_of(posts) if structured else ())
        made = self.announcements.announce(dedupe_key=name, kind="story", stories=[StoryRef("live", "live-v1", 1)], plans=[plan], created_by="announce", trigger="test", release_at=release, now=NOW)
        return made.deliveries[0]["id"]

    def row(self, delivery: str) -> dict:
        return self.deliveries.get(delivery)

    def run(self, operation: str, arguments: dict, caller: Caller = PERSON) -> dict:
        return execute(operation, arguments, caller, self.handlers)


@pytest.fixture
def world(monkeypatch):
    return World(monkeypatch)


# --- recording ------------------------------------------------------------------------------------------------------------------------------------


def test_a_thread_version_records_each_posts_kind_and_picture_and_its_words_are_the_posts_joined(world):
    delivery = world.thread()
    row = world.row(delivery)
    entry = dt.head_entry(row)
    assert [post["kind"] for post in entry["posts"]] == ["lead", "illustration", "illustration", "link"]
    assert entry["posts"][1]["picture"] == ONE and entry["posts"][0]["picture"] == THREE
    assert world.deliveries.text(row) == thread.join_posts([post.text for post in drafted()])
    assert [post.record() for post in world.versions.thread_posts(row)] == [post.record() for post in drafted()]
    assert thread.is_thread(row)


def test_the_catalog_holds_no_post_text_beside_the_words(world):
    entry = dt.head_entry(world.row(world.thread()))
    assert all(set(post) == {"kind", "picture"} for post in entry["posts"])


def test_a_save_is_one_new_version_of_the_whole_thread_and_the_old_version_stays_readable(world):
    delivery = world.thread()
    posts = drafted()
    posts[2] = thread.Post(thread.ILLUSTRATION, "Channels carry information.", dict(TWO))
    saved = world.versions.save_thread(delivery, replaces=1, posts=[post.record() for post in posts], available=thread.illustrations(BODY), by="ellie", now=NOW)
    assert saved.status == "saved" and saved.row["version"] == 2
    row = world.row(delivery)
    assert [post.text for post in world.versions.thread_posts(row)][2] == "Channels carry information."
    assert [post.text for post in world.versions.thread_posts(row, 1)][2] == "Information flows along channels."   # version history unchanged
    assert dt.entry_of(row, 2)["owner"] == "human" and dt.entry_of(row, 2)["replaces"] == 1


# --- editing --------------------------------------------------------------------------------------------------------------------------------------


def save(world, delivery, posts, replaces=None, **options):
    row = world.row(delivery)
    return world.versions.save_thread(delivery, replaces=replaces or int(row["version"]), posts=[post if isinstance(post, dict) else post.record() for post in posts],
                                      available=thread.illustrations(BODY), by="ellie", now=NOW, **options)


def test_posts_can_be_added_removed_and_reordered(world):
    delivery = world.thread()
    posts = drafted()
    added = [*posts[:3], thread.Post(thread.SUMMARY, "A point with no picture."), posts[3]]
    save(world, delivery, added)
    assert [post.kind for post in world.versions.thread_posts(world.row(delivery))] == ["lead", "illustration", "illustration", "summary", "link"]
    save(world, delivery, [added[0], added[2], added[1], added[3], added[4]])
    assert [post.picture["source"] for post in world.versions.thread_posts(world.row(delivery)) if post.picture] == ["assets/a/three.png", "assets/a/two.png", "assets/a/one.png"]
    save(world, delivery, [added[0], added[1], added[4]])
    assert len(world.versions.thread_posts(world.row(delivery))) == 3 and world.row(delivery)["version"] == 4


def test_a_picture_can_be_attached_replaced_and_removed(world):
    delivery = world.thread()
    posts = drafted()
    posts[1] = thread.Post(posts[1].kind, posts[1].text, {**THREE, "source": "assets/a/two.png", "alt": "Two boxes joined by an arrow"})   # replace one.png with two.png...
    posts[2] = thread.Post(posts[2].kind, posts[2].text, None)                                                                              # ...and take it off the other post
    save(world, delivery, posts)
    shown = world.versions.thread_posts(world.row(delivery))
    assert shown[1].picture["source"] == "assets/a/two.png" and shown[2].picture is None
    posts[1] = thread.Post(posts[1].kind, posts[1].text, None)
    save(world, delivery, posts)
    assert world.versions.thread_posts(world.row(delivery))[1].picture is None


def test_the_dark_picture_comes_from_the_story_and_a_dark_file_names_the_light_illustration(world):
    delivery = world.thread()
    posts = drafted()
    posts[1] = thread.Post(thread.ILLUSTRATION, posts[1].text, {"source": "assets/a/one.dark.png", "alt": "A box with a secret inside"})
    save(world, delivery, posts)
    assert world.versions.thread_posts(world.row(delivery))[1].picture == {"source": "assets/a/one.png", "sourceDark": "assets/a/one.dark.png", "alt": "A box with a secret inside", "caption": ""}


# --- refusals -------------------------------------------------------------------------------------------------------------------------------------


def refused(world, delivery, posts, *words):
    with pytest.raises(thread.ThreadRefused) as problem:
        save(world, delivery, posts)
    for text in words:
        assert text in str(problem.value), (text, str(problem.value))
    assert world.row(delivery)["version"] == 1 and len(dt.versions_of(world.row(delivery))) == 1, "nothing was saved"
    return problem.value


def test_a_link_anywhere_but_the_last_post_is_refused(world):
    delivery = world.thread()
    posts = drafted()
    posts[1] = thread.Post(posts[1].kind, f"See {LINK}", posts[1].picture)
    refused(world, delivery, posts, "Post 2 has a link; only the last post carries the Story's link")
    posts = drafted()
    posts[3] = thread.Post(thread.LINK_POST, "The full essay is not linked.")
    refused(world, delivery, posts, "must carry the Story's link once; it has 0")
    posts[3] = thread.Post(thread.LINK_POST, "The full essay:\n\nhttps://elsewhere.example/other")
    refused(world, delivery, posts, "not the Story's canonical link")


def test_a_lead_post_with_no_picture_is_refused_because_it_would_go_out_as_bare_text(world):
    delivery = world.thread()
    posts = drafted()
    assert posts[0].picture
    posts[0] = thread.Post(posts[0].kind, posts[0].text, None)
    refused(world, delivery, posts, thread.LEAD_WITHOUT_PICTURE)


def test_a_picture_that_is_not_one_of_the_storys_illustrations_is_refused(world):
    delivery = world.thread()
    posts = drafted()
    posts[1] = thread.Post(posts[1].kind, posts[1].text, {"source": "assets/a/elsewhere.png", "alt": "Something else"})
    refused(world, delivery, posts, "assets/a/elsewhere.png, is not one of the Story's published illustrations", "assets/a/one.png, assets/a/two.png, assets/a/three.png")


def test_a_picture_with_no_alt_text_or_too_much_is_refused(world):
    delivery = world.thread()
    posts = drafted()
    posts[1] = thread.Post(posts[1].kind, posts[1].text, {**ONE, "alt": ""})
    refused(world, delivery, posts, "post 2, assets/a/one.png, has no alt text")
    posts[1] = thread.Post(posts[1].kind, posts[1].text, {**ONE, "alt": "x" * (thread.ALT_LIMIT + 1)})
    refused(world, delivery, posts, f"is {thread.ALT_LIMIT + 1} characters; X allows {thread.ALT_LIMIT}")


def test_a_post_over_xs_weight_is_refused_with_its_weight(world):
    delivery = world.thread()
    posts = drafted()
    posts[2] = thread.Post(posts[2].kind, "secret " * 60, posts[2].picture)
    refused(world, delivery, posts, "Post 3 is too long for X by", "of 280")


def test_a_picture_used_twice_is_refused(world):
    delivery = world.thread()
    posts = drafted()
    posts[2] = thread.Post(posts[2].kind, posts[2].text, dict(ONE))
    refused(world, delivery, posts, "assets/a/one.png is on post 2 and on post 3; a picture is used once")


def test_fewer_than_two_posts_are_refused(world):
    delivery = world.thread()
    refused(world, delivery, [drafted()[-1]], "A thread has at least two posts")


def test_every_problem_is_named_at_once_and_a_post_has_a_kind_and_words(world):
    delivery = world.thread()
    posts = [{"text": "", "kind": "lead", "picture": None}, {"text": "Words", "kind": "headline", "picture": None}, drafted()[-1].record()]
    error = refused(world, delivery, posts, "Post 1 has no words", "kind 'headline'")
    assert len(error.problems) == 2


def test_a_line_that_is_only_the_separator_is_refused_inside_a_post(world):
    delivery = world.thread()
    posts = drafted()
    posts[0] = thread.Post(thread.LEAD, "One.\n---\nTwo.")
    refused(world, delivery, posts, "a line holding only ---")


# --- editing words only, and older threads ----------------------------------------------------------------------------------------------------------


def test_a_words_only_save_keeps_the_kinds_and_pictures_and_a_different_count_is_refused(world):
    delivery = world.thread()
    words = world.deliveries.text(world.row(delivery)).replace("A box can hold a secret.", "A box holds a secret.")
    world.versions.save(delivery, replaces=1, text=words, by="ellie", now=NOW)
    shown = world.versions.thread_posts(world.row(delivery))
    assert shown[1].text == "A box holds a secret." and shown[1].picture["source"] == "assets/a/one.png"
    with pytest.raises(thread.ThreadRefused, match="thread of 4 posts and these words make 3"):
        world.versions.save(delivery, replaces=2, text=thread.join_posts([post.text for post in drafted()[1:]]), by="ellie", now=NOW)
    assert world.row(delivery)["version"] == 2


def legacy_row(world, delivery):
    """A thread as it was recorded before posts were: plain words and a check named thread holding what the words do not say."""
    row = world.row(delivery)
    versions = [{key: value for key, value in entry.items() if key != "posts"} for entry in dt.versions_of(row)]
    plan = {"name": "thread", "passed": True, "problems": [], "posts": [{"kind": post.kind, "media": {"src": post.picture["source"], "srcDark": post.picture["sourceDark"], "alt": post.picture["alt"], "caption": post.picture["caption"]} if post.picture else None} for post in drafted()],
            "estimate": {"total": "0.250"}}
    return {**row, "versions": versions, "checks": [plan]}


def test_a_thread_drafted_before_posts_were_recorded_is_still_read_and_still_sends(world):
    delivery = world.thread()
    row = legacy_row(world, delivery)
    assert thread.is_thread(row)
    text = world.deliveries.text(world.row(delivery))
    assert [post.record() for post in thread.posts_of(row, text)] == [post.record() for post in drafted()]
    with pytest.raises(thread.ThreadMismatch, match="3 posts and the thread plan has 4"):
        thread.posts_of(row, thread.join_posts([post.text for post in drafted()[1:]]))


def test_the_first_save_thread_of_an_older_thread_makes_it_structured(world):
    delivery = world.thread(structured=False)
    world.backend.records["Delivery"][delivery]["checks"] = json.dumps(legacy_row(world, delivery)["checks"])
    row = world.row(delivery)
    assert thread.plan_of(row) is not None and not dt.head_entry(row).get("posts")
    assert [post.record() for post in world.versions.thread_posts(row)] == [post.record() for post in drafted()]
    posts = drafted()
    posts[1] = thread.Post(posts[1].kind, "A box holds a secret.", posts[1].picture)
    save(world, delivery, posts)
    row = world.row(delivery)
    assert thread.plan_of(row) is None and dt.head_entry(row)["posts"][1]["picture"]["source"] == "assets/a/one.png"


def test_a_single_post_is_not_a_thread(world):
    delivery = world.thread("single", posts=[thread.Post("lead", "Just one post.")], structured=False)
    with pytest.raises(Exception, match="single post, not a thread"):
        world.versions.thread_posts(world.row(delivery))


# --- show-thread and save-thread ---------------------------------------------------------------------------------------------------------------------


def test_show_thread_prints_the_posts_and_the_illustrations_to_pick_from_as_yaml(world):
    delivery = world.thread()
    shown = world.run("announcements_thread_show", {"delivery": delivery})
    assert shown["ok"], shown
    result = shown["result"]
    assert result["version"] == 1 and result["headVersion"] == 1 and result["link"] == LINK
    document = yaml.safe_load(result["yaml"])
    assert document["delivery"] == delivery and [post["kind"] for post in document["posts"]] == ["lead", "illustration", "illustration", "link"]
    assert document["posts"][3]["text"] == f"The full essay:\n\n{LINK}" and document["posts"][1]["picture"]["sourceDark"] == "assets/a/one.dark.png"
    assert [(item["source"], item["usedByPost"]) for item in document["illustrations"]] == [("assets/a/one.png", 2), ("assets/a/two.png", 3), ("assets/a/three.png", 1)]
    assert "|" in result["yaml"] and "\\n" not in result["yaml"], "a post's words are a block, not an escaped line"


def test_show_thread_reads_an_older_version(world):
    delivery = world.thread()
    posts = drafted()
    posts[0] = thread.Post(thread.LEAD, "A new lead.", dict(THREE))
    save(world, delivery, posts)
    older = world.run("announcements_thread_show", {"delivery": delivery, "version": 1})["result"]
    assert older["version"] == 1 and older["headVersion"] == 2 and older["posts"][0]["text"] == "A system can keep a secret from itself."


def test_show_edit_save_round_trip_through_the_one_door(world):
    delivery = world.thread()
    document = yaml.safe_load(world.run("announcements_thread_show", {"delivery": delivery})["result"]["yaml"])
    document["posts"][1]["text"] = "A box can hold a secret inside it."
    document["posts"].insert(3, {"text": "One more point.", "kind": "summary", "picture": None})
    document["posts"][2]["picture"]["alt"] = "Two boxes with an arrow"
    saved = world.run("announcements_thread_save", {"delivery": delivery, "replaces": 1, **document})
    assert saved["ok"], saved
    assert saved["result"]["status"] == "saved" and saved["result"]["version"] == 2 and saved["result"]["posts"] == 5
    again = yaml.safe_load(world.run("announcements_thread_show", {"delivery": delivery})["result"]["yaml"])
    assert [post["text"] for post in again["posts"]] == [post["text"] for post in document["posts"]]
    assert again["posts"][2]["picture"]["alt"] == "Two boxes with an arrow" and again["version"] == 2


def test_a_save_that_names_a_stale_version_is_refused_naming_the_one_that_replaced_it(world):
    delivery = world.thread()
    posts = drafted()
    posts[0] = thread.Post(thread.LEAD, "Another lead.", dict(THREE))
    save(world, delivery, posts)
    refusal = world.run("announcements_thread_save", {"delivery": delivery, "replaces": 1, "posts": [post.record() for post in drafted()]})
    assert not refusal["ok"] and refusal["error"]["code"] == "stale_version" and "version 2" in refusal["error"]["message"]


def test_a_refused_thread_is_a_plain_sentence_with_every_problem(world):
    delivery = world.thread()
    posts = [post.record() for post in drafted()]
    posts[1]["picture"]["alt"] = ""
    posts[0]["text"] = f"A link {LINK}"
    refusal = world.run("announcements_thread_save", {"delivery": delivery, "replaces": 1, "posts": posts})
    assert not refusal["ok"] and refusal["error"]["code"] == "constraint_conflict"
    assert "Post 1 has a link" in refusal["error"]["message"] and "has no alt text" in refusal["error"]["message"] and refusal["error"]["message"].endswith("Nothing was saved.")
    assert any(problem.startswith("Post 1 has a link") for problem in refusal["error"]["details"]["problems"])   # each problem on its own, for the console to show beside its post


def test_an_agent_may_save_a_draft_recorded_as_the_persons_agent_and_a_stale_one_is_refused(world):
    delivery = world.thread()
    posts = [post.record() for post in drafted()]
    posts[2]["text"] = "Channels carry information."
    saved = world.run("announcements_thread_save", {"delivery": delivery, "replaces": 1, "posts": posts, "agent": "Claude"}, AGENT)
    entry = dt.entry_of(world.row(delivery), 2)
    assert saved["ok"] and saved["result"]["status"] == "saved" and entry["owner"] == "machine" and entry["by"] == "announce via cli (Claude)", (saved, entry)
    late = world.run("announcements_thread_save", {"delivery": delivery, "replaces": 1, "posts": posts, "agent": "Claude"}, AGENT)
    assert not late["ok"] and late["error"]["code"] == "stale_version" and world.row(delivery)["version"] == 2, late   # an interactive agent is told, never silently dropped


def test_an_agent_save_that_a_persons_pin_would_break_is_refused_naming_every_problem(world):
    delivery = world.thread()
    person = [post.record() for post in drafted()]
    person[0]["text"] = f"Read it now: {LINK}"   # a person pins a lead that carries the link
    person[3]["text"] = "The full essay."
    with pytest.raises(thread.ThreadRefused):
        thread.validate(thread.parse_posts(person, thread.illustrations(BODY)), link=LINK)
    world.versions.save(delivery, replaces=1, text=thread.words_of(thread.parse_posts(person)), by="ellie", owner=dt.HUMAN, posts=thread.structure_of(thread.parse_posts(person)), now=NOW)
    refused = world.run("announcements_thread_save", {"delivery": delivery, "replaces": 2, "posts": [post.record() for post in drafted()], "agent": "Claude"}, AGENT)
    assert not refused["ok"] and refused["error"]["code"] == "constraint_conflict", refused
    assert any("only the last post carries the Story's link" in problem for problem in refused["error"]["details"]["problems"]), refused
    assert world.row(delivery)["version"] == 2


def test_a_locked_delivery_refuses_a_late_thread_save(world):
    delivery = world.thread()
    world.deliveries._change(world.row(delivery), {"lockedAt": NOW, "lockedVersion": 1}, by="deliver", note="locked", now=NOW)
    refusal = world.run("announcements_thread_save", {"delivery": delivery, "replaces": 1, "posts": [post.record() for post in drafted()]})
    assert not refusal["ok"] and refusal["error"]["code"] == "locked"


def test_the_mcp_body_of_a_save_is_the_document_show_thread_printed(world, monkeypatch):
    from papyrus_content import command_runner
    from papyrus_content.command_runner import Principal, StaffReads

    from papyrus_content.mcp_automation_commands_test import as_tool, staff

    delivery = world.thread()
    document = world.run("announcements_thread_show", {"delivery": delivery})["result"]["yaml"].replace("A box can hold a secret.", "A box holds a secret.")
    monkeypatch.setattr(StaffReads, "_operation_handlers", lambda self: world.handlers)
    answer = as_tool(Principal("staff", "ellie"), "announcements_threads-save-revision", {"delivery": delivery, "replaces": 1, "changes": document}, staff())
    assert answer["status"] == "saved" and world.versions.thread_posts(world.row(delivery))[1].text == "A box holds a secret."
    assert command_runner  # the tool refused nothing


# --- preview --------------------------------------------------------------------------------------------------------------------------------------


def test_the_preview_numbers_the_posts_and_shows_weights_pictures_checks_and_the_cost(world):
    delivery = world.thread()
    shown = world.run("announcements_preview", {"delivery": delivery})
    assert shown["ok"], shown
    result = shown["result"]
    posts = result["thread"]["posts"]
    assert [post["label"] for post in posts] == ["1/4", "2/4", "3/4", "4/4"]
    assert posts[1]["picture"]["alt"] == "A box with a secret inside" and posts[1]["weight"] == 24 and posts[1]["limit"] == 280
    assert all(check["passed"] for post in posts for check in post["checks"]) and {"length", "words", "picture"} == {check["name"] for check in posts[0]["checks"]}
    assert {check["name"] for check in result["thread"]["checks"]} == {"count", "link", "duplicates", "alt"} and result["passed"] is True
    assert result["thread"]["estimate"]["total"] == "0.260" and "0.260" in result["thread"]["estimateWords"]   # 3 x 0.015 + 0.2 + 2 x 0.005


def test_the_preview_says_when_the_upload_price_is_missing(monkeypatch):
    world = World(monkeypatch, settings={"prices": {"createPost": "0.015", "createPostWithUrl": "0.2"}, "spacing": {}})
    delivery = world.thread()
    result = world.run("announcements_preview", {"delivery": delivery})["result"]
    assert result["thread"]["estimate"]["total"] is None and result["thread"]["estimate"]["missing"] == ["mediaUpload"]
    assert "mediaUpload price" in result["thread"]["estimateWords"]


def test_the_preview_names_what_each_post_and_the_whole_get_wrong(world):
    delivery = world.thread()
    long = "secret " * 60
    result = world.run("announcements_preview", {"delivery": delivery, "text": thread.join_posts([drafted()[0].text, long, f"Two {LINK}", f"The end {LINK}"])})["result"]
    shown = result["thread"]
    assert result["passed"] is False
    assert any("Post 2 is too long for X by" in problem for check in shown["posts"][1]["checks"] for problem in check["problems"])
    assert any(check["name"] == "link" and not check["passed"] and "Post 3 has a link" in check["problems"][0] for check in shown["checks"])


def test_the_preview_of_an_unsaved_thread_follows_the_posts_as_given(world):
    delivery = world.thread()
    posts = [post.record() for post in drafted()]
    moved = [posts[0], posts[2], posts[1], posts[3]]
    moved.insert(1, {"text": "", "kind": "summary", "picture": None})   # a new post with no words yet is shown with its problem, not refused
    result = world.run("announcements_preview", {"delivery": delivery, "posts": moved})["result"]
    shown = result["thread"]
    assert result["saved"] is False and [post["label"] for post in shown["posts"]] == ["1/5", "2/5", "3/5", "4/5", "5/5"]
    assert shown["posts"][3]["picture"]["alt"] == "A box with a secret inside" and shown["passed"] is False
    assert world.row(delivery)["version"] == 1   # nothing was saved


# --- schedule -------------------------------------------------------------------------------------------------------------------------------------


def test_a_person_moves_the_release_and_the_lock_keeps_its_distance(world):
    delivery = world.thread(release="2026-12-12T14:00:00Z")
    world.backend.records["Delivery"][delivery]["lockAt"] = "2026-12-12T13:55:00Z"
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-14T09:00:00-05:00"})
    assert answer["ok"], answer
    result = answer["result"]
    assert result["releaseAt"] == "2026-12-14T14:00:00Z" and result["lockAt"] == "2026-12-14T13:55:00Z" and result["previousReleaseAt"] == "2026-12-12T14:00:00Z"
    assert world.row(delivery)["releaseAt"] == "2026-12-14T14:00:00Z" and "history" in world.row(delivery)
    assert result["spacing"] == {"minutes": 60, "conflicts": []} and "at least 60 minutes" in result["words"]


def test_a_local_time_is_read_in_the_zone_named_and_with_no_zone_it_is_refused(world):
    delivery = world.thread()
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-14 09:00", "zone": "America/New_York"})
    assert answer["ok"] and answer["result"]["releaseAt"] == "2026-12-14T14:00:00Z"
    unclear = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-14 09:00"})
    assert not unclear["ok"] and unclear["error"]["code"] == "invalid_input" and "offset" in unclear["error"]["message"]


def test_an_agent_schedules_for_the_person_it_acts_for_and_it_is_recorded_as_their_agent(world):
    delivery = world.thread()
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-14T14:00:00Z", "agent": "Claude"}, Caller(kind="agent", subject="ellie"))
    assert answer["ok"] and answer["result"]["releaseAt"] == "2026-12-14T14:00:00Z"
    assert "ellie via cli (Claude)" in str(world.row(delivery)["history"])


def test_an_agent_with_no_person_behind_it_may_not_schedule(world):
    delivery = world.thread()
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-14T14:00:00Z"}, AGENT_WITHOUT_PERSON)
    assert not answer["ok"] and answer["error"]["code"] == "not_authorized"
    assert world.row(delivery)["releaseAt"] == LATER


def test_a_time_that_has_passed_is_refused(world):
    delivery = world.thread()
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-08T09:00:00Z"})
    assert not answer["ok"] and answer["error"]["code"] == "constraint_conflict" and "in the past" in answer["error"]["message"]
    assert world.row(delivery)["releaseAt"] == LATER


def test_a_delivery_that_has_gone_is_not_scheduled(world):
    from papyrus_content.announcements.records import SENT

    delivery = world.thread()
    world.deliveries.finish(world.row(delivery), SENT, by="worker", note="sent", now=NOW)
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-15T14:00:00Z"})
    assert not answer["ok"] and "has gone" in answer["error"]["message"] and world.row(delivery)["releaseAt"] == LATER


APPROVAL_AND_LOCK_FIELDS = ("approval", "approvedVersion", "approvedBy", "lockedAt", "lockedVersion")


def test_a_new_time_makes_an_issue_blocked_for_lateness_ready_again_in_one_write_with_its_approval_unchanged(world):
    from papyrus_content.list_cadence.late_issue import BLOCKED_REASON

    delivery = world.thread()
    before = world.row(delivery)
    world.deliveries.block(before, BLOCKED_REASON, by="guard", now=NOW)
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-15T14:00:00Z"})
    row = world.row(delivery)
    assert answer["ok"], answer
    assert row["state"] == "ready" and row["releaseAt"] == "2026-12-15T14:00:00Z" and row["revision"] == before["revision"] + 2
    assert not any(row.get(name) for name in ("blockedReason", "nextAttemptAt", "waitingFor"))
    assert [row.get(name) for name in APPROVAL_AND_LOCK_FIELDS] == [before.get(name) for name in APPROVAL_AND_LOCK_FIELDS]
    assert "ready again (it was blocked" in str(row["history"]) and "ready again" in answer["result"]["words"]


def test_a_hard_review_still_holds_a_late_issue_that_has_a_new_time(world):
    from papyrus_content.announcements.records import HARD
    from papyrus_content.list_cadence.late_issue import BLOCKED_REASON

    delivery = world.thread()
    world.backend.records["Delivery"][delivery]["approval"] = HARD
    world.deliveries.block(world.row(delivery), BLOCKED_REASON, by="guard", now=NOW)
    assert world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-15T14:00:00Z"})["ok"]
    assert world.row(delivery)["approval"] == HARD
    assert world.deliveries.releasable(world.row(delivery), "2026-12-15T15:00:00Z")[0] is False


def test_a_new_time_answers_the_flag_the_lateness_guard_raised(world):
    from papyrus_content.list_cadence import late_issue
    from papyrus_content.review_requests import get_review

    delivery = world.thread()
    late = "2026-12-20T14:00:00Z"
    audience = world.row(delivery).get("audience") or ["weekly"]
    issue = {**world.row(delivery), "audience": audience}
    assert late_issue.guard(world.deliveries, lists=lambda: {audience[0]: {"template": "roundup"}})(issue, late)
    flag = late_issue.late_flag_id(issue)
    assert get_review(world.deliveries.client, flag)["state"] == "open"
    assert world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-21T14:00:00Z"})["ok"]
    answered = get_review(world.deliveries.client, flag)
    assert answered["state"] == "answered" and answered["answer"]["decision"] == "acknowledge"


def test_a_flag_that_cannot_be_answered_is_left_open_in_words_and_the_new_time_still_stands(world, monkeypatch):
    from papyrus_content.list_cadence import late_issue

    def refused(*_, **__):
        raise PermissionError("not authorized to updateReviewRequest")

    monkeypatch.setattr(late_issue, "answer_flag", refused)
    delivery = world.thread()
    world.deliveries.block(world.row(delivery), late_issue.BLOCKED_REASON, by="guard", now=NOW)
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-15T14:00:00Z"})
    assert answer["ok"], answer
    assert "flag was left open" in answer["result"]["words"] and "not authorized" in answer["result"]["words"]
    assert world.row(delivery)["state"] == "ready" and world.row(delivery)["releaseAt"] == "2026-12-15T14:00:00Z"


@pytest.mark.parametrize("reason", ["postal address missing", "paused", "check failed"])
def test_a_new_time_leaves_a_delivery_blocked_for_another_reason_blocked(world, reason):
    delivery = world.thread()
    world.deliveries.block(world.row(delivery), reason, by="worker", now=NOW)
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-15T14:00:00Z"})
    row = world.row(delivery)
    assert answer["ok"] and row["state"] == "blocked" and row["blockedReason"] == reason
    assert "ready again" not in answer["result"]["words"]


def test_a_post_closer_than_the_accounts_spacing_is_reported_in_words_and_the_move_is_still_made(world):
    other = world.thread("other", account="mom", release="2026-12-15T14:30:00Z")
    delivery = world.thread("this", account="mom")
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-15T14:00:00Z"})
    assert answer["ok"], answer
    conflicts = answer["result"]["spacing"]["conflicts"]
    assert len(conflicts) == 1 and other in conflicts[0] and "30 minutes from this one" in conflicts[0] and "asks for 60 minutes between posts" in conflicts[0]
    assert "Post spacing:" in answer["result"]["words"] and world.row(delivery)["releaseAt"] == "2026-12-15T14:00:00Z"
    far = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-15T16:00:00Z"})
    assert far["result"]["spacing"]["conflicts"] == []


def test_another_accounts_post_is_no_conflict(world):
    world.thread("other", account="other", release="2026-12-15T14:10:00Z")
    delivery = world.thread("this", account="mom")
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-15T14:00:00Z"})
    assert answer["result"]["spacing"]["conflicts"] == []


def test_the_site_whose_spacing_cannot_be_read_schedules_nothing(monkeypatch):
    world = World(monkeypatch)

    def unreadable(client):
        raise RuntimeError("the settings function did not answer")

    world.handlers = edit_handlers.signed_in_handlers(client_factory=lambda: world.backend, files=world.files, clock=lambda: NOW, settings=unreadable)
    delivery = world.thread()
    answer = world.run("announcements_schedule", {"delivery": delivery, "at": "2026-12-15T14:00:00Z"})
    assert not answer["ok"] and answer["error"]["code"] == "service_unavailable" and "nothing was scheduled" in answer["error"]["message"]
    assert world.row(delivery)["releaseAt"] == LATER


def test_a_thread_saved_over_an_unsent_single_post_makes_it_a_thread_and_the_hold_stays(world):
    delivery = world.thread("single-to-thread", posts=[thread.Post("lead", f"Just one post.\n\n{LINK}")], structured=False)
    before = world.row(delivery)
    saved = save(world, delivery, drafted(), link=LINK)
    after = world.row(delivery)
    assert [post.kind for post in world.versions.thread_posts(after)] == [post.kind for post in drafted()]
    assert after["approval"] == before["approval"] and not after.get("approvedVersion")
    assert saved is not None


def test_a_thread_saved_over_a_single_post_with_no_known_story_address_is_refused(world):
    delivery = world.thread("single-no-address", posts=[thread.Post("lead", "Just one post.")], structured=False)
    with pytest.raises(Exception, match="address is not known"):
        save(world, delivery, drafted())
