"""Papyrus-layer content markup: ``::image{}``, ``::video{}``, ``[@key]``, ``::citations{}``.

Why a Papyrus layer at all
--------------------------
Markus owns the Markdown vocabulary and validates it strictly: directive
attribute schemas are pydantic models with ``extra="forbid"`` and an unknown
directive name is a hard error. ``:::figure`` therefore cannot carry a layout
or a responsive-sizes hint, and Papyrus cannot register a new directive
because ``convert_fragment`` shells out to the pinned ``markus`` CLI (which is
also the security boundary -- the build never passes ``--allow-html``).

So Papyrus resolves its own small vocabulary *before* Markus runs, lowering
each construct to an opaque alphanumeric sentinel, and substitutes real HTML
back into the converted fragment afterwards. Consequences worth knowing:

* Markus never sees Papyrus markup, so Markus stays the single authority on
  the Markdown it does own.
* Author text can still never introduce HTML: the sentinel carries no content,
  and every substituted attribute is escaped here.
* The whole layer is opt-in. ``build_markus_site`` leaves fragments completely
  untouched unless the caller passes ``images=`` or ``citations=``.

Authoring syntax is specified in ``docs/markus-content-markup.md``; that doc
is the contract reader-site build scripts and content codemods are written
against.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from .citations import CitationCollector, CitationRendering, follows_own_heading
from .images import ImageBuilder, ImagePipeline, ImageRequest
from .video import VideoRendering, VideoRequest, parse_video, provider_of, render_plain, render_video
from . import tweet as tweet_markup
from .tweet import TweetRendering, TweetRequest

#: Deliberately alphanumeric: Markdown cannot style it, Markus's typography
#: pass cannot rewrite it, and HTML escaping cannot alter it.
_TOKEN = "PAPYRUSMARKUP{0:05d}END"
_TOKEN_RE = re.compile(r"PAPYRUSMARKUP(\d{5})END")

# The attribute block may wrap across lines -- a codemod lifting a multi-line
# JSX element produces that naturally, and a long alt text is more readable
# wrapped. The closing brace still has to end its line, so a brace inside an
# attribute value is not supported (quote-aware block scanning would be, but
# nothing in the corpus needs it).
_IMAGE_DIRECTIVE_RE = re.compile(r"^[ \t]*::image\{(?P<attrs>[^}]*)\}[ \t]*$", re.M)
_VIDEO_DIRECTIVE_RE = re.compile(r"^[ \t]*::video\{(?P<attrs>[^}]*)\}[ \t]*$", re.M)
_TWEET_DIRECTIVE_RE = re.compile(r"^[ \t]*::tweet\{(?P<attrs>[^}]*)\}[ \t]*$", re.M)
_CITATIONS_DIRECTIVE_RE = re.compile(
    r"^[ \t]*::citations(?:\{(?P<attrs>[^}]*)\})?[ \t]*$", re.M
)
_CITE_REF_RE = re.compile(r"\[@(?P<body>[^\]\n]+)\]")
_ATTR_RE = re.compile(
    r"""(?P<key>[A-Za-z_][\w-]*)\s*=\s*(?:"(?P<dq>[^"]*)"|'(?P<sq>[^']*)'|(?P<bare>[^\s}]+))"""
)
_FENCE_RE = re.compile(r"^(?P<indent>[ \t]*)(?P<fence>`{3,}|~{3,})", re.M)
_INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)

_IMG_TAG_RE = re.compile(r"<img\b(?P<attrs>[^>]*?)/?>", re.I)
_LONE_IMG_PARAGRAPH_RE = re.compile(
    r"<p>\s*(?P<img><img\b[^>]*?/?>)\s*</p>", re.I
)


#: The attributes of ``::image{...}`` (the reference in docs/markus-content-markup.md names each of them).
IMAGE_ATTRIBUTES = ("src", "alt", "layout", "caption", "credit", "sizes", "loading", "srcDark")


class ContentMarkupError(RuntimeError):
    """Raised for malformed Papyrus content markup."""


class VideoMarkupError(ContentMarkupError):
    """Raised for a malformed ``::video{...}`` (save reports it as ``video-attrs``)."""


class TweetMarkupError(ContentMarkupError):
    """Raised for a malformed ``::tweet{...}`` (save reports it as ``tweet-attrs``)."""


