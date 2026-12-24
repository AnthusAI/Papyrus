"""Steps for features_backend/stories/embedded-post-translation.feature: the translation of an embedded X post, kept in its snapshot.

No model is called: the translator is a fake held on the behave context. The fact-check steps are those of embedded_posts_steps."""
from __future__ import annotations

from behave import given, then, when

from papyrus_content import story_citation_check as citation_check
from papyrus_content.markus_renderer.content_markup import tweet_snapshots_of
from papyrus_content.tweet_snapshot import _front_matter_with_block, embedded_post_warnings, ensure_tweet_snapshots
from papyrus_content.tweet_translation import MAXIMUM_POSTS_TRANSLATED_PER_CALL, TranslationFailed, _mask, localized_view, translate_snapshots_in_front_matter

POST = "123456"


def _embed_line(post_id):
    return f'::tweet{{url="https://x.com/NASA/status/{post_id}"}}'


def _answer(text, language):
    return {"text": text, "lang": language, "created_at": "2026-03-21T20:50:14.000Z", "user": {"name": "NASA", "screen_name": "NASA"}}


def _prepare(context, text, language, post_ids=(POST,)):
    context.body = "Intro.\n\n" + "\n\n".join(_embed_line(post_id) for post_id in post_ids) + "\n\nOutro."
    context.x_answers = {post_id: _answer(text, language) for post_id in post_ids}
    context.fetch_calls = []
    context.story_language = "en"
    context.translator_calls = 0
    context.translator_available = True
    context.translator_answer = None
    context.saved_front = None
    context.translation_warnings = []


def _translator(context):
    def translate(masked_text, post_language, target_language):
        context.translator_calls += 1
        if not context.translator_available:
            raise TranslationFailed("no model is available")
        masked_answer, _parts = _mask(context.translator_answer)
        return masked_answer, "test-model"
    return translate


def _save(context, front_matter="title: T\n", refresh=None):
    result = ensure_tweet_snapshots(front_matter, context.body, refresh=refresh, fetch=lambda post_id: context.x_answers[post_id],
                                    fetch_picture=lambda address: (b"\x89PNG", "image/png"), rehost=None, now="2026-12-14T00:00:00Z")
    translated = translate_snapshots_in_front_matter(result.front_matter_yaml, context.story_language, translator=_translator(context), now="2026-12-14T00:00:01Z")
    context.translation_warnings = translated.warnings
    context.saved_front = translated.front_matter_yaml
    return translated.front_matter_yaml


def _snapshot(context, post_id=POST):
    return tweet_snapshots_of(context.saved_front or "").get(post_id)


@given('an English Story that embeds the X post 123456 written in Chinese saying "{text}"')
def english_story_chinese_post(context, text):
    _prepare(context, text, "zh")
    context.original_text = text


@given('an English Story that embeds the X post 123456 written in "{language}" saying "{text}"')
def english_story_post_in(context, language, text):
    _prepare(context, text, language)
    context.translator_answer = "Some translated words"


@given('the translator answers "{text}" with every handle, hashtag and link as a placeholder')
def translator_answers(context, text):
    context.translator_answer = text


@given("the translator is not available")
def translator_unavailable(context):
    context.translator_available = False


@given('the Story is written in "{language}"')
def story_written_in(context, language):
    context.story_language = language


@given("a Story that embeds {count:d} posts in Chinese")
def story_with_many_posts(context, count):
    post_ids = [str(1000 + number) for number in range(count)]
    _prepare(context, "火箭今天成功发射了", "zh", post_ids)
    context.translator_answer = "The rocket launched successfully today"


@given("the Story has been saved with its translation")
def saved_with_translation(context):
    _save(context)
    assert "en" in (_snapshot(context) or {}).get("translations", {}), context.saved_front


@when("the Story is saved")
def story_saved(context):
    _save(context)


@when("the Story is saved again")
def story_saved_again(context):
    _save(context, front_matter=context.saved_front)


@when("the post's text changes on X and the Story is refreshed with the translator unavailable")
def post_changes_and_refresh(context):
    context.x_answers[POST] = _answer("火箭昨天发射了", "zh")
    context.translator_available = False
    _save(context, front_matter=context.saved_front, refresh={POST})


@when("a person hides the translation of post 123456")
def person_hides_translation(context):
    snapshots = tweet_snapshots_of(context.saved_front)
    snapshots[POST] = {**snapshots[POST], "translationHidden": True}
    context.saved_front = _front_matter_with_block(context.saved_front, snapshots)


