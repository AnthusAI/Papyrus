import pytest

from papyrus_content.markus_renderer.citations import CitationCollector, CitationRendering, author_date_label
from papyrus_content.markus_renderer.derive import derive_body
from papyrus_content.story_citation_components import component_problems, find_components
from papyrus_content.story_citation_convert import ConversionRefused, convert, front_matter_with_citations

PI = ('<Citation data={{ type: "webpage", title: "Pi vs OMP (Oh My Pi Agent)", author: "Shrijal", "container-title": "Composio", '
      "URL: \"https://composio.dev/content/pi-vs-omp\", accessed: { 'date-parts': [[2026, 12, 12]] }, issued: { 'date-parts': [[2026, 9, 1]] } }} />")
PAPER = '<Citation data={{ type: "article-journal", title: "A Paper", author: [{ family: "Gundlach", given: "Hans" }, "Jayson Lynch"], DOI: "10.1/x", issued: { \'date-parts\': [[2025]] } }} />'


def test_components_are_found_outside_code_with_their_lines():
    body = f"One.{PI}\n\n<CitationsList citationFormat=\"apa\" />\n\n`<Citation data={{{{}}}} />`\n```\n<Citation data={{{{}}}} />\n```\n"
    found = find_components(body)
    assert [(component.kind, component.line) for component in found] == [("citation", 1), ("list", 3)]
    assert found[0].data["author"] == "Shrijal" and found[0].data["issued"] == {"date-parts": [[2026, 9, 1]]}
    assert found[1].attributes == {"citationFormat": "apa"}


def test_an_unreadable_component_is_returned_with_its_error_and_refused_by_name():
    body = 'Claim.<Citation data={{ title: oops }} />'
    assert find_components(body)[0].error
    [(line, message)] = component_problems(body)
    assert line == 1 and "<Citation> on line 1" in message and "[@key]" in message and "cannot be read" in message


def test_convert_hoists_each_citation_to_a_stable_key_and_the_list_to_a_directive():
    body = f"Intro.{PI} Then.{PAPER}\n\n<CitationsList citationFormat=\"apa\" />\n"
    result = convert(body, 'title: "T"\n')
    assert result.body == 'Intro.[@shrijal2026] Then.[@gundlach2025]\n\n::citations{format="apa"}\n'
    assert "[@shrijal2026]" in result.body and "[@gundlach2025]" in result.body and '::citations{format="apa"}' in result.body
    assert "<Citation" not in result.body and "<CitationsList" not in result.body
    assert result.front_matter.startswith('title: "T"\ncitations:\n  shrijal2026:\n')
    assert result.new_keys == ("shrijal2026", "gundlach2025") and result.lists == 1


def test_converting_twice_changes_nothing():
    first = convert(f"A.{PI}", "")
    second = convert(first.body, first.front_matter)
    assert not second.changed and second.body == first.body and second.front_matter == first.front_matter


def test_one_address_is_one_key_touching_citations_share_a_marker_and_a_clash_takes_a_letter():
    one = '<Citation data={{ title: "One", author: "Ann Smith", URL: "https://e.org/1", issued: { \'date-parts\': [[2025]] } }} />'
    two = '<Citation data={{ title: "Two", author: "Bo Smith", URL: "https://e.org/2", issued: { \'date-parts\': [[2025]] } }} />'
    result = convert(f"A.{one}{two} B.{one}", "")
    assert result.body == "A.[@smith2025; @smith2025b] B.[@smith2025]"


def test_a_source_the_front_matter_already_holds_keeps_its_key_and_other_front_matter_is_untouched():
    front = "title: T\n# a comment\ncitations:\n  pi:\n    title: Pi\n    URL: https://composio.dev/content/pi-vs-omp\ndek: after\n"
    result = convert(f"A.{PI}", front)
    assert result.body == "A.[@pi]" and result.reused_keys == ("pi",) and result.front_matter == front
    added = convert(f"A.{PAPER}", front)
    assert added.front_matter.startswith("title: T\n# a comment\ncitations:\n  pi:") and "gundlach2025:" in added.front_matter and added.front_matter.rstrip().endswith("dek: after")


def test_nothing_is_converted_while_a_component_cannot_be_read():
    with pytest.raises(ConversionRefused, match="Nothing was converted"):
        convert(f"A.{PI} B.<Citation data={{{{ title: oops }}}} />", "")


def test_an_unknown_list_format_is_refused():
    with pytest.raises(ConversionRefused, match="format 'mla'"):
        convert('<CitationsList citationFormat="mla" />', "")


def test_a_list_inside_a_paragraph_gets_its_own_block():
    assert convert("Text <CitationsList /> more", "").body == "Text\n\n::citations{format=\"apa\"}\n\nmore"


def test_front_matter_is_appended_when_there_is_none():
    assert front_matter_with_citations("", {"k": {"title": "T"}}) == "citations:\n  k:\n    title: T\n"


def test_a_converted_body_derives_and_a_body_with_a_component_does_not():
    converted = convert(f"A.{PI}\n\n<CitationsList />\n", 'title: "T"\n')
    assert derive_body(converted.front_matter, converted.body).ok
    refused = derive_body(None, f"A.{PI}")
    assert not refused.ok and refused.errors[0].code == "citation-component" and refused.errors[0].line == 1


def test_an_entry_without_a_type_still_formats():
    result = derive_body("citations:\n  a:\n    title: T\n    author: Someone\n", "A.[@a]\n\n::citations\n")
    assert result.ok


def test_author_date_labels():
    assert author_date_label({"author": [{"family": "Zechner", "given": "M"}], "issued": {"date-parts": [[2025, 11]]}}) == "(Zechner, 2025)"
    assert author_date_label({"author": ["Ann Lee", "Bo Park"], "issued": {"date-parts": [[2024]]}}) == "(Lee & Park, 2024)"
    assert author_date_label({"author": ["A One", "B Two", "C Three"], "issued": {"date-parts": [[2024]]}}) == "(One et al., 2024)"
    assert author_date_label({"container-title": "Composio", "title": "T"}) == "(Composio, n.d.)"


def test_author_date_markers_link_to_the_source_and_number_markers_are_unchanged():
    entries = {"a": {"title": "T", "author": [{"family": "Zechner"}], "issued": {"date-parts": [[2025]]}, "URL": "https://e.org/a"}, "b": {"title": "U", "DOI": "10.1/b"}}
    dated = CitationCollector(entries, CitationRendering(inline="author-date"))
    assert dated.marker_html("a") == '<span class="citation citation-author-date"><a href="https://e.org/a">(Zechner, 2025)</a></span>'
    assert 'href="https://doi.org/10.1/b"' in dated.marker_html("b")
    assert CitationCollector(entries, CitationRendering()).marker_html("a") == '<span class="citation"><a href="#citation-1">1</a></span>'
    with pytest.raises(Exception, match="inline citation style"):
        CitationRendering(inline="footnote")


def test_the_inline_style_is_a_projection_setting():
    from papyrus_content.projection.projector import settings_from_mapping

    assert settings_from_mapping({"citations": {"inline": "author-date"}}).citation_inline == "author-date"
    assert settings_from_mapping({}).citation_inline == "number"
    with pytest.raises(ValueError, match="citations.inline"):
        settings_from_mapping({"citations": {"inline": "x"}})
