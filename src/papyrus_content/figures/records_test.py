"""A site's design system as backend data: the stored document and fonts, the BackendSource, push, pull, show, the settings and the context entry.
A fake backend that fails on any table scan; no network, no AWS."""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from papyrus import cli
from papyrus_content.figures import cli as figures_cli
from papyrus_content.figures import design_system_cli, records
from papyrus_content.figures.context_entry import design_system_entry
from papyrus_content.figures.design_system import DesignSystemError, DirectorySource, load_design_system
from papyrus_content.figures.neutral import MAPPING, neutral_design_system
from papyrus_content.figures.records import BackendSource, DesignSystemRecords, collect, validate_design_system_document
from papyrus_content.guidelines import GuidelineError, kind_names, slug_for
from papyrus_content.guidelines.fakes import FakeBackend, FakeFiles
from papyrus_content.story_images import dark_figures_required

FONT = b"\x00\x01\x00\x00 not really a font " * 20
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="680" height="160"><!--primitives--><rect width="680" height="160" fill="{ground}"/></svg>\n'
EXAMPLE_JSON = json.dumps({"slug": "one", "kind": "diagram"})


def write_folder(folder: Path, *, font: bytes = FONT, mutate=None, settings: dict | None = None, examples: tuple[str, ...] = ("one",)) -> Path:
    mapping = json.loads(json.dumps(MAPPING))
    mapping["tokens_file"] = "tokens.json"
    mapping["fonts"] = {"display": {"family": "Test Display", "file": "fonts/Display.ttf", "weight": "700"},
                        "text": {"family": "Test Text", "file": "fonts/Text.ttf", "weight": "400 800"}}
    tokens = json.loads(json.dumps(neutral_design_system().tokens))
    if mutate:
        mutate(mapping, tokens)
    (folder / "fonts").mkdir(parents=True, exist_ok=True)
    (folder / "mapping.json").write_text(json.dumps(mapping, indent=2))
    (folder / "tokens.json").write_text(json.dumps(tokens, indent=2))
    (folder / "fonts" / "Display.ttf").write_bytes(font)
    (folder / "fonts" / "Text.ttf").write_bytes(font + b"2")
    for name in examples:
        (folder / "examples" / name).mkdir(parents=True, exist_ok=True)
        (folder / "examples" / name / "figure.svg").write_text(SVG)
        (folder / "examples" / name / "figure.json").write_text(EXAMPLE_JSON)
    if settings is not None:
        (folder / "settings.json").write_text(json.dumps(settings))
    return folder


def make(**kwargs):
    backend = FakeBackend(**kwargs)
    return backend, DesignSystemRecords(backend, FakeFiles(backend))


def push(store, folder, reason="First design system", **kwargs):
    return store.push(DirectorySource(folder), actor="Ada Admin", reason=reason, settings=records.read_settings_file(folder), now="2026-11-10T10:00:00Z", **kwargs)


