"""The Item change feed: a DynamoDB stream consumer on the Item table that puts wakes on the site's agent wake queue (PPY-8a374e).

All the logic is ``papyrus_content.item_change_feed``. This file decodes nothing itself: it builds the collaborators with the function's own role: the
site's listener index (``agent_listeners.ListenerIndex`` over the site store: one point read of the live version, the body from S3 only when the version
moved) and the site's wake queue (``agent_wakes.wake_sender``). Nothing here lists a table. Between the changes and the queue stands the wake gate (``wake_gate.py``): a paid step waits for quiet on a follow-up timer, a person's change clears the loop count, and an agent that reaches the limit raises one hard gate.

A batch is processed in order. A record whose wakes cannot all be put on the queue is reported as failed, and Lambda retries from it; every wake key is the same on
the retry, so what was already sent starts nothing twice. Records that are no change (a version marked superseded, a card's counts refreshed) cost nothing.
"""
from __future__ import annotations

import json
import os
from typing import Any

from papyrus_content.bundled_settings import load_bundled_environment

load_bundled_environment()   # the site's URL settings travel in the bundle, not the 4 KB Lambda environment (bundled_settings.py)

_INDEX: Any = None   # held across invocations of one container: the listener index re-reads the body only when the live version moves


def listener_index(site) -> Any:
    global _INDEX
    if _INDEX is None:
        import boto3

        from papyrus_content.agent_listeners import ListenerIndex
        from papyrus_content.agent_policy.run_gate import SiteCatalogue
        from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient
        from papyrus_content.site_store import SiteStore

        if not (site.tenant_id and site.site_bucket):
            raise RuntimeError("the change feed needs the site's tenant id and bucket (PAPYRUS_TENANT_ID, PAPYRUS_SITE_BUCKET) to find who listens")
        os.environ.setdefault("PAPYRUS_GRAPHQL_AUTH", "iam")   # the function's own role signs the calls
        client = PapyrusGraphQLAuthoringClient(endpoint=site.appsync_endpoint)
        _INDEX = ListenerIndex(SiteStore(boto3.client("s3"), site.site_bucket, SiteCatalogue(client)), site.tenant_id)
    return _INDEX


_CLIENT: Any = None


def site_client(site) -> Any:
    global _CLIENT
    if _CLIENT is None:
        from papyrus_content.graphql_authoring import PapyrusGraphQLAuthoringClient

        os.environ.setdefault("PAPYRUS_GRAPHQL_AUTH", "iam")   # the function's own role signs the calls
        _CLIENT = PapyrusGraphQLAuthoringClient(endpoint=site.appsync_endpoint)
    return _CLIENT


def wake_gate(site, environment) -> Any:
    """The gate between the feed and the queue (PPY-67e3cd, PPY-4e7e8b): the agent policy's window and loop limit, the site's follow-up timers, the Story's counter and the hard gate."""
    import boto3

    from papyrus_content import wake_gate as gate
    from papyrus_content.agent_policy import AgentPolicyStore
    from papyrus_content.agent_policy.run_gate import SiteCatalogue
    from papyrus_content.follow_up_timers import FollowUpTimers
    from papyrus_content.site_store import SiteStore

    client = site_client(site)
    store = AgentPolicyStore(SiteStore(boto3.client("s3"), site.site_bucket, SiteCatalogue(client)))
    timers = FollowUpTimers.for_site(site.publication_id, account=environment["PAPYRUS_AWS_ACCOUNT_ID"], region=environment["AWS_REGION"],
                                     partition=environment.get("PAPYRUS_AWS_PARTITION") or "aws")
    return gate.WakeGate(policy=lambda: store.read(site.tenant_id).document, timers=timers, chain=gate.StoryChain(client),
                         review=lambda **found: gate.raise_loop_review(client, **found))


def handler(event: dict[str, Any], context: Any = None, *, index=None, send=None, environment=None, gate=None, enabled=None) -> dict[str, Any]:
    from papyrus_content import item_change_feed
    from papyrus_content.agent_enabled import AutomationEnabledReader
    from papyrus_content.agent_wakes import wake_sender
    from papyrus_content.localize.dispatch import decode_image

    environment = os.environ if environment is None else environment
    site = item_change_feed.Site.from_environment(environment)
    record_activity = None
    if table := environment.get("PAPYRUS_STORY_ACTIVITY_TABLE"):
        from functools import partial
        import boto3
        from papyrus_content.spime_item_feed import capture_item_activity

        record_activity = partial(capture_item_activity, tenant_id=site.tenant_id, table=table, db=boto3.client("dynamodb"))
    result = item_change_feed.handle(event.get("Records", []), decode=decode_image, listeners=lambda: (index or listener_index(site)).document(),
                                     send=send or wake_sender(), site=site, record_activity=record_activity,
                                     gate=gate or (wake_gate(site, environment) if event.get("Records") else None),
                                     enabled=enabled if enabled is not None else (AutomationEnabledReader(site_client(site)) if event.get("Records") else None))
    failures = result["batchItemFailures"]
    if draft_function := (environment.get("PAPYRUS_DRAFT_PREVIEW_FUNCTION") or "").strip():
        # A site that serves draft previews: ask content-actions to build each changed Story's draft page (papyrus_content.projection.draft_trigger).
        from papyrus_content.projection.draft_trigger import request_from_records

        failures = request_from_records(event.get("Records", []), decode=decode_image, send=draft_preview_sender(draft_function), tenant_id=site.tenant_id, failed=failures)
    print(json.dumps({"event": "papyrus_item_change_feed", "records": len(event.get("Records", [])), "wakesSent": result["wakesSent"], "failed": len(failures)}))
    return {"batchItemFailures": failures}


def draft_preview_sender(function_name: str):
    """One asynchronous invocation of content-actions per task (the same call content-actions makes to schedule its own tasks)."""
    import boto3

    client = boto3.client("lambda")
    return lambda payload: client.invoke(FunctionName=function_name, InvocationType="Event", Payload=json.dumps(payload).encode("utf-8"))