def parse_attrs(raw: str) -> dict[str, str]:
    """Parse ``key="value"`` / ``key='value'`` / ``key=value`` pairs."""
    out: dict[str, str] = {}
    for match in _ATTR_RE.finditer(raw or ""):
        value = match.group("dq")
        if value is None:
            value = match.group("sq")
        if value is None:
            value = match.group("bare") or ""
        out[match.group("key")] = value
    return out


_MACHINE_CREDIT_RE = re.compile(
    r"""^\s*(?:(?:illustration|image|picture|art|artwork|cover|photo)\s+)?
    (?:
        (?:(?:drafted|generated|made|created|produced|rendered)\s+(?:with|by)\s+
           (?:an?\s+)?(?:ai|a\.i\.|model|artificial\s+intelligence|machine))
      | (?:ai[\s-]+(?:generated|drafted|made|created|produced|rendered))
      | generated
    )\s*\.?\s*$""",
    re.I | re.X,
)


# "Approved by NAME": the name runs to the end of the sentence. A full stop inside it belongs to the name after an initial or a title ("Ryan P. Porter", "Dr. Ada").
_NAME_TITLES = ("Dr", "Mr", "Mrs", "Ms", "Mx", "Prof", "Jr", "Sr", "St")
_APPROVAL_CREDIT_RE = re.compile(
    r"[,;]?\s*\bApproved\s+by\b(?:[^.;\n]|(?<=\b[A-Z])\." + "".join(rf"|(?<=\b{title})\." for title in _NAME_TITLES) + r")*[.;]?",
    re.I,
)


def is_machine_credit(text: str | None) -> bool:
    """True when a credit only says a machine made the picture ("Illustration generated with AI", "Generated").

    A generated image has no credit at all, so such a credit is dropped, never shown. Any other credit (a person, a photographer, a source) is real."""
    return bool(text and _MACHINE_CREDIT_RE.match(text))


def without_approval_credit(text: str | None) -> str | None:
    """The credit with every "Approved by NAME" statement cut out. Who approved a picture is metadata (``approvedBy``), never part of what a reader sees."""
    if not text or not _APPROVAL_CREDIT_RE.search(text):
        return text
    return re.sub(r"\s{2,}", " ", _APPROVAL_CREDIT_RE.sub("", text)).strip(" ,;") or None


def visible_credit(text: str | None) -> str | None:
    """The credit to show: ``None`` when it is empty, only says a machine made the picture, or only says who approved it; otherwise the credit with any
    "Approved by NAME" statement removed and the rest unchanged."""
    if not text:
        return text
    cut = without_approval_credit(text)
    return None if not cut or is_machine_credit(cut) else cut


_FRONT_MATTER_CREDIT_KEYS = ("imageCredit", "coverCredit", "credit")


def approval_credit_problems(source: str) -> list[str]:
    """Every place a page source names who approved a picture in a credit: each ``::image{...}`` credit, and the front matter's ``imageCredit``,
    ``coverCredit``, ``credit`` and ``coverImage.credit``. Used where a body is saved or published, which refuses it: approval is metadata
    (``coverImage`` ``approvedBy``), never part of what a reader sees. Rendering does not refuse; it drops the statement (``visible_credit``)."""
    import yaml

    front_matter, body = split_front_matter(source)
    problems: list[str] = []
    masked, _ = _mask_code(body)
    for match in _IMAGE_DIRECTIVE_RE.finditer(masked):
        credit = parse_attrs(match.group("attrs")).get("credit")
        if credit and _APPROVAL_CREDIT_RE.search(credit):
            line = masked.count("\n", 0, match.start()) + 1
            problems.append(f'line {line}: the credit {credit!r} names who approved the picture')
    try:
        loaded = yaml.safe_load(front_matter) or {} if front_matter else {}
    except yaml.YAMLError:
        loaded = {}
    if isinstance(loaded, dict):
        cover = loaded.get("coverImage")
        values = [(key, loaded.get(key)) for key in _FRONT_MATTER_CREDIT_KEYS] + [("coverImage.credit", cover.get("credit") if isinstance(cover, dict) else None)]
        problems += [f"front matter {key}: {value!r} names who approved the picture" for key, value in values if isinstance(value, str) and _APPROVAL_CREDIT_RE.search(value)]
    return problems