def tree(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


# --- the kind and the document ---------------------------------------------------------------------------------------------------------------------

def test_the_design_system_is_a_registered_guideline_kind():
    assert "design-system" in kind_names()
    assert slug_for("design-system") == "editorial-doctrine-design-system"


@pytest.mark.parametrize("change,path", [
    ({"files": {"mapping.json": "{}", "../x": "y"}}, "files.../x"),
    ({"files": {"mapping.json": "{}", "/etc/passwd": "y"}}, "files./etc/passwd"),
    ({"files": {"mapping.json": 3}}, "files.mapping.json"),
    ({"files": {}}, "files.mapping.json"),
    ({"mystery": 1}, "mystery"),
    ({"settings": {"requireLight": True}}, "settings.requireLight"),
    ({"settings": {"requireDarkFigures": "yes"}}, "settings.requireDarkFigures"),
    ({"settings": {"illustrationRequiredTypes": "article"}}, "settings.illustrationRequiredTypes"),
    ({"settings": {"illustrationRequiredTypes": ["article", ""]}}, "settings.illustrationRequiredTypes"),
    ({"media": {"fonts/a.ttf": {"sha256": "nope", "byteSize": 1}}}, "media.fonts/a.ttf"),
    ({"media": {"fonts/A B.ttf": {"sha256": "0" * 64, "byteSize": 1}, "fonts/a-b.ttf": {"sha256": "0" * 64, "byteSize": 1}}}, "media.fonts/a-b.ttf"),
])
def test_document_problems_are_named_by_field(change, path):
    document = {"schemaVersion": 1, "files": {"mapping.json": "{}"}, **change}
    assert path in {p.path for p in validate_design_system_document(document)}


def test_the_illustration_setting_is_a_list_of_story_types():
    document = {"schemaVersion": 1, "files": {"mapping.json": "{}"}, "settings": {"illustrationRequiredTypes": ["article", "post"], "requireDarkFigures": True}}
    assert validate_design_system_document(document) == []


def test_a_section_has_no_design_system():
    assert [p.code for p in validate_design_system_document({"schemaVersion": 1, "files": {"mapping.json": "{}"}}, "section")] == ["publication_only"]


# --- pushing: a catalog row in the database, the content in S3 ---------------------------------------------------------------------------------------

def test_push_stores_one_catalog_row_and_the_content_in_s3(tmp_path):
    backend, store = make()
    result = push(store, write_folder(tmp_path / "ds"))
    assert result["changed"] and result["reference"]["versionNumber"] == 1
    [row] = backend.items
    assert (row["slug"], row["type"], row["status"], row["versionState"]) == ("editorial-doctrine-design-system", "doctrine", "private", "current")
    assert row["bodyMarkus"] == "" and row["body"] == [] and json.loads(row["metadata"]) == {}
    assert [a["role"] for a in backend.attachments].count("doctrine_document") == 1
    assert sorted(a["sortKey"] for a in backend.attachments if a["role"] == "doctrine_asset") == ["fonts/Display.ttf", "fonts/Text.ttf"]
    # no text of the design system is in the database rows
    assert "figure.svg" not in json.dumps(backend.items) and "Test Display" not in json.dumps(backend.items)
    assert [w[:2] for w in backend.writes] == [("create", "Item"), ("update", "Item")]   # the row first (pending), then the files, then the row is made current


def test_nothing_is_stored_for_a_design_system_that_cannot_draw(tmp_path):
    def drop_dark(_mapping, tokens):
        del tokens["color"]["tokens"][0]["value"]["dark"]

    backend, store = make()
    with pytest.raises(DesignSystemError, match="no dark value; light and dark are both mandatory"):
        push(store, write_folder(tmp_path / "ds", mutate=drop_dark))
    assert backend.items == [] and backend.attachments == []


def test_an_unchanged_push_makes_no_version_and_a_new_font_makes_one(tmp_path):
    backend, store = make()
    folder = write_folder(tmp_path / "ds")
    push(store, folder)
    assert push(store, folder)["changed"] is False and len(backend.items) == 1
    write_folder(folder, font=FONT + b"changed")
    second = push(store, folder, reason="New font")
    assert second["changed"] and second["reference"]["versionNumber"] == 2
    assert [r["versionState"] for r in backend.items] == ["superseded", "current"]
    assert store.read(1).source.read_bytes("fonts/Display.ttf") == FONT          # the older version stays readable
    assert store.read().source.read_bytes("fonts/Display.ttf") == FONT + b"changed"
    assert [h["reason"] for h in store.history()] == ["New font", "First design system"]


# --- reading: the BackendSource ------------------------------------------------------------------------------------------------------------------

def test_a_backend_source_answers_the_three_questions_like_the_folder(tmp_path):
    backend, store = make()
    folder = write_folder(tmp_path / "ds", examples=("one", "two"))
    push(store, folder)
    source = store.read().source
    directory = DirectorySource(folder)
    assert isinstance(source, BackendSource)
    assert source.read_text("mapping.json") == directory.read_text("mapping.json")
    assert source.read_bytes("fonts/Text.ttf") == directory.read_bytes("fonts/Text.ttf")
    assert source.read_text("examples/two/figure.svg") == SVG
    assert source.list_examples() == directory.list_examples() == ["examples/one", "examples/two"]


def test_a_stored_design_system_loads_and_draws_like_the_folder(tmp_path):
    backend, store = make()
    folder = write_folder(tmp_path / "ds")
    push(store, folder)
    stored, original = load_design_system(store.read().source), load_design_system(DirectorySource(folder))
    assert stored.mapping == original.mapping and stored.tokens == original.tokens and stored.fonts == original.fonts
    assert stored.examples == original.examples == ["examples/one"]
    assert stored.type_style_rules(680) == original.type_style_rules(680) and stored.role_colors("dark") == original.role_colors("dark")


def test_a_missing_file_or_a_changed_font_is_refused(tmp_path):
    backend, store = make()
    push(store, write_folder(tmp_path / "ds"))
    source = store.read().source
    with pytest.raises(DesignSystemError, match="has no file nope.json"):
        source.read_text("nope.json")
    tampered = next(path for path in backend.bodies if path.endswith("fonts-display-ttf"))
    backend.bodies[tampered] = b"someone changed this"
    with pytest.raises(DesignSystemError, match="does not match its hash"):
        store.read().source.read_bytes("fonts/Display.ttf")


def test_nothing_is_read_by_scanning_a_table(tmp_path):
    backend, store = make()
    push(store, write_folder(tmp_path / "ds"))
    backend.reads.clear()
    store.read().source.read_bytes("fonts/Display.ttf")
    store.settings(), store.history(), store.current_row()
    assert {index for index, _ in backend.reads} == {"itemBySlug", "modelAttachmentsByOwnerRoleAndSortKey"}


def test_a_site_with_no_design_system_reads_as_none():
    backend, store = make()
    assert store.read() is None and store.settings() == {} and store.current_row() is None


# --- tenants ---------------------------------------------------------------------------------------------------------------------------------------

def test_the_catalog_row_carries_the_tenant_slug_and_another_tenant_cannot_read_it(tmp_path):
    backend, store = make(tenant_id="tenant-a")
    backend.tenant_slug = "acme"
    push(store, write_folder(tmp_path / "ds"))
    assert backend.items[0]["tenantSlug"] == "acme" and backend.items[0]["tenantId"] == "tenant-a"
    backend.tenant_id = "tenant-b"
    with pytest.raises(ValueError, match="tenant does not match"):
        store.read()


# --- pull ------------------------------------------------------------------------------------------------------------------------------------------

def test_pull_writes_back_the_folder_that_was_pushed(tmp_path):
    backend, store = make()
    folder = write_folder(tmp_path / "ds")
    (folder / "settings.json").write_text(json.dumps({"requireDarkFigures": True}, indent=2) + "\n")    # pull writes settings.json in this form
    push(store, folder)
    written = store.read().write_to(tmp_path / "out")
    assert tree(tmp_path / "out") == tree(folder) and "settings.json" in written


def test_pull_refuses_to_leave_the_folder(tmp_path):
    backend, store = make()
    push(store, write_folder(tmp_path / "ds"))
    stored = store.read()
    stored.source._files["../escape.txt"] = "x"
    with pytest.raises(DesignSystemError, match="outside the folder"):
        stored.write_to(tmp_path / "out")


# --- the settings -----------------------------------------------------------------------------------------------------------------------------------

def test_the_site_setting_is_pushed_and_read(tmp_path):
    backend, store = make()
    folder = write_folder(tmp_path / "ds", settings={"requireDarkFigures": True})
    push(store, folder)
    assert store.settings() == {"requireDarkFigures": True}


def test_a_push_with_no_settings_file_keeps_the_sites_settings_and_an_explicit_false_turns_it_off(tmp_path):
    backend, store = make()
    folder = write_folder(tmp_path / "ds", settings={"requireDarkFigures": True})
    push(store, folder)
    (folder / "settings.json").unlink()
    write_folder(folder, font=FONT + b"v2")
    push(store, folder, reason="Font")
    assert store.settings() == {"requireDarkFigures": True}
    (folder / "settings.json").write_text(json.dumps({"requireDarkFigures": False}))
    push(store, folder, reason="Allow light")
    assert store.settings() == {"requireDarkFigures": False}


def test_a_settings_file_with_an_unknown_setting_is_refused(tmp_path):
    backend, store = make()
    with pytest.raises(DesignSystemError, match="not a figure setting"):
        push(store, write_folder(tmp_path / "ds", settings={"requireLight": True}))
    assert backend.items == []


def test_site_requires_dark_figures_reads_the_stored_setting(tmp_path, monkeypatch):
    backend, store = make()
    monkeypatch.setattr(records, "DesignSystemRecords", lambda client: DesignSystemRecords(client, FakeFiles(backend)))
    assert records.site_requires_dark_figures(backend) is False
    push(store, write_folder(tmp_path / "ds", settings={"requireDarkFigures": True}))
    assert records.site_requires_dark_figures(backend) is True


@pytest.mark.parametrize("flag,environment,site,expected", [
    (False, None, False, (False, "")),
    (False, None, True, (True, "this site's requireDarkFigures setting")),
    (True, None, False, (True, "--require-dark-figures")),
    (False, "1", False, (True, "PAPYRUS_REQUIRE_DARK_FIGURES")),
    (False, "0", True, (False, "PAPYRUS_REQUIRE_DARK_FIGURES")),      # the variable is an override in both directions
    (True, "0", True, (True, "--require-dark-figures")),
])
def test_the_refusal_decision(flag, environment, site, expected):
    assert dark_figures_required(flag, environment, lambda: site) == expected


def test_the_site_setting_is_not_read_when_a_flag_or_variable_decides():
    def boom():
        raise AssertionError("read the site")

    assert dark_figures_required(True, None, boom)[0] and dark_figures_required(False, "1", boom)[0] and not dark_figures_required(False, "off", boom)[0]


# --- the context pack ---------------------------------------------------------------------------------------------------------------------------------

def test_the_context_entry_is_a_pointer_from_the_catalog_row_alone(tmp_path):
    backend, store = make()
    assert design_system_entry(backend, store.store) is None
    push(store, write_folder(tmp_path / "ds"))
    backend.reads.clear()
    entry = design_system_entry(backend, store.store)
    assert "figures design show" in entry["text"] and "version 1" in entry["text"] and "Never invent a brand" in entry["text"]
    assert entry["row"]["id"] == backend.items[0]["id"]
    assert {index for index, _ in backend.reads} == {"itemBySlug"}       # one index query; nothing downloaded


# --- the commands -------------------------------------------------------------------------------------------------------------------------------------

def run_command(function, tokens, store, **environment):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), patch("papyrus_content.story_commands._version_author", return_value="Ada Admin"):
        status = function(tokens, store)
    return status, out.getvalue()


