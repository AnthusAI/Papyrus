import pytest

from papyrus_content.story_citation_components import ComponentSyntaxError, component_key, parse_object_literal, scan_body


def test_object_literal_reads_what_mdx_writes():
    data = parse_object_literal("""{ type: "webpage", 'title': `a "b"`, n: 3, ok: true, list: [1, 2.5, null,], nested: { "date-parts": [[2026, 8]] }, // c
        /* d */ URL: "https://x.example/a?b=1&c=2\\u0021", }""")
    assert data == {"type": "webpage", "title": 'a "b"', "n": 3, "ok": True, "list": [1, 2.5, None], "nested": {"date-parts": [[2026, 8]]}, "URL": "https://x.example/a?b=1&c=2!"}


@pytest.mark.parametrize("text", ["{ title: foo }", "{ ...rest }", "{ title }", "{ [k]: 1 }", "{ a: `x${y}` }", '{ a: "open }', "{ a: 1 b: 2 }", "{ a: f(1) }"])
def test_object_literal_refuses_what_is_not_a_literal(text):
    with pytest.raises(ComponentSyntaxError):
        parse_object_literal(text)


def test_tag_with_closing_characters_inside_a_string_is_one_component():
    body = 'A claim.<Citation data={{ title: "has /> and }} inside", URL: "https://x.example/1" }} /> Next.'
    scan = scan_body(body)
    assert [entry["URL"] for _, entry in scan.entries] == ["https://x.example/1"] and scan.uncovered == ()
    assert scan.marked_body.startswith("A claim.[@component-") and scan.marked_body.endswith("] Next.")


def test_key_is_a_hash_of_the_address_or_the_position():
    assert component_key({"URL": "https://x.example/1"}, 4) == component_key({"url": "https://x.example/1", "title": "Other"}, 9)
    assert component_key({"DOI": "10.1/x"}, 1) == component_key({"URL": "https://doi.org/10.1/x"}, 2)
    assert component_key({"title": "No address"}, 3) == "component-position-3"


def test_unreadable_component_and_footnotes_are_uncovered_and_code_is_ignored():
    body = 'One.<Citation data={{ title: oops }} />\n\nTwo[^1] and [a][b].\n\n[b]: https://b.example\n\n```\n<Citation data={{}} />\n[^2]\n```\n'
    scan = scan_body(body)
    assert [(row.kind, row.line) for row in scan.uncovered] == [("citation-component", 1), ("footnote", 3), ("reference-link", 3), ("reference-link", 5)]
    assert scan.entries == ()


def test_citations_list_is_not_a_citation():
    assert scan_body('<CitationsList citationFormat="apa" />').uncovered == ()
