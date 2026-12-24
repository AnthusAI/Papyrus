"""The citation check of a Story draft: the ``fact_check`` step of the Story procedure (docs/story-procedure.md, "The Fact-check step").

An agent does the reading and the judging, and code proves what it can. For every source the draft cites, the agent confirms that the source exists,
quotes the line in it that supports each passage citing it, and looks for the most primary source there is (an official transcript, a government
record, the original paper, the organization's own report) in place of a blog or a news write-up. ``papyrus stories citations worklist LINEAGE``
prints the worklist; ``--record FILE`` checks the agent's answers against the draft and against the sources themselves, and only a check that
passes is recorded on the version (metadata ``citationCheck``) and closes the step. The record is tied to the text it checked by a digest, so any
change to the text leaves the step open until the check is run again. Code never decides that a source supports a claim: it proves that the quoted
line is in the source the agent named, that the source answers at its address, and that every cited passage and every source was answered.

A Story cites a source in any of three ways, and all are checked the same way: a ``[@key]`` marker naming an entry in the front matter
``citations``; an ordinary inline link to an outside address (``[words](https://...)``), where the sentence holding the link is the cited passage; or an
MDX ``<Citation data={{...}}/>`` component, which is not a Papyrus body syntax (a save or a publish refuses it; ``stories citations convert`` turns it into a
``[@key]`` marker) but is still read, by ``story_citation_components``, in a version saved before it was refused, where the text before the component is the cited passage. Which way a publication uses is its own editorial choice; the check does not depend on the Story's type.
Markup that looks like a citation but that none of these reads (a ``<Citation`` that does not parse, footnotes, reference-style links) is listed as
``uncovered`` in the worklist, and a check cannot pass while any is uncovered: a pass must not mean that none of the real citations was checked."""

from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable, Mapping

from .fact_check import UNSPACED_SCRIPT, SourceText, fold, letters_and_digits_with_single_spaces, quote_pieces
from .item_front_matter import metadata_to_change
from .story_citation_components import is_component_key, scan_body

CITATION_CHECK_METADATA_KEY = "citationCheck"
CITATION_CHECK_CONTRACT = "citation-check/v1"

DONE = "done"
NOT_DONE = "not_done"

EXISTENCE_CONFIRMED = "confirmed"
MINIMUM_SUPPORTING_QUOTE_LETTERS = 20
MINIMUM_SUPPORTING_QUOTE_CHARACTERS_IN_UNSPACED_SCRIPT = 8
MINIMUM_PRIMARY_SEARCH_NOTE_CHARACTERS = 40
SOURCE_FETCH_TIMEOUT_SECONDS = 8
TOTAL_SOURCE_READING_BUDGET_SECONDS = 10
MAXIMUM_SOURCES_READ_AT_ONCE = 16
SOURCE_FETCH_MAXIMUM_BYTES = 25 * 1024 * 1024
SOURCE_FETCH_USER_AGENT = "Mozilla/5.0 (compatible; Papyrus citation check; +https://github.com/AnthusAI/Papyrus)"

READ_FETCHED = "fetched"
READ_FROM_CHECKER_FILE = "checker-supplied text"
SOURCE_MISSING_HTTP_STATUSES = (404, 410)

CITATION_MARKER_PATTERN = re.compile(r"\[((?:[^\[\]]*?)@[^\[\]]+)\]")
CITATION_KEY_PATTERN = re.compile(r"@([A-Za-z0-9_][\w:.#$%&+?<>~/-]*)")
SENTENCE_BOUNDARY_PATTERN = re.compile(r"(?<=[.!?])[\"”’')\]]*\s+")
INLINE_LINK_PATTERN = re.compile(r"(?<!!)\[([^\[\]]*)\]\((https?://[^)\s]+)(?:\s+\"[^\"]*\")?\)")
INLINE_LINK_KEY_PREFIX = "inline-link-"


class CitationCheckError(ValueError):
    """The check cannot be run or recorded as asked (no such version, an unreadable answers file)."""


@dataclass(frozen=True)
class CitedPassage:
    passage_id: str
    text: str
    citation_keys: tuple[str, ...]


@dataclass(frozen=True)
class SourceReading:
    """What came back from a source's address: ``read`` with its text, ``missing`` (404 or 410: the source is not there), ``refused`` (it answered but
    would not give its text to a program, such as 401, 403 or 429) or ``unreachable`` (no answer at all)."""

    outcome: str
    http_status: int | None = None
    final_url: str | None = None
    text: str = ""
    detail: str = ""


@dataclass
class CitationCheckOutcome:
    passed: bool
    findings: list[dict[str, str]] = field(default_factory=list)
    record: dict[str, Any] | None = None


SourceReader = Callable[[str], SourceReading]