def drop_hidden_credits(markus: str) -> str:
    """The Markus source with every ``::image{...}`` credit made visible: a credit that only says a machine made the picture or who approved it is cut out as an
    attribute, and an "Approved by NAME" statement inside a real credit is cut out of its text.

    Only the credit is touched (with the space that separated it), so the rest of the directive, including a multi-line one, stays valid."""

    def directive(match: re.Match) -> str:
        attrs = match.group("attrs")
        out, pos = [], 0
        for attr in _ATTR_RE.finditer(attrs):
            if attr.group("key") != "credit":
                continue
            quote_group = next((name for name in ("dq", "sq", "bare") if attr.group(name) is not None), "bare")
            value = attr.group(quote_group)
            shown = visible_credit(value)
            if shown == value:
                continue
            start, end = attr.start(), attr.end()
            before = attrs[pos:start]
            if shown is not None:   # a real credit with the approval cut out: keep the attribute and its quotes
                out.append(before + attrs[start:attr.start(quote_group)] + shown + attrs[attr.end(quote_group):end])
                pos = end
                continue
            stripped = before.rstrip()
            if stripped:   # there is an attribute before it: cut the space that separated them
                out.append(stripped)
            else:          # it is first: cut the space after it instead
                out.append(before)
                end = len(attrs) - len(attrs[end:].lstrip())
            pos = end
        out.append(attrs[pos:])
        cut = "".join(out)
        return match.group(0) if cut == attrs else match.group(0).replace("{" + attrs + "}", "{" + cut + "}", 1)

    return _IMAGE_DIRECTIVE_RE.sub(directive, markus)


# -- front matter ----------------------------------------------------------


def split_front_matter(text: str) -> tuple[str, str]:
    """Return ``(front_matter_yaml, body)``; empty YAML when there is none."""
    if not text.startswith("---"):
        return "", text
    end = text.find("\n---", 3)
    if end == -1:
        return "", text
    newline = text.find("\n", end + 1)
    body = text[newline + 1 :] if newline != -1 else ""
    return text[3:end], body


def read_citation_entries(text: str) -> dict[str, dict[str, Any]]:
    """Read the page's front-matter ``citations:`` block as CSL-JSON."""
    front_matter, _ = split_front_matter(text)
    embedded = tweet_snapshots_of(front_matter)
    tweet_entries = {snapshot_citation_key(post_id): snapshot_citation_entry(snapshot) for post_id, snapshot in embedded.items()}
    if "citations:" not in front_matter:
        return tweet_entries
    import yaml

    try:
        loaded = yaml.safe_load(front_matter) or {}
    except yaml.YAMLError as exc:  # pragma: no cover - author error path
        raise ContentMarkupError(f"Front matter is not valid YAML: {exc}") from exc
    entries = loaded.get("citations") if isinstance(loaded, Mapping) else None
    if entries is None:
        return {}
    if not isinstance(entries, Mapping):
        raise ContentMarkupError(
            "Front-matter `citations:` must be a mapping of key -> CSL-JSON object"
        )
    out: dict[str, dict[str, Any]] = {}
    for key, value in entries.items():
        if not isinstance(value, Mapping):
            raise ContentMarkupError(
                f"Citation {key!r} must be a mapping of CSL-JSON fields, got {type(value).__name__}"
            )
        out[str(key)] = dict(value)
    return {**tweet_entries, **out}


def tweet_snapshots_of(front_matter: str) -> dict[str, dict[str, Any]]:
    """The front matter ``tweets:`` block (``{post id: snapshot}``), empty when there is none or it cannot be read."""
    if f"{tweet_markup.FRONT_MATTER_KEY}:" not in (front_matter or ""):
        return {}
    import yaml

    try:
        loaded = yaml.safe_load(front_matter) or {}
    except yaml.YAMLError:
        return {}
    block = loaded.get(tweet_markup.FRONT_MATTER_KEY) if isinstance(loaded, Mapping) else None
    return {str(key): dict(value) for key, value in block.items() if isinstance(value, Mapping)} if isinstance(block, Mapping) else {}


def snapshot_citation_key(post_id: str) -> str:
    return f"{tweet_markup.CITATION_KEY_PREFIX}{post_id}"


