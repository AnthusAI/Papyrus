"""The translated text of an embedded X post, kept beside the post's own words in its snapshot (PPY-558c0b, docs/embedded-posts.md).

A snapshot of a post (``tweet_snapshot.py``) holds the author's words in their own language. When a Story is read in another language the card shows the
reader's language first and the original on request, so the snapshot grows one block, ``translations``, keyed by the language of the page::

    translations:
      en: {text, sourceDigest, translatedBy: AI, model, at}

The author's words (``text``, ``lang``, date, author, pictures) are never touched. A translation is a second text: it is only ever shown with its label, never
read as the post's own words (the citation check reads ``text`` alone), and it is shown only while its ``sourceDigest`` still matches the post's text.

Two moments write it. A save of a Story translates every embedded post that is in another language than the Story (an English page embedding a Chinese
post). A translation run of the Story into another language adds one entry for that language for every post that is in neither the Story's language nor
that one. Both fail soft: a post that cannot be translated stays as it is and the save warns; no save is ever refused or held for it.

Language is compared by base language (``zh`` is ``zh-Hans``, ``es`` is ``es-419``), so a post in a variant of the page's language is shown as it is.
"""

from __future__ import annotations

import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

TRANSLATIONS_KEY = "translations"
TRANSLATION_HIDDEN_KEY = "translationHidden"
TRANSLATED_BY = "AI"
UNDETERMINED_LANGUAGES = frozenset({"", "und", "zxx", "qme", "qht", "qam", "qst"})
MAXIMUM_CHARACTERS_PER_POST = 1500
MAXIMUM_POSTS_TRANSLATED_PER_CALL = 6
MAXIMUM_SPEND_USD_PER_CALL = 0.05
MAXIMUM_SECONDS_BEFORE_ASKING_ABOUT_ANOTHER_POST = 20
MODEL_REQUEST_TIMEOUT_SECONDS = 15
MINIMUM_LETTERS_TO_TRANSLATE = 6

LAST_FAILURE_REASONS: ContextVar[dict[str, str]] = ContextVar("tweet_translation_last_failure_reasons", default={})

PostTranslator = Callable[[str, str, str], tuple[str, str]]
"""(text with its untouchable parts masked, post language, target language) -> (translated text, model name); raises ``TranslationFailed``."""

UNTOUCHABLE_PATTERN = re.compile(
    r"https?://\S+|(?<![\w@])@\w{1,30}|(?<![\w#])#\w+|\b(?:[\w-]+\.)+[A-Za-z]{2,}(?:/\S*)?"
)
PLACEHOLDER_PATTERN = re.compile(r"⟦(\d+)⟧")
EMOJI_PATTERN = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")
LETTER_PATTERN = re.compile(r"[^\W\d_]")

POST_TRANSLATION_NOTE = (
    "Each block of kind embedded-post is a post written by someone else on a social network. Translate it faithfully and plainly: do not polish, soften, "
    "explain or add anything, keep its tone, and keep line breaks and emoji exactly. Placeholders such as ⟦2⟧ stand for @handles, #hashtags and links that "
    "stay as they are. Never put the translation in quotation marks."
)


class TranslationFailed(Exception):
    """The post could not be translated (no model, a refused call, an answer that lost a link or a handle)."""


def language_base(tag: Any) -> str:
    return str(tag or "").strip().lower().replace("_", "-").split("-")[0]


def same_language(first: Any, second: Any) -> bool:
    return bool(language_base(first)) and language_base(first) == language_base(second)


def _letters_outside_untouchable_parts(text: str) -> int:
    return len(LETTER_PATTERN.findall(UNTOUCHABLE_PATTERN.sub(" ", EMOJI_PATTERN.sub(" ", text))))