def test_push_dry_run_writes_nothing_and_push_writes_a_version(tmp_path):
    backend, store = make()
    store.client = backend
    folder = write_folder(tmp_path / "ds")
    status, text = run_command(design_system_cli.design_system_push, [str(folder), "--reason", "First", "--dry-run"], store)
    assert status == 0 and "dry run\tversion 1" in text and "fonts/Display.ttf" in text and backend.items == []
    status, text = run_command(design_system_cli.design_system_push, [str(folder), "--reason", "First"], store)
    assert "saved\tversion 1" in text and len(backend.items) == 1 and backend.items[0]["versionCreatedBy"] == "Ada Admin"
    _, text = run_command(design_system_cli.design_system_push, [str(folder), "--reason", "Again"], store)
    assert "unchanged\tversion 1" in text
    _, text = run_command(design_system_cli.design_system_push, [str(folder), "--reason", "Again", "--dry-run"], store)
    assert "unchanged at version 1" in text


def test_push_needs_a_folder_and_a_reason(tmp_path):
    backend, store = make()
    with pytest.raises(ValueError, match="needs the design system folder"):
        run_command(design_system_cli.design_system_push, ["--reason", "x"], store)
    with pytest.raises(ValueError, match="--reason is required"):
        run_command(design_system_cli.design_system_push, [str(write_folder(tmp_path / "ds"))], store)
    with pytest.raises(ValueError, match="there is no such folder"):
        run_command(design_system_cli.design_system_push, [str(tmp_path / "empty"), "--reason", "x"], store)
    (tmp_path / "bare").mkdir()
    with pytest.raises(ValueError, match="needs mapping.json, or figures.json with tokens.json"):
        run_command(design_system_cli.design_system_push, [str(tmp_path / "bare"), "--reason", "x"], store)


