"""The check a deploy ends with reads the live site and names what is wrong for readers (infra/pipeline/check_live_site.py). It only reads."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

CHECK_PATH = Path(__file__).resolve().parents[2] / "infra" / "pipeline" / "check_live_site.py"
specification = importlib.util.spec_from_file_location("check_live_site", CHECK_PATH)
check_live_site = importlib.util.module_from_spec(specification)
sys.modules["check_live_site"] = check_live_site
specification.loader.exec_module(check_live_site)

STORY_BODY = b"<html><body>Words.</body></html>\n<!-- papyrus-source-version: 3 -->\n"
STRICT_HEADERS = ["Strict-Transport-Security", "X-Content-Type-Options"]


def site_serving(pages: dict):
    def read(address: str):
        status, content_type, header_names, body = pages.get(address, (404, "text/html", (), b""))
        return check_live_site.PageRead(address, status, content_type, frozenset(header_names), body)
    return read


def test_a_site_whose_pages_answer_with_their_marker_and_headers_has_no_problem():
    read = site_serving({
        "https://news.example/": (200, "text/html; charset=utf-8", ("strict-transport-security", "x-content-type-options"), b"<html></html>"),
        "https://news.example/articles/one-1a2b3c4d/": (200, "text/html", ("strict-transport-security", "x-content-type-options"), STORY_BODY)})
    assert check_live_site.problems_of_a_site("https://news.example/", ["/"], ["articles/one-1a2b3c4d/"], STRICT_HEADERS, read) == []


def test_each_thing_wrong_for_readers_is_named_with_its_address():
    read = site_serving({
        "https://news.example/": (200, "application/xml", (), b"<Error/>"),
        "https://news.example/articles/one-1a2b3c4d/": (200, "text/html", ("strict-transport-security",), b"<html>Not found</html>")})
    assert check_live_site.problems_of_a_site("https://news.example", ["/", "/missing/"], ["/articles/one-1a2b3c4d/"], STRICT_HEADERS, read) == [
        "https://news.example/ is served as application/xml, not HTML",
        "https://news.example/ has no Strict-Transport-Security header",
        "https://news.example/ has no X-Content-Type-Options header",
        "https://news.example/missing/ answered 404, not 200",
        "https://news.example/articles/one-1a2b3c4d/ does not end with the marker of the Story version it was rendered from",
        "https://news.example/articles/one-1a2b3c4d/ has no X-Content-Type-Options header"]


def test_a_site_that_cannot_be_reached_is_a_problem_not_a_crash():
    def unreachable(address: str):
        raise OSError("name not resolved")
    assert check_live_site.problems_of_a_site("https://news.example", ["/"], [], [], unreachable) == ["https://news.example/ could not be read: name not resolved"]


def test_the_check_sends_only_reads():
    source = CHECK_PATH.read_text(encoding="utf-8")
    assert 'method="GET"' in source and all(word not in source for word in ('method="POST"', 'method="PUT"', 'method="DELETE"', "Authorization"))
