"""``stories preview show`` (PPY-42cd42): who may ask, which version is drawn, what the answer holds, and what the command line prints."""
from __future__ import annotations

import pytest

from features_backend.fixtures.story_preview_site import FOREIGN_LINEAGE, LINEAGE, StoryPreviewSite
from .command_runner import NotFound, Principal, StaffReads, ToolForbidden, run_command
from .grammar.stories import _preview_lines

STAFF = Principal("staff", "editor", is_agent=True)


class SiteClient:
    tenant_id = None

    def __init__(self, site: StoryPreviewSite) -> None:
        self.graphql = site.graphql


@pytest.fixture()
def site():
    found = StoryPreviewSite()
    yield found
    found.cleanup()


def staff(site) -> StaffReads:
    reads = StaffReads(client=SiteClient(site))
    reads.available_commands = frozenset({"stories preview show"})
    return reads


def test_the_current_draft_is_drawn_with_its_version_title_and_revision(site):
    preview = run_command(STAFF, "stories preview show", {"lineageId": LINEAGE}, staff=staff(site))["preview"]
    assert preview["versionNumber"] == 3 and preview["versionId"] == f"{LINEAGE}-v3" and preview["title"] == "Fords and Crossings"
    assert "The third version crosses the river" in preview["markup"]
    assert preview["revision"] == '["2026-12-13T10:00:00Z",null]'
    assert preview["stylesheets"] and preview["origin"] == "https://news.example"
    assert site.store.writes == []


def test_the_answer_gives_the_storys_console_address_where_the_site_says_where_its_console_is(site, monkeypatch):
    monkeypatch.delenv("PAPYRUS_CONSOLE_URL", raising=False)
    assert "consoleUrl" not in run_command(STAFF, "stories preview show", {"lineageId": LINEAGE}, staff=staff(site))["preview"], "an address is never guessed"
    monkeypatch.setenv("PAPYRUS_CONSOLE_URL", "https://cms.example/newsroom")
    address = run_command(STAFF, "stories preview show", {"lineageId": LINEAGE}, staff=staff(site))["preview"]["consoleUrl"]
    from .console_links import story_newsroom_path

    assert address == f"https://cms.example/newsroom{story_newsroom_path(site.versions[3])}"


def test_an_earlier_version_is_that_versions_text(site):
    preview = run_command(STAFF, "stories preview show", {"lineageId": LINEAGE, "version": 2}, staff=staff(site))["preview"]
    assert preview["versionNumber"] == 2 and "A second paragraph that only version two has" in preview["markup"] and "third version" not in preview["markup"]


def test_a_version_the_story_does_not_have_is_not_found(site):
    with pytest.raises(NotFound):
        run_command(STAFF, "stories preview show", {"lineageId": LINEAGE, "version": 9}, staff=staff(site))


def test_another_sites_story_is_not_found_and_nothing_is_drawn(site):
    with pytest.raises(NotFound):
        run_command(STAFF, "stories preview show", {"lineageId": FOREIGN_LINEAGE}, staff=staff(site))
    assert not [query for query, _variables in site.requests if "storyCommand(" in query]


def test_a_reader_is_refused_and_nothing_is_asked_of_the_site(site):
    reader = Principal("reader", "reader-1", site_subject="ss1_x")
    with pytest.raises(ToolForbidden):
        staff(site).story_preview_show(reader, lineageId=LINEAGE)
    assert site.requests == []


def test_a_new_saved_revision_is_the_next_preview(site):
    number = site.save_revision("Fords predate bridges.\n\nA fourth version, saved after the panel was opened.\n")
    preview = run_command(STAFF, "stories preview show", {"lineageId": LINEAGE}, staff=staff(site))["preview"]
    assert preview["versionNumber"] == number == 4 and "A fourth version" in preview["markup"]


def test_the_command_line_prints_the_title_and_version_and_with_full_the_markup(site):
    result = run_command(STAFF, "stories preview show", {"lineageId": LINEAGE}, staff=staff(site))
    brief = _preview_lines(result, {"lineageId": LINEAGE})
    assert brief[0].split("\t")[-2:] == ["version 3", "Fords and Crossings"] and "drawn in the Papyrus app" in brief[-1] and result["preview"]["markup"] not in "\n".join(brief)
    full = _preview_lines(result, {"lineageId": LINEAGE, "full": True})
    assert full[-1] == result["preview"]["markup"]
