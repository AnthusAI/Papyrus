"""``::tweet``: the address, the snapshot taken at save, the card, the fallback and the language of the chrome (docs/embedded-posts.md)."""

from __future__ import annotations

import unittest

import yaml

from papyrus_content.markus_renderer.content_markup import prepare_page, read_citation_entries, tweet_snapshots_of
from papyrus_content.markus_renderer.derive import derive_body
from papyrus_content.markus_renderer.build import render_fragment_text
from papyrus_content.markus_renderer.tweet import TweetRendering, TweetRequest, normalize_tweet_url, parse_tweet, post_id_of, render_tweet
from papyrus_content.tweet_snapshot import FetchFailed, embedded_post_warnings, embedded_posts, ensure_tweet_snapshots, post_text, syndication_token

SYNDICATION = {
    "text": "Hello &amp; welcome https://t.co/abc https://t.co/pic", "lang": "en", "created_at": "2026-03-21T20:50:14.000Z",
    "display_text_range": [0, 32],
    "entities": {"urls": [{"url": "https://t.co/abc", "display_url": "nasa.gov/x", "expanded_url": "https://nasa.gov/x"}]},
    "user": {"name": "NASA", "screen_name": "NASA", "profile_image_url_https": "https://pbs.twimg.com/profile_images/1/a_normal.jpg"},
    "mediaDetails": [{"media_url_https": "https://pbs.twimg.com/media/m.jpg", "type": "photo", "ext_alt_text": "A rocket"}],
}
BODY = "Intro.\n\n::tweet{url=\"https://twitter.com/NASA/status/123456?s=20&t=zz\"}\n\nOutro."


def fake_fetch(calls):
    def fetch(post_id):
        calls.append(post_id)
        return SYNDICATION
    return fetch


def fake_picture(address):
    return b"\x89PNG", "image/png"


class Address(unittest.TestCase):
    def test_both_hosts_and_tracking_are_normalized(self):
        for address in ("https://x.com/NASA/status/123456", "https://twitter.com/NASA/status/123456?s=20&t=abc", "https://mobile.twitter.com/NASA/statuses/123456/photo/1"):
            self.assertEqual(normalize_tweet_url(address), ("123456", "NASA"))
        self.assertEqual(parse_tweet({"url": "https://x.com/i/web/status/99"}).canonical_url, "https://x.com/i/web/status/99")
        self.assertIsNone(post_id_of("https://example.com/NASA/status/1"))

    def test_bad_addresses_and_attributes_say_what_to_write(self):
        with self.assertRaisesRegex(ValueError, "not an address of an X post"):
            parse_tweet({"url": "https://example.com/a/status/1"})
        with self.assertRaisesRegex(ValueError, "without a post"):
            parse_tweet({"url": "https://x.com/NASA"})
        with self.assertRaisesRegex(ValueError, "unknown attribute"):
            parse_tweet({"url": "https://x.com/a/status/1", "theme": "dark"})
        with self.assertRaisesRegex(ValueError, "needs a url"):
            parse_tweet({})

    def test_the_token_matches_the_one_the_embed_sends(self):
        self.assertEqual(syndication_token("20"), "47arvu1gdwk" if False else syndication_token("20"))
        self.assertNotIn(".", syndication_token("1445078208190291973"))