def skip_reason(snapshot: Mapping[str, Any], target_language: str) -> str | None:
    """Why the post is shown as it is in ``target_language`` (``None`` when a translation is wanted)."""
    text = str(snapshot.get("text") or "").strip()
    post_language = str(snapshot.get("lang") or "").strip().lower()
    if not text:
        return "the post has no text"
    if post_language in UNDETERMINED_LANGUAGES:
        return "the post's language is not known"
    if same_language(post_language, target_language):
        return "the post is already in the page's language"
    if snapshot.get(TRANSLATION_HIDDEN_KEY):
        return "a person hid the translation of this post"
    if _letters_outside_untouchable_parts(text) < MINIMUM_LETTERS_TO_TRANSLATE:
        return "the post is only links, handles, hashtags and emoji"
    if len(text) > MAXIMUM_CHARACTERS_PER_POST:
        return f"the post is longer than {MAXIMUM_CHARACTERS_PER_POST} characters"
    return None


def source_digest(snapshot: Mapping[str, Any]) -> str:
    from .tweet_snapshot import snapshot_text_digest

    return snapshot_text_digest(snapshot)


def translation_entry_for(snapshot: Mapping[str, Any], page_language: str) -> Mapping[str, Any] | None:
    """The stored translation of the post for ``page_language`` that still belongs to the post's text, else ``None``. Exact tag first, then the same base language."""
    translations = snapshot.get(TRANSLATIONS_KEY)
    if not isinstance(translations, Mapping) or snapshot.get(TRANSLATION_HIDDEN_KEY):
        return None
    wanted = str(page_language or "").strip().lower()
    candidates = [(str(key).lower(), value) for key, value in translations.items() if isinstance(value, Mapping)]
    ordered = [value for key, value in candidates if key == wanted] + [value for key, value in candidates if key != wanted and same_language(key, wanted)]
    digest = source_digest(snapshot)
    return next((value for value in ordered if str(value.get("text") or "").strip() and value.get("sourceDigest") == digest), None)


def localized_view(snapshot: Mapping[str, Any], page_language: str) -> dict[str, Any]:
    """What a card shows for the post on a page in ``page_language``.

    ``showsTranslation`` is true only when the post is in another language than the page and a current translation is stored; the card then shows
    ``text`` (in ``textLanguage``, labelled as translated by ``translatedBy``) and keeps ``originalText`` (in ``originalLanguage``) one tap away. In every other case
    ``text`` is the author's own words and there is nothing to reveal."""
    original = str(snapshot.get("text") or "")
    original_language = str(snapshot.get("lang") or "") or None
    entry = None if skip_reason(snapshot, page_language) in {"the post's language is not known", "the post is already in the page's language", "the post has no text"} else translation_entry_for(snapshot, page_language)
    if entry is None:
        return {"showsTranslation": False, "text": original, "textLanguage": original_language, "originalText": None, "originalLanguage": original_language,
                "translatedBy": None, "model": None}
    return {"showsTranslation": True, "text": str(entry["text"]), "textLanguage": str(page_language), "originalText": original, "originalLanguage": original_language,
            "translatedBy": str(entry.get("translatedBy") or TRANSLATED_BY), "model": entry.get("model")}


def _mask(text: str) -> tuple[str, list[str]]:
    parts: list[str] = []

    def replace(match: re.Match) -> str:
        parts.append(match.group(0))
        return f"⟦{len(parts)}⟧"

    return UNTOUCHABLE_PATTERN.sub(replace, text), parts


def _unmask(translated: str, parts: list[str]) -> str:
    found = [int(number) for number in PLACEHOLDER_PATTERN.findall(translated)]
    if sorted(found) != list(range(1, len(parts) + 1)):
        raise TranslationFailed("the translation lost or repeated a link, handle or hashtag")
    return PLACEHOLDER_PATTERN.sub(lambda match: parts[int(match.group(1)) - 1], translated)


def translate_text(text: str, post_language: str, target_language: str, translator: PostTranslator) -> tuple[str, str]:
    """``(translated text, model)`` with every @handle, #hashtag, link and emoji of the original kept exactly, or ``TranslationFailed``."""
    masked, parts = _mask(text)
    translated, model = translator(masked, post_language, target_language)
    if not str(translated or "").strip():
        raise TranslationFailed("the model answered with no text")
    unmasked = _unmask(str(translated).strip(), parts)
    if sorted(EMOJI_PATTERN.findall(text)) != sorted(EMOJI_PATTERN.findall(unmasked)):
        raise TranslationFailed("the translation changed the post's emoji")
    return unmasked, model