def run_show(store, backend, *arguments):
    """``papyrus figures design show`` through the grammar, against the in-memory site."""
    from papyrus_content import grammar_cli

    out = io.StringIO()
    with patch.object(records, "open_records", return_value=store):
        status = grammar_cli.run(["figures", "design", "show", *arguments], client=backend, out=out, err=io.StringIO())
    return status, out.getvalue()


def test_show_describes_the_stored_design_system_or_says_there_is_none(tmp_path):
    backend, store = make()
    _, text = run_show(store, backend)
    assert "This site has no design system" in text and "--neutral-default" in text
    push(store, write_folder(tmp_path / "ds", settings={"requireDarkFigures": True}))
    _, text = run_show(store, backend)
    assert "version 1" in text and "examples/one" in text and "requireDarkFigures = true" in text and "fonts/Display.ttf" in text
    _, text = run_show(store, backend, "--json")
    data = json.loads(text)["result"]["designSystem"]
    assert data["version"] == 1 and data["settings"] == {"requireDarkFigures": True} and "ground" in data["figureRoles"] and data["examples"] == ["examples/one"]


def test_pull_writes_a_new_folder_and_refuses_a_full_one(tmp_path):
    backend, store = make()
    folder = write_folder(tmp_path / "ds")
    push(store, folder)
    _, text = run_command(design_system_cli.design_system_pull, [str(tmp_path / "out")], store)
    assert "wrote\tmapping.json" in text and tree(tmp_path / "out") == tree(folder)
    with pytest.raises(ValueError, match="is not empty"):
        run_command(design_system_cli.design_system_pull, [str(tmp_path / "out")], store)
    run_command(design_system_cli.design_system_pull, [str(tmp_path / "out"), "--force"], store)
    with pytest.raises(ValueError, match="needs the design system folder"):
        run_command(design_system_cli.design_system_pull, [], store)


