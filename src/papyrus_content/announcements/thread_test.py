"""Illustrated X threads for Articles (PPY-3a265b): the pure parts. The behaviour is features_backend/announcements/announcement-article-threads.feature."""
import hashlib
from types import SimpleNamespace

import pytest

from papyrus_content.announcements import channel_preview, thread
from papyrus_content.announcements.attempts import ANSWER_FAILED, ANSWER_SENT
from papyrus_content.announcements.eligibility import StoryFacts
from papyrus_content.announcements.fakes import FakeX
from papyrus_content.announcements.link_guard import LinkGuardRejected, Resource, _PageTags, verify_illustrations
from papyrus_content.announcements.records import RecordError
from papyrus_content.announcements.x_channel import XChannel

LINK = "https://machines.example/articles/a/?utm_source=x&utm_medium=social&utm_campaign=announcement"
PRICES = {"createPost": 0.015, "createPostWithUrl": 0.2, "deletePost": 0.01, "readPost": 0.005, "mediaUpload": 0.005, "asOf": "2026-12-08"}
BODY = """Intro paragraph about a secret.

## First idea

A system can keep a secret from itself.

::image{src="assets/a/one.png" srcDark="assets/a/one.dark.png" alt="A box with a secret inside" caption="One"}

## Second idea

Information flows along channels.

![Two boxes joined by an arrow](assets/a/two.png)
![Two boxes joined by an arrow](assets/a/two.dark.png)

::image{src="assets/a/one.png" alt="A box with a secret inside"}

::image{src="https://elsewhere.example/x.png" alt="A remote picture"}

::image{src="assets/a/three.png" alt="Three layers" caption="Three"}
"""


def story(body=BODY, kind="article"):
    return StoryFacts(lineage_id="a", item_id="a-v1", version_number=1, story_type=kind, section=None, published=True, retired=False, stars=5, title="Secrets", dek="A look.",
                      summary="Whether a system can keep a secret.", body=body, path="/articles/a/")


def test_each_distinct_illustration_is_one_and_light_and_dark_versions_are_not_two():
    found = thread.illustrations(BODY)
    assert [picture.src for picture in found] == ["assets/a/one.png", "assets/a/two.png", "assets/a/three.png"]
    assert found[0].src_dark == "assets/a/one.dark.png" and found[1].src_dark == "assets/a/two.dark.png" and found[2].src_dark is None
    assert [picture.alt for picture in found] == ["A box with a secret inside", "Two boxes joined by an arrow", "Three layers"]
    assert found[0].heading == "First idea" and found[0].before == "A system can keep a secret from itself."
    assert thread.illustrations("Only words.") == []


def test_the_thread_is_the_posts_between_separator_lines_and_a_post_is_never_split():
    text = thread.join_posts(["One.", "Two.\nStill two.", "Three https://x.example/a"])
    assert thread.split_posts(text) == ["One.", "Two.\nStill two.", "Three https://x.example/a"]
    assert thread.is_thread_text(text) and not thread.is_thread_text("A single post.\n\nhttps://x.example/a")
    assert thread.split_posts("Only one.") == ["Only one."]


POINTS = ["A system can keep a secret.", "Information flows along channels.", "Layers matter here."]


def written(order=(0, 1, 2)):
    """A thread a person wrote: a lead, a post for each picture in the order given, and the link post last."""
    pictures = thread.illustrations(BODY)
    posts = [thread.Post(thread.LEAD, "A system can keep a secret from itself."), *(thread.Post(thread.ILLUSTRATION, POINTS[number], pictures[number].picture()) for number in order),
             thread.Post(thread.LINK_POST, f"The full essay:\n\n{LINK}")]
    return SimpleNamespace(posts=posts, text=thread.words_of(posts), checks=[])


def test_the_estimate_prices_every_post_the_link_post_and_each_upload():
    posts = written().posts
    estimated = thread.estimate(posts, PRICES)
    assert estimated["posts"] == 5 and estimated["uploads"] == 3 and estimated["total"] == "0.275"   # 4 x 0.015 + 0.2 + 3 x 0.005
    assert thread.estimate(posts[3:], PRICES)["total"] == "0.220"   # what is left of the thread after a confirmed prefix: one upload, one post, the link post
    assert thread.estimate(posts, {**PRICES, "mediaUpload": None})["missing"] == ["mediaUpload"]


def row_for(drafted, **extra):
    """The Delivery of a drafted thread: its one version records each post's kind and picture beside the words (PPY-6e1170)."""
    entry = {"number": 1, "file": "v1", "posts": thread.structure_of(drafted.posts)}
    return {"id": "d1", "channel": "x", "accountId": "mom", "version": 1, "versions": [entry], "checks": drafted.checks, **extra}


def test_the_words_must_match_the_record_of_the_thread_or_nothing_is_sent():
    drafted = written()
    row = row_for(drafted)
    assert [post.kind for post in thread.posts_of(row, drafted.text)][-1] == thread.LINK_POST
    with pytest.raises(thread.ThreadMismatch, match="5"):
        thread.posts_of(row, thread.join_posts(thread.split_posts(drafted.text)[:-1]))
    no_link = thread.join_posts([*thread.split_posts(drafted.text)[:-1], "No link here."])
    with pytest.raises(thread.ThreadMismatch, match="link"):
        thread.posts_of(row, no_link)
    with pytest.raises(thread.ThreadMismatch):
        thread.posts_of({"id": "single", "checks": []}, "One post.")