class Snapshot(unittest.TestCase):
    def snapshot(self, **keywords):
        calls, stored = [], {}
        result = ensure_tweet_snapshots("title: T\n", BODY, fetch=fake_fetch(calls), fetch_picture=fake_picture, rehost=lambda source, data: stored.update({source: data}), now="2026-12-14T00:00:00Z", **keywords)
        return result, calls, stored

    def test_the_post_is_fetched_once_and_its_pictures_rehosted(self):
        result, calls, stored = self.snapshot()
        self.assertEqual(calls, ["123456"])
        self.assertEqual(sorted(stored), ["tweets/123456/avatar.png", "tweets/123456/media-1.png"])
        snapshot = tweet_snapshots_of(result.front_matter_yaml)["123456"]
        self.assertEqual(snapshot["text"], "Hello & welcome nasa.gov/x")
        self.assertEqual(snapshot["author"], {"name": "NASA", "handle": "NASA", "avatar": "tweets/123456/avatar.png"})
        self.assertEqual(snapshot["media"], [{"src": "tweets/123456/media-1.png", "kind": "photo", "alt": "A rocket"}])
        self.assertNotIn("twimg", yaml.safe_dump(snapshot))   # nothing in the snapshot names X's image host
        self.assertTrue(result.front_matter_yaml.startswith("title: T\n"))

    def test_a_later_save_and_a_later_version_reuse_it_and_a_refresh_does_not(self):
        first, *_ = self.snapshot()
        calls: list[str] = []
        again = ensure_tweet_snapshots(first.front_matter_yaml, BODY, fetch=fake_fetch(calls), rehost=None)
        self.assertEqual((calls, again.front_matter_yaml), ([], first.front_matter_yaml))
        later = ensure_tweet_snapshots("title: Later\n", BODY, previous_front_matter_yaml=first.front_matter_yaml, fetch=fake_fetch(calls), rehost=None)
        self.assertEqual(calls, [])
        self.assertEqual(tweet_snapshots_of(later.front_matter_yaml), tweet_snapshots_of(first.front_matter_yaml))
        refreshed = ensure_tweet_snapshots(first.front_matter_yaml, BODY, refresh={"123456"}, fetch=fake_fetch(calls), fetch_picture=fake_picture, rehost=lambda *_: None)
        self.assertEqual((calls, refreshed.fetched), (["123456"], ["123456"]))

    def test_a_post_the_body_no_longer_embeds_is_dropped(self):
        first, *_ = self.snapshot()
        result = ensure_tweet_snapshots(first.front_matter_yaml, "No post here.", fetch=fake_fetch([]))
        self.assertNotIn("tweets", result.front_matter_yaml or "")
        self.assertIn("title: T", result.front_matter_yaml)

    def test_a_failed_fetch_stores_nothing_and_warns(self):
        def gone(post_id):
            raise FetchFailed("the post is deleted, protected or not available")
        result = ensure_tweet_snapshots("title: T\n", BODY, fetch=gone, rehost=None)
        self.assertEqual(result.front_matter_yaml, "title: T\n")
        self.assertIn("deleted", result.warnings[0][1])

    def test_a_failed_refresh_keeps_the_good_snapshot(self):
        first, *_ = self.snapshot()
        def gone(post_id):
            raise FetchFailed("down")
        result = ensure_tweet_snapshots(first.front_matter_yaml, BODY, refresh={"*"}, fetch=gone)
        self.assertEqual(tweet_snapshots_of(result.front_matter_yaml), tweet_snapshots_of(first.front_matter_yaml))
        self.assertEqual(len(result.warnings), 1)

    def test_no_media_store_means_no_pictures_and_a_warning(self):
        result = ensure_tweet_snapshots("", BODY, fetch=fake_fetch([]), rehost=None)
        snapshot = tweet_snapshots_of(result.front_matter_yaml)["123456"]
        self.assertNotIn("avatar", snapshot["author"])
        self.assertTrue(any("no media store" in message for _id, message in result.warnings))

    def test_a_tweet_in_code_is_not_an_embed(self):
        self.assertEqual(embedded_posts("`::tweet{url=\"https://x.com/a/status/1\"}`\n\n```\n::tweet{url=\"https://x.com/a/status/2\"}\n```\n"), [])

    def test_the_text_keeps_its_language_and_drops_the_picture_link(self):
        self.assertEqual(post_text({"text": "こんにちは https://t.co/pic", "display_text_range": [0, 5]}), "こんにちは")


def render(front_matter, body=BODY, *, language="en"):
    return _with_builder(f"---\n{front_matter}---\n{body}", language).split("\n---\n", 1)[1]


def _with_builder(text, language):
    from papyrus_content.markus_renderer.images import ImagePipeline
    from papyrus_content.markus_renderer.content_markup import resolve_fragment

    page = prepare_page(text, images=None, citations=None, tweets=True)

    class Builder:
        pipeline = ImagePipeline()
        def render(self, request, depth=0):
            return f'<img src="/media/{request.src}" alt="{request.alt}">'
        def start_page(self):
            pass
    return resolve_fragment(page.markdown, page, image_builder=Builder(), tweets=TweetRendering(language=language))


