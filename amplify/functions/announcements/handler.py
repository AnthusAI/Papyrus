"""The announcements function: the X and LinkedIn account connections and the announcement settings (PPY-09ee86, PPY-48030e).

Configuration comes from the environment the stack sets; a missing variable stops the cold start.
"""

from __future__ import annotations

import os
import time
from typing import Any

import boto3

from papyrus_content.announcements.actions import handle_event
from papyrus_content.announcements.linkedin_account import ConnectionRowPauses, LinkedInAccounts, LinkedInEndpoints
from papyrus_content.announcements.opportunity_runs import RunStore
from papyrus_content.announcements.settings import AnnouncementSettings
from papyrus_content.announcements.stores import DynamoConnection, DynamoSettings, SsmParameters
from papyrus_content.announcements.x_account import XAccounts, XEndpoints

_dynamodb = boto3.resource("dynamodb")
_settings = AnnouncementSettings(DynamoSettings(_dynamodb.Table(os.environ["ANNOUNCEMENT_SETTINGS_TABLE"]), time.time), time.time)
_accounts = XAccounts(
    site_id=os.environ["SITE_ID"],
    endpoints=XEndpoints(
        authorize_url=os.environ["X_AUTHORIZE_URL"], token_url=os.environ["X_TOKEN_URL"],
        revoke_url=os.environ["X_REVOKE_URL"], api_base=os.environ["X_API_BASE"],
    ),
    parameters=SsmParameters(boto3.client("ssm")),
    connection=DynamoConnection(_dynamodb.Table(os.environ["X_CONNECTION_TABLE"]), time.time),
    pauses=_settings,
    lease_seconds=float(os.environ["X_REFRESH_LEASE_SECONDS"]),
)
_linkedin_connection = DynamoConnection(_dynamodb.Table(os.environ["X_CONNECTION_TABLE"]), time.time, connection_id="linkedin")
_linkedin = LinkedInAccounts(
    site_id=os.environ["SITE_ID"],
    endpoints=LinkedInEndpoints(authorize_url=os.environ.get("LINKEDIN_AUTHORIZE_URL") or LinkedInEndpoints().authorize_url, token_url=os.environ.get("LINKEDIN_TOKEN_URL") or LinkedInEndpoints().token_url, userinfo_url=os.environ.get("LINKEDIN_USERINFO_URL") or LinkedInEndpoints().userinfo_url),
    parameters=SsmParameters(boto3.client("ssm")),
    connection=_linkedin_connection,
    pauses=ConnectionRowPauses(_linkedin_connection),
    lease_seconds=float(os.environ["X_REFRESH_LEASE_SECONDS"]),
)


def _ledger():
    from papyrus_content.announcements.spend import ledger_from_environment

    return ledger_from_environment(os.environ)   # made when a request needs it: a site with no tenant answers that, and nothing else about the function changes


def _run_store() -> RunStore:
    ledger = _ledger()
    return RunStore(ledger.table, ledger.tenant_id)


def _reference(reference_id: str) -> dict | None:
    table = os.environ.get("OPPORTUNITY_REFERENCE_TABLE")
    if not table:
        return None
    return _dynamodb.Table(table).get_item(
        Key={"id": reference_id}, ConsistentRead=True,
        ProjectionExpression="#tenant, #version, #curation, #title, #source, #stars, #accepted",
        ExpressionAttributeNames={"#tenant": "tenantId", "#version": "versionState", "#curation": "curationStatus",
                                  "#title": "title", "#source": "sourceUri", "#stars": "starRating", "#accepted": "curationStatusUpdatedAt"},
    ).get("Item")


def _account(context: Any) -> str | None:
    parts = str(getattr(context, "invoked_function_arn", None) or "").split(":")
    return parts[4] if len(parts) > 4 and parts[4] else None


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    if event.get("task") == "saved-x-reference-read":
        from papyrus_content.announcements.reference_reads import saved_reference_read

        return saved_reference_read(event, _accounts)
    if event.get("task") == "x-news-read":
        from papyrus_content.announcements.x_news_read import x_news_read

        return x_news_read(event, _accounts)
    if event.get("task") == "x-post-read":
        from papyrus_content.announcements.x_post_read import x_post_read

        return x_post_read(event, _accounts, _settings, _ledger)
    return handle_event(event, _accounts, _settings, _ledger, account_id=_account(context), run_store=_run_store,
                        reference_lookup=_reference if os.environ.get("OPPORTUNITY_REFERENCE_TABLE") else None, linkedin=_linkedin)