def snapshot_citation_entry(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """The CSL-JSON entry an embedded post is cited by (``[@tweet-<id>]``): the post as a web page by its author on X."""
    author = snapshot.get("author") if isinstance(snapshot.get("author"), Mapping) else {}
    name = str(author.get("name") or author.get("handle") or "")
    created = str(snapshot.get("createdAt") or "")[:10]
    entry: dict[str, Any] = {"type": "webpage", "title": f"Post by {name} (@{author.get('handle') or ''}) on X", "URL": snapshot.get("url") or "", "publisher": "X", "author": [{"literal": name}]}
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", created):
        entry["issued"] = {"date-parts": [[int(part) for part in created.split("-")]]}
    return entry


# -- lowering --------------------------------------------------------------


@dataclass
class PreparedPage:
    """A page's Markdown with Papyrus markup lowered to sentinels."""

    markdown: str
    images: dict[str, ImageRequest] = field(default_factory=dict)
    videos: dict[str, VideoRequest] = field(default_factory=dict)
    tweets: dict[str, TweetRequest] = field(default_factory=dict)
    #: ``{post id: snapshot}`` read from the page's front matter ``tweets:``; the render draws a card from it and never fetches.
    tweet_snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)
    citation_keys: dict[str, list[str]] = field(default_factory=dict)
    citation_lists: dict[str, str | None] = field(default_factory=dict)
    entries: dict[str, dict[str, Any]] = field(default_factory=dict)

    @property
    def block_tokens(self) -> set[str]:
        """Tokens that stood alone on their own line in the source."""
        return set(self.images) | set(self.videos) | set(self.tweets) | set(self.citation_lists)

    @property
    def touched(self) -> bool:
        return bool(self.images or self.videos or self.tweets or self.citation_keys or self.citation_lists)


def _mask_code(body: str) -> tuple[str, list[str]]:
    """Replace fenced blocks and inline code spans with sentinels.

    Papyrus markup inside a code span is documentation about the syntax, not
    an instance of it -- this doc's own examples would otherwise be rendered.
    """
    stash: list[str] = []

    def park(chunk: str) -> str:
        stash.append(chunk)
        return f"\x00CODE{len(stash) - 1}\x00"

    # Fenced blocks first, scanning line by line so an unterminated fence
    # swallows the rest of the document exactly as Markdown would.
    out: list[str] = []
    fence: str | None = None
    buffer: list[str] = []
    for line in body.splitlines(keepends=True):
        if fence is None:
            match = _FENCE_RE.match(line)
            if match:
                fence = match.group("fence")[0] * 3
                buffer = [line]
                continue
            out.append(line)
        else:
            buffer.append(line)
            if line.strip().startswith(fence):
                out.append(park("".join(buffer)))
                fence = None
                buffer = []
    if fence is not None:
        out.append(park("".join(buffer)))

    masked = "".join(out)
    masked = _INLINE_CODE_RE.sub(lambda m: park(m.group(0)), masked)
    return masked, stash


def _unmask_code(text: str, stash: list[str]) -> str:
    def restore(match: re.Match[str]) -> str:
        return stash[int(match.group(1))]

    return re.sub(r"\x00CODE(\d+)\x00", restore, text)


