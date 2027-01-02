"""The Reference curation commands beyond decide and rate: read the captured text, add a source by its address, set a section, tag with a Concept, link to another Reference.

These are the handlers of ``papyrus references text show|add|clear-rating|set-section|link-concept|unlink-concept|link-reference``. They are composed into ``StaffReads``
(``command_runner.py``) the way the Story writes are, and each runs through the signed-in editor's own session, so every decision is recorded as theirs. This
module holds no tool table: the commands are registered in ``command_registry.py`` and reached through the grammar only.

Imports from ``command_runner`` are inside the functions, because ``command_runner`` imports this module while it is still being defined.
"""
from __future__ import annotations

import json

# The same action the Newsroom's Add dialog and the catalog intake send (reference_intake_cli.MUTATION; that module is heavier than a hosted tool should load).
INTAKE_MUTATION = "mutation IntakePendingReferences($input: AWSJSON!) { intakePendingReferences(input: $input) }"

NOT_FINISHED = "The Reference was added but not finished: {problem} Run the same command again; an address that is already a Reference is never added twice."


def reference_progress(card: dict, *, requested: dict | None = None) -> dict:
    """Where a Reference's intake stands, from its own row: the capture and the Cyclotron's prediction continue after the Reference exists.

    ``requested`` is the site's answer about queuing the prediction (``prediction`` on the intake answer); it adds the failure to the note when the request could not be made."""
    from .reference_capture_state import normalize_capture_state
    from .reference_prediction_queue import has_prediction

    capture = normalize_capture_state(card.get("captureState"))
    predicted = has_prediction(card)
    done = capture == "full" and predicted
    progress = {"capture": capture, "prediction": "ready" if predicted else "pending", "continues": not done}
    if isinstance(requested, dict) and requested.get("error"):
        progress["problem"] = f"The prediction could not be requested: {requested['error']}"
    progress["note"] = ("Capture, preview and prediction are complete." if done else
                        "Capture, preview and prediction continue on the site; run references show to see the progress.")
    if capture == "thin":
        progress["captureNote"] = ("The captured text is short or may be cut off. Run references text show for the reasons. If you hold the full source as a PDF, "
                                   "attach it with references attach-pdf and the full text replaces the capture.")
    return progress


def _actor_label(principal) -> str:
    return f"user:{principal.subject}" + (" via an agent" if principal.is_agent else "")


