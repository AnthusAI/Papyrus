#!/usr/bin/env python3
"""Read a live site after a deploy and fail when what readers get is wrong. It only reads: every request is a GET of a public address, with no credentials.

    python infra/pipeline/check_live_site.py --origin https://news.example --page / --story-page /articles/a-story-1a2b3c4d/ \\
        --required-header strict-transport-security --required-header x-content-type-options

Each ``--page`` must answer 200 with HTML. Each ``--story-page`` must also end with the marker that says which version of the Story the page was rendered from
(page_refresh/marker.py), which proves the page came from the publication and not from an error page that happens to answer 200. Each ``--required-header``
must be present on every page checked. The addresses and headers are the calling site's own settings; none is assumed.
"""
from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass

SOURCE_VERSION_MARKER = re.compile(rb"<!-- papyrus-source-version: (\d+) -->\s*\Z")
SECONDS_TO_WAIT_FOR_A_PAGE = 20


@dataclass(frozen=True)
class PageRead:
    address: str
    status: int
    content_type: str
    header_names: frozenset[str]
    body: bytes


def read_page(address: str) -> PageRead:
    request = urllib.request.Request(address, method="GET", headers={"User-Agent": "papyrus-live-site-check"})
    try:
        with urllib.request.urlopen(request, timeout=SECONDS_TO_WAIT_FOR_A_PAGE) as answer:
            return PageRead(address, answer.status, answer.headers.get("content-type", ""), frozenset(name.lower() for name in answer.headers.keys()), answer.read())
    except urllib.error.HTTPError as refused:
        return PageRead(address, refused.code, refused.headers.get("content-type", ""), frozenset(name.lower() for name in refused.headers.keys()), b"")


def problems_of_a_page(page: PageRead, *, is_a_story_page: bool, required_headers: list[str]) -> list[str]:
    if page.status != 200:
        return [f"{page.address} answered {page.status}, not 200"]
    problems = []
    if "text/html" not in page.content_type.lower():
        problems.append(f"{page.address} is served as {page.content_type or 'no content type'}, not HTML")
    if is_a_story_page and SOURCE_VERSION_MARKER.search(page.body[-200:]) is None:
        problems.append(f"{page.address} does not end with the marker of the Story version it was rendered from")
    problems.extend(f"{page.address} has no {header} header" for header in required_headers if header.lower() not in page.header_names)
    return problems


def problems_of_a_site(origin: str, pages: list[str], story_pages: list[str], required_headers: list[str], read=read_page) -> list[str]:
    problems: list[str] = []
    for path, is_a_story_page in [(path, False) for path in pages] + [(path, True) for path in story_pages]:
        try:
            page = read(origin.rstrip("/") + "/" + path.lstrip("/"))
        except OSError as unreachable:
            problems.append(f"{origin.rstrip('/')}/{path.lstrip('/')} could not be read: {unreachable}")
            continue
        problems.extend(problems_of_a_page(page, is_a_story_page=is_a_story_page, required_headers=required_headers))
    return problems


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read a live site after a deploy and fail when what readers get is wrong. Reads only.")
    parser.add_argument("--origin", required=True, help="the site's public origin, such as https://news.example")
    parser.add_argument("--page", action="append", default=[], help="a path that must answer 200 with HTML; repeat for more")
    parser.add_argument("--story-page", action="append", default=[], help="a published Story's path, which must also carry its source version marker; repeat for more")
    parser.add_argument("--required-header", action="append", default=[], help="a response header every checked page must carry; repeat for more")
    given = parser.parse_args(arguments)
    if not given.origin.startswith("https://"):
        parser.error("--origin must be an https address")
    pages = given.page or ([] if given.story_page else ["/"])
    problems = problems_of_a_site(given.origin, pages, given.story_page, given.required_header)
    for problem in problems:
        print(f"::error::{problem}")
    print(f"live site check of {given.origin}: {len(pages) + len(given.story_page)} page(s) read, {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
