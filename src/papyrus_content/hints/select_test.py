"""The hints field: the selector, its limits, the surface filter and both front ends (PPY-2270fc)."""
from __future__ import annotations

import io
import json
from unittest.mock import patch

import pytest

from features_backend.fixtures.design_system_index import DesignSystemIndex
from features_backend.fixtures.tool_session import call_tool as configured_tool

from .. import command_runner, grammar_cli
from ..figures.figures_test import METADATA, SOURCE
from ..guidelines import figure_rules
from . import Entry, Facts, load_table, select, text_lines


def entry(id_, kind="recommended", when="yes", command="papyrus figures rules show", **fields):
    return Entry(id=id_, after="figures check", when=when, kind=kind, why=f"Why {id_}.", command=command, **fields)


CONDITIONS = {"yes": lambda facts: True, "no": lambda facts: None, "broken": lambda facts: 1 / 0}


def test_the_packaged_table_loads():
    ids = [row.id for row in load_table()]
    assert "figures.check.render" in ids and len(ids) == len(set(ids))


def test_at_most_three_required_first_one_per_id():
    table = (entry("a"), entry("b", kind="related"), entry("a"), entry("c"), entry("d", kind="required"), entry("e"))
    found = select(Facts("figures check"), table=table, conditions=CONDITIONS)
    assert [hint["id"] for hint in found] == ["d", "a", "c"]


def test_a_condition_that_raises_or_says_no_adds_nothing():
    table = (entry("a", when="broken"), entry("b", when="no"))
    assert select(Facts("figures check"), table=table, conditions=CONDITIONS) == []


def test_an_entry_fires_only_after_its_command_and_on_success():
    table = (entry("a"),)
    assert select(Facts("figures render"), table=table, conditions=CONDITIONS) == []
    assert select(Facts("figures check", error="not_found"), table=table, conditions=CONDITIONS) == []


def test_over_mcp_a_hint_names_the_tool_from_the_verb_access():
    table = (entry("read"), entry("write", command="papyrus stories steps complete story-1 --step fact_check --note Done"))
    found = select(Facts("figures check", surface="mcp", runnable=lambda verb: True), table=table, conditions=CONDITIONS)
    assert {hint["id"]: hint["tool"] for hint in found} == {"read": "papyrus", "write": "papyrus_write"}
    assert all("tool" not in hint for hint in select(Facts("figures check"), table=table, conditions=CONDITIONS))


def test_over_mcp_a_command_this_server_does_not_run_becomes_words_or_nothing():
    table = (entry("words", elsewhere="A person does this."), entry("silent"))
    found = select(Facts("figures check", surface="mcp", runnable=lambda verb: False), table=table, conditions=CONDITIONS)
    assert found == [{"id": "words", "kind": "recommended", "why": "A person does this.", "for": "command-line"}]


def test_values_are_quoted_into_the_command():
    table = (Entry(id="q", after="figures check", when="slug", kind="related", why="For {slug}.", command="papyrus figures render {folder}"),)
    found = select(Facts("figures check"), table=table, conditions={"slug": lambda facts: {"folder": "./two words", "slug": "two words"}})
    assert found[0]["command"] == "papyrus figures render './two words'" and found[0]["why"] == "For two words."


def test_text_lines_are_tab_separated():
    lines = text_lines([{"id": "a", "kind": "recommended", "command": "papyrus x", "needs": {"--reason": "why"}, "body": False, "why": "Because."},
                        {"id": "b", "kind": "required", "why": "A person decides.", "for": "person"}])
    assert lines == ["hint\trecommended\tpapyrus x\tBecause.\tadd --reason (why)", "hint\trequired\t(a person)\tA person decides."]


# --- the two front ends ---------------------------------------------------------------------------------------------------------------------------

def PACKAGED_RULES(client, packaged, guidelines=None):   # noqa: N802 - a fixed answer standing in for the site
    return {"text": packaged, "source": "packaged", "reference": None}


def run_cli(*args, tmp_path, client=None):
    body = tmp_path / "figure.svg"
    body.write_text(SOURCE)
    out, err = io.StringIO(), io.StringIO()
    with patch.object(figure_rules, "figure_rules", PACKAGED_RULES):
        status = grammar_cli.run(["figures", "check", "--metadata", json.dumps(METADATA), "--neutral-default", "--body-file", str(body), *args], client=client or DesignSystemIndex(), out=out, err=err)
    return status, out.getvalue()