# --- figures render uses the stored design system ---------------------------------------------------------------------------------------------------------

def test_render_defaults_to_the_stored_design_system(tmp_path, capsys):
    backend, store = make()
    push(store, write_folder(tmp_path / "ds"))
    with patch.object(records, "open_records", return_value=store):
        design_system = figures_cli.resolve_design_system({})
    assert design_system.name == "Neutral default (unbranded)" and design_system.embeds_fonts
    assert "using the site's stored design system" in capsys.readouterr().err


def test_a_folder_overrides_the_stored_design_system(tmp_path):
    folder = write_folder(tmp_path / "ds", mutate=lambda mapping, _t: mapping.update(publication="From the folder"))
    with patch.object(records, "open_records", side_effect=AssertionError("read the site")):
        assert figures_cli.resolve_design_system({"--design-system": str(folder)}).name == "From the folder"
        assert figures_cli.resolve_design_system({"--neutral-default": True}).name == "Neutral default (unbranded)"


def test_render_with_no_stored_design_system_never_invents_one():
    backend, store = make()
    with patch.object(records, "open_records", return_value=store):
        with pytest.raises(ValueError, match="the site stores none") as raised:
            figures_cli.resolve_design_system({})
    assert "never invent a brand" in str(raised.value) and "--neutral-default" in str(raised.value)


def test_render_says_why_the_site_could_not_be_read():
    with patch.object(records, "open_records", side_effect=RuntimeError("not signed in")):
        with pytest.raises(ValueError, match="reading the site's design system failed \\(not signed in\\).*never invent a brand"):
            figures_cli.resolve_design_system({})


def test_the_group_is_routed_by_the_cli(tmp_path):
    backend, store = make()
    out = io.StringIO()
    with patch.object(records, "open_records", return_value=store), patch("papyrus_content.grammar_cli._site_for", return_value=None), \
            patch("papyrus_content.graphql_authoring.create_authoring_client", return_value=(backend, {})), contextlib.redirect_stdout(out):
        assert cli.main(["figures", "design", "show"]) == 0
    assert "This site has no design system" in out.getvalue()


# --- the native layout: a design system kept the way a Claude design system is (design-system.json, figures.json, tokens.json, a guide) -----------------------

def write_native_folder(folder: Path, *, title: str = "Native Test", mutate=None) -> Path:
    """The same design system as ``write_folder``, in the native layout, with a brand book, a further section and one component's guidelines and preview."""
    write_folder(folder, mutate=mutate)
    mapping = json.loads((folder / "mapping.json").read_text())
    mapping.pop("tokens_file")
    mapping.pop("publication")
    (folder / "mapping.json").unlink()
    (folder / "figures.json").write_text(json.dumps(mapping, indent=2))
    (folder / "design-system.json").write_text(json.dumps({"v": 3, "layout": "files", "title": title}))
    (folder / "README.md").write_text("Neutral first; colour only where the idea is.\n")
    (folder / "voice.md").write_text("# Voice\nSentence case.\n")
    (folder / "components" / "Node").mkdir(parents=True)
    (folder / "components" / "Node" / "README.md").write_text("# Node\nA box for a thing.\n")
    (folder / "components" / "Node" / "preview.html").write_text("<!-- @dsCard group=\"Primitives\" -->\n<div></div>\n")
    (folder / ".hidden").write_text("left out")
    return folder


