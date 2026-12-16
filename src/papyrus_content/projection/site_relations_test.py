"""A Reference whose address carries identity is withheld from a Story's linked References; it never aborts the render."""
from papyrus_content.projection.site_relations import _linked_references

PRIVATE = "https://example.org/people/ss1_Ab3dEf9hJkLm/profile"
PUBLIC = "https://example.org/paper"
PUBLISHED = {"L1": ("item-1", "2026-12-01")}


def row(identifier, address):
    return {"id": identifier, "lineageId": identifier, "curationStatus": "accepted", "sourceUri": address, "title": identifier}


def test_a_linked_reference_with_an_identifying_address_is_withheld_and_the_others_render():
    rows = {"r-private": row("r-private", PRIVATE), "r-public": row("r-public", PUBLIC)}
    links = [("L1", "r-private", "2026-12-03", "", ""), ("L1", "r-public", "2026-12-02", "", "")]
    found = _linked_references(PUBLISHED, links, rows)
    assert [entry["referenceId"] for entry in found["item-1"]] == ["r-public"]
    assert PRIVATE not in str(found)


def test_a_story_whose_only_linked_reference_is_withheld_has_none():
    found = _linked_references(PUBLISHED, [("L1", "r-private", "2026-12-03", "", "")], {"r-private": row("r-private", PRIVATE)})
    assert found == {}
