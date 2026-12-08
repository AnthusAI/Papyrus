"""The Reference curation commands beyond decide and rate: read the captured text, add a source by its address, set a section, tag with a Concept, link to another Reference.

These are the handlers of ``papyrus references read-text|add|clear-rating|set-section|link-concept|unlink-concept|link-reference``. They are composed into ``StaffReads``
(``mcp_tools.py``) the way the Story writes are, and each runs through the signed-in editor's own session, so every decision is recorded as theirs. This
module holds no tool table: the commands are registered in ``command_registry.py`` and reached through the grammar only.

Imports from ``mcp_tools`` are inside the functions, because ``mcp_tools`` imports this module while it is still being defined.
"""
from __future__ import annotations

import json

# The same action the Newsroom's Add dialog and the catalog intake send (reference_intake_cli.MUTATION; that module is heavier than a hosted tool should load).
INTAKE_MUTATION = "mutation IntakePendingReferences($input: AWSJSON!) { intakePendingReferences(input: $input) }"

NOT_FINISHED = "The Reference was added but not finished: {problem} Run the same command again; an address that is already a Reference is never added twice."


def _actor_label(principal) -> str:
    return f"user:{principal.subject}" + (" via an agent" if principal.is_agent else "")


class StaffReferenceCuration:
    """Reference curation handlers for ``StaffReads``."""

    def reference_read_text(self, principal, *, lineageId: str, offset: int | None = None, length: int | None = None) -> dict:
        from .reference_text_read import DEFAULT_LIMIT, NoCapturedText, read_reference_text

        self.reference_get(principal, lineageId=lineageId)   # scope, tenant and existence: NotFound for an unknown id
        try:
            return {"text": read_reference_text(self.client, lineageId, offset=offset or 0, limit=length or DEFAULT_LIMIT)}
        except NoCapturedText as missing:
            return {"text": None, **missing.details, "note": "No captured text is stored for this Reference."}

    def reference_add(self, principal, *, url: str, title: str, rationale: str, rating: int | None = None) -> dict:
        from .mcp_tools import InvalidArgument
        from .reference_intake_validation import IntakeError, canonical_source_url

        self._reference_scope()
        for name, value, limit in (("url", url, 4096), ("title", title, 1000), ("rationale", rationale, 4000)):
            if not str(value).strip() or len(value) > limit:
                raise InvalidArgument(f"Invalid argument: {name}. Give words of at most {limit} characters.", field=name)
        try:
            source = canonical_source_url(url)
        except IntakeError as error:
            raise InvalidArgument(f"Invalid argument: url. {error}", field="url") from None
        answer = self.client.graphql(INTAKE_MUTATION, {"input": json.dumps({"items": [{"source_uri": source, "title": title.strip(), "ingestion_rationale": rationale.strip()}]})})
        answer = answer["intakePendingReferences"]
        answer = json.loads(answer) if isinstance(answer, str) else answer
        if not isinstance(answer, dict) or answer.get("ok") is not True or not answer.get("references"):
            message = ((answer or {}).get("errors") or [{}])[0].get("message") if isinstance(answer, dict) else None
            raise InvalidArgument(f"The site did not accept this address: {message}" if message else "The site did not confirm the new Reference.", field="url")
        row = answer["references"][0]
        lineage = row["lineageId"]
        problems: list[str] = []
        approved = False
        try:
            card = self.reference_get(principal, lineageId=lineage)["reference"]
            if card["curationStatus"] == "pending":   # a source added by hand never waits in the queue
                self.reference_decide(principal, lineageId=lineage, expectedCurrentVersionId=card["id"], expectedRevision=card["revision"],
                                      decision="accept", note=rationale.strip())
                approved = True
                card = self.reference_get(principal, lineageId=lineage)["reference"]
            elif card["curationStatus"] == "rejected":
                problems.append("This address was already a Reference that a person rejected; it was left rejected. Use references approve to reverse that.")
            if rating is not None and card["curationStatus"] == "accepted":
                self.reference_star(principal, lineageId=lineage, expectedCurrentVersionId=card["id"], expectedRevision=card["revision"], stars=rating)
                card = self.reference_get(principal, lineageId=lineage)["reference"]
        except Exception as error:
            from .mcp_tools import ToolError

            problem = error.message if isinstance(error, ToolError) else "the site could not finish it."
            raise InvalidArgument(NOT_FINISHED.format(problem=problem.rstrip(".") + "."), field="url") from error
        return {"reference": card, "created": bool(row.get("created")), "reusedExisting": bool(row.get("reusedExisting")), "matchedBy": row.get("matchedBy"),
                "approved": approved, "source": "manual", "problems": problems}

    def reference_clear_stars(self, principal, *, lineageId: str, expectedCurrentVersionId: str, expectedRevision: str) -> dict:
        from .mcp_tools import StaleRevision

        self._reference_scope()
        current = self.reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise StaleRevision("The Reference changed. Refresh the card and try again.")
        mutation = """mutation AgentClearReferenceStars($referenceId: ID!, $lineageId: ID!, $expectedRevision: String!) {
          agentSetReferenceStars(referenceId: $referenceId, lineageId: $lineageId, clear: true, expectedRevision: $expectedRevision) {
            ok referenceId stars status
          }
        }"""
        result = self.client.graphql(mutation, {"referenceId": expectedCurrentVersionId, "lineageId": lineageId, "expectedRevision": expectedRevision})
        if not (result.get("agentSetReferenceStars") or {}).get("ok"):
            raise RuntimeError("The site did not confirm clearing the Reference rating.")
        return {"rating": result["agentSetReferenceStars"], **self.reference_get(principal, lineageId=lineageId)}

    def reference_set_section(self, principal, *, lineageId: str, expectedCurrentVersionId: str, expectedRevision: str, section: str | None = None,
                              clear: bool = False) -> dict:
        from .mcp_tools import InvalidArgument, StaleRevision
        from .operator_errors import GraphQLRequestError
        from .reference_section import SectionError, set_reference_section

        self._reference_scope()
        if bool(section) == bool(clear):
            raise InvalidArgument("Give a section name, or --clear to remove it, not both and not neither.", field="section")
        current = self.reference_get(principal, lineageId=lineageId)["reference"]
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
        return {"section": result, **self.reference_get(principal, lineageId=lineageId)}

    def reference_link_concept(self, principal, *, lineageId: str, concept: str, note: str | None = None) -> dict:
        from .concept_tags import tag_with_concepts
        from .mcp_tools import InvalidArgument, NotFound

        self._reference_scope()
        try:
            result = tag_with_concepts(self.client, "reference", lineageId, [concept], actor=_actor_label(principal),
                                       provenance="derived" if principal.is_agent else "human", note=note, apply=True)
        except ValueError as error:
            text = str(error).splitlines()[0]
            if text.startswith("Reference not found"):
                raise NotFound(text) from None
            raise InvalidArgument(text, field="concept") from None
        row = result["concepts"][0]
        return {"target": result["target"], "concept": row, "outcome": row["outcome"]}

    def reference_unlink_concept(self, principal, *, lineageId: str, concept: str, note: str | None = None) -> dict:
        from .concept_tags import untag_concept
        from .mcp_tools import InvalidArgument, NotFound

        self._reference_scope()
        try:
            return untag_concept(self.client, "reference", lineageId, concept, note=note)
        except ValueError as error:
            text = str(error).splitlines()[0]
            if text.startswith("Reference not found"):
                raise NotFound(text) from None
            raise InvalidArgument(text, field="concept") from None

    # --- references operator commands (legacy-routes slice): the editorial link between two References ---
    def reference_link_reference(self, principal, *, lineageId: str, toReference: str, predicate: str | None = None, note: str | None = None) -> dict:
        from .mcp_tools import InvalidArgument
        from .signed_in_concepts import REFERENCE_LINK_PREDICATES, create_reference_link

        self._reference_scope()
        predicate = predicate or "related_to"
        if predicate == "tagged_with":
            raise InvalidArgument("tagged_with tags a Reference with a concept; between two References use related_to, cites, supports or contradicts.", field="predicate")
        if predicate not in REFERENCE_LINK_PREDICATES:
            raise InvalidArgument(f"predicate must be one of {', '.join(REFERENCE_LINK_PREDICATES[:-1])}.", field="predicate")
        subject = self.reference_get(principal, lineageId=lineageId)["reference"]["lineageId"]
        target = self.reference_get(principal, lineageId=toReference)["reference"]["lineageId"]
        try:
            answer = create_reference_link(self.client, reference=subject, object_kind="reference", object_id=target, predicate=predicate, note=note)
        except ValueError as error:
            raise InvalidArgument(str(error).splitlines()[0], field="toReference") from None
        return {"reference": subject, "to": target, "predicate": predicate, "outcome": answer.get("outcome"), "relationId": answer.get("relationId")}
    # --- end references operator commands ---