def test_a_native_folder_loads_with_its_title_tokens_and_guide(tmp_path):
    design_system = load_design_system(DirectorySource(write_native_folder(tmp_path / "ds")))
    assert design_system.layout == "native"
    assert design_system.name == "Native Test"
    assert design_system.mapping["tokens_file"] == "tokens.json"
    assert list(design_system.guide) == ["README.md", "voice.md", "components/Node/README.md"]
    assert design_system.guide["components/Node/README.md"].startswith("# Node")


def test_a_native_figures_file_may_not_name_its_own_tokens(tmp_path):
    folder = write_native_folder(tmp_path / "ds")
    mapping = json.loads((folder / "figures.json").read_text())
    (folder / "figures.json").write_text(json.dumps({**mapping, "tokens_file": "other.json"}))
    with pytest.raises(DesignSystemError, match="takes its tokens from tokens.json"):
        load_design_system(DirectorySource(folder))


def test_a_native_push_keeps_every_text_file_and_the_fonts_and_reads_back_the_same(tmp_path):
    backend, store = make()
    folder = write_native_folder(tmp_path / "ds")
    push(store, folder)
    stored = store.read()
    assert {"design-system.json", "figures.json", "tokens.json", "README.md", "voice.md", "components/Node/README.md", "components/Node/preview.html",
            "examples/one/figure.svg", "examples/one/figure.json"} == set(stored.document["files"])
    assert set(stored.document["media"]) == {"fonts/Display.ttf", "fonts/Text.ttf"}
    assert stored.document["publication"] == "Native Test"
    again = load_design_system(stored.source)
    assert again.layout == "native" and list(again.guide) == ["README.md", "voice.md", "components/Node/README.md"]
    assert validate_design_system_document(stored.document) == []


def test_show_lists_the_guide_and_prints_it_with_guide(tmp_path):
    backend, store = make()
    push(store, write_native_folder(tmp_path / "ds"))
    info = design_system_cli.describe_stored(store.read())
    lines = design_system_cli.show_lines(info)
    assert any(line.endswith("guide\tREADME.md, voice.md, components/Node/README.md") for line in lines)
    from ..hints import Facts, select

    assert [hint["command"] for hint in select(Facts("figures design show", result={"designSystem": info})) if hint["id"] == "figures.design-show.guide"] == [
        "papyrus figures design show --guide"]   # the hint names the read that prints the guide
    full = design_system_cli.show_lines(design_system_cli.describe_stored(store.read(), guide=True))
    assert "===== components/Node/README.md =====" in full and "A box for a thing." in full


def test_a_mapping_layout_design_system_says_it_has_no_guide(tmp_path):
    backend, store = make()
    push(store, write_folder(tmp_path / "ds"))
    lines = design_system_cli.show_lines(design_system_cli.describe_stored(store.read()))
    assert any("guide\tnone (a design system in the mapping layout has no guide)" in line for line in lines)


def _set_color(name: str, light: str | None = None, dark: str | None = None):
    def mutate(_mapping, tokens):
        for token in tokens["color"]["tokens"]:
            if token["name"] == name:
                token["value"] = {"light": light or token["value"]["light"], "dark": dark or token["value"]["dark"]}
    return mutate


def test_a_ground_that_matches_the_page_is_refused_so_figures_stand_out(tmp_path):
    folder = write_folder(tmp_path / "ds", mutate=_set_color("panel", dark="#0d0f12"))
    with pytest.raises(DesignSystemError, match=r"dark: the figure's ground \(#0d0f12\) is 1\.00:1 against the page"):
        load_design_system(DirectorySource(folder))


def test_an_inverted_focal_tile_is_refused(tmp_path):
    def invert(mapping, _tokens):
        mapping["figure_roles"].update({"focal": "ink", "on-focal": "paper"})
    with pytest.raises(DesignSystemError, match=r"light: on-focal \(#f7f7f7\) is lighter than focal \(#111111\); a figure never inverts a region"):
        load_design_system(DirectorySource(write_folder(tmp_path / "ds", mutate=invert)))


def test_pure_white_or_black_is_refused(tmp_path):
    folder = write_folder(tmp_path / "ds", mutate=_set_color("card", light="#FFFFFF"))
    with pytest.raises(DesignSystemError, match=r"light: figure role inset is pure white \(#FFFFFF\)"):
        load_design_system(DirectorySource(folder))