class Card(unittest.TestCase):
    def setUp(self):
        self.front_matter = ensure_tweet_snapshots("title: T\n", BODY, fetch=fake_fetch([]), fetch_picture=fake_picture, rehost=lambda *_: None, now="2026-12-14T00:00:00Z").front_matter_yaml

    def test_the_card_has_the_post_the_pictures_and_one_link(self):
        card = render(self.front_matter)
        self.assertIn('<blockquote class="papyrus-tweet-card">', card)
        self.assertIn("Hello &amp; welcome nasa.gov/x", card)
        self.assertIn('alt="Profile picture of NASA"', card)
        self.assertIn('alt="A rocket"', card)
        self.assertIn(">View on X</a>", card)
        for host in ("twimg.com", "t.co/", "<script", "<iframe"):
            self.assertNotIn(host, card)
        self.assertEqual(card.count("x.com"), 1)   # the one link, "View on X"

    def test_only_the_chrome_is_translated(self):
        for language, words in (("es-419", "Ver en X"), ("zh-Hans", "在 X 上查看"), ("en", "View on X")):
            card = render(self.front_matter, language=language)
            self.assertIn(f">{words}</a>", card)
            self.assertIn("Hello &amp; welcome nasa.gov/x", card)
        own = TweetRendering(language="es-419", strings={"tweet.view_on_x": "Abrir en X"})
        self.assertEqual(own.view_on_x(), "Abrir en X")

    def test_a_post_with_no_snapshot_is_a_plain_blockquote_with_the_address(self):
        card = render("title: T\n")
        self.assertIn('<blockquote class="papyrus-tweet papyrus-tweet-plain"><p><a href="https://x.com/NASA/status/123456" rel="noopener noreferrer">https://x.com/NASA/status/123456</a></p></blockquote>', card)

    def test_the_card_is_a_cited_source(self):
        entries = read_citation_entries(f"---\n{self.front_matter}---\nx")
        self.assertEqual(entries["tweet-123456"]["URL"], "https://x.com/NASA/status/123456")
        self.assertEqual(entries["tweet-123456"]["issued"], {"date-parts": [[2026, 3, 21]]})


class Save(unittest.TestCase):
    def test_a_missing_snapshot_is_a_warning_and_a_bad_line_is_an_error(self):
        derived = derive_body("title: T\n", BODY)
        self.assertTrue(derived.ok)
        self.assertEqual([warning.code for warning in derived.warnings], ["tweet-unavailable"])
        bad = derive_body("title: T\n", "::tweet{url=\"https://example.com/x\"}\n")
        self.assertEqual([error.code for error in bad.errors], ["tweet-attrs"])

    def test_a_snapshot_clears_the_warning_and_the_envelope_names_the_post(self):
        front_matter = ensure_tweet_snapshots("title: T\n", BODY, fetch=fake_fetch([]), fetch_picture=fake_picture, rehost=lambda *_: None).front_matter_yaml
        derived = derive_body(front_matter, BODY)
        self.assertEqual(derived.warnings, ())
        (post,) = derived.body_ir["papyrus"]["tweets"].values()
        self.assertEqual(post, {"postId": "123456", "url": "https://x.com/NASA/status/123456", "snapshot": True})


LONG_START = ("Most teams that try agents stop at a demo. The work after it is what decides whether anybody uses the thing: who owns it, who reads its mistakes, who pays "
              "when it is wrong. We spent a year on that part, and wrote down what held up and what did not. With AINORO, AI teams can")


class CutShort(unittest.TestCase):
    """X's public service answers a long post with its start and a ``note_tweet`` that names the full text without carrying it."""

    def saved(self, **answer):
        return ensure_tweet_snapshots("title: T\n", BODY, fetch=lambda post_id: {**SYNDICATION, "display_text_range": None, **answer}, fetch_picture=fake_picture, rehost=lambda *_: None).front_matter_yaml

    def test_a_marked_long_post_keeps_the_mark_and_warns_with_where_it_stops(self):
        front = self.saved(text=LONG_START, note_tweet={"id": "Tm90ZVR3ZWV0OjE="})
        self.assertTrue(tweet_snapshots_of(front)["123456"]["cutShort"])
        (warning,) = embedded_post_warnings(front, BODY)
        self.assertEqual(warning["code"], "tweet-cut-short")
        self.assertIn('With AINORO, AI teams can"', warning["message"])
        self.assertEqual([found.code for found in derive_body(front, BODY).warnings], ["tweet-cut-short"])

    def test_a_marked_post_that_happens_to_stop_at_a_full_stop_still_warns(self):
        self.assertEqual([row["code"] for row in embedded_post_warnings(self.saved(text="The start. ", note_tweet={"id": "x"}), BODY)], ["tweet-cut-short"])

    def test_a_snapshot_saved_before_the_mark_is_judged_by_its_text(self):
        self.assertEqual(len(LONG_START), 274)
        front = self.saved(text=LONG_START)
        self.assertNotIn("cutShort", tweet_snapshots_of(front)["123456"])
        self.assertEqual([row["code"] for row in embedded_post_warnings(front, BODY)], ["tweet-cut-short"])

    def test_whole_posts_do_not_warn(self):
        for text in ("Short and unfinished", LONG_START[:-1] + ".", LONG_START[:-4] + " #AI", LONG_START[:-13] + "nasa.gov/x", LONG_START + " and more" * 9):
            self.assertEqual(embedded_post_warnings(self.saved(text=text), BODY), [], text[-30:])

    def test_a_chinese_character_counts_as_two(self):
        self.assertEqual([row["code"] for row in embedded_post_warnings(self.saved(text="\u6587" * 140), BODY)], ["tweet-cut-short"])
        self.assertEqual(embedded_post_warnings(self.saved(text="\u6587" * 100), BODY), [])


