"""Render an already disclosed history in a story template or a standard-site hook."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import cached_property
from hashlib import sha256
import json
from urllib.parse import quote

from lxml import etree, html

from ...markus_renderer.build import render_fragment_text
from ...markus_renderer.citations import CitationRendering
from ...markus_renderer.images import ImagePipeline, ImageRequest
from ...markus_renderer.tweet import TweetRendering
from ...markus_renderer.video import REGISTRY, VideoRendering
from ...story_images import body_image_sources
from ...url_paths import encoded_path
from ..spimes import PublicEvent, PublicStorySpime, SpimeVersion, safe_link
from . import blocks
from .components import displayed_day, esc, shown_date, shows_updated

STYLESHEET = "css/papyrus-spime.css"
SCRIPT = "js/papyrus-spime.js"
DEFAULTS = {
    "comparisonUnavailable": "Before and after details are unavailable.",
    "relatedLink": "Related link", "present": "Present", "absent": "Absent",
    "byline": "Byline", "section": "Section", "tags": "Tags",
    "editor": "Edited by {actor}", "publisher": "Published by {actor}",
    "revision_saved": "Development revision", "developmentIncomplete": "Some development versions are unavailable.",
    "heading": "Story history", "first_publication": "First published", "revision_published": "Revision published",
    "correction": "Correction", "public_metadata_changed": "Story details updated", "withdrawal": "Withdrawal",
    "before": "Before", "after": "After", "version": "Version {number}", "updated": "Updated {date}",
    "headlineImageUpdated": "Headline image updated", "imageUpdated": "Image updated", "imageUploader": "Image uploaded by {actor}",
    "headlineImageUploader": "Headline image uploaded by {actor}", "noHeadlineImage": "No headline image.",
    "currentVersion": "This is published version {number}.",
    "coverage": "Detailed change tracking began {date}. Earlier revisions are outside this timeline.", "withheld": "Historical material withheld.",
    "unavailable": "Historical picture unavailable.",
    "person": "Human editor", "interactive": "Interactive AI", "autonomous": "Autonomous AI", "unrecorded": "Attribution unrecorded",
    "modelUnavailable": "Model version unavailable", "evidence": "Public evidence", "approval": "Approved by {name}",
    "versionAffected": "Affected: {versions}", "unavailableVersion": "Historical version unavailable.",
}


IMAGE_LABELS = {
    "es": {"headlineImageUpdated": "Imagen de portada actualizada", "imageUpdated": "Imagen actualizada",
           "headlineImageUploader": "Imagen de portada subida por {actor}", "imageUploader": "Imagen subida por {actor}",
           "noHeadlineImage": "Sin imagen de portada."},
    "zh": {"headlineImageUpdated": "头图已更新", "imageUpdated": "图片已更新",
           "headlineImageUploader": "头图上传者：{actor}", "imageUploader": "图片上传者：{actor}", "noHeadlineImage": "无头图。"},
}


def _image_update(event: PublicEvent) -> tuple[str, tuple[str, ...]] | None:
    before, after = event.before, event.after
    if event.withheld or before is None or after is None:
        return None

    def changed(previous: tuple[str, ...], current: tuple[str, ...]) -> bool:
        if previous != current:
            return True
        return any(before.media[src].asset_id != after.media[src].asset_id
                   for src in previous if src in before.media and src in after.media)

    before_cover, after_cover = (before.cover_src, before.cover_dark_src), (after.cover_src, after.cover_dark_src)
    before_body, after_body = body_image_sources(before.body_markus), body_image_sources(after.body_markus)
    cover_changed, body_changed = changed(before_cover, after_cover), changed(before_body, after_body)
    if not (cover_changed or body_changed):
        return None
    previous_sources = set((*before_cover, *before_body))
    new_sources = tuple(dict.fromkeys(
        src for src in (*after_cover, *after_body)
        if src in after.media and (src not in previous_sources
                                   or src in before.media and before.media[src].asset_id != after.media[src].asset_id)
    ))
    return ("headlineImageUpdated" if cover_changed else "imageUpdated"), new_sources


def has_story_include(text: str) -> bool:
    return "::include" in text and any(attrs.get("kind") in {"spime", "story-updated"} for attrs in blocks.includes_in(text))


def check_include(attributes: Mapping, source: str) -> bool:
    name = attributes.get("kind")
    if name not in ("spime", "story-updated"):
        return False
    allowed = {"kind", "mode", "expanded"} if name == "spime" else {"kind"}
    if (set(attributes) - allowed or attributes.get("mode", "detailed") not in {"summary", "detailed"}
            or attributes.get("expanded") not in {None, "true", "false"}):
        raise ValueError(f"{source}: invalid attributes for {name!r}")
    return True


class HistoricalImages:
    """Resolve both Markus and ordinary Markdown pictures exclusively from retained public renditions."""
    pipeline = ImagePipeline()

    def __init__(self, version: SpimeVersion, unavailable: str, image_text: list | None = None):
        self.version = version
        self.image_text = image_text
        self.unavailable = unavailable

    def start_page(self):
        pass

    def render(self, request: ImageRequest, *, depth: int, approval: str = "") -> str:
        if self.image_text is not None:
            self.image_text.extend([request.alt, request.caption, request.credit, approval])
        asset = self.version.media.get(request.src)
        if not asset or not asset.renderable():
            return f'<span class="spime-missing-image">{esc(self.unavailable)}</span>'
        picture = f'<img src="{esc(asset.url)}" alt="{esc(request.alt)}" loading="lazy">'
        dark = self.version.media.get(request.src_dark) if request.src_dark else None
        if request.src_dark and (not dark or not dark.renderable()):
            picture += f'<span class="spime-missing-image">{esc(self.unavailable)}</span>'
        if dark and dark.renderable():
            picture = f'<picture><source media="(prefers-color-scheme: dark)" srcset="{esc(dark.url)}">{picture}</picture>'
        if request.bare:
            return picture
        caption = " · ".join(esc(text) for text in (request.caption, request.credit, approval) if text)
        return f'<figure>{picture}' + (f'<figcaption>{caption}</figcaption>' if caption else "") + "</figure>"


def _snapshot_blocks(version: SpimeVersion, convert: Callable, unavailable: str, *, image_text=None, approval_label: str = "Approved by {name}",
                     no_cover: str = "") -> list[str]:
    """``no_cover`` is said where the headline picture stands when this version has none (the other side of the comparison has one)."""
    images = HistoricalImages(version, unavailable, image_text)
    def render_part(source):
        return render_fragment_text(source, convert=convert, images=images.pipeline, image_builder=images,
                                    citations=CitationRendering(strict=False), videos=VideoRendering(tuple(REGISTRY), skip_invalid=True),
                                    tweets=TweetRendering())   # an embedded post is its address here: its snapshot is private front matter
    body = version.body_markus
    if blocks.uses_blocks(body):
        body = blocks.render(body, "historical story", render_part, lambda _attributes: "", implicit_band=True)
    else:
        body = render_part(body)
    root = html.fragment_fromstring(body, create_parent="div")
    # Keep historic text and formatting. Live widgets, external loads and document-wide ids do not belong inside a comparison.
    formatting = set("a abbr article aside b blockquote br caption cite code dd del details div dl dt em figcaption figure h1 h2 h3 h4 h5 h6 hr i img ins kbd li mark ol p picture pre q s samp section small source span strong sub summary sup table tbody td th thead tr u ul var".split())
    mathematics = set("math mrow mi mn mo mtext mfrac msub msup msubsup mroot msqrt mover munder munderover mtable mtr mtd mspace mfenced semantics annotation".split())
    allowed_media = {asset.url for asset in version.media.values() if asset.renderable()}
    for node in list(root.iterdescendants()):
        if node.tag not in formatting and node.tag not in mathematics:
            root_node = node.getparent()
            if root_node is not None:
                root_node.remove(node)
            continue
        permitted = {"a": {"href"}, "img": {"src", "alt", "loading"}, "source": {"media", "srcset"},
                     "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan", "scope"}}.get(node.tag, set())
        if node.tag in {"td", "th"} and node.get("style") in {"text-align:left", "text-align:center", "text-align:right"}:
            permitted = permitted | {"style"}
        for name, value in list(node.attrib.items()):
            if (name not in permitted or (name in {"src", "srcset"} and value not in allowed_media)
                    or (name == "href" and not safe_link(value))):
                del node.attrib[name]
    for node in root.xpath(".//article"):
        node.drop_tag()
    result = [f"<h3>{esc(version.title)}</h3>"] if version.title else []
    if version.deck:
        result.append(f"<p>{esc(version.deck)}</p>")
    if version.cover_src:
        from ...markus_renderer.content_markup import visible_credit
        from ...story_illustration import _directive_for, normalize_path

        cover_directive = _directive_for(version.body_markus, normalize_path(version.cover_src)) if not version.cover_credit else None
        credit = version.cover_credit or visible_credit((cover_directive or {}).get("credit")) or ""
        approval = approval_label.format(name=version.cover_approval) if version.cover_approval else ""
        result.append(images.render(ImageRequest(src=version.cover_src, src_dark=version.cover_dark_src or None, credit=credit),
                                    depth=0, approval=approval))
    elif no_cover:
        result.append(f'<p class="spime-no-image">{esc(no_cover)}</p>')
    result.extend(etree.tostring(node, encoding="unicode", method="html", with_tail=False) for node in root)
    return result


@dataclass
class SpimePresentation:
    load: Callable[[], PublicStorySpime | None]
    convert: Callable[[str], str]
    strings: Mapping[str, str]
    language: str
    date_format: str
    date_locale: str
    directory: str = ""
    time_zone: str = ""
    files: dict[str, bytes] = field(default_factory=dict, init=False)

    @cached_property
    def history(self) -> PublicStorySpime | None:
        return self.load()

    def label(self, key: str) -> str:
        value = self.strings.get(f"spime.{key}")
        if value:
            return value
        language = self.language.split("-")[0]
        if key in {"headlineImageUpdated", "imageUpdated", "headlineImageUploader", "imageUploader", "noHeadlineImage"}:
            return IMAGE_LABELS.get(language, DEFAULTS)[key]
        if language and language != "en":
            raise ValueError(f"Missing spime.{key} in the {self.language} site's interface strings")
        return DEFAULTS[key]

    def date(self, value: str, date_format: str = "") -> str:
        return shown_date(displayed_day(value, self.time_zone), date_format or self.date_format, self.date_locale or self.language)

    def updated(self, date_format: str = "") -> str:
        if not self.history or not self.history.updated_at:
            return ""
        at = self.history.updated_at
        if not shows_updated(self.history.published_at, at, self.time_zone):
            return ""
        time = f'<time class="spime-updated-date" datetime="{esc(at)}">{esc(self.date(at, date_format))}</time>'
        return f'<span class="spime-updated">{esc(self.label("updated")).format(date=time)}</span>'

    def comparison(self, event: PublicEvent) -> str:
        def comparison_blocks(version: SpimeVersion, no_cover: str = "") -> list[str]:
            approval_label = self.label("approval") if version.cover_approval else ""
            return _snapshot_blocks(version, self.convert, self.label("unavailable"), approval_label=approval_label, no_cover=no_cover)

        if event.withheld:
            return f'<p>{esc(self.label("withheld"))}</p>'
        if event.related_link:
            sides = []
            for side, present in zip(("before", "after"), event.related_link):
                value = self.label("present" if present else "absent")
                sides.append(f'<section class="spime-{side}"><h4>{esc(self.label(side))}</h4><dl><dt>{esc(self.label("relatedLink"))}</dt><dd>{esc(value)}</dd></dl></section>')
            return f'<div class="spime-comparison">{"".join(sides)}</div>'
        if event.kind == "revision_saved" and event.before is None and event.after is not None:
            parts = "".join(comparison_blocks(event.after))
            message = esc(self.label("unavailableVersion"))
            return (f'<div class="spime-comparison"><section class="spime-before"><h4>{esc(self.label("before"))}</h4>'
                    f'<p>{message}</p></section><section class="spime-after"><h4>{esc(self.label("after"))}</h4>{parts}</section></div>')
        if not event.before or not event.after:
            if event.kind == "public_metadata_changed":
                return f'<p>{esc(self.label("comparisonUnavailable"))}</p>'
            return f'<p>{esc(self.label("unavailableVersion"))}</p>' if event.kind in {"revision_published", "correction", "revision_saved"} else ""
        # A headline picture added or removed: the side without one says so, rather than showing nothing.
        no_cover = self.label("noHeadlineImage") if bool(event.before.cover_src) != bool(event.after.cover_src) else ""
        sides = [comparison_blocks(version, no_cover) for version in (event.before, event.after)]
        for compared_field in ("byline", "section", "tags"):
            previous, following = getattr(event.before, compared_field), getattr(event.after, compared_field)
            if previous is None or following is None or previous == following:
                continue
            for blocks_of_side, value in zip(sides, (previous, following)):
                values = value if compared_field == "tags" else (value,)
                rows = "".join(f"<dd>{esc(text)}</dd>" for text in values if text)
                if not rows:
                    rows = f'<dd>{esc(self.label("absent"))}</dd>'
                blocks_of_side.append(f"<dl><dt>{esc(self.label(compared_field))}</dt>{rows}</dl>")
        groups = []
        for tag, lo, hi, lo2, hi2 in SequenceMatcher(None, *sides, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            columns = []
            for label, version, parts in (("before", event.before, sides[0][lo:hi]), ("after", event.after, sides[1][lo2:hi2])):
                heading = self.label(label)
                if version.number is not None:
                    heading += " · " + self.label("version").format(number=version.number)
                columns.append(f'<section class="spime-{label}"><h4>{esc(heading)}</h4>{"".join(parts)}</section>')
            groups.append(f'<div class="spime-comparison">{"".join(columns)}</div>')
        if not groups and event.kind == "public_metadata_changed":
            return f'<p>{esc(self.label("comparisonUnavailable"))}</p>'
        return "".join(groups)

    def entry(self, event: PublicEvent, *, detailed: bool) -> str:
        anchor = "spime-" + quote(event.identifier, safe="")
        action = esc(self.label(event.kind))
        image_update = _image_update(event)
        if image_update:
            action += " · " + esc(self.label(image_update[0]))
        if event.after and event.after.number is not None:
            version = self.label("version").format(number=event.after.number)
            action += " · " + esc(version)
        date = self.date(event.at)
        if event.kind == "revision_saved":
            from datetime import datetime, timezone

            clock = datetime.fromisoformat(event.at).astimezone(timezone.utc)
            date += " · " + clock.strftime("%H:%M UTC")
        at = f'<time datetime="{esc(event.at)}">{esc(date)}</time>'
        summary = f'{action} <span class="spime-when">{at}</span>'
        if event.kind == "first_publication" and event.actor.category == "unrecorded":
            return f'<li id="{esc(anchor)}"><strong>{action}</strong> <span class="spime-when">{at}</span></li>'

        def attribution(actor):
            return " · ".join(value for value in (self.label(actor.category), actor.display_name, actor.vendor,
                              actor.product, actor.model, actor.version, self.label("modelUnavailable") if actor.version_unavailable else "") if value)
        actor = attribution(event.actor)
        if event.version_actor:
            actor = self.label("publisher").format(actor=actor)
        elif image_update and event.kind == "revision_saved" and event.actor.category != "unrecorded":
            actor = self.label("editor").format(actor=actor)
        notes = [f'<p class="spime-attribution">{esc(actor)}</p>']
        if event.version_actor:
            editor = self.label("editor").format(actor=attribution(event.version_actor))
            notes.append(f'<p class="spime-attribution">{esc(editor)}</p>')
        if image_update:
            headline_sources = {event.after.cover_src, event.after.cover_dark_src}
            uploaders = dict.fromkeys((src in headline_sources, event.after.media[src].uploader) for src in image_update[1])
            for headline, uploader in uploaders:
                if uploader:
                    label = "headlineImageUploader" if headline else "imageUploader"
                    credit = self.label(label).format(actor=attribution(uploader))
                    notes.append(f'<p class="spime-attribution">{esc(credit)}</p>')
        if event.affected_versions:
            versions = ", ".join(self.label("version").format(number=n) for n in event.affected_versions)
            notes.append(f'<p>{esc(self.label("versionAffected").format(versions=versions))}</p>')
        if event.reason:
            notes.append(f'<p>{esc(event.reason)}</p>')
        if event.approval:
            notes.append(f'<p>{esc(self.label("approval").format(name=event.approval))}</p>')
        if event.evidence:
            links = "".join(f'<li><a href="{esc(url)}">{esc(label)}</a></li>' for label, url in event.evidence)
            notes.append(f'<p>{esc(self.label("evidence"))}</p><ul>{links}</ul>')
        comparison = self.comparison(event) if detailed else ""
        if event.withheld:
            notes.append(comparison)
            comparison = ""
        attrs = ""
        if comparison:
            name = sha256(f"{event.kind}\0{event.identifier}".encode()).hexdigest()
            attrs = f' data-spime-url="{esc(self.response(name, comparison))}"'
            notes.append('<div data-spime-content></div>')
        return f'<li><details id="{esc(anchor)}"{attrs}><summary>{summary}</summary>{"".join(notes)}</details></li>'

    def response(self, name: str, markup: str) -> str:
        if not self.directory:
            raise ValueError("A projected story history needs an output directory")
        key = f"{self.directory}{name}.json"
        self.files[key] = json.dumps({"html": markup}, ensure_ascii=False).encode()
        return encoded_path("/" + key)

    def render(self, mode: str = "detailed", *, expanded: bool | None = None) -> str:
        if mode not in {"summary", "detailed"}:
            raise ValueError("A spime mode must be summary or detailed.")
        if not self.history:
            return ""
        coverage = ""
        if self.history.coverage_from:
            note = self.label("coverage").format(date=self.date(self.history.coverage_from))
            if self.history.current_public_version is not None:
                current = self.label("currentVersion").format(number=self.history.current_public_version)
                note = f"{current} {note}"
            coverage = f"<p>{esc(note)}</p>"
        if self.history.development_incomplete:
            coverage += f'<p>{esc(self.label("developmentIncomplete"))}</p>'
        rows = "".join(self.entry(event, detailed=mode == "detailed") for event in self.history.events)
        url = self.response(f"timeline-{mode}", f"{coverage}<ol>{rows}</ol>")
        if expanded is None:
            expanded = mode == "detailed" and not self.history.full_history
        opened = " open" if expanded else ""
        unavailable = esc(self.label("comparisonUnavailable"))
        return (f'<details class="spime" data-spime-url="{esc(url)}" data-spime-error="{unavailable}" data-nosnippet{opened}>'
                f'<summary>{esc(self.label("heading"))}</summary><div data-spime-content></div></details>')
