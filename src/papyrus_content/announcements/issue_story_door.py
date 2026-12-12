"""How an issue Story is written from the shared procedure runner (PPY-2c29e5).

The runner holds no site table: the Item and Story-activity tables are each site's own, and the one function that holds them and their grants is the site's ``content-actions``. So the issue
Story's atomic write is the site's ``issueStorySave`` mutation, which the runner signs with its role, as it does every field it asks of a site (its ``appsync:GraphQL`` grant already covers each
site's Mutation fields: no runner environment or IAM changes). ``save`` is the function's side, ``through_graphql`` the runner's. The field opens this one write for this one kind of Story: the lineage must be an issue Story's (``issue_story.issue_lineage``), and the write is ``persist_agent_story_version``'s own transaction, conditional on the
version the writer read. A stale version comes back as ``ValueError("stale_version...")``, the answer ``save_story_version`` expects of an atomic write.
"""
from __future__ import annotations

import json
import os
from typing import Any, Callable, Mapping

from .records import RecordError

ISSUE_PREFIX = "content-item-roundup-"   # issue_story.issue_lineage("roundup:<list>:<period>")
MUTATION = "mutation IssueStorySave($input: AWSJSON!) { issueStorySave(input: $input) }"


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


def through_graphql(client: Any) -> Callable[[str, str, dict[str, Any], str], None]:
    """The runner's side: the ``persist`` of ``issue_story.StoryVersions``, as the site's ``issueStorySave`` mutation, signed with the runner's role (the same way it asks the announcements function
    for the settings). A stale answer becomes the ``ValueError("stale_version...")`` ``save_story_version`` expects of an atomic write; any other refusal is raised in words."""
    def persist(lineage: str, expected: str, record: dict[str, Any], expected_updated_at: str) -> None:
        payload = {"lineage": lineage, "expected": expected, "record": record, "expectedUpdatedAt": expected_updated_at}
        answer = client.graphql(MUTATION, {"input": json.dumps(payload)}).get("issueStorySave")
        result = json.loads(answer) if isinstance(answer, str) else (answer or {})
        if result.get("ok"):
            return
        if result.get("error") == "stale_version":
            raise ValueError("stale_version: The current Story changed; reload it before saving.")
        raise RecordError(str(result.get("message") or result.get("error") or "The site refused to write the issue Story."))
    return persist


def runner_documents(client: Any):
    """The issue Stories' versions as the runner writes them: through the site's ``issueStorySave`` mutation, with the client the run already has."""
    from .issue_story import StoryVersions

    return StoryVersions(client, through_graphql(client))


def function_persist(client: Any, environ: Mapping[str, str] | None = None, dynamodb: Any = None) -> Callable[[str, str, dict[str, Any], str], None]:
    """The ``persist`` of ``issue_story.StoryVersions`` in a function that holds the Item tables (content-actions, the image service's write door): the write itself, ``save``. The runner's is ``through_graphql``."""
    def persist(lineage: str, expected: str, record: dict[str, Any], expected_updated_at: str) -> None:
        save(client, lineage, expected, record, expected_updated_at, environ=environ, dynamodb=dynamodb)
    return persist
