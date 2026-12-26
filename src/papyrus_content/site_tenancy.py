"""Whether a site has a tenant, as the site itself says it, and the refusal of a write that would disagree.

The site's deploy lists a tenanted site's rows through the ``tenantId`` index and an untenanted site's rows (those with no ``tenantId``) by a named sweep, so a row written
with the other kind of identity is invisible to the deploy and stops it. The caller's ``PAPYRUS_TENANT_ID`` is the weakest evidence of which kind of site this is, so a write
is checked against the site's own declaration first: the document the site serves at ``/.well-known/papyrus-site.json`` (it carries ``tenant_id`` only for a tenanted site),
reached through the signed-in site or the site's public origin. Where no document can be read, the site's runtime record (the one the shared runner reads, keyed by the site's
endpoint) says it, and where that cannot be read either, the rows themselves can still show a tenanted site (a row that carries the tenant the caller names, or another). They never show an untenanted
one, because a tenanted site's rows written before the backfill carry none either, so a caller naming a tenant that nothing corroborates is refused rather than trusted.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from . import request_meter, site_document, site_origin, site_runtime_record
from .tenancy import tenant_id_from_environment


class SiteTenancyMismatch(ValueError):
    pass


@dataclass(frozen=True)
class DeclaredTenancy:
    known: bool
    tenant_id: str | None
    source: str


UNKNOWN = DeclaredTenancy(False, None, "nothing")


def declared_by_the_site_document(client) -> DeclaredTenancy:
    from .env import site_tenant_id

    endpoint = getattr(client, "endpoint", None)
    signed_in_tenant = site_tenant_id(endpoint)
    if signed_in_tenant:
        return DeclaredTenancy(True, signed_in_tenant, "the document the signed-in site serves")
    origin = site_origin.from_environment(os.environ)
    document = site_document.for_site(origin, refresh=True) if origin is not None else None
    if document:
        return DeclaredTenancy(True, document.get("tenant_id"), f"the document {origin} serves")
    record = site_runtime_record.record_of_the_endpoint(endpoint)
    if record:
        return DeclaredTenancy(True, record["tenantId"], "the site's runtime record")
    return UNKNOWN


def tenants_the_automations_belong_to(client) -> set[str]:
    from .graphql_authoring import UNTENANTED_SWEEP_NAME

    with request_meter.sweep(UNTENANTED_SWEEP_NAME):
        return {row["tenantId"] for row in client.list_row_owners("Automation") if row.get("tenantId")}


def refuse_a_write_that_disagrees_with_the_site(client) -> None:
    acting_for = getattr(client, "tenant_id", None)
    declared = declared_by_the_site_document(client)
    if declared.known:
        if declared.tenant_id == acting_for:
            return
        if declared.tenant_id is None:
            raise SiteTenancyMismatch(
                f"this site has no tenant ({declared.source} names none), but this command acts for the tenant {acting_for}, so the row it writes would carry a tenantId "
                "and the site's deploy, which lists only rows with none, would never see it. Unset PAPYRUS_TENANT_ID and run the command again.")
        if acting_for is None:
            raise SiteTenancyMismatch(
                f"this site's tenant is {declared.tenant_id} ({declared.source}), but this command acts for no tenant, so the row it writes would carry no tenantId and the "
                f"site's deploy, which lists its tenant's rows through the tenantId index, would never see it. Set PAPYRUS_TENANT_ID={declared.tenant_id} and run the command again.")
        raise SiteTenancyMismatch(f"this site's tenant is {declared.tenant_id} ({declared.source}), but this command acts for the tenant {acting_for}. "
                                  f"Set PAPYRUS_TENANT_ID={declared.tenant_id} and run the command again.")
    belonging = tenants_the_automations_belong_to(client)
    if acting_for is None:
        if belonging:
            raise SiteTenancyMismatch(
                f"this site's automations belong to the tenant {', '.join(sorted(belonging))}, but this command acts for no tenant, so the row it writes would carry no "
                f"tenantId and the site's deploy would never see it. Set PAPYRUS_TENANT_ID={sorted(belonging)[0]} and run the command again.")
        return
    if acting_for not in belonging:
        raise SiteTenancyMismatch(
            f"this command acts for the tenant {acting_for}, but neither the site's document nor its runtime record could be read to say that the site has that tenant, and none of its "
            "automations carries it. A row written now would carry a tenantId the site's deploy may not list, so nothing was written. Run it where the site's address is known "
            "(PAPYRUS_SITE_ORIGIN) or where the site's runtime record can be read, or unset PAPYRUS_TENANT_ID if the site has no tenant.")


def refuse_a_backfill_for_a_site_with_no_tenant(client, tenant_id: str) -> None:
    declared = declared_by_the_site_document(client)
    if declared.known and declared.tenant_id != tenant_id:
        what = "no tenant" if declared.tenant_id is None else f"the tenant {declared.tenant_id}"
        raise SiteTenancyMismatch(f"this site has {what} ({declared.source}), not {tenant_id}. Stamping its rows with {tenant_id} would hide them from the site's deploy"
                                  + (", which lists only rows with no tenantId." if declared.tenant_id is None else "."))


def policy_owner_of_client(client, *, read_record=None) -> str | None:
    """The key a site's agent policy is stored under, as the site says: the client's own tenant, else the owner in the site's runtime record, found by the endpoint the client talks
    to. Never from a flag or the caller's environment. None when the site names neither (it has no tenant and its record cannot be read), and the command refuses and says so."""
    if getattr(client, "tenant_id", None):
        return client.tenant_id
    from .site_runtime_record import owner_in_the_record_of_the_endpoint

    return owner_in_the_record_of_the_endpoint(getattr(client, "endpoint", None), read_record=read_record)