def prepare_page(
    text: str,
    *,
    images: ImagePipeline | None,
    citations: CitationRendering | None,
    videos: VideoRendering | None = None,
    tweets: bool = False,
) -> PreparedPage:
    """Lower Papyrus markup in ``text`` to sentinels. ``tweets`` lowers ``::tweet{}`` (a Story's embedded X posts; always read when the line is there).

    Returns the page unchanged when no capability is enabled. ``videos`` lowers ``::video{}`` only when it lists a provider, and then only
    the ones whose address is of a provider in the registry; every other ``::video`` stays as written for the site's hooks.
    """
    handles_videos = videos is not None and videos.enabled   # with no provider listed core does not read ::video: it is exactly as it was
    handles_tweets = tweets and "::tweet{" in text
    if images is None and citations is None and not handles_videos and not handles_tweets:
        return PreparedPage(markdown=text)

    front_matter, body = split_front_matter(text)
    prefix = f"---{front_matter}\n---\n" if front_matter else ""
    if citations is not None:
        from ..story_citation_components import component_problems

        problems = component_problems(body)
        if problems:   # an MDX component is not a Papyrus body syntax; it would print as text, so the page does not build
            raise ContentMarkupError(" ".join(f"Line {line}: {message}" for line, message in problems))
    masked, stash = _mask_code(body)

    page = PreparedPage(markdown=text)
    page.entries = read_citation_entries(text) if citations is not None else {}
    counter = 0
    page.tweet_snapshots = tweet_snapshots_of(front_matter) if handles_tweets else {}

    def next_token() -> str:
        nonlocal counter
        counter += 1
        return _TOKEN.format(counter)

    if images is not None:

        def lower_image(match: re.Match[str]) -> str:
            attrs = parse_attrs(match.group("attrs"))
            src = attrs.get("src")
            if not src:
                raise ContentMarkupError(
                    f"::image{{...}} needs a src attribute: {match.group(0).strip()!r}"
                )
            unknown = set(attrs) - set(IMAGE_ATTRIBUTES)
            if unknown:
                raise ContentMarkupError(
                    f"::image{{...}} got unknown attribute(s) {', '.join(sorted(unknown))}. "
                    "Allowed: src, srcDark, alt, layout, caption, credit, sizes, loading."
                )
            token = next_token()
            page.images[token] = ImageRequest(
                src=src,
                alt=attrs.get("alt", ""),
                layout=attrs.get("layout"),
                caption=attrs.get("caption"),
                credit=visible_credit(attrs.get("credit")),
                sizes=attrs.get("sizes"),
                loading=attrs.get("loading"),
                src_dark=attrs.get("srcDark"),
                pair_by_name=True,
            )
            return token

        masked = _IMAGE_DIRECTIVE_RE.sub(lower_image, masked)

    if handles_videos:

        def lower_video(match: re.Match[str]) -> str:
            attrs = parse_attrs(match.group("attrs"))
            # Only an address of a registered provider is core's. Any other ::video (a site's own embed of some other service) is left as written.
            if provider_of(attrs.get("src", "")) is None:
                return match.group(0)
            try:
                request = parse_video(attrs, match.group(0))
            except ValueError as error:
                if videos.skip_invalid:
                    return ""
                raise VideoMarkupError(str(error)) from None
            token = next_token()
            page.videos[token] = request
            return token

        masked = _VIDEO_DIRECTIVE_RE.sub(lower_video, masked)

    if handles_tweets:

        def lower_tweet(match: re.Match[str]) -> str:
            try:
                request = tweet_markup.parse_tweet(parse_attrs(match.group("attrs")), match.group(0))
            except ValueError as error:
                raise TweetMarkupError(str(error)) from None
            token = next_token()
            page.tweets[token] = request
            return token

        masked = _TWEET_DIRECTIVE_RE.sub(lower_tweet, masked)

    if citations is not None:

        def lower_cite(match: re.Match[str]) -> str:
            keys = [part.strip().lstrip("@").strip() for part in match.group("body").split(";")]
            keys = [key for key in keys if key]
            if not keys:
                return match.group(0)
            token = next_token()
            page.citation_keys[token] = keys
            return token

        masked = _CITE_REF_RE.sub(lower_cite, masked)

        def lower_list(match: re.Match[str]) -> str:
            attrs = parse_attrs(match.group("attrs") or "")
            unknown = set(attrs) - {"format"}
            if unknown:
                raise ContentMarkupError(
                    f"::citations{{...}} got unknown attribute(s) {', '.join(sorted(unknown))}. "
                    "Allowed: format."
                )
            token = next_token()
            page.citation_lists[token] = attrs.get("format")
            return token

        masked = _CITATIONS_DIRECTIVE_RE.sub(lower_list, masked)

    page.markdown = prefix + _unmask_code(masked, stash)
    return page


# -- resolution ------------------------------------------------------------


