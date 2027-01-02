"""The ``stories`` commands of the papyrus grammar that change a Story, as handlers on the staff adapter (PPY-617c64, PPY-802c06).

Every handler goes to the site and never writes a row itself: through the site's own mutations (``setStoryStep``, ``scheduleItem``, ``refreshSitePages``), through
``agentSetItemStars``, or through the ``storyCommand`` mutation that runs ``story_operations.OPERATIONS`` in the content-actions function with its own rights. Who is
acting is decided on the server from the token, never from the request.
"""
from __future__ import annotations

import json
from typing import Any



def _tools():
    """``command_runner`` holds the error classes and imports this module, so it is read when a handler runs, not when this module loads."""
    from . import command_runner

    return command_runner


REMOTE_MESSAGE_LIMIT = 4000   # a bound on text that came back from the site; the messages this code writes itself are never cut


def _remote(text: Any, fallback: str) -> str:
    """The site's own message for a refusal, whole, up to the safety bound."""
    shown = str(text or fallback)
    return shown if len(shown) <= REMOTE_MESSAGE_LIMIT else shown[:REMOTE_MESSAGE_LIMIT - 1] + "…"


_STORY_ERROR_CLASSES = {"stale_version": "StaleRevision", "stale_revision": "StaleRevision", "not-found": "NotFound", "unavailable": "Unavailable"}   # every other code is an InvalidArgument