def test_the_confirmed_prefix_is_what_the_earlier_attempts_posted_in_order():
    attempts = [{"number": 1, "outcome": "refused", "posted": ["11", "12"]}, {"number": 2, "outcome": "refused"}, {"number": 3, "outcome": "refused", "posted": ["13"]}]
    assert thread.posted_before({"attempts": attempts}) == ["11", "12", "13"]
    assert thread.posted_before({}) == []


def test_the_channel_hands_over_the_whole_thread_with_verified_pictures_and_the_prefix():
    drafted = written()
    x = FakeX()
    channel = XChannel(x)
    media = [{"url": f"https://machines.example/p{i}.png", "sha256": "ab" * 32, "contentType": "image/png", "size": 10} for i in range(3)]
    row = row_for(drafted, threadMedia=media, attempts=[{"number": 1, "outcome": "refused", "posted": ["21"]}])
    channel.submit(row, drafted.text, "delivery:d1:a2")
    event = x.events["delivery:d1:a2"]
    assert event["after"] == ["21"] and [post["text"] for post in event["thread"]] == thread.split_posts(drafted.text)
    assert [post["media"]["alt"] for post in event["thread"] if post["media"]] == ["A box with a secret inside", "Two boxes joined by an arrow", "Three layers"]
    assert event["url"] == LINK
    with pytest.raises(RecordError, match="verified"):
        channel.submit({**row, "threadMedia": media[:1]}, drafted.text, "delivery:d1:a3")


def test_the_channel_reads_a_thread_as_posts_confirmed_or_as_ambiguous_and_never_as_sent_when_partial():
    drafted = written()
    x = FakeX()
    channel = XChannel(x)
    media = [{"url": "u", "sha256": "ab" * 32, "contentType": "image/png", "size": 1}] * 3
    row = row_for(drafted, threadMedia=media)
    channel.submit(row, drafted.text, "e1")
    x.deliver_thread("e1", stop_after=2)
    partial = channel.delivery("e1")
    assert partial.status == ANSWER_FAILED and len(partial.posted) == 2 and partial.code == "403 Forbidden"
    channel.submit(row, drafted.text, "e2")
    x.deliver_thread("e2", stop_after=1, ambiguous=True)
    unclear = channel.delivery("e2")
    assert unclear.code == thread.RECONCILE_CODE and len(unclear.posted) == 1
    channel.submit({**row, "attempts": [{"number": 1, "outcome": "refused", "posted": list(partial.posted)}]}, drafted.text, "e3")
    x.deliver_thread("e3")
    done = channel.delivery("e3")
    assert done.status == ANSWER_SENT and len(done.posted) == 3 and len(x.thread_posts) == 2 + 2 + 3   # e1 made two, e2 made one and X made one more it never confirmed, e3 continued after e1's two and made three
    assert [post["id"] for post in x.thread_posts if post["replyTo"]] != []


def test_a_thread_is_shown_post_by_post_with_each_weight_against_the_limit():
    drafted = written()
    shown = channel_preview.render("x", drafted.text)
    assert shown["thread"] and len(shown["posts"]) == 5 and shown["over"] == 0 and shown["card"] == LINK
    over = channel_preview.render("x", thread.join_posts(["a " * 200, "End https://machines.example/a"]))
    assert over["over"] > 0 and "post 1" in over["words"]
    assert "thread" not in channel_preview.render("x", "One post.\n\nhttps://machines.example/a")


def test_each_picture_is_found_on_the_published_page_by_its_alt_text_and_checked_byte_for_byte():
    page = ('<img src="/m/one.dark.png" alt="A box with a secret inside" class="papyrus-image-dark"><img src="/m/one.png" alt="A box with a   secret inside" class="papyrus-image-light">'
            '<img src="/m/two.png" alt="Two boxes joined by an arrow">')
    tags = _PageTags()
    tags.feed(page)
    png = b"\x89PNG\r\n\x1a\n" + b"data"
    reads = []

    def fetch(url, origin, limit):
        reads.append(url)
        return Resource(200, url, "image/png", png)

    planned = [{"src": "assets/a/one.png", "alt": "A box with a secret inside"}, {"src": "assets/a/two.png", "alt": "Two boxes joined by an arrow"}]
    described = verify_illustrations(tags, planned, "https://machines.example/articles/a/", "https://machines.example", fetch)
    assert reads == ["https://machines.example/m/one.png", "https://machines.example/m/two.png"]   # the light picture, never the dark one
    assert described[0] == {"url": reads[0], "sha256": hashlib.sha256(png).hexdigest(), "contentType": "image/png", "size": len(png)}
    with pytest.raises(LinkGuardRejected, match="does not show"):
        verify_illustrations(tags, [{"src": "assets/a/missing.png", "alt": "Absent"}], "https://machines.example/articles/a/", "https://machines.example", fetch)
    with pytest.raises(LinkGuardRejected, match="not a verified JPEG or PNG"):
        verify_illustrations(tags, planned[:1], "https://machines.example/articles/a/", "https://machines.example", lambda url, origin, limit: Resource(200, url, "image/png", b"<html>"))
    with pytest.raises(LinkGuardRejected, match="origin"):
        verify_illustrations(tags, planned[:1], "https://other.example/articles/a/", "https://machines.example", fetch)