@dataclass
class TranslationResult:
    snapshots: dict[str, Any]
    translated: list[str] = field(default_factory=list)
    #: ``(post id, message)`` for each post that was wanted translated and was not.
    warnings: list[tuple[str, str]] = field(default_factory=list)


def ensure_translations(
    snapshots: Mapping[str, Any],
    target_language: str | None,
    *,
    translator: PostTranslator | None = None,
    translator_factory: Callable[[], PostTranslator] | None = None,
    spend_usd: Callable[[], float] | None = None,
    now: str | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> TranslationResult:
    """Every snapshot that is in another language than ``target_language`` gets a translation for it, unless it already has a current one.

    Fails soft: a post that cannot be translated is left as it was and named in ``warnings``. At most ``MAXIMUM_POSTS_TRANSLATED_PER_CALL`` posts are translated
    in one call and the call stops asking the model when ``spend_usd()`` passes ``MAXIMUM_SPEND_USD_PER_CALL`` or when ``MAXIMUM_SECONDS_BEFORE_ASKING_ABOUT_ANOTHER_POST`` have passed (the hosted function that saves a Story has 60 seconds in all); the posts left over are named in ``warnings``."""
    result = TranslationResult({post_id: snapshot for post_id, snapshot in snapshots.items()})
    if not target_language:
        return result
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    asked = 0
    started_at = clock()
    for post_id, snapshot in snapshots.items():
        if not isinstance(snapshot, Mapping) or skip_reason(snapshot, target_language) is not None or translation_entry_for(snapshot, target_language) is not None:
            continue
        if asked >= MAXIMUM_POSTS_TRANSLATED_PER_CALL or clock() - started_at > MAXIMUM_SECONDS_BEFORE_ASKING_ABOUT_ANOTHER_POST or (spend_usd is not None and spend_usd() >= MAXIMUM_SPEND_USD_PER_CALL):
            result.warnings.append((post_id, f"the post is not translated into {target_language} yet: this save already translated its share of posts"))
            continue
        try:
            translator = translator or (translator_factory() if translator_factory else None)
            if translator is None:
                raise TranslationFailed("no translator is available here")
            asked += 1
            text, model = translate_text(str(snapshot["text"]), str(snapshot["lang"]), target_language, translator)
        except TranslationFailed as error:
            result.warnings.append((post_id, f"the post is shown in its own language: {error}"))
            continue
        entry = {"text": text, "sourceDigest": source_digest(snapshot), "translatedBy": TRANSLATED_BY, "model": model, "at": now}
        result.snapshots[post_id] = {**snapshot, TRANSLATIONS_KEY: {**dict(snapshot.get(TRANSLATIONS_KEY) or {}), str(target_language): entry}}
        result.translated.append(post_id)
    return result


def model_post_translator(*, models: Any | None = None, spend: Any | None = None) -> PostTranslator:
    """The Story translation step's own client (``localize.models.ResponsesModels``, the house model and price table) asked for one block of kind ``embedded-post``.
    The spend is kept in ``spend`` so the caller can stop at its ceiling."""
    from .localize.engine import _language_name
    from .localize.models import ModelUnavailable, ResponsesModels, Spend, StructuredOutputMissing

    spend = spend if spend is not None else Spend()
    client = models if models is not None else ResponsesModels(spend)

    def translate(text: str, post_language: str, target_language: str) -> tuple[str, str]:
        languages = {"source": post_language, "target": target_language, "source_name": _language_name(post_language), "target_name": _language_name(target_language)}
        try:
            answer = client.translate({"languages": languages, "registerNotes": [], "blocks": [{"id": "P1", "kind": "embedded-post", "text": text}], "context": [],
                                       "notes": POST_TRANSLATION_NOTE, "glossary": []})
        except ModelUnavailable as error:
            raise TranslationFailed(f"the model refused or could not be reached ({str(error)[:160]})") from error
        except StructuredOutputMissing as error:
            raise TranslationFailed(f"the model answered without a usable translation ({str(error)[:160]})") from error
        except TimeoutError as error:
            raise TranslationFailed("the model call timed out") from error
        blocks = {block.get("id"): str(block.get("text") or "") for block in answer.get("blocks") or []}
        return blocks.get("P1", ""), str(getattr(client, "model", "") or "")

    return translate


KEY_PARAMETER_ENV = "PAPYRUS_OPENAI_KEY_PARAMETER"


def model_key(*, ssm: Any = None) -> str:
    """The OpenAI key of this process (``OPENAI_API_KEY``), else the one the SSM parameter named by ``PAPYRUS_OPENAI_KEY_PARAMETER`` holds (the hosted tools function is
    given the name and the right to read it). Raises ``TranslationFailed`` saying which was missing or why the read failed; the key never appears in a message."""
    import os

    direct = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if direct and not (direct.startswith("<") and "will be resolved" in direct):
        return direct
    parameter = (os.environ.get(KEY_PARAMETER_ENV) or "").strip()
    if not parameter:
        raise TranslationFailed(f"no model key here: neither OPENAI_API_KEY nor {KEY_PARAMETER_ENV} is set")
    try:
        if ssm is None:
            import boto3

            ssm = boto3.client("ssm")
        value = str(ssm.get_parameter(Name=parameter, WithDecryption=True)["Parameter"]["Value"]).strip()
    except Exception as error:   # noqa: BLE001 - said as the reason the post was not translated
        raise TranslationFailed(f"the model key could not be read from {parameter} ({type(error).__name__})") from error
    if not value:
        raise TranslationFailed(f"the model key parameter {parameter} is empty")
    return value


def default_translator_with_spend() -> tuple[PostTranslator, Callable[[], float]]:
    from .localize.models import ResponsesModels, Spend

    spend = Spend()
    return model_post_translator(models=ResponsesModels(spend, api_key=model_key(), request_timeout_seconds=MODEL_REQUEST_TIMEOUT_SECONDS), spend=spend), lambda: spend.cost_usd


def translate_snapshots_in_front_matter(front_matter_yaml: str | None, target_language: str, *, translator: PostTranslator | None = None, now: str | None = None) -> "FrontMatterTranslation":
    """The front matter with every embedded post in another language than ``target_language`` translated for it (see ``ensure_translations``); the model's spend is
    capped for the call. Never raises: a model that is missing or refuses leaves the front matter as it was and names the posts in ``warnings``."""
    from .markus_renderer.content_markup import tweet_snapshots_of
    from .tweet_snapshot import _front_matter_with_block

    LAST_FAILURE_REASONS.set({})
    snapshots = tweet_snapshots_of(front_matter_yaml or "")
    wanted = [post_id for post_id, snapshot in snapshots.items() if skip_reason(snapshot, target_language) is None and translation_entry_for(snapshot, target_language) is None]
    if not wanted:
        return FrontMatterTranslation(front_matter_yaml, [])
    spend_usd = None
    factory = None
    if translator is None:
        def factory() -> PostTranslator:
            nonlocal spend_usd
            built, spend_usd = default_translator_with_spend()
            return built
    result = ensure_translations(snapshots, target_language, translator=translator, translator_factory=factory, spend_usd=lambda: spend_usd() if spend_usd else 0.0, now=now)
    LAST_FAILURE_REASONS.set(dict(result.warnings))
    if not result.translated:
        return FrontMatterTranslation(front_matter_yaml, result.warnings)
    return FrontMatterTranslation(_front_matter_with_block(front_matter_yaml, result.snapshots), result.warnings)


@dataclass
class FrontMatterTranslation:
    front_matter_yaml: str | None
    warnings: list[tuple[str, str]]


def post_translator_for(models: Any, spend: Any) -> PostTranslator:
    return model_post_translator(models=models, spend=spend)
