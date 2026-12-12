"""What makes a rendered Story page a draft preview (Ryan, 2026-12-11; PPY-afcd94; docs/story-public-ids.md, "Draft previews").

The page is the one the projector draws for the Story as it would publish. Marking it:

* a large transparent DRAFT across the content, fixed over the viewport, in the page's own markup and style (no script, no icon, nothing to load), so no
  reader mistakes it for a published Story; it takes no clicks, and its words are said once for a screen reader;
* ``<meta name="robots" content="noindex, nofollow">``: never indexed;
* no ``<link rel="canonical">``: nothing names the draft as a published address (and no Markdown twin is written or linked);
* ``<meta name="papyrus-draft-preview" ...>``: how the store and a reconcile tell a draft page from a published page at the same key.
"""
from __future__ import annotations

import re

DRAFT_MARKER_NAME = "papyrus-draft-preview"
ROBOTS = '<meta name="robots" content="noindex, nofollow">'
_CANONICAL = re.compile(r'\s*<link rel="canonical"[^>]*>')
_MARKDOWN_ALTERNATE = re.compile(r'\s*<link rel="alternate" type="text/markdown"[^>]*>')
_ROBOTS = re.compile(r'<meta name="robots"[^>]*>')

OVERLAY = (
    '<div class="papyrus-draft-overlay" role="note" aria-label="Draft: this Story is not published">DRAFT</div>'
    "<style>"
    ".papyrus-draft-overlay{position:fixed;inset:0;z-index:2147483000;display:flex;align-items:center;justify-content:center;pointer-events:none;"
    "font:800 clamp(5rem,24vw,20rem)/1 system-ui,-apple-system,'Segoe UI',sans-serif;letter-spacing:.12em;color:rgba(190,20,20,.16);"
    "transform:rotate(-24deg);user-select:none;-webkit-user-select:none;white-space:nowrap}"
    "@media (prefers-color-scheme:dark){.papyrus-draft-overlay{color:rgba(255,110,110,.2)}}"
    "@media print{.papyrus-draft-overlay{position:absolute}}"
    "</style>"
)


def mark_draft(html: bytes, item_id: str) -> bytes:
    """The page ``html`` marked as a draft preview of the version ``item_id``."""
    text = html.decode("utf-8")
    text = _CANONICAL.sub("", text)
    text = _MARKDOWN_ALTERNATE.sub("", text)
    text = _ROBOTS.sub("", text)
    marker = f'{ROBOTS}<meta name="{DRAFT_MARKER_NAME}" content="{_attribute(item_id)}">'
    text = text.replace("</head>", marker + "</head>", 1) if "</head>" in text else marker + text
    text = text.replace("</body>", OVERLAY + "</body>", 1) if "</body>" in text else text + OVERLAY
    return text.encode("utf-8")


def is_draft_page(html: bytes | None) -> bool:
    return html is not None and f'<meta name="{DRAFT_MARKER_NAME}"'.encode() in html


def _attribute(value: str) -> str:
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
