"""The ``?drafts`` option of the index pages (Ryan, 2026-12-14; PPY-afcd94).

Index pages stay static. An id site with draft previews on writes (unless it sets ``urls.draftIndex`` to false, Ryan, 2026-12-14: on by default, a site can opt out) one small file, ``papyrus-drafts.json``, naming each
draft preview: its title, dek, kind, section and address. Its index pages carry a small script that reads the file only when the address has ``?drafts``, and
then lists the drafts above the page, each with a DRAFT pill, and tells search engines not to index that view. Without the option nothing is fetched and the
page is the page every reader sees; a site that does not set it writes no file and carries no script.
"""
from __future__ import annotations

import json

MANIFEST_KEY = "papyrus-drafts.json"
#: The kinds of page that list Stories: the others (a Story, a form, a newsletter) never carry the script.
INDEX_KINDS = ("home", "listing", "tags", "tag", "archive", "showcase")

STYLE = (
    ".papyrus-drafts{box-sizing:border-box;width:calc(100% - 2rem);max-width:56rem;margin:1rem auto 2rem;padding:1rem 1.25rem;border:1px dashed currentColor;border-radius:.5rem}"
    ".papyrus-drafts h2{margin:0 0 .25rem;font-size:1.1rem}.papyrus-drafts-note{margin:0 0 .75rem;font-size:.85rem;opacity:.75}"
    ".papyrus-drafts ul{margin:0;padding:0;list-style:none}.papyrus-drafts li{margin:.6rem 0}.papyrus-drafts p{margin:.1rem 0 0;opacity:.8}"
    ".papyrus-draft-pill{display:inline-block;margin-right:.5em;padding:.05em .5em;border:1px solid currentColor;border-radius:999px;"
    "font-size:.7em;font-weight:700;letter-spacing:.1em;vertical-align:.15em}"
)
SCRIPT = """(function () {
  "use strict";
  var me = document.currentScript;
  if (!me || !/[?&]drafts(=|&|$)/.test(window.location.search)) return;
  var robots = document.createElement("meta");
  robots.name = "robots";
  robots.content = "noindex, nofollow";
  document.head.appendChild(robots);
  fetch(me.getAttribute("data-manifest"), { credentials: "omit" })
    .then(function (answer) { return answer.ok ? answer.json() : { drafts: [] }; })
    .then(function (manifest) {
      var drafts = manifest.drafts || [];
      var box = document.createElement("section");
      box.className = "papyrus-drafts";
      var head = document.createElement("h2");
      head.textContent = "Drafts";
      var note = document.createElement("p");
      note.className = "papyrus-drafts-note";
      note.textContent = drafts.length ? "Not published. Shown because the address has ?drafts." : "There are no drafts to show.";
      box.appendChild(head);
      box.appendChild(note);
      var list = document.createElement("ul");
      drafts.forEach(function (draft) {
        var item = document.createElement("li");
        var pill = document.createElement("span");
        pill.className = "papyrus-draft-pill";
        pill.textContent = "DRAFT";
        var link = document.createElement("a");
        link.href = draft.href;
        link.textContent = draft.title;
        item.appendChild(pill);
        item.appendChild(link);
        if (draft.dek) {
          var dek = document.createElement("p");
          dek.textContent = draft.dek;
          item.appendChild(dek);
        }
        list.appendChild(item);
      });
      box.appendChild(list);
      var main = document.querySelector("main") || document.body;
      main.insertBefore(box, main.firstChild);
    })
    .catch(function () {});
})();"""


def snippet(manifest_path: str) -> str:
    """The style and script an index page carries, naming where the drafts file is."""
    return f'<style data-papyrus="drafts">{STYLE}</style><script data-papyrus="drafts" data-manifest="{manifest_path}">{SCRIPT}</script>'


def card(item, href: str) -> dict:
    """What the drafts file says of one draft: ``item`` is its ``ProjectedItem``, ``href`` its public address."""
    summary = item.summary
    front = summary.front_matter or {}
    dek = next((str(front[name]).strip() for name in ("dek", "blurb", "description") if front.get(name)), "")
    return {"title": summary.title or summary.page_title or summary.slug, "dek": dek, "href": href, "type": summary.type, "section": summary.section or "",
            "version": summary.version_number}


def manifest(cards: list[dict]) -> bytes:
    """The drafts file: the cards sorted by title and address, so an unchanged set is the same bytes and writes nothing."""
    ordered = sorted(cards, key=lambda entry: (entry["title"].lower(), entry["href"]))
    return json.dumps({"drafts": ordered}, sort_keys=True, separators=(",", ":")).encode("utf-8")
