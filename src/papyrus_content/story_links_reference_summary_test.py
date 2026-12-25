from papyrus_content.story_links import reference_summary


def test_a_reference_with_an_identifying_address_is_listed_marked_withheld_not_crashed():
    row = {"id": "r1", "lineageId": "L", "title": "T", "curationStatus": "accepted", "sourceUri": "https://example.org/people/ss1_Ab3dEf9hJkLm/profile"}
    summary = reference_summary(row)
    assert summary["withheldFromPublic"] is True and summary["host"] == "example.org" and "ss1_" not in str(summary)


def test_a_public_reference_is_not_marked():
    assert "withheldFromPublic" not in reference_summary({"id": "r2", "sourceUri": "https://example.org/paper"})