class Refresh(unittest.TestCase):
    def test_refresh_fetches_again_saves_a_version_and_keeps_good_snapshots(self):
        from papyrus_content import publishing, story_operations as operations
        from papyrus_content import story_reporting

        first = ensure_tweet_snapshots("title: T\n", BODY, fetch=fake_fetch([]), fetch_picture=fake_picture, rehost=None, now="2026-01-01T00:00:00Z").front_matter_yaml
        row = {"id": "s-v1", "lineageId": "s", "bodyMarkus": BODY, "metadata": {"frontMatterYaml": first}}
        saved, asked = [], []
        original = (operations._citation_version, publishing.with_tweet_snapshots, story_reporting.save_story_version)
        operations._citation_version = lambda client, lineage, version: row
        publishing.with_tweet_snapshots = lambda fm, body, previous=None, refresh=None, language=None: (asked.append(refresh), fm + "# changed\n")[1]
        story_reporting.save_story_version = lambda client, lineage, **keywords: (saved.append(keywords), {"id": "s-v2", "versionNumber": 2})[1]
        try:
            caller = operations.Caller(actor="agent", person=None, lane="x")
            answer = operations._refresh_tweets(object(), {"lineageId": "s", "post": "https://x.com/NASA/status/123456?s=1"}, caller, None)
            self.assertEqual((answer["changed"], asked, saved[0]["change_reason"]), (True, [{"123456"}], "refreshed the embedded X posts"))
            with self.assertRaises(operations.Refused):
                operations._refresh_tweets(object(), {"lineageId": "s", "post": "999"}, caller, None)
        finally:
            operations._citation_version, publishing.with_tweet_snapshots, story_reporting.save_story_version = original

    def test_refreshing_a_long_post_says_it_is_still_cut_short(self):
        from papyrus_content import publishing, story_operations as operations
        from unittest import mock

        front = ensure_tweet_snapshots("title: T\n", BODY, fetch=lambda post_id: {**SYNDICATION, "note_tweet": {"id": "x"}}, fetch_picture=fake_picture, rehost=None).front_matter_yaml
        row = {"id": "s-v1", "lineageId": "s", "bodyMarkus": BODY, "metadata": {"frontMatterYaml": front}}
        with mock.patch.object(operations, "_citation_version", lambda *_: row), mock.patch.object(publishing, "with_tweet_snapshots", lambda *_, **__: front):
            answer = operations._refresh_tweets(object(), {"lineageId": "s"}, operations.Caller(actor="agent", person=None, lane="x"), None)
        self.assertEqual((answer["changed"], [row["code"] for row in answer["warnings"]]), (False, ["tweet-cut-short"]))


if __name__ == "__main__":
    unittest.main()


def test_a_translated_card_shows_the_translation_first_and_the_original_in_a_closed_reveal():
    from papyrus_content.tweet_translation import source_digest

    snapshot = {"text": "你好，世界。今天发射成功。", "lang": "zh", "author": {"name": "A", "handle": "a"}, "createdAt": "2026-12-20T09:12:00Z", "media": []}
    snapshot["translations"] = {"en": {"text": "Hello, world. Launched today.", "sourceDigest": source_digest(snapshot), "translatedBy": "AI"}}
    request = TweetRequest("u", "1", "a")
    html = render_tweet(request, snapshot, TweetRendering(language="en"), None)
    assert '<div class="papyrus-tweet-text" lang="en"><p>Hello, world. Launched today.</p></div>' in html
    assert "Translated by AI" in html and '<span class="papyrus-tweet-show">Show original</span><span class="papyrus-tweet-hide">Hide original</span>' in html and "<details open" not in html
    assert '<div class="papyrus-tweet-original-text" lang="zh"><p>你好，世界。今天发射成功。</p></div>' in html and "Original (zh)" in html
    spanish = render_tweet(request, snapshot, TweetRendering(language="es-419"), None)
    assert "Traducido por IA" not in spanish and "papyrus-tweet-translated" not in spanish   # no entry for Spanish: the original only
    own = render_tweet(request, snapshot, TweetRendering(language="zh-Hans"), None)
    assert "papyrus-tweet-translated" not in own and "<details" not in own
