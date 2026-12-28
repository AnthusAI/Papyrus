from papyrus_content.monitoring_router import entries_naming_no_site_identity


def test_entries_naming_neither_a_tenant_nor_a_policy_owner_are_listed_by_publication():
    raw = {"publications": [
        {"publicationId": "web-distinctive"},
        {"publicationId": "hn-mine", "tenantId": "mine"},
        {"publicationId": "hn-owned", "policyOwner": "owned"},
        {"publicationId": "huggingface", "tenantId": None, "policyOwner": None}]}
    assert entries_naming_no_site_identity(raw) == ["huggingface", "web-distinctive"]


def test_a_config_with_no_publications_lists_nothing():
    assert entries_naming_no_site_identity({}) == []
