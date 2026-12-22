"""Steps for features_backend/stories/embedded-posts.feature: ``::tweet`` through the derive, snapshot, render, citation check and refresh entry points.

X is never contacted: the fetch of the post, the fetch of a picture and the site's media store are fakes held on the behave context."""
from __future__ import annotations

import html
from unittest import mock

from behave import given, then, when

from papyrus_content import story_citation_check as citation_check, story_operations as operations, story_reporting, tweet_snapshot
from papyrus_content.markus_renderer.content_markup import prepare_page, resolve_fragment, tweet_snapshots_of
from papyrus_content.markus_renderer.derive import derive_body
from papyrus_content.markus_renderer.images import ImagePipeline
from papyrus_content.markus_renderer.tweet import TweetRendering, parse_tweet
from papyrus_content.tweet_snapshot import FetchFailed, ensure_tweet_snapshots

SYNDICATION = {
    "text": "Hello &amp; welcome https://t.co/abc https://t.co/pic", "lang": "en", "created_at": "2026-03-21T20:50:14.000Z",
    "display_text_range": [0, 32],
    "entities": {"urls": [{"url": "https://t.co/abc", "display_url": "nasa.gov/x", "expanded_url": "https://nasa.gov/x"}]},
    "user": {"name": "NASA", "screen_name": "NASA", "profile_image_url_https": "https://pbs.twimg.com/profile_images/1/a_normal.jpg"},
    "mediaDetails": [{"media_url_https": "https://pbs.twimg.com/media/m.jpg", "type": "photo", "ext_alt_text": "A rocket"}],
}
EMBED_LINE = '::tweet{url="https://twitter.com/NASA/status/123456?s=20&t=zz"}'
POST = "123456"


def _fetch(context):
    def fetch(post_id):
        context.fetch_calls.append(post_id)
        if context.x_gone:
            raise FetchFailed("the post is deleted, protected or not available")
        return context.x_answer
    return fetch


def _save(context, front_matter="title: T\n", body=None, previous=None):
    context.stored_media = getattr(context, "stored_media", {})
    result = ensure_tweet_snapshots(
        front_matter, context.body if body is None else body, previous_front_matter_yaml=previous, fetch=_fetch(context),
        fetch_picture=lambda address: (b"\x89PNG", "image/png"), rehost=lambda source, data: context.stored_media.update({source: data}), now="2026-12-14T00:00:00Z",
    )
    context.save_result = result
    return result.front_matter_yaml


def _snapshot(front_matter):
    return tweet_snapshots_of(front_matter or "").get(POST)


@given("a Story whose text embeds the X post 123456 by NASA")
def story_embeds_post(context):
    context.body = f"Intro.\n\n{EMBED_LINE}\n\nOutro."
    context.x_answer, context.x_gone, context.fetch_calls = dict(SYNDICATION), False, []
    context.site_strings = None
    context.saved_front = None


@given("the Story has been saved with its snapshot")
def story_saved_with_snapshot(context):
    context.saved_front = _save(context)
    context.fetch_calls.clear()


@given("X cannot give the post because it is deleted, protected or not available")
def x_cannot_give_post(context):
    context.x_gone = True


@given("X now gives the post the text \"{text}\"")
def x_gives_new_text(context, text):
    context.x_answer = {**SYNDICATION, "text": text}


@given('the site words the link "{words}"')
def site_words_link(context, words):
    context.site_strings = {"tweet.view_on_x": words}


@when('the editor writes the post as "{written}"')
def editor_writes_post(context, written):
    context.request = parse_tweet({"url": written})


@then('the post is {post_id} by {handle} at "{address}"')
def post_is(context, post_id, handle, address):
    request = context.request
    assert (request.post_id, request.handle, request.canonical_url) == (post_id, handle, address), request


@when('the editor saves the text with the line "{line}"')
def editor_saves_line(context, line):
    context.derived = derive_body("title: T\n", f"{line}\n")


@then('the save is refused with the error "{code}"')
def save_refused(context, code):
    assert [error.code for error in context.derived.errors] == [code], context.derived.errors


@then('the refusal says to use "{words}"')
def refusal_says(context, words):
    assert words in context.derived.errors[0].message, context.derived.errors[0].message


@when("the Story is saved for the first time")
def saved_first_time(context):
    context.first_front = context.saved_front = _save(context)
    context.derived = derive_body(context.saved_front, context.body)


@when("the Story is saved again with the same text")
def saved_again(context):
    again = _save(context, front_matter=context.saved_front)
    assert again == context.saved_front, "a save of the same text changed the front matter"
    context.derived = derive_body(again, context.body)


@when("a later version of the Story is saved with a new title")
def later_version(context):
    context.later_front = _save(context, front_matter="title: Later\n", previous=context.saved_front)


@then("X was asked for the post {count:d} time")
def x_asked(context, count):
    assert len(context.fetch_calls) == count, context.fetch_calls