def checked_text_digest(body: str, entries: Mapping[str, Mapping[str, Any]]) -> str:
    """The digest that ties a recorded check to the exact text it checked: the prose of the body and the front matter citations. A changed sentence or a
    changed source address is a change; white space, a picture or another directive line (``::image{...}``) is not, so adding a cover keeps the check."""
    normalized_body = "\n\n".join("\n".join(line.rstrip() for line in paragraph.split("\n")) for paragraph in _paragraphs_of(body))
    canonical_entries = json.dumps({str(key): dict(value) for key, value in (entries or {}).items()}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256((normalized_body + "\n\n" + canonical_entries).encode("utf-8")).hexdigest()


def citation_entries_of_metadata(metadata: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The version's front matter ``citations:`` (CSL-JSON by key), read from its stored front matter; empty when it has none or it cannot be read."""
    import yaml

    try:
        front_matter = yaml.safe_load(str((metadata or {}).get("frontMatterYaml") or "")) or {}
    except yaml.YAMLError:
        return {}
    entries = front_matter.get("citations") if isinstance(front_matter, Mapping) else None
    cited = {str(key): dict(value) for key, value in entries.items() if isinstance(value, Mapping)} if isinstance(entries, Mapping) else {}
    return {**tweet_source_entries(front_matter if isinstance(front_matter, Mapping) else {}), **cited}


TWEET_SNAPSHOT_TEXT_FIELD = "x-papyrus-snapshot-text"
TWEET_TRANSLATION_TEXTS_FIELD = "x-papyrus-snapshot-translation-texts"


def tweet_source_entries(front_matter: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """The embedded X posts (front matter ``tweets:``) as citation sources keyed ``tweet-<id>``: what a ``[@tweet-<id>]`` cites. The entry carries the snapshot's
    text, which is what the check reads in place of the post (it never asks X): a quote of the post has to be in the snapshot."""
    from .markus_renderer.content_markup import snapshot_citation_entry, snapshot_citation_key

    block = front_matter.get("tweets")
    return {
        snapshot_citation_key(str(post_id)): {**snapshot_citation_entry(snapshot), TWEET_SNAPSHOT_TEXT_FIELD: str(snapshot.get("text") or ""),
                                                  TWEET_TRANSLATION_TEXTS_FIELD: _translation_texts_of(snapshot)}
        for post_id, snapshot in (block.items() if isinstance(block, Mapping) else [])
        if isinstance(snapshot, Mapping)
    }


def _translation_texts_of(snapshot: Mapping[str, Any]) -> list[str]:
    """The AI translations stored beside a post's own words. They are never source text; the check only uses them to tell a quote of a translation from a misquote."""
    translations = snapshot.get("translations")
    return [str(value["text"]) for value in translations.values() if isinstance(value, Mapping) and value.get("text")] if isinstance(translations, Mapping) else []


def is_inline_link_key(key: str) -> bool:
    return str(key).startswith(INLINE_LINK_KEY_PREFIX)


def citation_label(key: str, entries: Mapping[str, Mapping[str, Any]]) -> str:
    """How a source is named to the checker: its ``[@key]`` marker, or the address an inline link points to."""
    if is_inline_link_key(key):
        return f"the link to {source_address(entries.get(key) or {}) or key}"
    if is_component_key(key):
        return f"the <Citation> of {source_address(entries.get(key) or {}) or key}"
    return f"[@{key}]"


def inline_link_entries(body: str) -> dict[str, dict[str, Any]]:
    """Every outside address the prose links to, as citation entries keyed in reading order (``inline-link-1`` ...), one per distinct address."""
    entries: dict[str, dict[str, Any]] = {}
    key_by_address: dict[str, str] = {}
    for paragraph in _paragraphs_of(body):
        for link in INLINE_LINK_PATTERN.finditer(paragraph):
            address = link.group(2)
            if address in key_by_address:
                continue
            key = f"{INLINE_LINK_KEY_PREFIX}{len(key_by_address) + 1}"
            key_by_address[address] = key
            entries[key] = {"title": _plain_passage_text(link.group(1)), "URL": address}
    return entries


def component_entries(body: str) -> dict[str, dict[str, Any]]:
    """The CSL-JSON entry of every ``<Citation data={{...}}/>`` component the body holds, keyed by a hash of its address (or by position when it has none)."""
    return {key: dict(entry) for key, entry in scan_body(body).entries}


def entries_with_inline_links(body: str, entries: Mapping[str, Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Every source the text cites: the front matter entries, the inline links and the ``<Citation>`` components."""
    return {**{str(key): dict(value) for key, value in (entries or {}).items()}, **inline_link_entries(body), **component_entries(body)}


def _sentences_of(paragraph: str) -> list[str]:
    return [sentence for sentence in SENTENCE_BOUNDARY_PATTERN.split(paragraph) if sentence.strip()]


def _plain_passage_text(markdown: str) -> str:
    without_links = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", markdown)
    without_emphasis = re.sub(r"[*_`]+", "", without_links)
    without_heading_marks = re.sub(r"^\s*(?:#+|>|[-+*]|\d+\.)\s+", "", without_emphasis, flags=re.MULTILINE)
    return re.sub(r"\s+", " ", without_heading_marks).strip()


def _paragraphs_of(body: str) -> list[str]:
    paragraphs, current, in_fence = [], [], False
    for line in str(body or "").replace("\r\n", "\n").split("\n"):
        if line.strip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or line.strip().startswith("::"):
            continue
        if not line.strip():
            if current:
                paragraphs.append("\n".join(current))
                current = []
            continue
        current.append(line)
    if current:
        paragraphs.append("\n".join(current))
    return paragraphs


def cited_passages(body: str) -> list[CitedPassage]:
    """Each run of prose that a source supports, in reading order. For a citation marker it is the text of the paragraph from the previous marker (or
    the paragraph's start) up to the marker; ``[@a; @b]`` after two sentences makes one passage of both sentences, cited to both sources. For an inline
    link to an outside address it is the sentence holding the link, cited to every address linked in that sentence."""
    passages: list[CitedPassage] = []
    body = scan_body(body).marked_body   # each <Citation> component read as the [@key] marker it stands for
    key_by_address = {entry["URL"]: key for key, entry in inline_link_entries(body).items()}
    for paragraph in _paragraphs_of(body):
        _append_marker_passages(paragraph, passages)
        for sentence in _sentences_of(paragraph):
            keys = tuple(dict.fromkeys(key_by_address[link.group(2)] for link in INLINE_LINK_PATTERN.finditer(sentence)))
            if keys:
                text = _plain_passage_text(CITATION_MARKER_PATTERN.sub("", sentence))
                passages.append(CitedPassage(f"p{len(passages) + 1}", text, keys))
    return passages


def _append_marker_passages(paragraph: str, passages: list[CitedPassage]) -> None:
    position = 0
    for marker in CITATION_MARKER_PATTERN.finditer(paragraph):
        keys = tuple(dict.fromkeys(CITATION_KEY_PATTERN.findall(marker.group(1))))
        if not keys:
            continue
        text = _plain_passage_text(CITATION_MARKER_PATTERN.sub("", paragraph[position:marker.start()])).lstrip(",;: ")
        position = marker.end()
        previous_passage_was_cited_by_marker = bool(passages) and not any(is_inline_link_key(key) for key in passages[-1].citation_keys)
        if not text and previous_passage_was_cited_by_marker and passages[-1].text:
            previous = passages[-1]
            passages[-1] = CitedPassage(previous.passage_id, previous.text, tuple(dict.fromkeys(previous.citation_keys + keys)))
            continue
        passages.append(CitedPassage(f"p{len(passages) + 1}", text, keys))


def source_address(entry: Mapping[str, Any]) -> str | None:
    """Where a cited source lives: its URL, else its DOI as a doi.org address."""
    url = str(entry.get("URL") or entry.get("url") or "").strip()
    if url:
        return url
    doi = str(entry.get("DOI") or entry.get("doi") or "").strip()
    if doi:
        return doi if doi.lower().startswith("http") else f"https://doi.org/{doi.removeprefix('doi:').strip()}"
    return None


def author_text(entry: Mapping[str, Any]) -> str:
    """The author of a CSL-JSON entry as plain text: a string, or a list of names ({family, given}, {literal} or "Given Family")."""
    author = entry.get("author")
    names = [author] if isinstance(author, (str, Mapping)) else list(author or [])
    texts = []
    for name in names:
        if isinstance(name, Mapping):
            texts.append(str(name.get("literal") or " ".join(part for part in (name.get("given"), name.get("family")) if part)).strip())
        else:
            texts.append(str(name).strip())
    return "; ".join(text for text in texts if text)


def carried_record(metadata: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The passing citation check a version inherited from the version before it, or None. Its answers about a sentence that is unchanged (the same words, the same
    citations, every source at the same address) stay true, so a new check of a tweak asks only about what changed (Ryan, 2026-12-15)."""
    record = metadata.get(CITATION_CHECK_METADATA_KEY) if isinstance(metadata, Mapping) else None
    return record if isinstance(record, Mapping) and record.get("passed") else None


def carried_answers(body: str, entries: Mapping[str, Mapping[str, Any]], record: Mapping[str, Any] | None) -> tuple[dict[str, Mapping[str, Any]], set[str]]:
    """``(passages, sources)`` whose recorded answers still hold for this text: ``passages`` maps a passage id to its recorded row, ``sources`` is the set of cited
    keys whose every passage is carried, so their sources need no new reading. A passage is carried when the record answered the same words with the same citations,
    quoted a line from each, and each cited source is still at the address the check read."""
    if not record:
        return {}, set()
    recorded_sources = record.get("sources") if isinstance(record.get("sources"), Mapping) else {}
    recorded = {(_text(row.get("text")), tuple(row.get("citations") or ())): row for row in record.get("passages") or [] if isinstance(row, Mapping)}
    current_entries = entries_with_inline_links(body, entries)
    passages = cited_passages(body)
    carried: dict[str, Mapping[str, Any]] = {}
    for passage in passages:
        row = recorded.get((passage.text, passage.citation_keys))
        if row is None:
            continue
        holds = all(isinstance(recorded_sources.get(key), Mapping) and recorded_sources[key].get("address") == source_address(current_entries.get(key) or {})
                    and (row.get("quotes") or {}).get(key) for key in passage.citation_keys)
        if holds:
            carried[passage.passage_id] = row
    uncarried_keys = {key for passage in passages if passage.passage_id not in carried for key in passage.citation_keys}
    keys = {key for passage in passages for key in passage.citation_keys}
    return carried, keys - uncarried_keys


def worklist(*, lineage: str, version_id: str, version_number: int, body: str, entries: Mapping[str, Mapping[str, Any]],
             carried: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The answers file an agent fills in: one entry per cited source and one per cited passage, every answer left empty. With ``carried`` (the passing check the
    version inherited, ``carried_record``) a passage or source whose recorded answers still hold is marked ``"carried": true``: it needs no new answer."""
    carried_passages, carried_sources = carried_answers(body, entries, carried)
    passages = cited_passages(body)
    cited_keys = list(dict.fromkeys(key for passage in passages for key in passage.citation_keys))
    sources_by_key = entries_with_inline_links(body, entries)
    return {
        "contract": CITATION_CHECK_CONTRACT,
        "story": lineage,
        "versionId": version_id,
        "versionNumber": version_number,
        "textDigest": checked_text_digest(body, entries),
        "sources": {
            key: {
                "title": str((sources_by_key.get(key) or {}).get("title") or ""),
                "address": source_address(sources_by_key.get(key) or {}),
                **({"author": author_text(sources_by_key[key])} if author_text(sources_by_key.get(key) or {}) else {}),
                "exists": None,
                "sourceKind": None,
                "primary": None,
                "primarySearch": None,
                "sourceText": None,
                **({"carried": True} if key in carried_sources else {}),
            }
            for key in cited_keys
        },
        "passages": [{"passage": passage.passage_id, "text": passage.text, "support": {key: None for key in passage.citation_keys},
                      **({"carried": True} if passage.passage_id in carried_passages else {})} for passage in passages],
        "uncovered": [row.as_dict() for row in scan_body(body).uncovered],
        **({"embeddedPosts": embedded} if (embedded := {key: {"address": source_address(entry), "text": entry[TWEET_SNAPSHOT_TEXT_FIELD]} for key, entry in (entries or {}).items() if TWEET_SNAPSHOT_TEXT_FIELD in entry}) else {}),
    }


class _VisibleTextExtractor(HTMLParser):
    INVISIBLE_ELEMENTS = frozenset({"script", "style", "noscript", "template", "svg", "head"})
    BLOCK_ELEMENTS = frozenset({"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "blockquote", "pre", "td", "th"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth_inside_invisible_elements = 0
        self.pieces: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.INVISIBLE_ELEMENTS:
            self.depth_inside_invisible_elements += 1
        elif tag in self.BLOCK_ELEMENTS:
            self.pieces.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.INVISIBLE_ELEMENTS and self.depth_inside_invisible_elements:
            self.depth_inside_invisible_elements -= 1
        elif tag in self.BLOCK_ELEMENTS:
            self.pieces.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.depth_inside_invisible_elements:
            self.pieces.append(data)


def visible_text_of_html(markup: str) -> str:
    extractor = _VisibleTextExtractor()
    extractor.feed(markup)
    extractor.close()
    return re.sub(r"[ \t]+", " ", "".join(extractor.pieces))


def text_of_document_bytes(data: bytes, content_type: str = "") -> str:
    """The readable text of a fetched or saved document: a PDF page by page, HTML without its markup, anything else as text."""
    from .pdf_text import is_pdf_bytes, iter_page_texts

    if is_pdf_bytes(data):
        return "\n".join(iter_page_texts(data))
    decoded = data.decode("utf-8", errors="replace")
    if "html" in content_type.lower() or re.search(r"<(?:!doctype html|html|body|p|div)\b", decoded[:5000], re.IGNORECASE):
        return visible_text_of_html(decoded)
    return decoded


def fetch_source_reading(address: str) -> SourceReading:
    """GET the source's address, following redirects, and read its text."""
    request = urllib.request.Request(address, headers={"User-Agent": SOURCE_FETCH_USER_AGENT, "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.8"})
    try:
        with urllib.request.urlopen(request, timeout=SOURCE_FETCH_TIMEOUT_SECONDS) as response:   # noqa: S310 - the draft's own source addresses
            data = response.read(SOURCE_FETCH_MAXIMUM_BYTES)
            return SourceReading("read", response.status, response.geturl(), text_of_document_bytes(data, response.headers.get("Content-Type", "")))
    except urllib.error.HTTPError as error:
        outcome = "missing" if error.code in SOURCE_MISSING_HTTP_STATUSES else "refused"
        return SourceReading(outcome, error.code, getattr(error, "url", None) or address, detail=f"HTTP {error.code}")
    except (urllib.error.URLError, OSError, ValueError) as error:
        return SourceReading("unreachable", detail=str(getattr(error, "reason", error))[:200])


SIGN_IN_PATH_SEGMENTS = frozenset({"login", "log-in", "log_in", "signin", "sign-in", "sign_in", "sso", "authenticate", "oauth", "oauth2", "authorize"})
SIGN_IN_HOST_LABELS = frozenset({"login", "signin", "sign-in", "sso", "auth", "accounts", "id"})


def looks_like_sign_in_page(address: str | None) -> bool:
    """True for an address that is a sign-in or login page: its path has a sign-in segment (``/login``, ``/sign-in``, ``/sso``), or its host is a sign-in host
    (``login.example.com``, ``accounts.example.com``)."""
    from urllib.parse import urlparse

    parts = urlparse(address or "")
    if not parts.netloc:
        return False
    first_label = parts.netloc.lower().split(".")[0]
    segments = {segment.lower() for segment in parts.path.split("/") if segment}
    return bool(segments & SIGN_IN_PATH_SEGMENTS) or (first_label in SIGN_IN_HOST_LABELS and len(parts.netloc.split(".")) > 2)


def redirected_to_sign_in(address: str, final_address: str | None) -> bool:
    """The source's address ends at a sign-in page it did not start at: the source moved behind sign-in (arena.ai -> vercel.com/login)."""
    return bool(final_address) and final_address != address and looks_like_sign_in_page(final_address) and not looks_like_sign_in_page(address)


def _normalized_for_matching(text: str) -> str:
    """One normal form for both sides of a quote match: curly and straight quotes, en and em dashes and hyphens, runs of white space, no-break spaces and the
    ellipsis character are all the differences between an HTML converter's text and a person's copy, and none of them is a difference of meaning. Nothing
    else is touched: words are never fuzzy-matched."""
    import unicodedata

    text = unicodedata.normalize("NFKC", str(text or ""))
    text = re.sub(r"[\u2018\u2019\u201a\u201b\u2032]", "'", text)
    text = re.sub(r"[\u201c\u201d\u201e\u201f\u2033]", '"', text)
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    text = text.replace("\u2026", "...")
    return re.sub(r"\s+", " ", text.replace("\u00a0", " ")).strip()


CLOSEST_LINE_MAXIMUM_CHARACTERS = 240


def _normalized_for_matching_keeping_lines(text: str) -> str:
    return "\n".join(_normalized_for_matching(line) for line in str(text or "").split("\n"))


def closest_line(quote: str, text: str) -> tuple[str, float] | None:
    """The line of ``text`` most like ``quote``, with a similarity from 0 to 1, to show an agent whose quote is not found what the source actually says.
    Lines are the source's own lines and sentences, compared in the matching normal form, and a long line is compared window by window. It informs; it never
    decides that a quote passes."""
    from difflib import SequenceMatcher

    wanted = letters_and_digits_with_single_spaces(fold(_normalized_for_matching(quote)))
    wanted_words = wanted.split()
    if not wanted_words:
        return None
    best: tuple[str, float] | None = None
    for line in (line for raw in str(text or "").split("\n") for line in _sentences_of(raw) or [raw]):
        original = _normalized_for_matching(line)
        words = letters_and_digits_with_single_spaces(fold(original)).split()
        if not words or len(set(words) & set(wanted_words)) * 3 < len(set(wanted_words)):
            continue
        window = max(len(wanted_words) + 2, 8)
        candidates = [words] if len(words) <= window * 2 else [words[start:start + window] for start in range(0, len(words) - window // 2, max(window // 2, 1))]
        score = max(SequenceMatcher(None, wanted, " ".join(candidate), autojunk=False).ratio() for candidate in candidates)
        if best is None or score > best[1]:
            best = (original, score)
    if best is None:
        return None
    shown = best[0] if len(best[0]) <= CLOSEST_LINE_MAXIMUM_CHARACTERS else best[0][:CLOSEST_LINE_MAXIMUM_CHARACTERS - 3] + "..."
    return shown, round(best[1], 2)


def _finding(scope: str, check: str, message: str) -> dict[str, str]:
    return {"scope": scope, "check": check, "message": message}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _letters_and_digits(text: str) -> int:
    return sum(1 for character in text if character.isalnum())


def _long_enough_to_show_support(quote: str) -> bool:
    """A Chinese or Japanese character carries about a word, so a quote in such a script needs fewer characters than one in an alphabet."""
    if len(UNSPACED_SCRIPT.findall(quote)) >= MINIMUM_SUPPORTING_QUOTE_CHARACTERS_IN_UNSPACED_SCRIPT:
        return True
    return _letters_and_digits(quote) >= MINIMUM_SUPPORTING_QUOTE_LETTERS


def readings_fetched_together(read_source: SourceReader, addresses: list[str], budget_seconds: float = TOTAL_SOURCE_READING_BUDGET_SECONDS) -> SourceReader:
    """Reads every source at once instead of one after another, and gives all of them one shared budget, so a draft with dozens of sources, or a few slow ones,
    is checked within the time a hosted call is given. A source that has not answered when the budget ends is reported as unreachable, which the check
    turns into a finding asking for its text: it is never counted as read.
    Returns a reader that answers from those readings, and reads any other address as before."""
    distinct_addresses = list(dict.fromkeys(addresses))
    if len(distinct_addresses) < 2:
        return read_source
    from concurrent.futures import ThreadPoolExecutor, wait
    pool = ThreadPoolExecutor(max_workers=min(MAXIMUM_SOURCES_READ_AT_ONCE, len(distinct_addresses)))
    futures_by_address = {address: pool.submit(read_source, address) for address in distinct_addresses}
    wait(futures_by_address.values(), timeout=budget_seconds)
    pool.shutdown(wait=False, cancel_futures=True)
    readings_by_address: dict[str, SourceReading] = {}
    for address, future in futures_by_address.items():
        if future.done():
            readings_by_address[address] = future.result()
        else:
            readings_by_address[address] = SourceReading("unreachable", detail=f"no answer within {budget_seconds:g} seconds")
    return lambda address: readings_by_address[address] if address in readings_by_address else read_source(address)


def verify_citation_check(answers: Mapping[str, Any], *, version_id: str, version_number: int, body: str, entries: Mapping[str, Mapping[str, Any]],
                          read_source: SourceReader | None = None, checked_by: str, checked_at: str, carried: Mapping[str, Any] | None = None) -> CitationCheckOutcome:
    """Checks an agent's answers against the version's text and against the sources, and returns every finding. Passes only with no finding; the record
    it returns then is what is stored on the version.

    ``carried`` is the passing check the version inherited (``carried_record``): a passage whose words, citations and source addresses are unchanged keeps its recorded
    answer and needs none now, and a source cited only by such passages is not read again."""
    read_source = read_source or fetch_source_reading
    findings: list[dict[str, str]] = []
    if _text(answers.get("textDigest")) != checked_text_digest(body, entries):
        findings.append(_finding("story", "stale", f"The answers were made for other text than version {version_number}. Ask for the worklist again (`papyrus stories citations worklist`) for the current version."))
        return CitationCheckOutcome(False, findings)
    passages = cited_passages(body)
    cited_keys = list(dict.fromkeys(key for passage in passages for key in passage.citation_keys))
    sources_by_key = entries_with_inline_links(body, entries)
    answered_sources = answers.get("sources") if isinstance(answers.get("sources"), Mapping) else {}
    answered_passages = {(_text(row.get("passage"))): row for row in answers.get("passages") or [] if isinstance(row, Mapping)}
    carried_passages, carried_sources = carried_answers(body, entries, carried)

    addresses_to_read = [source_address(sources_by_key[key]) for key in cited_keys if key in sources_by_key and key not in carried_sources]
    read_source = readings_fetched_together(read_source, [address for address in addresses_to_read if address])
    source_texts: dict[str, SourceText] = {}
    raw_source_texts: dict[str, str] = {}
    recorded_sources: dict[str, dict[str, Any]] = {}
    for key in cited_keys:
        scope = f"source {key}"
        entry = sources_by_key.get(key)
        if key in carried_sources and entry is not None:
            recorded_sources[key] = dict(carried["sources"][key])   # unchanged: the reading and the answers recorded before stand
            continue
        if entry is None:
            findings.append(_finding(scope, "exists", f"[@{key}] is cited in the text but has no entry in the front matter citations."))
            continue
        answer = answered_sources.get(key) if isinstance(answered_sources.get(key), Mapping) else {}
        address = source_address(entry)
        if not address:
            findings.append(_finding(scope, "exists", "The citation has no URL or DOI, so nobody can open the source. Add the address where it can be read."))
            continue
        if _text(answer.get("exists")).lower() != EXISTENCE_CONFIRMED:
            findings.append(_finding(scope, "exists", f"The checker has not confirmed the source exists (exists: {EXISTENCE_CONFIRMED}) after opening {address}."))
        snapshot_text = entry.get(TWEET_SNAPSHOT_TEXT_FIELD)
        reading = SourceReading("read", 200, address, str(snapshot_text)) if snapshot_text else read_source(address)   # an embedded post is read from its snapshot, never from X
        supplied_text = _text(answer.get("sourceText"))   # the source's text, pasted in by the checker, for a site that refuses programs
        read_via, text = None, ""
        moved_behind_sign_in = reading.outcome == "read" and redirected_to_sign_in(address, reading.final_url)
        if moved_behind_sign_in:
            findings.append(_finding(scope, "sign-in", f"Source moved behind sign-in: {address} redirects to {reading.final_url}, a sign-in page, so a reader cannot open it. "
                                     "Find where the source is public now (an archive, the original publication), or replace or cut the citation. "
                                     "The sign-in page's own text is not read as the source."))
        elif reading.outcome == "read" and reading.text.strip():
            read_via, text = READ_FETCHED, reading.text
        elif reading.outcome == "missing":
            findings.append(_finding(scope, "exists", f"{address} answers {reading.detail}: the source is not there. Find where it lives now, or replace or cut the citation."))
        if supplied_text and reading.outcome != "missing":
            text = "\n".join(part for part in (text, supplied_text) if part)
            read_via = READ_FETCHED if read_via == READ_FETCHED else READ_FROM_CHECKER_FILE
        if read_via is None and reading.outcome != "missing" and not moved_behind_sign_in:
            findings.append(_finding(scope, "readable", f"{address} could not be read by a program ({reading.outcome}{', ' + reading.detail if reading.detail else ''}). "
                                     "Open it in a browser, copy its text, and give it as sourceText."))
        if text:
            source_texts[key] = SourceText([_normalized_for_matching_keeping_lines(text)])
            raw_source_texts[key] = text
        source_kind = _text(answer.get("sourceKind"))
        primary = answer.get("primary")
        primary_search = _text(answer.get("primarySearch"))
        if not source_kind:
            findings.append(_finding(scope, "primary", "Say what kind of source it is (sourceKind), such as official transcript, government record, original paper, organization's own report, news report or blog."))
        if primary is not True and primary is not False:
            findings.append(_finding(scope, "primary", "Say whether this is the most primary source available (primary: true or false)."))
        elif primary is False and len(primary_search) < MINIMUM_PRIMARY_SEARCH_NOTE_CHARACTERS:
            findings.append(_finding(scope, "primary", "A source that is not primary needs primarySearch: where you looked for the transcript, record, paper or report it rests on, "
                                     "and why none can be cited. If you found one, cite it instead."))
        recorded_sources[key] = {
            "title": _text(entry.get("title")), "address": address, "finalAddress": reading.final_url, "httpStatus": reading.http_status, "readVia": read_via,
            "sourceKind": source_kind, "primary": primary, "primarySearch": primary_search or None,
            **({"suppliedText": {"by": checked_by, "characters": len(supplied_text), "sha256": hashlib.sha256(supplied_text.encode("utf-8")).hexdigest()}}
               if supplied_text and reading.outcome != "missing" else {}),
        }

    for row in scan_body(body).uncovered:
        findings.append(_finding(f"uncovered line {row.line}", "uncovered", f"{row.kind} {row.text!r} is not covered by the worklist: {row.reason}"))

    recorded_passages: list[dict[str, Any]] = []
    for passage in passages:
        scope = f"passage {passage.passage_id}"
        if passage.passage_id in carried_passages:
            recorded_passages.append({"passage": passage.passage_id, "text": passage.text, "citations": list(passage.citation_keys), "quotes": dict(carried_passages[passage.passage_id].get("quotes") or {})})
            continue
        answer = answered_passages.get(passage.passage_id) or {}
        support = answer.get("support") if isinstance(answer.get("support"), Mapping) else {}
        quotes: dict[str, str] = {}
        for key in passage.citation_keys:
            quote = _text(support.get(key))
            if not quote:
                findings.append(_finding(scope, "supports", f"No supporting line is quoted from {citation_label(key, sources_by_key)} for: \"{passage.text[:160]}\". Quote it, or fix or cut the claim."))
                continue
            if not _long_enough_to_show_support(quote):
                findings.append(_finding(scope, "supports", f"The line quoted from {citation_label(key, sources_by_key)} is too short to show support ({MINIMUM_SUPPORTING_QUOTE_LETTERS} letters at least, "
                                         f"or {MINIMUM_SUPPORTING_QUOTE_CHARACTERS_IN_UNSPACED_SCRIPT} characters of Chinese or Japanese): \"{quote}\"."))
                continue
            source = source_texts.get(key)
            missing_piece = next((piece for piece in quote_pieces(_normalized_for_matching(quote)) if source is not None and not source.has_phrase(piece)), None)
            if missing_piece is not None:
                nearest = closest_line(missing_piece, raw_source_texts.get(key, ""))
                nearest_note = f" The closest line found in the source ({nearest[1]:.0%} alike): \"{nearest[0]}\"." if nearest else " No line in the source is close to it."
                translation_texts = (sources_by_key.get(key) or {}).get(TWEET_TRANSLATION_TEXTS_FIELD) or []
                if any(SourceText([_normalized_for_matching_keeping_lines(text)]).has_phrase(piece) for text in translation_texts for piece in quote_pieces(_normalized_for_matching(quote))):
                    findings.append(_finding(scope, "supports", f"The line quoted from {citation_label(key, sources_by_key)} is from the AI translation of the post, not the author's words: \"{quote[:200]}\". "
                                             f"Quote the original text word for word (the post's own language).{nearest_note}"))
                    continue
                findings.append(_finding(scope, "supports", f"The line quoted from {citation_label(key, sources_by_key)} is not in the source's text: \"{quote[:200]}\".{nearest_note} Quote it word for word."))
                continue
            quotes[key] = quote
        recorded_passages.append({"passage": passage.passage_id, "text": passage.text, "citations": list(passage.citation_keys), "quotes": quotes})

    if findings:
        return CitationCheckOutcome(False, findings)
    record = {
        "contract": CITATION_CHECK_CONTRACT, "versionId": version_id, "versionNumber": version_number, "textDigest": checked_text_digest(body, entries),
        "checkedAt": checked_at, "checkedBy": checked_by, "passed": True, "sources": recorded_sources, "passages": recorded_passages,
        "counts": {"sources": len(recorded_sources), "passages": len(recorded_passages),
                   "primarySources": sum(1 for source in recorded_sources.values() if source["primary"] is True)},
    }
    return CitationCheckOutcome(True, [], record)


def citation_check_evidence(metadata: Mapping[str, Any], body: str) -> tuple[str, str]:
    """(done or not done, what proves it or what is missing), read from a version's own metadata and text: done only when a passing check is recorded
    for exactly this text. A newer version inherits the record, so a change to the text leaves the step open."""
    record = metadata.get(CITATION_CHECK_METADATA_KEY) if isinstance(metadata, Mapping) else None
    if not isinstance(record, Mapping) or not record.get("passed"):
        return NOT_DONE, "no citation check is recorded for this version"
    if record.get("textDigest") != checked_text_digest(body, citation_entries_of_metadata(metadata)):
        return NOT_DONE, f"the citation check was recorded for version {record.get('versionNumber')}, and the text has changed since"
    counts = record.get("counts") if isinstance(record.get("counts"), Mapping) else {}
    return DONE, (f"citation check of version {record.get('versionNumber')} by {record.get('checkedBy')}: {counts.get('passages', 0)} cited passages, "
                  f"{counts.get('sources', 0)} sources, {counts.get('primarySources', 0)} primary")


CLAIM_CHECKED = "checked"
CLAIM_UNCHECKED = "unchecked"


def claim_statuses(metadata: Mapping[str, Any], body: str) -> list[dict[str, Any]]:
    """The status of every cited passage of the current text, for the editor's console (the per-claim view of the ``fact_check`` step).

    A passage is ``checked`` when the recorded passing check answered this very sentence with the same citations and every source it cites is still at the
    address the check read; it then carries the supporting line quoted from each source. Anything else is ``unchecked``: no check is recorded, or the sentence,
    its citations or a source address changed since, so a rewritten sentence does not keep the status of the one it replaced. Code only reports what the record
    proves; it never decides that a source supports a claim."""
    entries = entries_with_inline_links(body, citation_entries_of_metadata(metadata))
    record = metadata.get(CITATION_CHECK_METADATA_KEY) if isinstance(metadata, Mapping) else None
    recorded_passages = {}
    recorded_sources: Mapping[str, Any] = {}
    if isinstance(record, Mapping) and record.get("passed"):
        recorded_sources = record.get("sources") if isinstance(record.get("sources"), Mapping) else {}
        for row in record.get("passages") or []:
            if isinstance(row, Mapping):
                recorded_passages[(_text(row.get("text")), tuple(row.get("citations") or ()))] = row
    statuses: list[dict[str, Any]] = []
    for passage in cited_passages(body):
        row = recorded_passages.get((passage.text, passage.citation_keys))
        sources = []
        unchanged = row is not None
        for key in passage.citation_keys:
            source = recorded_sources.get(key) if isinstance(recorded_sources.get(key), Mapping) else None
            if source is None or source.get("address") != source_address(entries.get(key) or {}):
                unchanged = False
                continue
            quote = ((row or {}).get("quotes") or {}).get(key)
            sources.append({"key": key, "label": _recorded_source_label(key, {"sources": recorded_sources}), "primary": source.get("primary") is True,
                            "sourceKind": source.get("sourceKind") or None, "quote": quote})
        statuses.append({"passage": passage.passage_id, "text": passage.text, "status": CLAIM_CHECKED if unchanged else CLAIM_UNCHECKED,
                         "sources": sources if unchanged else []})
    return statuses


def _recorded_source_label(key: str, record: Mapping[str, Any]) -> str:
    source = (record.get("sources") or {}).get(key) or {}
    return f"<{source.get('address')}>" if (is_inline_link_key(key) or is_component_key(key)) and source.get("address") else f"[@{key}]"


def step_note(record: Mapping[str, Any]) -> str:
    """The findings note for the checklist: each cited passage with the line quoted from each source, and each source's kind."""
    lines = []
    for passage in record.get("passages") or []:
        for key, quote in (passage.get("quotes") or {}).items():
            lines.append(f"{passage['passage']} {_recorded_source_label(key, record)} \"{quote}\"")
    for key, source in (record.get("sources") or {}).items():
        kind = source.get("sourceKind") or "?"
        lines.append(f"{_recorded_source_label(key, record)} {kind}, " + ("primary" if source.get("primary") else f"not primary: {source.get('primarySearch')}"))
    return "\n".join(lines) if lines else "The draft cites no sources."


def resolution(lineage: str) -> str:
    """How to close an open Fact-check step, in the words every refusal uses."""
    return (f"Run the citation check: `papyrus stories citations worklist {lineage}` returns the worklist; confirm each source, quote the line that supports "
            f"each cited passage and look for a more primary source, then record the filled-in answers with `papyrus stories citations record {lineage}` (the answers are its body). "
            "A person can record an exception instead with `papyrus stories steps complete --step fact_check --state skipped --reason <why>`.")


def story_version_facts(version: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, Any]], str, int]:
    """The metadata, the citation entries, the body and the number of a stored Story version row."""
    raw = version.get("metadata")
    metadata = json.loads(raw or "{}") if isinstance(raw, str) else dict(raw or {})
    return metadata, citation_entries_of_metadata(metadata), version.get("bodyMarkus") or "", int(version.get("versionNumber") or 1)


def check_and_record(client, lineage: str, version: Mapping[str, Any], answers: Mapping[str, Any], *, actor: Mapping[str, Any], checked_at: str,
                     apply: bool = True, read_source: SourceReader | None = None) -> tuple[CitationCheckOutcome, str | None]:
    """Checks an agent's or a person's answers against a version and, when they pass and ``apply`` is set, records the check on that version and closes the
    ``fact_check`` step if the version is the Story's current one. One path for the command line and for a procedure's tool, so a run that does the check
    records the step it did. Returns the outcome and what happened to the step (None when nothing was recorded)."""
    from .record_helpers import to_aws_json
    from .story_checklist import ChecklistError, set_step
    from .story_reporting import current_story_version

    metadata, entries, body, number = story_version_facts(version)
    outcome = verify_citation_check(answers, version_id=version["id"], version_number=number, body=body, entries=entries, read_source=read_source,
                                    checked_by=str(actor["label"]), checked_at=checked_at, carried=carried_record(metadata))
    if not (outcome.passed and apply):
        return outcome, None
    stored = client.get_record("Item", version["id"]) or version
    stored_metadata = metadata_to_change(stored)
    stored_metadata[CITATION_CHECK_METADATA_KEY] = outcome.record
    client.update_record("Item", {"id": version["id"], "metadata": to_aws_json(stored_metadata)})
    if current_story_version(client, lineage)["id"] != version["id"]:
        return outcome, "recorded on the version"
    try:
        set_step(client, lineage, "fact_check", "done", actor=dict(actor), note=step_note(outcome.record))
        return outcome, "step done"
    except ChecklistError as error:
        return outcome, f"step not changed: {error}"