@when('the Story is translated into "{language}"')
def story_translated_into(context, language):
    context.saved_front = translate_snapshots_in_front_matter(context.saved_front, language, translator=_translator(context)).front_matter_yaml


@then("the snapshot of post 123456 keeps the author's text exactly as it was")
def author_text_kept(context):
    assert _snapshot(context)["text"] == context.original_text, _snapshot(context)


@then('the snapshot holds a translation for "{language}" by AI whose text reads "{text}"')
@then('the snapshot of post 123456 holds a translation for "{language}" by AI whose text reads "{text}"')
def snapshot_holds_translation(context, language, text):
    entry = _snapshot(context)["translations"][language]
    assert entry["text"] == text and entry["translatedBy"] == "AI" and entry["model"] == "test-model", entry


@then('the snapshot holds a translation for "{language}" as well as for "{other}"')
def snapshot_holds_both(context, language, other):
    assert {language, other} <= set(_snapshot(context)["translations"]), _snapshot(context)


@then("the snapshot of post 123456 holds no translation")
def snapshot_holds_none(context):
    snapshot = _snapshot(context)
    assert snapshot is not None and not snapshot.get("translations"), snapshot


@then("the card data for an English page shows the translation and keeps the original one tap away")
def card_shows_translation_en(context):
    _card_shows_translation(context, "en")


@then('the card data for a "{language}" page shows the translation and keeps the original one tap away')
def card_shows_translation_in(context, language):
    _card_shows_translation(context, language)


def _card_shows_translation(context, language):
    view = localized_view(_snapshot(context), language)
    assert view["showsTranslation"] and view["translatedBy"] == "AI", view
    assert view["originalText"] == context.original_text and view["originalLanguage"] == "zh", view
    assert view["text"] != view["originalText"], view


@then("the card data for a Chinese page shows the author's own words with nothing to reveal")
def card_original_zh(context):
    view = localized_view(_snapshot(context), "zh-Hans")
    assert not view["showsTranslation"] and view["text"] == context.original_text and view["originalText"] is None, view


@then("the card data for an English page shows the author's own words with nothing to reveal")
def card_original_en(context):
    view = localized_view(_snapshot(context), "en")
    assert not view["showsTranslation"] and view["text"] == _snapshot(context)["text"] and view["originalText"] is None, view


@then("the translator was not asked")
def translator_not_asked(context):
    assert context.translator_calls == 0, context.translator_calls


@then("the translator was asked {count:d} time")
@then("the translator was asked {count:d} times")
def translator_asked(context, count):
    assert context.translator_calls == count, context.translator_calls


@then("the save says the post has no translation yet")
def save_says_no_translation(context):
    codes = [warning["code"] for warning in embedded_post_warnings(context.saved_front, context.body, "en")]
    assert "tweet-translation-missing" in codes, codes


@then("the save says {count:d} posts have no translation yet")
def save_says_posts_missing(context, count):
    assert len(context.translation_warnings) == count, context.translation_warnings
    assert len(embedded_post_warnings(context.saved_front, context.body, "en")) == count


@then("the save still goes through")
def save_goes_through(context):
    assert context.saved_front is not None and POST in tweet_snapshots_of(context.saved_front)


@then("the citation check fails with a finding that the quote is from the AI translation")
def citation_fails_translation(context):
    assert not context.outcome.passed
    assert any("AI translation of the post" in finding["message"] for finding in context.outcome.findings), context.outcome.findings


def _card(context, language):
    from papyrus_content.markus_renderer.tweet import TweetRendering, TweetRequest, render_tweet

    return render_tweet(TweetRequest("u", "123456", "someone"), _snapshot(context), TweetRendering(language=language), None)


@then('the card on an English page shows the translation in English under the label "{label}"')
def card_html_translation(context, label):
    html = _card(context, "en")
    assert 'class="papyrus-tweet-text" lang="en"' in html and f">{label}<" in html, html
    assert "<script" not in html and "x.com/i/" not in html, html


@then('the card keeps the author\'s own words in Chinese inside a closed "{summary}" reveal that needs no script')
def card_html_reveal(context, summary):
    html = _card(context, "en")
    assert f"<details" in html and "<details open" not in html and f'<span class="papyrus-tweet-show">{summary}</span>' in html and "papyrus-tweet-hide" in html, html
    assert 'class="papyrus-tweet-original-text" lang="zh"' in html and context.original_text.split()[0] in html, html


@then("the card on a Chinese page shows the author's own words with no label and no reveal")
def card_html_plain(context):
    html = _card(context, "zh")
    assert "papyrus-tweet-translated" not in html and "<details" not in html and 'lang="zh"' in html, html