@then('the saved front matter holds a snapshot of post 123456 with the text "{text}" and the author "{name}"')
def snapshot_holds(context, text, name):
    snapshot = _snapshot(context.saved_front)
    assert snapshot and snapshot["text"] == text and snapshot["author"]["name"] == name, snapshot


@then("the later version holds the same snapshot as the first")
def later_same(context):
    assert _snapshot(context.later_front) == _snapshot(context.first_front)
    assert _snapshot(context.later_front)


@when("the editor saves a version whose text no longer embeds the post")
def saves_without_post(context):
    context.saved_front = _save(context, front_matter=context.saved_front, body="No post here.")


@then("the saved front matter holds no snapshot")
def no_snapshot(context):
    assert _snapshot(context.saved_front) is None, context.saved_front
    assert "tweets" not in (context.saved_front or ""), context.saved_front


def _page(context, language):
    page = prepare_page(f"---\n{context.saved_front}---\n{context.body}", images=None, citations=None, tweets=True)

    class Builder:
        pipeline = ImagePipeline()

        def render(self, request, depth=0):
            return f'<img src="/media/{request.src}" alt="{request.alt}">'

        def start_page(self):
            pass

    rendering = TweetRendering(language=language, strings=context.site_strings)
    drawn = resolve_fragment(page.markdown, page, image_builder=Builder(), tweets=rendering)
    context.page = drawn.split("\n---\n", 1)[1] if drawn.startswith("---") else drawn   # the page's own text, without its front matter


@when('the page is drawn in "{language}"')
def page_drawn(context, language):
    _page(context, language)


@then("the site stored the avatar and the first picture as its own media")
def media_stored(context):
    assert sorted(context.stored_media) == ["tweets/123456/avatar.png", "tweets/123456/media-1.png"], sorted(context.stored_media)


@then("the saved snapshot names no address on twimg.com")
def snapshot_no_twimg(context):
    assert _snapshot(context.saved_front)
    assert "twimg" not in context.saved_front, context.saved_front


@then('the card shows the avatar with the description "{avatar}" and the picture "{picture}"')
def card_pictures(context, avatar, picture):
    assert f'alt="{avatar}"' in context.page and f'alt="{picture}"' in context.page, context.page
    assert "/media/tweets/123456/avatar.png" in context.page and "/media/tweets/123456/media-1.png" in context.page


@then('the page holds no request to x.com, twitter.com or twimg.com except the one "View on X" link')
def page_names_x_once(context):
    page = context.page
    assert page.count("x.com") == 1 and f'href="https://x.com/NASA/status/{POST}"' in page, page
    assert ">View on X</a>" in page
    for host in ("twitter.com", "twimg.com", "t.co/"):
        assert host not in page, host


@then("the page holds no script and no frame")
def page_no_script(context):
    for tag in ("<script", "<iframe"):
        assert tag not in context.page, tag


@then('the save carries the warning "{code}" and is not refused')
def save_warns(context, code):
    assert context.derived.ok and [warning.code for warning in context.derived.warnings] == [code], (context.derived.errors, context.derived.warnings)


@then('the page holds a plain blockquote that links to "{address}"')
def page_plain(context, address):
    expected = f'<blockquote class="papyrus-tweet papyrus-tweet-plain"><p><a href="{address}" rel="noopener noreferrer">{address}</a></p></blockquote>'
    assert expected in context.page, context.page


@then("the page shows nothing else from the post")
def page_nothing_else(context):
    for part in ("papyrus-tweet-card", "View on X", "Hello", "NASA</span>"):
        assert part not in context.page, part


@then('the card\'s link reads "{words}"')
def card_link_reads(context, words):
    assert f">{words}</a>" in context.page, context.page


@then('the post\'s text still reads "{text}"')
def post_text_reads(context, text):
    assert html.escape(text) in context.page, context.page


# A post X gives only the start of -------------------------------------------------------------------------------------------------------------

LONG_START = ("Most teams that try agents stop at a demo. The work after it is what decides whether anybody uses the thing: who owns it, who reads its mistakes, who pays "
              "when it is wrong. We spent a year on that part, and wrote down what held up and what did not. ")


@given('X gives only the start of the post, marked as a long post, ending "{ending}"')
def x_gives_the_start(context, ending):
    context.x_answer = {**SYNDICATION, "text": LONG_START + ending, "display_text_range": None, "note_tweet": {"id": "Tm90ZVR3ZWV0OjE="}}


@given("a saved snapshot of 274 characters with no mark that stops in the middle of a sentence")
def old_snapshot(context):
    text = LONG_START + "With AINORO, AI teams can"
    assert len(text) == 274, len(text)
    context.x_answer = {**SYNDICATION, "text": text, "display_text_range": None}
    context.first_front = context.saved_front = _save(context)
    assert "cutShort" not in context.saved_front


@given('X gives the whole post "{text}"')
def x_gives_the_whole(context, text):
    context.x_answer = {**SYNDICATION, "text": text, "display_text_range": None}


