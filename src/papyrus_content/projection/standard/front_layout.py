"""The standard front layout: how an index page is composed, factored out of Machines on Machines (Ryan, 2026-12-21).

``prominence_blocks.py`` arranges one block of Stories (a main column with a side column of briefs, or a grid of briefs). This module is the page around those
blocks, so a site gets the whole layout from its page files and its theme, with no hook code of its own:

* ``::include{kind="top" ...}`` is the head of an index page: a heading, the best Story as a large lead with its picture, a side column of the site's own
  blocks, and a panel of the latest posts under both. The lead always shows, however old its Story is: a dwell window decides what a *section* features, never
  whether the page has a lead. A part with nothing to show is not drawn: with no side the lead takes the width with its picture beside its words, and with no
  posts there is no panel.
* ``layout="front"`` on a listing include draws its Stories (or each section's group) in the front layout: a large section heading that links to the section's
  page, the newspaper front, and the ``more`` link under it. It always draws the front, so a section whose Stories are all old, or a site that has rated nothing,
  is a grid of briefs with pictures.

The rules are ``assets/papyrus-front-layout.css``, every size, colour and space a custom property a theme sets. They ride with the page that uses the layout
(once, like the prominence rules); a page that does not use it carries nothing and renders byte for byte as before.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .components import ARROW_RIGHT_ICON, esc

CSS_PATH = Path(__file__).parent / "assets" / "papyrus-front-layout.css"
LAYOUT = "front"                    # the listing include's ``layout`` value
LAYOUT_CLASS = "papyrus-layout"     # every element the rules apply to
#: How many posts the panel asks for: two rows of the widest layout. A narrower window shows fewer whole rows of them (the stylesheet).
DEFAULT_POSTS = 8
TOP_ATTRIBUTES = {
    "kind", "type", "section", "by", "tags", "notTags", "fallback", "bucket", "heading", "more", "moreLabel", "side", "depends",
    "posts", "postsCount", "postsHeading", "postsMore", "postsMoreLabel",
}
#: In the front layout a post that no tier enlarges keeps its small picture (a brief with no blurb), so a column of them is not a column of bare lines.
POST_TIER_SHAPES = {"lead": "cover", "feature": "featured", "minimum": "brief"}
_STYLE: str | None = None


@dataclass(frozen=True)
class CardLayout:
    """What the front layout asks of a standard card beside its tier: the level of its headline and whether the label of its section is over it."""

    heading_level: int = 3
    kicker: bool = False


CARD = CardLayout()   # a card under a section's heading, which already names the section


def lead_card(attributes: Mapping) -> CardLayout:
    """The lead of a top: it can be from any section, so it names its own; its headline is one level under the top's heading, or takes that level without one."""
    return CardLayout(heading_level=3 if attributes.get("heading") else 2, kicker=True)


def style_html() -> str:
    global _STYLE
    if _STYLE is None:
        _STYLE = '<style data-papyrus="front-layout">' + CSS_PATH.read_text(encoding="utf-8").strip() + "</style>"
    return _STYLE


def is_front(attributes: Mapping | None) -> bool:
    return bool(attributes) and attributes.get("layout") == LAYOUT


def side_names(attributes: Mapping) -> tuple[str, ...]:
    """The blocks of the side column, top to bottom: names the site's ``block`` hook draws."""
    return tuple(part.strip() for part in attributes.get("side", "").split(",") if part.strip())


def lead_attributes(attributes: Mapping) -> dict:
    """The lead of a top as the listing include it is: one Story, claimed so that no later ``unique`` listing repeats it."""
    kept = {name: attributes[name] for name in ("type", "section", "by", "tags", "notTags", "fallback", "bucket") if name in attributes}
    return {"kind": "listing", "count": "1", "card": "lead", "layout": "bare", "unique": "true", **kept}


def posts_attributes(attributes: Mapping) -> dict | None:
    """The posts panel of a top as the listing include it is (newest first), or None when the top asks for none."""
    if "posts" not in attributes:
        return None
    kept = {name: attributes[name] for name in ("section", "by") if name in attributes}
    return {
        "kind": "listing", "type": attributes["posts"], "count": attributes.get("postsCount", str(DEFAULT_POSTS)), "bucket": "none", "card": "cover",
        "layout": "bare", "unique": "true", **kept,
    }


def top_listings(attributes: Mapping) -> list[dict]:
    """The listings a top is made of, in page order: what its digest, its Markdown twin and its markup all read."""
    posts = posts_attributes(attributes)
    return [lead_attributes(attributes), *([posts] if posts else [])]


def _head(title: str, more: str, label: str, identifier: str = "") -> str:
    if not title:
        return ""
    named = f' id="{esc(identifier)}"' if identifier else ""
    link = f'<a class="papyrus-group-more" href="{esc(more)}">{esc(label)}</a>' if more and label else ""
    return f'<header class="papyrus-group-head"><h2 class="papyrus-group-title"{named}>{esc(title)}</h2>{link}</header>'


def top_html(attributes: Mapping, lead: str, side: str, posts: str, posts_count: int = 0) -> str:
    """The head of an index page. ``lead`` is the lead card, ``side`` the markup of the side blocks and ``posts`` the cards of the panel; an empty part is left out,
    and the shape that is left is named in ``data-shape`` (``lead-side``, ``lead`` or ``side``) for the stylesheet."""
    if not (lead or side or posts):
        return ""
    shape = "lead-side" if lead and side else "lead" if lead else "side"
    parts = [_head(attributes.get("heading", ""), attributes.get("more", ""), attributes.get("moreLabel", "")) if lead else ""]
    if lead:
        parts.append(f'<div class="papyrus-top-lead">{lead}</div>')
    if side:
        parts.append(f'<div class="papyrus-top-side">{side}</div>')
    if posts:
        title = attributes.get("postsHeading", "Latest posts")
        head = _head(title, attributes.get("postsMore", ""), attributes.get("postsMoreLabel", "All posts"), "papyrus-top-posts")
        parts.append(f'<section class="papyrus-top-posts" aria-labelledby="papyrus-top-posts">{head}<div class="papyrus-top-posts-list" data-count="{posts_count}">{posts}</div></section>')
    return f'<div class="{LAYOUT_CLASS} papyrus-top" data-shape="{shape}">{"".join(parts)}</div>'


def group_head_html(label: str, href: str) -> str:
    """A section's heading in the front layout: its name, linked to the section's page when it has one."""
    name = f'<a href="{esc(href)}">{esc(label)}</a>' if href else esc(label)
    return f'<header class="papyrus-group-head"><h2 class="papyrus-group-title">{name}</h2></header>'


def group_more_html(text: str, href: str) -> str:
    """The link under a section's Stories that leads on to the section's page."""
    return f'<p class="papyrus-group-onward"><a href="{esc(href)}">{esc(text)} {ARROW_RIGHT_ICON}</a></p>' if text and href else ""
