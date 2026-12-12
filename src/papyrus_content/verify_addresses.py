"""``papyrus system pages verify-addresses --site-url URL``: check, read only, that every Story of a site addressed by id is served at its id address (PPY-26ca25).

The Story addresses come from the site's own sitemap (``/<base>/<id>/<slug>/``, PPY-461dbb). For each one three addresses are fetched: the address the sitemap
names, the bare id address ``/<base>/<id>/`` and the id with a slug no Story has. Each must answer 200 itself (never a redirect: a 3xx is a failure), carry the
same ``papyrus-source-version`` marker, and name the sitemap's address in its canonical link. That is the whole promise of the id route: one page, many
addresses, one canonical. Nothing about old slug-only addresses is checked: Papyrus keeps no redirect, so they answer not found by design.

Which version a page should show is ``papyrus system pages inspect``'s job; this reads no record and needs no sign-in, so it runs the same against a local
preview (``--site-url http://localhost:5492``) as against production.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from .announcements.public_paths import sitemap_paths
from .options import parse_options
from .page_refresh.marker import source_version_of
from .story_public_path import has_slug_segment, id_of_path, id_path

CANONICAL = re.compile(rb"""<link\s+rel=["']canonical["']\s+href=["']([^"']+)["']""")
TIMEOUT_SECONDS = 10

Fetch = Callable[[str], tuple[int, bytes]]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):   # a redirect is evidence to report, never followed
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def fetch_page(url: str) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": "papyrus-verify-addresses/1"})
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as response:   # noqa: S310 - the site's own address
            return response.status, response.read(4_000_000)
    except urllib.error.HTTPError as error:
        return error.code, b""


def fetch_text(url: str) -> str:
    status, body = fetch_page(url)
    if status != 200:
        raise ValueError(f"{url} answered {status}")
    return body.decode("utf-8", "replace")


def other_slug_path(path: str) -> str:
    """The id address with a slug no Story has, to prove the slug is never read."""
    return f"{id_path(path)}not-the-slug-{id_of_path(path)}/"


def check_story(origin: str, path: str, fetch: Fetch) -> dict[str, Any]:
    root = origin.rstrip("/")
    canonical = root + path
    seen: dict[str, Any] = {}
    for address in (path, id_path(path), other_slug_path(path)):
        try:
            status, body = fetch(root + address)
        except Exception as error:  # noqa: BLE001 - an unreachable address is evidence, not a crash
            seen[address] = {"status": None, "error": f"{type(error).__name__}: {error}"}
            continue
        found = CANONICAL.search(body or b"")
        seen[address] = {"status": status, "sourceVersion": source_version_of(body), "canonical": found.group(1).decode("utf-8", "replace") if found else None}
    versions = {entry.get("sourceVersion") for entry in seen.values()}
    problems = [f"{address} answered {entry.get('status') or entry.get('error')}" for address, entry in seen.items() if entry.get("status") != 200]
    if not problems and (None in versions or len(versions) != 1):
        problems.append("the addresses do not all carry one papyrus-source-version marker: " + ", ".join(f"{a} {e.get('sourceVersion')}" for a, e in seen.items()))
    problems += [f"{address} names {entry.get('canonical')} as canonical, not {canonical}" for address, entry in seen.items() if entry.get("status") == 200 and entry.get("canonical") != canonical]
    return {"path": path, "publicId": id_of_path(path), "ok": not problems, "problems": problems, "addresses": seen}


def verify_addresses(origin: str, *, fetch: Fetch = fetch_page, read_text: Callable[[str], str] = fetch_text) -> dict[str, Any]:
    paths = [path for path in sitemap_paths(origin, read_text) if has_slug_segment(path)]
    stories = [check_story(origin, path, fetch) for path in paths]
    failed = [story for story in stories if not story["ok"]]
    return {"ok": bool(stories) and not failed, "siteUrl": origin.rstrip("/"), "checked": len(stories), "failed": len(failed), "stories": stories,
            **({} if stories else {"reason": "the sitemap lists no Story at an id address (/<base>/<id>/<slug>/): the site does not address its Stories by id"})}


def verify_addresses_command(flags: list[str]) -> None:
    options = parse_options(flags, values={"site-url": "the site's address, such as https://example.com"})
    origin = str(options.get("site-url") or "").strip()
    if not origin.startswith(("https://", "http://")):
        raise ValueError("--site-url is required: the site's address, such as https://example.com or http://localhost:5492.")
    report = verify_addresses(origin)
    if options.get("json"):
        print(json.dumps(report, indent=2))
    else:
        for story in report["stories"]:
            print(f"verify-addresses\t{'ok' if story['ok'] else 'FAILED'}\t{story['path']}" + "".join(f"\n  {problem}" for problem in story["problems"]))
        print(f"verify-addresses\t{report['checked']} Stories checked\t{report['failed']} failed" + (f"\t{report['reason']}" if report.get("reason") else ""))
    if not report["ok"]:
        raise SystemExit(1)