@then('the warning says the card stops at "{words}"')
def warning_says_where(context, words):
    assert f'stops at "...' in context.derived.warnings[0].message and f'{words}"' in context.derived.warnings[0].message, context.derived.warnings


@then("the save carries no warning about the post")
def no_post_warning(context):
    assert context.derived.ok and not context.derived.warnings, context.derived.warnings


@then('the refresh answer\'s warnings hold "{code}"')
def refresh_warnings(context, code):
    assert [warning["code"] for warning in context.answer["warnings"]] == [code], context.answer


# The fact check ------------------------------------------------------------------------------------------------------------------------------

@given('the Story cites the post with the marker "{key}"')
def story_cites_post(context, key):
    context.body += f"\n\nThe agency said hello. [@{key}]\n"


def _citation_inputs(context, quote):
    entries = citation_check.citation_entries_of_metadata({"frontMatterYaml": context.saved_front})
    answers = citation_check.worklist(lineage="s", version_id="s-v1", version_number=1, body=context.body, entries=entries)
    context.worklist = answers
    answers["sources"]["tweet-123456"].update(exists="confirmed", sourceKind="organization's own post", primary=True)
    answers["passages"][0]["support"]["tweet-123456"] = quote
    return entries, answers


@when('the editor checks the citations with the quote "{quote}"')
def editor_checks(context, quote):
    context.x_asked_while_checking = []

    def never_asks_x(address):
        context.x_asked_while_checking.append(address)
        raise AssertionError(f"the check asked for {address}")

    entries, answers = _citation_inputs(context, quote)
    context.outcome = citation_check.verify_citation_check(answers, version_id="s-v1", version_number=1, body=context.body, entries=entries,
                                                           read_source=never_asks_x, checked_by="agent", checked_at="now")


@then('the worklist lists the embedded post 123456 at "{address}"')
def worklist_lists(context, address):
    assert context.worklist["embeddedPosts"]["tweet-123456"]["address"] == address, context.worklist.get("embeddedPosts")


@then("the citation check passes")
def citation_passes(context):
    assert context.outcome.passed, context.outcome.findings


@then("X was not asked while checking")
def x_not_asked_checking(context):
    assert context.x_asked_while_checking == []
    assert context.fetch_calls == []


@then("the citation check fails with a finding about the quote")
def citation_fails(context):
    assert not context.outcome.passed
    assert any(finding["scope"].startswith("passage") and "is not in the source" in finding["message"] for finding in context.outcome.findings), context.outcome.findings


# Refresh -------------------------------------------------------------------------------------------------------------------------------------

@when("the editor refreshes the post's embeds")
def editor_refreshes(context):
    _refresh(context, None)


@when('the editor refreshes the post "{post}"')
def editor_refreshes_post(context, post):
    _refresh(context, post)


def _refresh(context, post):
    row = {"id": "s-v1", "lineageId": "s", "bodyMarkus": context.body, "metadata": {"frontMatterYaml": context.saved_front}}
    context.saved_versions, context.refusal, context.answer = [], None, None

    def save_version(client, lineage, **keywords):
        context.saved_versions.append(keywords)
        return {"id": "s-v2", "versionNumber": 2}

    patches = [
        mock.patch.object(operations, "_citation_version", lambda client, lineage, version: row),
        mock.patch.object(story_reporting, "save_story_version", save_version),
        mock.patch.object(tweet_snapshot, "fetch_syndication", _fetch(context)),
        mock.patch.object(tweet_snapshot, "fetch_image", lambda address: (b"\x89PNG", "image/png")),
    ]
    arguments = {"lineageId": "s", **({"post": post} if post else {})}
    for patch in patches:
        patch.start()
    try:
        context.answer = operations._refresh_tweets(object(), arguments, operations.Caller(actor="agent", person=None, lane="editor"), None)
    except operations.Refused as refused:
        context.refusal = refused
    finally:
        for patch in patches:
            patch.stop()


@then('the refresh saved a next version with the reason "{reason}"')
def refresh_saved(context, reason):
    assert context.refusal is None, context.refusal
    assert context.answer["changed"] is True and len(context.saved_versions) == 1, context.answer
    assert context.saved_versions[0]["change_reason"] == reason


@then('the next version\'s snapshot of post 123456 has the text "{text}"')
def next_version_text(context, text):
    snapshot = _snapshot(context.saved_versions[0]["front_matter_yaml"])
    assert snapshot and snapshot["text"] == text, snapshot


@then("the refresh saved no version")
def refresh_saved_nothing(context):
    assert context.refusal is None and context.saved_versions == [] and context.answer["changed"] is False, (context.answer, context.refusal)


@then('the Story still holds the snapshot with the text "{text}"')
def story_still_holds(context, text):
    assert _snapshot(context.saved_front)["text"] == text


@then('the refresh is refused with "{code}"')
def refresh_refused(context, code):
    assert context.refusal is not None and context.refusal.code == code, (context.refusal, context.answer)
    assert context.saved_versions == []
