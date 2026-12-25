from types import SimpleNamespace

import pytest

from papyrus_content import site_document, site_tenancy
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

    def serve(document):
        monkeypatch.setattr(site_document, "for_site", lambda origin, refresh=False, opener=None: document)
    return serve


@pytest.fixture
def no_site_document(monkeypatch):
    monkeypatch.delenv("PAPYRUS_SITE_ORIGIN", raising=False)
    monkeypatch.setattr("papyrus_content.env.site_tenant_id", lambda endpoint=None: None)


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


def test_without_a_document_untenanted_rows_never_show_an_untenanted_site(no_site_document):
    site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows("anth-us", [None, None]))
    site_tenancy.refuse_a_write_that_disagrees_with_the_site(ClientWithAutomationRows(None, [None]))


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
