from types import SimpleNamespace

import pytest

from papyrus_content import site_document, site_runtime_record, site_tenancy
from papyrus_content.site_tenancy import SiteTenancyMismatch

SITE_ORIGIN = "https://newsroom.example.test"


class ClientWithAutomationRows:
    def __init__(self, tenant_id, automation_tenants=()):
        self.tenant_id = tenant_id
        self.endpoint = "https://api.example.test/graphql"
        self.automation_tenants = list(automation_tenants)

    def list_row_owners(self, model_name, **ignored):
        return [{"id": f"row-{index}", "tenantId": tenant} for index, tenant in enumerate(self.automation_tenants)]


@pytest.fixture
def site_serving(monkeypatch):
    monkeypatch.setenv("PAPYRUS_SITE_ORIGIN", SITE_ORIGIN)
    monkeypatch.setattr("papyrus_content.env.site_tenant_id", lambda endpoint=None: None)
    monkeypatch.setattr(site_runtime_record, "record_of_the_endpoint", lambda endpoint, **options: None)

    def serve(document):
        monkeypatch.setattr(site_document, "for_site", lambda origin, refresh=False, opener=None: document)
    return serve


@pytest.fixture
def no_site_document(monkeypatch):
    monkeypatch.delenv("PAPYRUS_SITE_ORIGIN", raising=False)
    monkeypatch.setattr("papyrus_content.env.site_tenant_id", lambda endpoint=None: None)
    monkeypatch.setattr(site_runtime_record, "record_of_the_endpoint", lambda endpoint, **options: None)


def test_a_command_acting_for_a_tenant_is_refused_on_a_site_whose_document_names_none(site_serving):
    site_serving({"papyrus_version": "6.57.0"})
    with pytest.raises(SiteTenancyMismatch, match="has no tenant.*acts for the tenant anth-us.*Unset PAPYRUS_TENANT_ID"):
        site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows("anth-us"))


def test_a_command_acting_for_no_tenant_is_refused_on_a_site_whose_document_names_one(site_serving):
    site_serving({"papyrus_version": "6.57.0", "tenant_id": "anth-us"})
    with pytest.raises(SiteTenancyMismatch, match="tenant is anth-us.*acts for no tenant.*Set PAPYRUS_TENANT_ID=anth-us"):
        site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows(None))


def test_a_command_acting_for_another_tenant_is_refused(site_serving):
    site_serving({"papyrus_version": "6.57.0", "tenant_id": "anth-us"})
    with pytest.raises(SiteTenancyMismatch, match="Set PAPYRUS_TENANT_ID=anth-us"):
        site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows("someone-else"))


@pytest.mark.parametrize("document, acting_for", [({"papyrus_version": "6.57.0"}, None), ({"papyrus_version": "6.57.0", "tenant_id": "anth-us"}, "anth-us")])
def test_a_write_that_agrees_with_the_site_document_is_allowed(site_serving, document, acting_for):
    site_serving(document)
    site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows(acting_for))


def test_without_a_document_a_tenanted_row_shows_the_site_is_tenanted(no_site_document):
    with pytest.raises(SiteTenancyMismatch, match="belong to the tenant anth-us.*Set PAPYRUS_TENANT_ID=anth-us"):
        site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows(None, ["anth-us"]))


def test_without_a_document_untenanted_rows_never_show_an_untenanted_site_so_a_named_tenant_nothing_corroborates_is_refused(no_site_document):
    with pytest.raises(SiteTenancyMismatch, match="acts for the tenant anth-us.*could be read.*nothing was written"):
        site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows("anth-us", [None, None]))
    with pytest.raises(SiteTenancyMismatch, match="nothing was written"):
        site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows("anth-us", []))
    site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows(None, [None]))


def test_without_a_document_a_row_that_carries_the_tenant_the_caller_names_corroborates_it(no_site_document):
    site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows("anth-us", ["anth-us", None]))