class StaffReferenceCuration:
    """Reference curation handlers for ``StaffReads``."""

    def reference_read_text(self, principal, *, lineageId: str, offset: int | None = None, length: int | None = None) -> dict:
        from .reference_text_read import DEFAULT_LIMIT, NoCapturedText, read_reference_text

        self._reference_get(principal, lineageId=lineageId)   # scope, tenant and existence: NotFound for an unknown id
        try:
            return {"text": read_reference_text(self.client, lineageId, offset=offset or 0, limit=length or DEFAULT_LIMIT)}
        except NoCapturedText as missing:
            return {"text": None, **missing.details, "note": "No captured text is stored for this Reference."}

    def reference_add(self, principal, *, url: str, title: str, rationale: str, stars: int | None = None, section: str | None = None) -> dict:
        """Add a source by its address, approved, and rated and filed when asked.

        The approval, the stars and the section travel with the address in the one intake request, and the site records them in the same write that creates the
        Reference (``reference_intake.py``), so a client that dies after sending it cannot leave a pending, unrated Reference. Nothing here waits on the source
        either: the site queues the capture, the preview and the prediction. The slow work (reading a large PDF took 65 seconds, past the API's 30 second limit)
        is never in the request (PPY-6e7950). The section is checked before anything is written, so a name the site does not know adds nothing.

        An address that is already a Reference keeps what its editors decided: a pending one is approved, rated and filed by the ordinary curation calls below
        (the same ones ``references approve``, ``rate`` and ``set-section`` make), and a rejected one is left rejected."""
        from .command_runner import InvalidArgument
        from .reference_intake_validation import IntakeError, canonical_source_url

        self._reference_scope()
        for name, value, limit in (("url", url, 4096), ("title", title, 1000), ("rationale", rationale, 4000)):
            if not str(value).strip() or len(value) > limit:
                raise InvalidArgument(f"Invalid argument: {name}. Give words of at most {limit} characters.", field=name)
        try:
            source = canonical_source_url(url)
        except IntakeError as error:
            raise InvalidArgument(f"Invalid argument: url. {error}", field="url") from None
        if section is not None:
            self._check_section(section)
        approval = {**({"stars": stars} if stars is not None else {}), **({"section": section} if section is not None else {})}
        item = {"source_uri": source, "title": title.strip(), "ingestion_rationale": rationale.strip(), "approval": approval}
        answer = self.client.graphql(INTAKE_MUTATION, {"input": json.dumps({"items": [item]})})
        answer = answer["intakePendingReferences"]
        answer = json.loads(answer) if isinstance(answer, str) else answer
        if not isinstance(answer, dict) or answer.get("ok") is not True or not answer.get("references"):
            message = ((answer or {}).get("errors") or [{}])[0].get("message") if isinstance(answer, dict) else None
            raise InvalidArgument(f"The site did not accept this address: {message}" if message else "The site did not confirm the new Reference.", field="url")
        row = answer["references"][0]
        lineage = row["lineageId"]
        problems: list[str] = []
        approved = bool(row.get("created"))   # the site created it approved, rated and filed
        try:
            card = self._reference_get(principal, lineageId=lineage)["reference"]
            if not approved:
                card, approved = self._finish_existing(principal, lineage, card, rationale=rationale.strip(), stars=stars, section=section, problems=problems)
        except Exception as error:
            from .command_runner import ToolError

            problem = error.message if isinstance(error, ToolError) else "the site could not finish it."
            raise InvalidArgument(NOT_FINISHED.format(problem=problem.rstrip(".") + "."), field="url") from error
        return {"reference": card, "created": bool(row.get("created")), "reusedExisting": bool(row.get("reusedExisting")), "matchedBy": row.get("matchedBy"),
                "approved": approved, "source": "manual", "problems": problems, "intake": reference_progress(card, requested=answer.get("prediction"))}

    def _finish_existing(self, principal, lineage: str, card: dict, *, rationale: str, stars: int | None, section: str | None, problems: list[str]) -> tuple[dict, bool]:
        """Approve, rate and file a Reference that already existed, by the ordinary curation calls. Returns the card and whether this call approved it."""
        approved = False
        if card["curationStatus"] == "pending":   # a source added by hand never waits in the queue
            card = self.reference_approve(principal, lineageId=lineage, expectedCurrentVersionId=card["id"], expectedRevision=card["revision"],
                                         decision="accept", note=rationale)["reference"]
            approved = True
        elif card["curationStatus"] == "rejected":
            problems.append("This address was already a Reference that a person rejected; it was left rejected. Use references approve to reverse that.")
        if stars is not None and card["curationStatus"] == "accepted":
            card = self.reference_set_rating(principal, lineageId=lineage, expectedCurrentVersionId=card["id"], expectedRevision=card["revision"], stars=stars)["reference"]
        if section is not None and card["curationStatus"] == "accepted":
            card = self.reference_set_section(principal, lineageId=lineage, expectedCurrentVersionId=card["id"], expectedRevision=card["revision"], section=section)["reference"]
        elif section is not None:
            problems.append("The section was not set: a section goes only on an accepted Reference.")
        return card, approved

    def _check_section(self, section: str) -> None:
        """Refuse a section the site does not have before a Reference is added (the same lookup ``set-section`` uses)."""
        from .command_runner import InvalidArgument
        from .reference_section import SectionError, resolve_section, sections_of

        try:
            resolve_section(sections_of(self.client), section)
        except SectionError as error:
            raise InvalidArgument(str(error), field="section") from None

    def reference_clear_rating(self, principal, *, lineageId: str, expectedCurrentVersionId: str, expectedRevision: str) -> dict:
        from .command_runner import StaleRevision

        self._reference_scope()
        current = self._reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise StaleRevision("The Reference changed. Refresh the card and try again.")
        if self.decides_as_signed_in_person:
            return self._direct_stars(principal, lineageId, expectedCurrentVersionId, None)
        mutation = """mutation AgentClearReferenceStars($referenceId: ID!, $lineageId: ID!, $expectedRevision: String!) {
          agentSetReferenceStars(referenceId: $referenceId, lineageId: $lineageId, clear: true, expectedRevision: $expectedRevision) {
            ok referenceId stars status
          }
        }"""
        result = self.client.graphql(mutation, {"referenceId": expectedCurrentVersionId, "lineageId": lineageId, "expectedRevision": expectedRevision})
        if not (result.get("agentSetReferenceStars") or {}).get("ok"):
            raise RuntimeError("The site did not confirm clearing the Reference rating.")
        return {"rating": result["agentSetReferenceStars"], **self._reference_get(principal, lineageId=lineageId)}

    def reference_set_section(self, principal, *, lineageId: str, expectedCurrentVersionId: str, expectedRevision: str, section: str | None = None,
                              clear: bool = False) -> dict:
        from .command_runner import InvalidArgument, StaleRevision
        from .operator_errors import GraphQLRequestError
        from .reference_section import SectionError, set_reference_section

        self._reference_scope()
        if bool(section) == bool(clear):
            raise InvalidArgument("Give a section name, or --clear to remove it, not both and not neither.", field="section")
        current = self._reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise StaleRevision("The Reference changed. Refresh the card and try again.")
        try:
            result = set_reference_section(self.client, reference=lineageId, section=section, clear=bool(clear), expected_revision=expectedRevision,
                                           agent_label="an agent" if principal.is_agent else "")
        except SectionError as error:
            raise InvalidArgument(str(error), field="section") from None
        except GraphQLRequestError as error:
            if "stale_revision" in str(error):
                raise StaleRevision("The Reference changed. Refresh the card and try again.") from None
            raise
        except ValueError as error:
            raise InvalidArgument(str(error).splitlines()[0], field="section") from None
        return {"section": result, **self._reference_get(principal, lineageId=lineageId)}

    def _reinstate_reference_edge(self, relation_id: str, note: str | None) -> None:
        """Accept a rejected Reference link again, through the site's own mutation (an editor's token may decide a link; it may not write the relation row)."""
        from .signed_in_concepts import DECIDE_REFERENCE_LINK_MUTATION, run_mutation

        run_mutation(self.client, DECIDE_REFERENCE_LINK_MUTATION, {"relationId": relation_id, "decision": "accept", "note": note}, "decideReferenceLink")

    def reference_link_concept(self, principal, *, lineageId: str, concept: str, note: str | None = None, reinstate: bool | None = None) -> dict:
        from .concept_tags import tag_with_concepts
        from .command_runner import InvalidArgument, NotFound

        self._reference_scope()
        try:
            result = tag_with_concepts(self.client, "reference", lineageId, [concept], actor=_actor_label(principal),
                                       provenance="derived" if principal.is_agent else "human", note=note, apply=True,
                                       reinstate=bool(reinstate), decide_edge=lambda relation_id: self._reinstate_reference_edge(relation_id, note))
        except ValueError as error:
            text = str(error).splitlines()[0]
            if text.startswith("Reference not found"):
                raise NotFound(text) from None
            raise InvalidArgument(text, field="concept") from None
        row = result["concepts"][0]
        return {"target": result["target"], "concept": row, "outcome": row["outcome"]}

    def reference_unlink_concept(self, principal, *, lineageId: str, concept: str, note: str | None = None) -> dict:
        from .concept_tags import untag_concept
        from .command_runner import InvalidArgument, NotFound

        self._reference_scope()
        try:
            return untag_concept(self.client, "reference", lineageId, concept, note=note)
        except ValueError as error:
            text = str(error).splitlines()[0]
            if text.startswith("Reference not found"):
                raise NotFound(text) from None
            raise InvalidArgument(text, field="concept") from None

    # --- references operator commands (legacy-routes slice): the editorial link between two References ---
    def reference_link_reference(self, principal, *, lineageId: str, toReference: str, predicate: str | None = None, note: str | None = None, reinstate: bool | None = None) -> dict:
        from .command_runner import InvalidArgument
        from .signed_in_concepts import REFERENCE_LINK_PREDICATES, create_reference_link

        self._reference_scope()
        predicate = predicate or "related_to"
        if predicate == "tagged_with":
            raise InvalidArgument("tagged_with tags a Reference with a concept; between two References use related_to, cites, supports or contradicts.", field="predicate")
        if predicate not in REFERENCE_LINK_PREDICATES:
            raise InvalidArgument(f"predicate must be one of {', '.join(REFERENCE_LINK_PREDICATES[:-1])}.", field="predicate")
        subject = self._reference_get(principal, lineageId=lineageId)["reference"]["lineageId"]
        target = self._reference_get(principal, lineageId=toReference)["reference"]["lineageId"]
        try:
            answer = create_reference_link(self.client, reference=subject, object_kind="reference", object_id=target, predicate=predicate, note=note)
        except ValueError as error:
            raise InvalidArgument(str(error).splitlines()[0], field="toReference") from None
        outcome = answer.get("outcome")
        if outcome == "rejected" and reinstate:
            self._reinstate_reference_edge(answer["relationId"], note)
            outcome = "write"
        return {"reference": subject, "to": target, "predicate": predicate, "outcome": outcome, "relationId": answer.get("relationId"), **({"reinstated": True} if reinstate and outcome == "write" and answer.get("outcome") == "rejected" else {})}
    # --- end references operator commands ---