class StaffStoryCommands:
    """Compose into the staff adapter next to ``StaffStoryWrites``."""

    def _story_operation(self, principal, operation: str, arguments: dict) -> dict:
        from .story_operations import call_story_operation

        result = call_story_operation(self.client, operation, {key: value for key, value in arguments.items() if value is not None})
        if result.get("ok") is False:
            error = (result.get("errors") or [{}])[0]
            if error.get("code") in ("approval-required", "approval-rejected") and isinstance(result.get("details"), dict):
                raise _tools().ApprovalRequired(error["code"], _remote(error.get("message"), "A person must approve this."), result["details"])
            refused = getattr(_tools(), _STORY_ERROR_CLASSES.get(error.get("code"), "InvalidArgument"))(_remote(error.get("message"), "The site refused the request."))
            if error.get("code") == "checklist-open":
                refused.refusal = error["code"]   # what its hint is chosen by; the envelope's code stays the tool's own
            raise refused
        return result

    # --- Write & Edit --------------------------------------------------------------------------------------------------------------------------
    def _checked_type(self, value):
        """The ``--type`` of a command, checked against the site's own list of Story types where this process can read it (a checkout's ``projection.json``)."""
        from .command_runner import checked_type_argument

        return checked_type_argument(value)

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

    def story_update(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, title=None, dek=None, blurb=None, slug=None, section=None,
                     type=None, reason=None) -> dict:
        if not any(value is not None for value in (title, dek, blurb, slug, section, type)):
            raise _tools().InvalidArgument("Give at least one of title, dek, blurb, slug, section or type to change.")
        type = self._checked_type(type)
        return self._story_operation(principal, "update", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId, "expectedRevision": expectedRevision,
                                                           "title": title, "dek": dek, "blurb": blurb, "slug": slug, "section": section, "type": type, "reason": reason})

    def story_assign_research(self, principal, *, lineageId, direction, type=None, title=None) -> dict:
        """``stories assign-research`` for a signed-in editor, a person or an agent in that session: the same Assignment as the command line's (``story_commands.assign_research``),
        and an idea moves to reporting through the recorded stage move."""
        import contextlib
        import io

        from .story_commands import assign_research

        current = self._story_current(principal, lineageId=lineageId)["story"]
        who = f"agent:{principal.subject}" if getattr(principal, "is_agent", False) else getattr(principal, "subject", None) or "papyrus-cli"
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                made = assign_research(self.client, lineageId, direction, actor=who, title=title, kind=type)
        except ValueError as error:
            raise _tools().InvalidArgument(str(error)) from None
        result = {"lineageId": lineageId, "assignmentId": made["assignmentId"], "assignmentTypeKey": made["assignmentTypeKey"], "queueKey": made["queueKey"], "status": made["status"],
                  "movedToReporting": False}
        if current.get("stage") == "idea":
            moved = self.story_move_stage(principal, lineageId=lineageId, expectedCurrentVersionId=current["id"], expectedRevision=current["revision"], stage="reporting",
                                          reason=f"Research assignment {made['assignmentId']} created")
            result["movedToReporting"] = bool(moved.get("changed", True))
        from .story_checklist import sync_quietly

        sync_quietly(self.client, lineageId)   # the command line's reminder does this; the Assignment is the evidence that closes the direction step
        return result

    def story_localize(self, principal, *, lineageId, language) -> dict:
        return self._story_operation(principal, "localize", {"lineageId": lineageId, "language": language})

    def story_localizations(self, principal, *, lineageId) -> dict:
        return self._story_operation(principal, "list_localizations", {"lineageId": lineageId})

    def story_save_revision_from_files(self, principal, *, lineageId, expectedCurrentVersionId, body, reason, images=None, frontMatter=None, advance=False, stage=None,
                                       dryRun=False, rewrite=False) -> dict:
        from .story_folder_save import save_from_folder

        return save_from_folder(self, principal, lineageId, expected=expectedCurrentVersionId, body=body, reason=reason, images=images, front_matter=frontMatter,
                                advance=bool(advance), stage=stage, dry_run=bool(dryRun), rewrite=bool(rewrite))

    # --- Checklist & Links ---------------------------------------------------------------------------------------------------------------------
    def story_complete_step(self, principal, *, lineageId, step, state="done", reason=None, note=None, evidence=None, onInstructionOf=None, quote=None) -> dict:
        from .story_provenance import current_provenance

        valid = self._story_step_keys(principal, lineageId)   # a read, to check the name
        if step not in valid:
            raise _tools().InvalidArgument(f"Unknown step {_tools()._shown(step)}. This Story's steps: {', '.join(valid)}.", field="step")
        payload = {"lineageId": lineageId, "stepKey": step, "state": state, "reason": reason, "note": note, "evidence": evidence, "onInstructionOf": onInstructionOf, "quote": quote}
        payload["provenance"] = current_provenance()
        if getattr(principal, "is_agent", False):
            payload["agent"] = "AI agent"
        query = "mutation SetStoryStep($input: AWSJSON!) { setStoryStep(input: $input) }"
        answer = self.client.graphql(query, {"input": json.dumps({key: value for key, value in payload.items() if value is not None})})["setStoryStep"]
        answer = json.loads(answer) if isinstance(answer, str) else answer
        if not isinstance(answer, dict):
            raise ValueError("Invalid checklist response.")
        if answer.get("ok") is False:
            first = (answer.get("errors") or [{}])[0]
            raise _tools().InvalidArgument(_remote(first.get("message"), "The step was not changed."))
        return answer

    def _story_step_keys(self, principal, lineageId) -> list[str]:
        """The step keys the Story's own checklist has: a translation's lineage has the language checklist (translate, faithfulness, copy_edit, human_review, publish), every other
        Story the site's procedure. The server's ``set_step`` routes by the same rule, so a name this accepts is a name it records."""
        from .story_checklist import is_translation_version, template_steps, translation_procedure
        from .newsroom_process import procedure_of
        from .story_reporting import working_rows

        rows = working_rows(self._story_versions(lineageId))
        if len(rows) == 1 and is_translation_version(self.client, rows[0]):
            return [step.key for step in template_steps(translation_procedure(procedure_of(self.client)))]
        return [row["key"] for row in self.story_procedure_show(principal, lineageId=lineageId)["procedure"]["steps"]]

    def story_citation_worklist(self, principal, *, lineageId, version=None) -> dict:
        return self._story_operation(principal, "citation_worklist", {"lineageId": lineageId, "version": version})

    def story_record_citation_check(self, principal, *, lineageId, body, version=None) -> dict:
        return self._story_operation(principal, "record_citation_check", {"lineageId": lineageId, "answers": body, "version": version})

    def story_check_lenses(self, principal, *, lineageId, lens=None, noNetwork=False) -> dict:
        """The deterministic checks of the four review lenses on the Story's current version (read only). The share picture the Story plans is fetched unless ``noNetwork``, and the site's settings
        are the site's own: the copy the deploy bundles into this function, or on a local run the web directory (``site_settings.site_static_directory``). A run with none says what it could not check."""
        from .lens_evidence import blockers, not_run, site_for_checks, run_checks, story_from_row, summarize
        from .audience_lenses import LENS_VERSION
        from .story_reporting import current_story_version

        row = current_story_version(self.client, lineageId)
        story = story_from_row(row)
        site = site_for_checks()
        fetch = None
        if not noNetwork:
            from .share_image_check import fetch_over_http as fetch
        from .story_link_check import ClientLookup

        findings = run_checks(story, site, lens=lens, fetch_image=fetch, story_lookup=ClientLookup(self.client))
        return {"lineageId": lineageId, "versionId": story.version_id, "versionNumber": story.version_number, "lensVersion": LENS_VERSION, "siteSettingsRead": site is not None,
                "findings": findings, "counts": summarize(findings), "problems": [found["check"] for found in blockers(findings)], "notRun": not_run(lens)}

    def story_import_translation(self, principal, *, lineageId, language, body, writtenBy, reason, frontMatter=None, draftingByAi=False, dryRun=False, includeText=False) -> dict:
        """Attach finished copy, written by a person or another agent, as the unpublished translation of a published Story, checked with no model. Never publishes."""
        from .localize.import_copy import import_translation

        who = f"agent:{principal.subject}" if principal.is_agent else principal.subject
        try:
            done = import_translation(self.client, story=lineageId, language=language, body=body, front_matter=frontMatter or None, written_by=writtenBy, applied_by=who, reason=reason,
                                      drafting_by_ai=bool(draftingByAi), apply=not dryRun, deadline=getattr(self.client, "deadline", None))
        except ValueError as error:
            raise _tools().InvalidArgument(str(error)) from None
        record = done.record
        answer = {"dryRun": bool(dryRun), "lineageId": done.lineage, "language": done.language, "blockCount": len(done.pairs), "findings": done.findings, "unresolved": done.unresolved,
                  "reason": done.reason, "replaces": done.replaces, "unchanged": done.unchanged, "versionId": record["id"] if record else None, "published": False}
        if includeText:
            answer["blocks"] = done.pairs
        return answer

    def story_citations_convert(self, principal, *, lineageId, apply=False) -> dict:
        """Hoist the ``<Citation>`` and ``<CitationsList>`` components of the Story's current version into front matter ``citations:``, ``[@key]`` markers and
        ``::citations{}``. A dry run (the default) answers with the diffs; ``apply`` saves them as the next version, quoting the version just read."""
        from .story_citation_convert import CONVERT_REASON, ConversionRefused, convert, unified_diff
        from .story_citation_check import story_version_facts
        from .story_reporting import current_story_version

        row = current_story_version(self.client, lineageId)
        metadata, _, body, number = story_version_facts(row)
        front = metadata.get("frontMatterYaml") or ""
        try:
            conversion = convert(body, front)
        except ConversionRefused as error:
            raise _tools().InvalidArgument(str(error)) from error
        answer = {"lineageId": lineageId, "versionId": row["id"], "versionNumber": number, "applied": False, "citations": len(conversion.replaced), "lists": conversion.lists,
                  "newKeys": list(conversion.new_keys), "reusedKeys": list(conversion.reused_keys), "replaced": list(conversion.replaced)}
        if not conversion.changed:
            return {**answer, "message": "The current version holds no <Citation> or <CitationsList> component; nothing to convert."}
        answer["bodyDiff"] = unified_diff(body, conversion.body, "body")
        answer["frontMatterDiff"] = unified_diff(front, conversion.front_matter, "front matter")
        if not apply:
            return {**answer, "message": f"Dry run: nothing was saved. Save it with: papyrus stories citations convert {lineageId} --apply"}
        saved = self.story_save_revision(principal, lineageId=lineageId, expectedCurrentVersionId=row["id"], body=conversion.body, reason=CONVERT_REASON, frontMatter=conversion.front_matter)
        return {**answer, "applied": True, "saved": saved, "message": "Saved as the next version. The citation check reads the new keys; run it again."}
    def story_refresh_tweets(self, principal, *, lineageId, post=None) -> dict:
        return self._story_operation(principal, "refresh_tweets", {"lineageId": lineageId, "post": post})

    def story_link_reference(self, principal, *, lineageId, reference, role=None, note=None, citationKey=None) -> dict:
        return self._story_operation(principal, "link_reference", {"lineageId": lineageId, "reference": reference, "role": role, "note": note, "citationKey": citationKey})

    def story_unlink_reference(self, principal, *, lineageId, reference) -> dict:
        return self._story_operation(principal, "unlink_reference", {"lineageId": lineageId, "reference": reference})

    def story_link_concept(self, principal, *, lineageId, concept, note=None, reinstate=None) -> dict:
        return self._story_operation(principal, "link_concept", {"lineageId": lineageId, "concept": concept, "note": note, "reinstate": reinstate})

    def story_unlink_concept(self, principal, *, lineageId, concept) -> dict:
        return self._story_operation(principal, "unlink_concept", {"lineageId": lineageId, "concept": concept})

    def story_link_story(self, principal, *, lineageId, to, note=None, reinstate=None) -> dict:
        return self._story_operation(principal, "link_story", {"lineageId": lineageId, "to": to, "note": note, "reinstate": reinstate})

    def story_unlink_story(self, principal, *, lineageId, to) -> dict:
        return self._story_operation(principal, "unlink_story", {"lineageId": lineageId, "to": to})

    def story_add_note(self, principal, *, lineageId, body, summary=None, kind=None, reference=None, version=None, agent=None, authorLabel=None, dryRun=False) -> dict:
        """A note on a Story. The caller decides the kind: naming an agent saves an agent note (a hosted tool is always an agent and must name it), otherwise it is a person's note."""
        from .operator_errors import OperatorError
        from .story_commands import add_story_note
        from .story_provenance import agent_name_of, current_provenance
        from .user_auth_mode import iam_requested

        if not (agent and str(agent).strip()):   # the declared provenance already names the agent: vendor, product and model
            agent = agent_name_of(current_provenance()) or agent
        if getattr(principal, "is_agent", False) and not (agent and str(agent).strip()):
            raise _tools().InvalidArgument("An agent names itself: give --agent with the agent's name, so the note is shown labelled as AI.", field="agent")
        operator = iam_requested() and (principal.is_operator or principal.subject == "operator")
        try:
            return add_story_note(self.client, lineageId, body=body, summary=summary, kind=kind, reference=reference, version=version, agent=agent, author_label=authorLabel,
                                  operator=operator, dry_run=bool(dryRun))
        except OperatorError as error:
            raise _tools().InvalidArgument(str(error)) from None
        except ValueError as error:
            raise _tools().InvalidArgument(str(error)) from None

    def story_suggest_links(self, principal, *, lineageId, kinds=None, limit=5, minScore=0.0, includeLinked=False) -> dict:
        from .link_suggestions import KIND_LABELS, suggest_links

        names = tuple(dict.fromkeys(part.strip() for part in str(kinds).split(",") if part.strip())) if kinds else tuple(KIND_LABELS)
        unknown = [name for name in names if name not in KIND_LABELS]
        if unknown:
            raise _tools().InvalidArgument(f"--kinds takes {', '.join(KIND_LABELS)}; {unknown[0]!r} is not one.", field="kinds")
        try:
            return {"ok": True, **suggest_links(self.client, lineageId, kinds=names, limit=limit, min_score=float(minScore), include_linked=bool(includeLinked))}
        except ValueError as error:
            raise _tools().NotFound(str(error)) from None

    def story_list_scheduled(self, principal, *, storyLineageId=None, **window) -> dict:
        arguments: dict[str, Any] = {key: value for key, value in (("storyLineageId", storyLineageId), ("from", window.get("from")), ("to", window.get("to"))) if value}
        states = [part.strip() for part in str(window.get("states") or "").split(",") if part.strip()]
        if states:
            arguments["states"] = states
        return self._schedule_call("schedule_list", arguments)

    def story_suggest_publish_time(self, principal, *, storyLineageId=None) -> dict:
        return self._schedule_call("schedule_suggest", {"storyLineageId": storyLineageId} if storyLineageId else {})

    # --- Publish & Lifecycle -------------------------------------------------------------------------------------------------------------------
    def _schedule_call(self, name: str, arguments: dict) -> dict:
        from .story_schedule import call_remote, refused_message

        answer = call_remote(self.client, name, arguments)
        if answer.get("ok") is False:
            raise _tools().InvalidArgument(_remote(refused_message(answer), "The request was refused."))
        return answer

    def story_schedule_publish(self, principal, *, lineageId, expectedCurrentVersionId, at) -> dict:
        return self._schedule_call("schedule", {"storyLineageId": lineageId, "itemId": expectedCurrentVersionId, "at": at})

    def story_cancel_schedule(self, principal, *, lineageId) -> dict:
        return self._schedule_call("schedule", {"storyLineageId": lineageId, "clear": True})

    def story_publish(self, principal, *, lineageId, expectedCurrentVersionId, publicCorrection=None, publicEvidenceUrl=None, publicEvidenceLabel=None,
                      noFactualChange=None) -> dict:
        return self._story_operation(principal, "publish", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                           "publicCorrection": publicCorrection, "publicEvidenceUrl": publicEvidenceUrl,
                                                           "publicEvidenceLabel": publicEvidenceLabel, "noFactualChange": noFactualChange})

    def story_suppress_history(self, principal, *, lineageId, correctionId, assetSha256=None) -> dict:
        return self._story_operation(principal, "suppress_history", {"lineageId": lineageId, "correctionId": correctionId, "assetSha256": assetSha256})

    def story_unpublish(self, principal, *, lineageId, expectedCurrentVersionId, reason) -> dict:
        return self._story_operation(principal, "unpublish", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId, "reason": reason})

    def story_refresh_page(self, principal, *, lineageId, confirm=False) -> dict:
        """Starts the re-render and answers at once with its job key. The function that runs this is stopped after 25 seconds, so it never waits for the job:
        ``story_page_status`` says how it ended."""
        from .page_refresh.cli import run_signed_in, start_rerender

        arguments: dict[str, Any] = {"scope": "story", "storyLineageId": lineageId}
        if confirm:
            arguments["confirm"] = True
        self._story_current(principal, lineageId=lineageId)   # a Story that is not there is not_found, not a refusal from the site
        result = start_rerender(lambda name, given: run_signed_in(self.client, name, given), "site_rerender_pages", arguments, check=_page_status_command(lineageId))
        if result.get("ok") is False:
            error = result.get("error") or {}
            raise _tools().InvalidArgument(_remote(error.get("message") or error.get("code"), "The page was not refreshed."))
        if result.get("scheduled") and result.get("jobKey"):
            result["check"] = _page_status_command(lineageId, result["jobKey"])
            result["note"] = "The re-render was started and has not ended yet. Say how it ended with the check command; it names the failure reason if it failed."
        return result

    def story_page_status(self, principal, *, lineageId, jobKey=None) -> dict:
        """How a Story's page re-render ended: ``state`` is done, failed (with ``reason``), running or unknown. Asks once; reads one record."""
        from .page_refresh.cli import rerender_status, run_signed_in
        from .story_rerender import _outcome

        arguments: dict[str, Any] = {"scope": "story", "storyLineageId": lineageId}
        if jobKey:
            arguments["jobKey"] = jobKey
        self._story_current(principal, lineageId=lineageId)
        result = rerender_status(lambda name, given: run_signed_in(self.client, name, given), "site_rerender_pages", arguments, check=_page_status_command(lineageId, jobKey))
        if result.get("ok") is False and result.get("error") and not result.get("job"):
            error = result["error"]
            raise _tools().InvalidArgument(_remote(error.get("message") if isinstance(error, dict) else error, "The re-render status could not be read."))
        state, reason = _outcome(result)
        return {**result, "state": {"ok": "done", "failed": "failed", "running": "running", "unknown": "unknown"}[state], **({"reason": reason} if reason else {})}

    def story_move_stage(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, stage, reason=None) -> dict:
        return self._story_operation(principal, "move_stage", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                               "expectedRevision": expectedRevision, "stage": stage, "reason": reason})

    def story_spike(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, reason) -> dict:
        return self._story_operation(principal, "spike", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                          "expectedRevision": expectedRevision, "reason": reason})

    def story_retire(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, reason=None, dryRun=None, undo=None) -> dict:
        return self._story_operation(principal, "retire", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                           "expectedRevision": expectedRevision, "reason": reason, "dryRun": dryRun, "undo": undo})

    def story_delete(self, principal, *, lineageId, expectedCurrentVersionId, expectedRevision, reason) -> dict:
        return self._story_operation(principal, "delete", {"lineageId": lineageId, "expectedCurrentVersionId": expectedCurrentVersionId,
                                                           "expectedRevision": expectedRevision, "reason": reason})


def _page_status_command(lineage: str, job_key: str | None = None) -> str:
    return f"papyrus stories page status {lineage}" + (f" --job-key '{job_key}'" if job_key else "")
