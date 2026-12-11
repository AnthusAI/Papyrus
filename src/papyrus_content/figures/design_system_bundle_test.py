"""--with-design-system (PPY-f28b43): the site's design system handed to the agent with its figure guidance. An in-memory site; no network, no AWS."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from papyrus_content.command_runner import Principal, StaffReads
from papyrus_content.figures import records
from papyrus_content.figures.design_system import DirectorySource
from papyrus_content.figures.design_system_bundle import FLAG, KEY, NONE_TEXT, POINTER_KEY, bundle_lines, design_system_bundle
from papyrus_content.figures.neutral import MAPPING, neutral_design_system
from papyrus_content.figures.records import DesignSystemRecords
from papyrus_content.guidelines.fakes import FakeBackend, FakeFiles

AGENT = Principal("staff", "someone", is_agent=True)
FONT = b"\x00\x01\x00\x00 not a real font " * 40
EXAMPLE = {"slug": "one", "kind": "diagram", "alt": "One tile", "caption": "A tile.", "layout": "inline"}
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="680" height="160"><!--primitives--><rect width="680" height="160" fill="{ground}"/></svg>\n'


def native_folder(folder: Path) -> Path:
    mapping = json.loads(json.dumps(MAPPING))
    mapping.pop("publication")
    mapping["fonts"] = {"display": {"family": "Test Display", "file": "fonts/Display.ttf", "weight": "700"},
                        "text": {"family": "Test Text", "file": "fonts/Text.ttf", "weight": "400 800"}}
    (folder / "fonts").mkdir(parents=True)
    (folder / "figures.json").write_text(json.dumps(mapping))
    (folder / "tokens.json").write_text(json.dumps(neutral_design_system().tokens))
    (folder / "design-system.json").write_text(json.dumps({"title": "Test Figures"}))
    (folder / "README.md").write_text("Neutral first; colour only where the idea is.\n")
    (folder / "components" / "Node").mkdir(parents=True)
    (folder / "components" / "Node" / "README.md").write_text("# Node\nA box for a thing.\n")
    (folder / "components" / "Node" / "preview.html").write_text("<div>" + "x" * 5000 + "</div>\n")
    (folder / "fonts" / "Display.ttf").write_bytes(FONT)
    (folder / "fonts" / "Text.ttf").write_bytes(FONT + b"2")
    (folder / "examples" / "one").mkdir(parents=True)
    (folder / "examples" / "one" / "figure.svg").write_text(SVG)
    (folder / "examples" / "one" / "figure.json").write_text(json.dumps(EXAMPLE))
    return folder


@pytest.fixture
def site(monkeypatch, tmp_path):
    backend = FakeBackend()
    store = DesignSystemRecords(backend, FakeFiles(backend))
    monkeypatch.setattr(records, "open_records", lambda *_: store)
    return backend, store, tmp_path


def publish(store, tmp_path) -> None:
    store.push(DirectorySource(native_folder(tmp_path / "ds")), actor="Ada", reason="First")


def test_a_site_with_no_design_system_says_so_and_never_invents_a_brand(site):
    backend, _, _ = site
    bundle = design_system_bundle(backend)
    assert bundle == {"stored": False, "text": NONE_TEXT}
    assert "Never invent a brand" in NONE_TEXT and "--neutral-default" in NONE_TEXT


def test_the_bundle_carries_roles_in_both_themes_type_fonts_guide_and_examples(site):
    backend, store, tmp_path = site
    publish(store, tmp_path)
    backend.reads.clear()
    bundle = design_system_bundle(backend)
    assert bundle["stored"] is True and bundle["version"] == 1 and bundle["publication"] == "Test Figures" and bundle["layout"] == "native"
    assert bundle["roles"]["light"]["ink"] == "#111111" and bundle["roles"]["dark"]["ink"] == "#f1f1f1"
    assert set(bundle["roles"]["light"]) == set(bundle["roles"]["dark"]) == set(MAPPING["figure_roles"])
    assert bundle["typeRoles"]["head"] == {"style": "figure-head", "family": "Test Text", "fontSize": "36px", "fontWeight": 700, "uppercase": True, "class": "t-head"}
    assert {"key": "display", "family": "Test Display", "weight": "700", "file": "fonts/Display.ttf", "byteSize": len(FONT)} in bundle["fonts"]
    assert bundle["guide"] == {"README.md": "Neutral first; colour only where the idea is.\n", "components/Node/README.md": "# Node\nA box for a thing.\n"}
    assert bundle["examples"] == [{"name": "examples/one", "svg": "examples/one/figure.svg", "metadata": EXAMPLE}]
    assert "components/Node/preview.html" in bundle["otherFiles"]


def test_the_bundle_never_inlines_fonts_previews_or_example_svg(site):
    backend, store, tmp_path = site
    publish(store, tmp_path)
    backend.reads.clear()
    dumped = json.dumps(design_system_bundle(backend))
    assert "not a real font" not in dumped and "x" * 100 not in dumped and "<rect" not in dumped
    # the font bytes are never fetched: the only attachment read is the stored document itself
    assert all(index in ("itemBySlug", "modelAttachmentsByOwnerRoleAndSortKey") for index, _ in backend.reads)


def test_the_text_lines_list_both_themes_and_the_guide(site):
    backend, store, tmp_path = site
    publish(store, tmp_path)
    lines = bundle_lines(design_system_bundle(backend))
    text = "\n".join(lines)
    assert "roles (light): page #f7f7f7" in text and "roles (dark): page #0d0f12" in text
    assert "===== README.md =====" in text and "===== components/Node/README.md =====" in text
    assert 'example examples/one: {"slug": "one"' in text


@pytest.mark.parametrize("call", [
    lambda staff: staff.figure_show_rules(AGENT, withDesignSystem=True),
    lambda staff: staff.figure_show_rules(AGENT, packaged=True, withDesignSystem=True),
    lambda staff: staff.figure_show_primitives(AGENT, withDesignSystem=True),
    lambda staff: staff.skills_show(AGENT, name="figures", withDesignSystem=True),
])
def test_every_figure_guidance_command_takes_the_option(site, call):
    backend, store, tmp_path = site
    publish(store, tmp_path)
    answer = call(StaffReads(backend))
    assert answer[KEY]["stored"] is True and answer[KEY]["version"] == 1


def test_the_figure_rules_point_at_the_design_system_without_the_option(site):
    backend, store, tmp_path = site
    staff = StaffReads(backend)
    assert "stores no design system" in staff.figure_show_rules(AGENT)[POINTER_KEY]
    publish(store, tmp_path)
    answer = staff.figure_show_rules(AGENT)
    assert KEY not in answer and "version 1" in answer[POINTER_KEY] and FLAG in answer[POINTER_KEY]
    assert POINTER_KEY not in staff.figure_show_rules(AGENT, packaged=True)
    assert POINTER_KEY not in staff.figure_show_primitives(AGENT) and KEY not in staff.skills_show(AGENT, name="figures")


def test_the_editorial_context_adds_the_design_system_on_the_option(site, monkeypatch):
    backend, store, tmp_path = site
    publish(store, tmp_path)
    monkeypatch.setattr("papyrus_content.editorial_context.resolve_editorial_context", lambda client, **kwargs: {"text": "the pack", "contextHash": "h"})
    backend.endpoint = "https://example.invalid/graphql"
    staff = StaffReads(backend)
    assert KEY not in staff.guideline_editorial_context(AGENT)
    assert staff.guideline_editorial_context(AGENT, withDesignSystem=True)[KEY]["roles"]["dark"]["ground"] == "#1d2127"


def test_the_option_runs_through_the_grammar_on_the_command_line(site):
    from papyrus_content import grammar_cli

    backend, store, tmp_path = site
    publish(store, tmp_path)
    out, err = io.StringIO(), io.StringIO()
    status = grammar_cli.run(["figures", "rules", "show", "--with-design-system"], client=backend, out=out, err=err)
    assert status == 0, err.getvalue()
    assert "===== design system =====" in out.getvalue() and "Test Figures, version 1" in out.getvalue()


def test_a_figure_check_points_at_the_design_system_and_carries_it_on_the_option(site):
    from papyrus_content.figures.figures_test import METADATA, SOURCE

    backend, store, tmp_path = site
    publish(store, tmp_path)
    staff = StaffReads(backend)
    plain = staff.figure_check(AGENT, body=SOURCE, metadata=METADATA)
    assert plain["designSystem"] == "Test Figures" and KEY not in plain and "version 1" in plain[POINTER_KEY]
    full = staff.figure_check(AGENT, body=SOURCE, metadata=METADATA, withDesignSystem=True)
    assert full[KEY]["roles"]["light"]["ground"] == "#e9ecef" and full["ok"] == plain["ok"]