def test_the_runtime_record_of_the_sites_endpoint_says_a_site_has_no_tenant_when_no_document_can_be_read(no_site_document, monkeypatch):
    monkeypatch.setattr(site_runtime_record, "record_of_the_endpoint", lambda endpoint, **options: {"tenantId": None, "policyOwner": "anth-us"})
    with pytest.raises(SiteTenancyMismatch, match="has no tenant \\(the site's runtime record names none\\)|has no tenant.*runtime record.*acts for the tenant anth-us"):
        site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows("anth-us"))
    site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows(None))


def test_the_runtime_record_of_the_sites_endpoint_names_the_tenant_a_tenanted_site_has(no_site_document, monkeypatch):
    monkeypatch.setattr(site_runtime_record, "record_of_the_endpoint", lambda endpoint, **options: {"tenantId": "anth-us", "policyOwner": None})
    site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows("anth-us"))
    with pytest.raises(SiteTenancyMismatch, match="this site's tenant is anth-us"):
        site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows("other"))


def test_a_backfill_is_refused_for_a_site_whose_document_names_no_tenant(site_serving):
    site_serving({"papyrus_version": "6.57.0"})
    with pytest.raises(SiteTenancyMismatch, match="has no tenant.*would hide them.*no tenantId"):
        site_tenancy.refuse_a_backfill_for_a_site_with_no_tenant(ClientWithAutomationRows(None), "anth-us")


def test_a_backfill_is_refused_for_another_tenant_and_allowed_for_the_sites_own(site_serving):
    site_serving({"papyrus_version": "6.57.0", "tenant_id": "anth-us"})
    with pytest.raises(SiteTenancyMismatch, match="tenant anth-us"):
        site_tenancy.refuse_a_backfill_for_a_site_with_no_tenant(ClientWithAutomationRows(None), "other")
    site_tenancy.refuse_a_backfill_for_a_site_with_no_tenant(ClientWithAutomationRows(None), "anth-us")


def test_a_backfill_with_no_readable_document_is_not_blocked(no_site_document):
    site_tenancy.refuse_a_backfill_for_a_site_with_no_tenant(ClientWithAutomationRows(None), "anth-us")


def test_a_client_with_a_tenant_owns_its_policy_under_it_and_the_record_is_not_read():
    client = SimpleNamespace(tenant_id="anth-us", endpoint="https://api.example.test/graphql")
    assert site_tenancy.policy_owner_of_client(client, read_record=lambda endpoint: pytest.fail("the record was read")) == "anth-us"


def test_a_client_with_no_tenant_gets_the_owner_the_sites_record_names_for_its_endpoint():
    client = ClientWithAutomationRows(None)
    assert site_tenancy.policy_owner_of_client(client, read_record=lambda endpoint: {"policyOwner": "anth-us"} if endpoint == client.endpoint else None) == "anth-us"


def test_a_client_with_no_tenant_and_no_readable_record_has_no_owner_and_so_no_guess():
    assert site_tenancy.policy_owner_of_client(ClientWithAutomationRows(None), read_record=lambda endpoint: None) is None


def test_the_records_of_every_site_are_found_by_path_and_matched_by_endpoint():
    from papyrus_content import site_runtime_record as records
    from papyrus_content.site_runtime_record_fakes import site_record

    untenanted = {**site_record("anth-us"), "tenantId": None, "policyOwner": "anth-us"}
    tenanted = site_record("shipped")

    class Parameters:
        def get_parameters_by_path(self, Path, Recursive, **ignored):
            return {"Parameters": [{"Name": "/papyrus/sites/anth-us/runtime", "Value": __import__("json").dumps(untenanted)},
                                   {"Name": "/papyrus/sites/shipped/runtime", "Value": __import__("json").dumps(tenanted)},
                                   {"Name": "/papyrus/sites/broken/runtime", "Value": "not json"}]}
    assert {record["site"] for record in records.records_of_every_site(Parameters())} == {"anth-us", "shipped"}


