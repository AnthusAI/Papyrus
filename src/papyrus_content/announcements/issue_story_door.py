"""How an issue Story is written from the shared procedure runner (PPY-2c29e5).

The runner holds no site table: the Item and Story-activity tables are each site's own, and the one function that holds them and their grants is the site's ``content-actions``. So the issue
Story's atomic write is a call of the records door (``records_door``, method ``issueStorySave``): ``save`` is the function's side, ``through_door`` the runner's. The door opens this one call
for this one kind of Story: the lineage must be an issue Story's (``issue_story.issue_lineage``), and the write is ``persist_agent_story_version``'s own transaction, conditional on the
version the writer read. A stale version comes back as ``ValueError("stale_version...")``, the answer ``save_story_version`` expects of an atomic write.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Mapping

from .records import RecordError

METHOD = "issueStorySave"
ISSUE_PREFIX = "content-item-roundup-"   # issue_story.issue_lineage("roundup:<list>:<period>")
FUNCTION_VARIABLE = "PAPYRUS_CONTENT_ACTIONS_FUNCTION"


def save(client: Any, lineage: str, expected: str, record: Mapping[str, Any], expected_updated_at: str, environ: Mapping[str, str] | None = None, dynamodb: Any = None) -> None:
    """The function's side: write the issue Story's next version in one transaction, or raise. Refuses any lineage that is not an issue Story's."""
    from ..mcp_story_transaction import persist_agent_story_version

    env = os.environ if environ is None else environ
    if not str(lineage).startswith(ISSUE_PREFIX) or record.get("lineageId") != lineage:
        raise RecordError(f"The records door writes only issue Stories ({ISSUE_PREFIX}...), not {lineage!r}.")
    item, activity = (env.get("PAPYRUS_ITEM_TABLE") or "").strip(), (env.get("PAPYRUS_STORY_ACTIVITY_TABLE") or "").strip()
    if not item or not activity:
        raise RecordError("The function has no Item and Story activity table named, so it cannot write an issue Story.")
    if dynamodb is None:
        import boto3

        dynamodb = boto3.client("dynamodb")
    persist_agent_story_version(client, item, dynamodb, lineage, expected, expected_updated_at, dict(record), activity_table=activity, media_table=env.get("PAPYRUS_MEDIA_ASSET_TABLE", ""))


def through_door(invoke: Callable[[dict[str, Any]], Mapping[str, Any]]) -> Callable[[str, str, dict[str, Any], str], None]:
    """The runner's side: the ``persist`` of ``issue_story.StoryVersions``, as one call of the door."""
    def persist(lineage: str, expected: str, record: dict[str, Any], expected_updated_at: str) -> None:
        try:
            invoke({"method": METHOD, "args": [lineage, expected, record, expected_updated_at], "kwargs": {}})
        except Exception as refused:   # noqa: BLE001 - the door's refusal arrives as whatever the invocation raises; only the stale-version answer is translated
            if "stale_version" in str(refused):
                raise ValueError("stale_version: The current Story changed; reload it before saving.") from refused
            raise
    return persist


def runner_documents(client: Any, environ: Mapping[str, str] | None = None, lambda_client: Any = None):
    """The issue Stories' versions as the runner writes them: through the site's content-actions function, named by ``PAPYRUS_CONTENT_ACTIONS_FUNCTION``. A run that does not name it stops."""
    import json

    from .issue_story import StoryVersions
    from .records_door import FIELD

    env = os.environ if environ is None else environ
    function = (env.get(FUNCTION_VARIABLE) or "").strip()
    if not function:
        raise RecordError(f"An issue Story is written through the site's content-actions function: set {FUNCTION_VARIABLE} for this run.")
    if lambda_client is None:
        import boto3

        lambda_client = boto3.client("lambda")

    def invoke(request: dict[str, Any]) -> Mapping[str, Any]:
        answer = lambda_client.invoke(FunctionName=function, Payload=json.dumps({"fieldName": FIELD, "arguments": request}).encode())
        body = json.loads(answer["Payload"].read() or "null")
        if answer.get("FunctionError") or (isinstance(body, dict) and body.get("errorMessage")):
            raise RecordError(str((body or {}).get("errorMessage") or "The records door refused the call."))
        return body

    return StoryVersions(client, through_door(invoke))
