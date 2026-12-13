import pytest

from papyrus_content import agent_runbook
from papyrus_content.agent_definitions.definition import CORE_DIRECTORY, load_sets, resolve

DEFINITIONS = resolve(load_sets(CORE_DIRECTORY, CORE_DIRECTORY))


def definition(agent):
    return next(item for item in DEFINITIONS if item["id"] == agent)


def sections(book):
    return {section["key"]: section["lines"] for section in book["sections"]}


def test_every_core_agent_has_a_runbook_with_the_eight_sections_at_every_rung():
    for item in DEFINITIONS:
        for rung in ("off", "observe", "propose", "draft", "prepare", "publish_soft"):
            book = agent_runbook.runbook(item, {"site": {}, "agents": {item["responsibility"]: {"rung": rung}}})
            assert [section["key"] for section in book["sections"]] == ["wakes", "rung", "writes", "pause", "undo", "unknown", "asks", "records"]
            assert all(section["lines"] for section in book["sections"])
            assert book["rung"] == rung and book["running"] is (rung != "off")


def test_a_site_pause_stops_every_agent_and_names_who_said_why():
    policy = {"site": {"paused": True, "pausedReason": "Audit"}, "agents": {"rate": {"rung": "propose"}}}
    book = agent_runbook.runbook(definition("rate"), policy)
    assert book["paused"] and not book["running"] and "the site is paused: Audit" in sections(book)["rung"][0]


def test_scoped_overrides_are_counted_not_guessed():
    policy = {"site": {}, "agents": {"announce": {"rung": "draft", "overrides": [{"channel": "x", "rung": "prepare"}]}}}
    assert any("1 scoped override" in line for line in sections(agent_runbook.runbook(definition("announce"), policy))["rung"])


def test_an_operation_the_table_no_longer_has_is_said_not_skipped():
    gone = {**definition("rate"), "operations": {"ratings_teleport": "propose"}}
    book = agent_runbook.runbook(gone, {"site": {}, "agents": {"rate": {"rung": "propose"}}})
    assert any(line.startswith(agent_runbook.NOT_THERE) and "ratings_teleport" in line for line in sections(book)["rung"])


def test_the_dispatched_agent_is_woken_by_its_dispatcher():
    assert "translation dispatcher" in " ".join(sections(agent_runbook.runbook(definition("translate"), {"site": {}, "agents": {}}))["wakes"])


def test_the_page_block_is_replaced_and_checked():
    page = f"before\n{agent_runbook.START}\nold\n{agent_runbook.END}\nafter\n"
    made = agent_runbook.replace_block(page, agent_runbook.inventory(DEFINITIONS))
    assert made.startswith("before\n") and made.endswith("\nafter\n") and agent_runbook.stale_in(made, DEFINITIONS) is None
    assert "differs" in agent_runbook.stale_in(page, DEFINITIONS)
    with pytest.raises(ValueError, match="once each"):
        agent_runbook.replace_block(page + page, "x")
    assert "must hold" in agent_runbook.stale_in("no markers", DEFINITIONS)


def test_the_inventory_in_the_page_is_the_inventory_of_the_core_definitions():
    from pathlib import Path

    page = (Path(__file__).resolve().parents[2] / "docs" / "automated-processes.md").read_text(encoding="utf-8")
    assert agent_runbook.stale_in(page, DEFINITIONS) is None
