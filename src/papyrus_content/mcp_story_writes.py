"""User-scoped client for the dedicated conditional agent draft mutation."""
from __future__ import annotations
import json

from .story_provenance import current_provenance


class StaffStoryWrites:
    """Compose into the staff adapter only when the site supports the mutation."""
    def story_save_revision(self, principal, *, lineageId: str, expectedCurrentVersionId: str, body: str, reason: str, frontMatter: str | None = None,
                            outline: bool = False, rewrite: bool = False) -> dict:
        query = """mutation AgentSaveStoryDraft($input: AWSJSON!) {
          agentSaveStoryDraft(input: $input)
        }"""
        payload = {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId, "body": body, "reason": reason}
        if current_provenance() is not None:
            payload["provenance"] = current_provenance()
        if frontMatter is not None:
            payload["frontMatter"] = frontMatter
        if outline:
            payload["outline"] = True   # the saved version is the Story's outline: the draft step counts the versions after it (story_reporting.mark_story_outline)
        if rewrite:
            payload["rewrite"] = True   # the saver says the claims, the argument or the structure changed: only a rewrite reopens the reviews (story_change_kind)
        result = self.client.graphql(query, {"input": json.dumps(payload)})["agentSaveStoryDraft"]
        if isinstance(result, str):
            result = json.loads(result)
        if not isinstance(result, dict):
            raise ValueError("Invalid Story save response.")
        return result

    def story_request_publish(self, principal, *, lineageId: str, expectedCurrentVersionId: str) -> dict:
        query = """mutation AgentRequestStoryPublish($input: AWSJSON!) {
          agentRequestStoryPublish(input: $input)
        }"""
        payload = {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId}
        if current_provenance() is not None:
            payload["provenance"] = current_provenance()
        result = self.client.graphql(query, {"input": json.dumps(payload)})["agentRequestStoryPublish"]
        if isinstance(result, str): result = json.loads(result)
        if not isinstance(result, dict): raise ValueError("Invalid publish request response.")
        return result
