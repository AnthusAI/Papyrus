"""``papyrus system pages verify-addresses --site-url URL``: check, read only, that every Story of a site addressed by id is served at its id address (PPY-26ca25).

The Story addresses come from the site's own sitemap (``/<base>/<id>/<slug>/``, PPY-461dbb). For each one three addresses are fetched: the address the sitemap
names, the bare id address ``/<base>/<id>/`` and the id with a slug no Story has. Each must answer 200 itself (never a redirect: a 3xx is a failure), carry the
same ``papyrus-source-version`` marker, and name the sitemap's address in its canonical link. That is the whole promise of the id route: one page, many
addresses, one canonical.

Old slug-only addresses: a Story published before the site switched keeps a real page at its frozen slug-only address (Ryan, 2026-12-11; recorded once by
``record-pre-switch-addresses``), so each of those must also answer 200 itself, with the id page's marker and a canonical link to the id address. The list
comes from ``--pre-switch-file`` (the JSON ``record-pre-switch-addresses --json`` printed) or, signed in, from the published rows' ``metadata.legacyPaths``
(one named read); with neither, the check prints that it was skipped and why. Any other old address answers not found, by design: Papyrus keeps no redirect.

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


def legacy_path_of_key(key: str) -> str:
    """The request path a page key is served at: ``articles/the-sound/index.html`` -> ``/articles/the-sound/``."""
    return "/" + (key[: -len("index.html")] if key.endswith("index.html") else key)


def pre_switch_from_report(report: dict) -> list[dict[str, str]]:
    """The pre-switch addresses in what ``record-pre-switch-addresses --json`` printed: ``[{"path", "publicId"}]``."""
    return [{"path": legacy_path_of_key(key), "publicId": story["publicId"]} for story in report.get("stories") or [] for key in (story.get("legacyPaths") or {}).values()]


def pre_switch_from_site(client) -> list[dict[str, str]]:
    """The pre-switch addresses the published rows carry (``metadata.legacyPaths``), read once (a named sweep)."""
    from .public_id_claims import LEGACY_PATHS_KEY
    from .request_meter import sweep
    from .story_public_id import _metadata_of, story_public_id

    with sweep("public-id-claims"):
        rows = list(client.list_published_item_summaries())
    found: dict[str, str] = {}
    for row in rows:
        paths = _metadata_of(row).get(LEGACY_PATHS_KEY)
        key = paths.get(row.get("language")) if isinstance(paths, dict) else None
        if key:
            found[legacy_path_of_key(key)] = story_public_id(row, getattr(client, "tenant_id", None))
    return [{"path": path, "publicId": public_id} for path, public_id in sorted(found.items())]


def check_pre_switch(origin: str, address: dict[str, str], stories: list[dict[str, Any]], fetch: Fetch) -> dict[str, Any]:
    """A frozen slug-only address: 200 itself (never a redirect), the id page's marker, and a canonical link to the id address the sitemap names."""
    root = origin.rstrip("/")
    path = address["path"]
    story = next((story for story in stories if story["publicId"] == address["publicId"]), None)
    if story is None:
        return {"path": path, "publicId": address["publicId"], "ok": False, "problems": [f"the sitemap lists no id address with the id {address['publicId']}"]}
    try:
        status, body = fetch(root + path)
    except Exception as error:  # noqa: BLE001 - an unreachable address is evidence, not a crash
        return {"path": path, "publicId": address["publicId"], "ok": False, "problems": [f"{path} could not be read: {type(error).__name__}: {error}"]}
    found = CANONICAL.search(body or b"")
    canonical = found.group(1).decode("utf-8", "replace") if found else None
    expected_version = story["addresses"].get(story["path"], {}).get("sourceVersion")
    problems = []
    if status != 200:
        problems.append(f"{path} answered {status}")
    else:
        if source_version_of(body) != expected_version:
            problems.append(f"{path} carries the marker {source_version_of(body)}, not the id page's {expected_version}")
        if canonical != root + story["path"]:
            problems.append(f"{path} names {canonical} as canonical, not {root + story['path']}")
    return {"path": path, "publicId": address["publicId"], "idPath": story["path"], "ok": not problems, "problems": problems}


def verify_addresses(origin: str, *, fetch: Fetch = fetch_page, read_text: Callable[[str], str] = fetch_text,
                     pre_switch: list[dict[str, str]] | None = None, pre_switch_skipped: str | None = None) -> dict[str, Any]:
    paths = [path for path in sitemap_paths(origin, read_text) if has_slug_segment(path)]
    stories = [check_story(origin, path, fetch) for path in paths]
    old = [check_pre_switch(origin, address, stories, fetch) for address in pre_switch or []]
    failed = [story for story in stories if not story["ok"]] + [address for address in old if not address["ok"]]
    return {"ok": bool(stories) and not failed, "siteUrl": origin.rstrip("/"), "checked": len(stories), "failed": len(failed), "stories": stories,
            "preSwitch": old, "preSwitchChecked": len(old), **({"preSwitchSkipped": pre_switch_skipped} if pre_switch_skipped else {}),
            **({} if stories else {"reason": "the sitemap lists no Story at an id address (/<base>/<id>/<slug>/): the site does not address its Stories by id"})}


def _pre_switch_list(options: dict) -> tuple[list[dict[str, str]] | None, str | None]:
    """The frozen addresses to check, or why the check is skipped: a file when one is given, else the signed-in site's published rows."""
    named = options.get("pre-switch-file")
    if named and named is not True:
        with open(str(named), encoding="utf-8") as handle:
            return pre_switch_from_report(json.load(handle)), None
    try:
        from .graphql_authoring import create_authoring_client

        return pre_switch_from_site(create_authoring_client()[0]), None
    except Exception as error:  # noqa: BLE001 - verifying the id addresses never needs a sign-in; say plainly why the old ones were not checked
        return None, f"no --pre-switch-file and the site's published rows could not be read ({type(error).__name__}: {str(error)[:160]})"


def verify_addresses_command(flags: list[str]) -> None:
    options = parse_options(flags, values={"site-url": "the site's address, such as https://example.com",
                                           "pre-switch-file": "the JSON record-pre-switch-addresses --json printed"})
    origin = str(options.get("site-url") or "").strip()
    if not origin.startswith(("https://", "http://")):
        raise ValueError("--site-url is required: the site's address, such as https://example.com or http://localhost:5492.")
    pre_switch, skipped = _pre_switch_list(options)
    report = verify_addresses(origin, pre_switch=pre_switch, pre_switch_skipped=skipped)
    if options.get("json"):
        print(json.dumps(report, indent=2))
    else:
        for story in report["stories"]:
            print(f"verify-addresses\t{'ok' if story['ok'] else 'FAILED'}\t{story['path']}" + "".join(f"\n  {problem}" for problem in story["problems"]))
        for address in report["preSwitch"]:
            print(f"verify-addresses\tpre-switch {'ok' if address['ok'] else 'FAILED'}\t{address['path']}" + "".join(f"\n  {problem}" for problem in address["problems"]))
        if skipped:
            print(f"verify-addresses\tpre-switch skipped\t{skipped}")
        print(f"verify-addresses\t{report['checked']} Stories checked\t{report['failed']} failed" + (f"\t{report['reason']}" if report.get("reason") else ""))
    if not report["ok"]:
        raise SystemExit(1)