def test_cli_json_carries_the_render_hint(tmp_path):
    status, out = run_cli("--json", tmp_path=tmp_path)
    envelope = json.loads(out)
    assert status == 0 and envelope["result"]["ok"] is True
    assert [hint["id"] for hint in envelope["hints"]] == ["figures.check.no-design-system", "figures.check.render"]   # required first: this site stores none
    assert envelope["hints"][1] == [{"id": "figures.check.render", "kind": "recommended", "command": f"papyrus figures render ./{METADATA['slug']}", "needs": {}, "body": False,
                                  "why": "The check reads only the text; rendering draws the light and dark pictures and measures them.", "learn": "papyrus guide check-a-figure"}][0]


def test_cli_text_ends_with_the_hint_line(tmp_path):
    status, out = run_cli(tmp_path=tmp_path)
    assert out.splitlines()[-1].split("\t")[:3] == ["hint", "recommended", f"papyrus figures render ./{METADATA['slug']}"]


def test_mcp_turns_render_into_words_for_a_person():
    from ..hosted_commands import hosted_commands

    staff = command_runner.StaffReads(DesignSystemIndex())
    staff.available_commands = hosted_commands({}, tenant=None, single_publication=True)
    assert "figures check" in staff.available_commands and "figures render" not in staff.available_commands
    with patch.object(figure_rules, "figure_rules", PACKAGED_RULES):
        envelope = configured_tool(command_runner.Principal("staff", "x", is_agent=True), "papyrus",
                                   {"argv": ["figures", "check", "--neutral-default", "--metadata", json.dumps(METADATA)], "body": SOURCE}, staff=staff)
    assert envelope["ok"] is True, envelope
    [render] = [hint for hint in envelope["hints"] if hint["id"] == "figures.check.render"]
    assert render["for"] == "command-line" and "command" not in render and "Chrome" in render["why"]


def test_an_answer_with_nothing_to_say_has_no_hints_key():
    staff = command_runner.StaffReads(DesignSystemIndex())
    envelope = configured_tool(command_runner.Principal("staff", "x", is_agent=True), "papyrus", {"command": "skills list"}, staff=staff)
    assert envelope["ok"] is True and "hints" not in envelope


@pytest.mark.parametrize("row", [{"id": "x", "after": "a", "when": "w", "kind": "maybe", "why": "y"}, {"id": "x", "after": "a", "when": "w", "kind": "related", "why": "y", "colour": 1}])
def test_a_malformed_row_is_refused_on_load(tmp_path, row):
    import yaml

    (tmp_path / "bad.yaml").write_text(yaml.safe_dump([row]))
    with pytest.raises(ValueError):
        load_table(tmp_path)


def test_the_packaged_table_passes_its_checks():
    from .checks import table_problems
    from . import packaged_table

    assert table_problems(packaged_table()) == []


@pytest.mark.parametrize("version, expected", [(None, ["figures.check.no-design-system", "figures.check.render"]), (3, ["figures.check.render", "figures.check.design-system"])])
def test_the_check_answers_whether_the_site_stores_a_design_system(tmp_path, version, expected):
    client = DesignSystemIndex(version)
    status, out = run_cli("--json", tmp_path=tmp_path, client=client)
    envelope = json.loads(out)
    assert status == 0 and envelope["result"]["designSystemVersion"] == version and client.reads, envelope
    assert [hint["id"] for hint in envelope["hints"]] == expected   # required first; otherwise table order


def test_skill_hints_come_from_front_matter_and_count_toward_the_limit():
    procedure = {"procedure": {"next": {"key": "illustration"}}}
    found = select(Facts("stories procedure show", result=procedure, surface="mcp", runnable=lambda verb: True))
    assert {hint["skill"] for hint in found if hint["kind"] == "skill"} == {"figures", "image-work"}
    assert all(hint["tool"] == "papyrus" and hint["command"].startswith("papyrus skills show ") for hint in found)


def test_a_figure_with_the_skills_criteria_gets_no_figures_skill_hint():
    from .skill_hints import skill_hints

    with_criteria = Facts("figures check", {"metadata": dict(METADATA)}, result={"ok": True})
    without = Facts("figures check", {"metadata": {"slug": "flow"}}, result={"ok": True})
    assert skill_hints(with_criteria) == [] and [hint["skill"] for hint in skill_hints(without)] == ["figures"]


def test_group_help_ends_with_the_skill_line():
    from ..grammar_help import render_help

    assert render_help(("figures",), lambda verb: True).rstrip().endswith("Recipe: papyrus guide check-a-figure\nSkill: papyrus skills show figures")
