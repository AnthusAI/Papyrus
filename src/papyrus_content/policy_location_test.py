

def test_a_site_with_no_tenant_keeps_its_money_under_publication_and_its_name_for_every_reader_and_writer():
    from papyrus_content.policy_location import ledger_site_for, ledger_site_of

    assert ledger_site_for("shipped", None) == "shipped" and ledger_site_for(None, "anth-us") == "publication:anth-us" and ledger_site_for(None, None) is None
    assert ledger_site_of({"tenantId": "shipped"}) == "shipped" and ledger_site_of({"policyOwner": "anth-us"}) == "publication:anth-us" and ledger_site_of({}) is None
