"""User-scoped client for the dedicated conditional agent draft mutation."""
from __future__ import annotations
import json

from .story_provenance import current_provenance


def _accepted(result: dict, nothing_done: str) -> dict:
    """The site's answer, or the refusal in it raised as the tool error it is. A refusal handed on as a result reached the agent as ``{"ok": true, "result": {"ok": false, ...}}``: it read as
    a save, and the agent went on with text the site had refused. Every problem is named with its line, so one more try can fix them all."""
    from .mcp_story_commands import _STORY_ERROR_CLASSES, _remote, _tools

    if result.get("ok") is not False:
        return result
    errors = [error for error in result.get("errors") or [] if isinstance(error, dict)] or [{}]
    told = []
    for error in errors:
        message, line = str(error.get("message") or "The site refused the request."), error.get("line")
        told.append(f"Line {line}: {message}" if line and f"line {line}" not in message.lower() else message)
    raise getattr(_tools(), _STORY_ERROR_CLASSES.get(errors[0].get("code"), "InvalidArgument"))(_remote(" ".join([nothing_done, *told]), nothing_done))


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
        return _accepted(result, "Nothing was saved.")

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
        return _accepted(result, "Nothing was requested.")