def _img_attrs(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for match in re.finditer(
        r"""([A-Za-z_:][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""", raw
    ):
        out[match.group(1).lower()] = html.unescape(
            match.group(2) if match.group(2) is not None else (match.group(3) or "")
        )
    return out


def upgrade_plain_images(fragment: str, builder: ImageBuilder, *, depth: int) -> str:
    """Give Markus's own ``<img>`` output responsive sources and dimensions.

    Covers plain Markdown images and ``:::figure{src=...}`` alike. An image
    that stands alone in its own paragraph is promoted to a ``<figure>``; one
    inside a sentence, or already inside Markus's ``<figure>``, is replaced in
    place so the surrounding structure is preserved.
    """

    # Generated markup contains <img> tags of its own, whose src already
    # carries the page-depth prefix. Park each result behind a sentinel so the
    # second pass cannot re-process what the first pass just produced.
    stash: list[str] = []

    def render(attrs: dict[str, str], *, bare: bool) -> str | None:
        src = attrs.get("src", "")
        if not src:
            return None
        request = ImageRequest(src=src, alt=attrs.get("alt", ""), bare=bare)
        try:
            rendered = builder.render(request, depth=depth)
        except Exception:
            if builder.pipeline.strict:
                raise
            return None
        if not rendered:
            return None
        stash.append(rendered)
        return f"\x00IMG{len(stash) - 1}\x00"

    def lone(match: re.Match[str]) -> str:
        return render(_img_attrs(match.group("img")), bare=False) or match.group(0)

    fragment = _LONE_IMG_PARAGRAPH_RE.sub(lone, fragment)

    def inline(match: re.Match[str]) -> str:
        return render(_img_attrs(match.group("attrs")), bare=True) or match.group(0)

    fragment = _IMG_TAG_RE.sub(inline, fragment)
    return re.sub(r"\x00IMG(\d+)\x00", lambda m: stash[int(m.group(1))], fragment)


def resolve_fragment(
    fragment: str,
    page: PreparedPage,
    *,
    depth: int = 0,
    image_builder: ImageBuilder | None = None,
    citations: CitationRendering | None = None,
    videos: VideoRendering | None = None,
    tweets: TweetRendering | None = None,
) -> str:
    """Substitute real HTML for the sentinels in a converted fragment."""
    if image_builder is not None and image_builder.pipeline.upgrade_plain_images:
        fragment = upgrade_plain_images(fragment, image_builder, depth=depth)

    if not page.touched:
        return fragment

    # Markus wraps a lone sentinel in its own paragraph; block constructs
    # replace that paragraph rather than nesting a <figure> inside a <p>.
    block = page.block_tokens
    if block:
        fragment = re.sub(
            r"<p>\s*(" + "|".join(re.escape(token) for token in sorted(block)) + r")\s*</p>",
            lambda m: m.group(1),
            fragment,
        )

    collector = (
        CitationCollector(page.entries, citations) if citations is not None else None
    )
    list_placeholders: dict[str, str] = {}
    video_style_emitted = False

    def substitute(match: re.Match[str]) -> str:
        nonlocal video_style_emitted
        token = match.group(0)
        if token in page.images:
            if image_builder is None:
                raise ContentMarkupError(
                    "::image{} used but no image pipeline is configured "
                    "(pass images=ImagePipeline(...) to build_markus_site)"
                )
            return image_builder.render(page.images[token], depth=depth)
        if token in page.videos:
            request = page.videos[token]
            rendering = videos if videos is not None else VideoRendering()
            pipeline = image_builder.pipeline if image_builder is not None else ImagePipeline()
            if request.provider not in rendering.providers:   # embeds are on but this provider is not listed: the plain linked credit line
                return render_plain(request)
            html_text = render_video(request, rendering, classes=pipeline.classes_for(request.layout), with_style=not video_style_emitted)
            video_style_emitted = True
            return html_text
        if token in page.tweets:
            request = page.tweets[token]
            snapshot = page.tweet_snapshots.get(request.post_id)
            if not tweet_markup.snapshot_is_usable(snapshot):   # no snapshot (the fetch failed, or the post is gone): a plain blockquote with the address
                return tweet_markup.render_plain(request)
            render_picture = None
            if image_builder is not None:
                render_picture = lambda source, alt: image_builder.render(ImageRequest(src=source, alt=alt, bare=True), depth=depth)   # noqa: E731 - the site's own renditions
            return tweet_markup.render_tweet(request, snapshot, tweets or TweetRendering(), render_picture)
        if collector is not None and token in page.citation_keys:
            rendered = [collector.marker_html(key) for key in page.citation_keys[token]]
            return "".join(bit for bit in rendered if bit)
        if collector is not None and token in page.citation_lists:
            list_placeholders[token] = page.citation_lists[token] or collector.config.default_format
            return token
        return token

    # ``re.sub`` scans left to right, so citation numbers follow the order the
    # markers appear in the rendered page.
    fragment = _TOKEN_RE.sub(substitute, fragment)

    for token, fmt in list_placeholders.items():
        at = fragment.find(token)
        own_heading = at >= 0 and follows_own_heading(fragment[:at])
        fragment = fragment.replace(token, collector.list_html(fmt=fmt, heading=not own_heading))  # type: ignore[union-attr]

    if collector is not None and page.citation_keys and not page.citation_lists:
        # Inside the document, before its closing tag, where a ``::citations{}`` line at the end would have put it.
        closing = fragment.rfind("</article>")
        bibliography = collector.list_html(heading=not follows_own_heading(fragment[:closing] if closing >= 0 else fragment))
        fragment = fragment + bibliography if closing < 0 else fragment[:closing] + bibliography + "\n" + fragment[closing:]

    return fragment
