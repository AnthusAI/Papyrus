"""The ``stories`` commands of the papyrus grammar that change a Story, as handlers on the staff adapter (PPY-617c64, PPY-802c06).

Every handler goes to the site and never writes a row itself: through the site's own mutations (``setStoryStep``, ``scheduleItem``, ``refreshSitePages``), through
``agentSetItemStars``, or through the ``storyCommand`` mutation that runs ``story_operations.OPERATIONS`` in the content-actions function with its own rights. Who is
acting is decided on the server from the token, never from the request.
"""
from __future__ import annotations

import json
from typing import Any



def _tools():
    """``mcp_tools`` holds the error classes and imports this module, so it is read when a handler runs, not when this module loads."""
    from . import mcp_tools

    return mcp_tools


_STORY_ERROR_CLASSES = {"stale_version": "StaleRevision", "stale_revision": "StaleRevision", "not-found": "NotFound"}   # every other code is an InvalidArgument


class StaffStoryCommands:
    """Compose into the staff adapter next to ``StaffStoryWrites``."""

    def _story_operation(self, principal, operation: str, arguments: dict) -> dict:
        from .story_operations import call_story_operation

        result = call_story_operation(self.client, operation, {key: value for key, value in arguments.items() if value is not None})
        if result.get("ok") is False:
            error = (result.get("errors") or [{}])[0]
            raise getattr(_tools(), _STORY_ERROR_CLASSES.get(error.get("code"), "InvalidArgument"))(str(error.get("message") or "The site refused the request.")[:500])
        return result

    # --- Write & Edit --------------------------------------------------------------------------------------------------------------------------
    def _checked_type(self, value):
        """The ``--type`` of a command, checked against the site's own list of Story types where this process can read it (a checkout's ``projection.json``)."""
        from .story_types import checked_story_type

        if value is None:
            return None
        try:
            return checked_story_type(value)
        except ValueError as error:
            raise _tools().InvalidArgument(str(error), field="type") from None

    def story_create(self, principal, *, title, type=None, section=None, stage=None, summary=None, reference=None, withAssignment=False) -> dict:
        type = self._checked_type(type)
        result = self._story_operation(principal, "create", {"title": title, "type": type, "section": section, "stage": stage, "summary": summary, "reference": reference})
        if withAssignment:
            result["assignment"] = self._assignment_for_new_story(principal, result["lineageId"], title=title, section=section, summary=summary or title)
        return result

    def _assignment_for_new_story(self, principal, lineage: str, *, title: str, section, summary: str) -> dict:
        """The reporting assignment ``stories create --with-assignment`` opens for the Story just made. The Story and its references already exist, so a refusal is an answer
        that says so and names the command that retries it, never an error that hides the Story."""
        import contextlib
        import io

        from .assignments_workflow import create_reporting_assignment

        who = f"agent:{principal.subject}" if getattr(principal, "is_agent", False) else getattr(principal, "subject", None) or "papyrus-cli"
        options = {"title": title, "type": "reporting.candidate", "content-item": lineage, "summary": summary, "actor-label": who}   # the Story's type is not the Assignment's
        if section:
            options["section"] = section
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                made = create_reporting_assignment(self.client, options)
        except Exception as error:   # noqa: BLE001 - the Story exists; say so and say how to retry
            retry = f"papyrus assignments create {lineage} --kind reporting --title {json.dumps(title)}" + (f" --section {section}" if section else "")
            return {"created": False, "error": (str(error).splitlines() or [type(error).__name__])[0], "retry": retry}
        return {"created": True, "id": made["assignmentId"], "assignmentTypeKey": made["assignmentTypeKey"], "queueKey": made["queueKey"], "status": made["status"]}

    def story_update(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, title=None, subtitle=None, blurb=None, slug=None, section=None,
                     type=None, reason=None) -> dict:
        if not any(value is not None for value in (title, subtitle, blurb, slug, section, type)):
            raise _tools().InvalidArgument("Give at least one of title, subtitle, blurb, slug, section or type to change.")
        type = self._checked_type(type)
        return self._story_operation(principal, "update", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId, "expectedRevision": expectedRevision,
                                                           "title": title, "subtitle": subtitle, "blurb": blurb, "slug": slug, "section": section, "type": type, "reason": reason})

    def story_localize(self, principal, *, lineageId, language) -> dict:
        return self._story_operation(principal, "localize", {"lineageId": lineageId, "language": language})

    def story_localizations(self, principal, *, lineageId) -> dict:
        return self._story_operation(principal, "list_localizations", {"lineageId": lineageId})

    def story_save_revision_from_files(self, principal, *, lineageId, expectedCurrentVersionId, body, reason, images=None, frontMatter=None, advance=False, stage=None) -> dict:
        from .story_commands import save_version

        return save_version(self.client, lineageId, expected=expectedCurrentVersionId, body=body, reason=reason, images=images, front_matter=frontMatter, advance=advance, stage=stage)

    # --- Checklist & Links ---------------------------------------------------------------------------------------------------------------------
    def story_complete_step(self, principal, *, lineageId, step, state="done", reason=None, note=None, evidence=None, onInstructionOf=None, quote=None) -> dict:
        valid = [row["key"] for row in self.story_next(principal, lineageId=lineageId)["procedure"]["steps"]]   # a read, to check the name
        if step not in valid:
            raise _tools().InvalidArgument(f"Unknown step {_tools()._shown(step)}. This Story's steps: {', '.join(valid)}.", field="step")
        payload = {"lineageId": lineageId, "stepKey": step, "state": state, "reason": reason, "note": note, "evidence": evidence, "onInstructionOf": onInstructionOf, "quote": quote}
        if getattr(principal, "is_agent", False):
            payload["agent"] = "AI agent"
        query = "mutation SetStoryStep($input: AWSJSON!) { setStoryStep(input: $input) }"
        answer = self.client.graphql(query, {"input": json.dumps({key: value for key, value in payload.items() if value is not None})})["setStoryStep"]
        answer = json.loads(answer) if isinstance(answer, str) else answer
        if not isinstance(answer, dict):
            raise ValueError("Invalid checklist response.")
        if answer.get("ok") is False:
            first = (answer.get("errors") or [{}])[0]
            raise _tools().InvalidArgument(str(first.get("message") or "The step was not changed.")[:500])
        return answer

    def story_link_reference(self, principal, *, lineageId, reference, role, note=None, citationKey=None) -> dict:
        return self._story_operation(principal, "link_reference", {"lineageId": lineageId, "reference": reference, "role": role, "note": note, "citationKey": citationKey})

    def story_unlink_reference(self, principal, *, lineageId, reference) -> dict:
        return self._story_operation(principal, "unlink_reference", {"lineageId": lineageId, "reference": reference})

    def story_link_concept(self, principal, *, lineageId, concept, note=None) -> dict:
        return self._story_operation(principal, "link_concept", {"lineageId": lineageId, "concept": concept, "note": note})

    def story_unlink_concept(self, principal, *, lineageId, concept) -> dict:
        return self._story_operation(principal, "unlink_concept", {"lineageId": lineageId, "concept": concept})

    def story_link_story(self, principal, *, lineageId, to, note=None) -> dict:
        return self._story_operation(principal, "link_story", {"lineageId": lineageId, "to": to, "note": note})

    def story_unlink_story(self, principal, *, lineageId, to) -> dict:
        return self._story_operation(principal, "unlink_story", {"lineageId": lineageId, "to": to})

    # --- Publish & Lifecycle -------------------------------------------------------------------------------------------------------------------
    def _schedule_call(self, name: str, arguments: dict) -> dict:
        from .story_schedule import call_remote, refused_message

        answer = call_remote(self.client, name, arguments)
        if answer.get("ok") is False:
            raise _tools().InvalidArgument(refused_message(answer)[:500])
        return answer

    def story_schedule_publish(self, principal, *, lineageId, expectedCurrentVersionId, at) -> dict:
        return self._schedule_call("schedule", {"storyLineageId": lineageId, "itemId": expectedCurrentVersionId, "at": at})

    def story_cancel_schedule(self, principal, *, lineageId) -> dict:
        return self._schedule_call("schedule", {"storyLineageId": lineageId, "clear": True})

    def story_publish(self, principal, *, lineageId, expectedCurrentVersionId) -> dict:
        return self._story_operation(principal, "publish", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId})

    def story_unpublish(self, principal, *, lineageId, expectedCurrentVersionId, reason) -> dict:
        return self._story_operation(principal, "unpublish", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId, "reason": reason})

    def story_refresh_page(self, principal, *, lineageId, confirm=False) -> dict:
        from .page_refresh.cli import rerender_with_job, run_signed_in

        arguments: dict[str, Any] = {"scope": "story", "storyLineageId": lineageId}
        if confirm:
            arguments["confirm"] = True
        self._story_current(principal, lineageId=lineageId)   # a Story that is not there is not_found, not a refusal from the site
        result = rerender_with_job(lambda name, given: run_signed_in(self.client, name, given), "site_rerender_pages", arguments,
                                   check=f"papyrus stories refresh-page {lineageId}")
        if result.get("ok") is False:
            error = result.get("error") or {}
            raise _tools().InvalidArgument(str(error.get("message") or error.get("code") or "The page was not refreshed.")[:500])
        return result

    def story_move_stage(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, stage, reason=None) -> dict:
        return self._story_operation(principal, "move_stage", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                               "expectedRevision": expectedRevision, "stage": stage, "reason": reason})

    def story_spike(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, reason) -> dict:
        return self._story_operation(principal, "spike", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                          "expectedRevision": expectedRevision, "reason": reason})

    def story_retire(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, redirectTo, reason=None, dryRun=None) -> dict:
        return self._story_operation(principal, "retire", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                           "expectedRevision": expectedRevision, "redirectTo": redirectTo, "reason": reason, "dryRun": dryRun})

    def story_delete(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, reason) -> dict:
        return self._story_operation(principal, "delete", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                           "expectedRevision": expectedRevision, "reason": reason})
