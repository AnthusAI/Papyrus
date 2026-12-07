"""Typed site-tool boundary. Authentication and transactional writes belong to the site adapter.

The adapter is bound to one verified request, not a process-wide credential. Conditional
writes must be implemented atomically by that adapter; this module never emulates them
with a read followed by an unconditional update.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Principal:
    kind: str
    subject: str
    site_subject: str | None = None
    is_agent: bool = False
    delegated_by: str | None = None
    is_operator: bool = False


from .command_registry import BY_TOOL_NAME, REGISTRY, STAFF


def _story_fields(row: dict) -> dict:
    import json
    allowed = {"id", "lineageId", "versionNumber", "versionState", "versionCreatedAt", "versionCreatedBy", "changeReason", "updatedAt", "title", "headline", "type", "section", "stage", "status", "bodyMarkus", "starRating"}
    result = {key: value for key, value in row.items() if key in allowed}
    if row.get("updatedAt"):
        result["revision"] = json.dumps([row["updatedAt"], row.get("starRevision")], separators=(",", ":"))
    return result


def list_tools(principal: Principal, *, staff: Any = None, reader: Callable[[dict], dict] | None = None) -> list[dict[str, Any]]:
    _identity(principal)
    return [{"name": command.tool_name, "description": command.description, "inputSchema": command.input_schema}
            for command in REGISTRY if command.audience == principal.kind
            and ((command.audience == "reader" and reader is not None)
                 or (command.audience == STAFF and callable(getattr(staff, command.handler, None)) and command.tool_name in getattr(staff, "available_tools", ())))]


def _identity(principal: Principal) -> None:
    if principal.kind not in ("staff", "reader") or not principal.subject:
        raise PermissionError("A verified site identity is required.")
    if principal.kind == "reader" and not principal.site_subject:
        raise PermissionError("A verified site subject is required.")


def _range_hint(rule: dict) -> str:
    if "minimum" in rule and "maximum" in rule:
        return f" (a whole number from {rule['minimum']} to {rule['maximum']})"
    return ""


def _validate(schema: dict, args: Any) -> None:
    if not isinstance(args, dict) or set(args) - set(schema["properties"]) or set(schema["required"]) - set(args):
        raise ValueError("Invalid tool arguments.")
    for key, value in args.items():
        rule = schema["properties"][key]
        kind = rule["type"]
        if ((kind == "string" and (not isinstance(value, str) or len(value) < rule.get("minLength", 0)))
            or (kind == "integer" and (type(value) is not int or value < rule.get("minimum", value) or value > rule.get("maximum", value)))
            or (kind == "object" and not isinstance(value, dict))
            or (kind == "boolean" and type(value) is not bool)
            or ("enum" in rule and value not in rule["enum"])):
            raise ValueError(f"Invalid argument: {key}{_range_hint(rule)}.")


def call_tool(principal: Principal, name: str, arguments: dict, *, staff: Any,
              reader: Callable[[dict], dict] | None = None) -> dict:
    """Dispatch to authenticated site operations; writes must enforce their own conditions.

    ``staff`` implements named operations, including atomic conditional writes and the
    existing publishing/review gates. It must preserve the supplied principal's authority.
    ``reader`` invokes the site's existing Reader Steering handler, including its policy.
    """
    _identity(principal)
    command = BY_TOOL_NAME.get(name)
    if command is None or command.audience != principal.kind:
        raise PermissionError("Tool is unavailable to this identity.")
    _validate(command.schema_for(principal.is_operator), arguments)
    if principal.kind == "reader":
        if reader is None:
            raise RuntimeError("Reader Steering is unavailable.")
        return reader({"siteSubject": principal.site_subject, "isStaff": False,
                       "action": "comment" if name == "reader_comment" else "submit", "payload": arguments})
    operation = getattr(staff, command.handler, None)
    if name not in getattr(staff, "available_tools", ()) or not callable(operation):
        raise RuntimeError("Site operation is unavailable.")
    return operation(principal, **arguments)


from .mcp_story_writes import StaffStoryWrites


class StaffReads(StaffStoryWrites):
    """Read through the same scoped GraphQL client used by the operator library."""

    available_tools = frozenset(command.tool_name for command in REGISTRY if command.audience == STAFF)

    def __init__(self, client: Any, *, single_publication: bool = False):
        self.client = client
        # The backend's own declaration that it serves one publication (PAPYRUS_SINGLE_PUBLICATION_BACKEND=true, docs/multi-tenancy.md).
        self.single_publication = single_publication

    def _reference_scope(self) -> None:
        # Knowledge rows carry no tenant authorization. A tenant-scoped backend establishes ownership only by declaring that it
        # serves one publication; a shared backend never does.
        if getattr(self.client, "tenant_id", None) and not self.single_publication:
            raise PermissionError("References are unavailable without a tenant ownership key.")

    def _reference_belongs(self, row: dict) -> None:
        """A row stamped for another tenant is never this backend's, whatever the declaration says."""
        tenant = getattr(self.client, "tenant_id", None)
        stamped = row.get("tenantId")
        if tenant and stamped and stamped != tenant:
            raise PermissionError("The Reference belongs to another publication.")

    def reference_get(self, principal: Principal, *, lineageId: str) -> dict:
        self._reference_scope()
        query = """query CurrentReference($lineageId: ID!, $limit: Int!) {
          listReferencesByLineageAndVersion(lineageId: $lineageId, limit: $limit) {
            items { id lineageId tenantId versionNumber versionState title sourceUri curationStatus starRating updatedAt }
            nextToken
          }
        }"""
        result = self.client.graphql(query, {"lineageId": lineageId, "limit": 100})
        page = result.get("listReferencesByLineageAndVersion") or {}
        if page.get("nextToken"):
            raise ValueError("Reference has too many versions to resolve safely.")
        rows = [r for r in page.get("items", []) if r and r.get("lineageId") == lineageId and r.get("versionState") == "current"]
        if len(rows) != 1 or not rows[0].get("updatedAt"):
            raise ValueError("Reference has no unambiguous current version and revision.")
        self._reference_belongs(rows[0])
        return {"reference": rows[0]}

    def reference_search(self, principal: Principal, *, query: str, limit: int | None = None, nextToken: str | None = None,
                         show: str | None = None, cursor: str | None = None) -> dict:
        if principal.is_operator:
            from .references_search_cli import operator_reference_search

            if nextToken is not None:
                raise ValueError("Invalid argument: nextToken. Use --cursor to continue a References search.")
            return operator_reference_search(self.client, query=query, show=show, limit=limit, cursor=cursor)
        limit = limit or 20
        self._reference_scope()
        operation = """query SearchReferences($limit: Int!, $nextToken: String, $filter: ModelReferenceFilterInput) {
          listReferences(limit: $limit, nextToken: $nextToken, filter: $filter) {
            items { id lineageId versionNumber versionState title sourceUri curationStatus starRating updatedAt }
            nextToken
          }
        }"""
        result = self.client.graphql(operation, {"limit": limit, "nextToken": nextToken, "filter": {"and": [{"versionState": {"eq": "current"}}, {"title": {"contains": query}}]}})
        page = result.get("listReferences") or {}
        return {"references": [row for row in page.get("items", []) if row], "nextToken": page.get("nextToken")}

    def reference_decide(self, principal: Principal, *, lineageId: str, expectedCurrentVersionId: str,
                         expectedRevision: str, decision: str, note: str | None = None) -> dict:
        self._reference_scope()
        if decision == "reject" and not (note or "").strip():
            raise ValueError("A rejection needs a reason.")
        current = self.reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise ValueError("stale_revision: The Reference changed. Refresh the card and try again.")
        mutation = """mutation AgentReviewReference($referenceId: ID!, $lineageId: ID!, $expectedRevision: String!, $action: String!, $note: String) {
          agentReviewReferenceCuration(referenceId: $referenceId, lineageId: $lineageId, expectedRevision: $expectedRevision, action: $action, note: $note) {
            ok action referenceId status reasonCode
          }
        }"""
        result = self.client.graphql(mutation, {"referenceId": expectedCurrentVersionId, "lineageId": lineageId,
            "expectedRevision": expectedRevision, "action": decision, "note": note})
        answer = result.get("agentReviewReferenceCuration")
        if not isinstance(answer, dict) or not answer.get("ok"):
            raise RuntimeError("The site did not confirm the Reference decision.")
        return {"decision": answer, **self.reference_get(principal, lineageId=lineageId)}

    def reference_star(self, principal: Principal, *, lineageId: str, expectedCurrentVersionId: str,
                       expectedRevision: str, stars: int) -> dict:
        self._reference_scope()
        current = self.reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise ValueError("stale_revision: The Reference changed. Refresh the card and try again.")
        mutation = """mutation AgentReferenceStars($referenceId: ID!, $lineageId: ID!, $stars: Int!, $expectedRevision: String!) {
          agentSetReferenceStars(referenceId: $referenceId, lineageId: $lineageId, stars: $stars, expectedRevision: $expectedRevision) {
            ok referenceId stars status
          }
        }"""
        result = self.client.graphql(mutation, {"referenceId": expectedCurrentVersionId, "lineageId": lineageId,
                                                "stars": stars, "expectedRevision": expectedRevision})
        if not (result.get("agentSetReferenceStars") or {}).get("ok"):
            raise RuntimeError("The site did not confirm the Reference rating.")
        return {"rating": result["agentSetReferenceStars"], **self.reference_get(principal, lineageId=lineageId)}

    def _story_versions(self, lineage_id: str) -> list[dict]:
        from .editorial_context import _check_tenant
        operation = """query StoryVersions($lineageId: ID!, $limit: Int!) {
          listItemsByLineageAndVersion(lineageId: $lineageId, limit: $limit) {
            items { id lineageId versionNumber versionState versionCreatedAt versionCreatedBy changeReason updatedAt tenantId title headline type section stage status bodyMarkus metadata starRating starRevision }
            nextToken
          }
        }"""
        page = self.client.graphql(operation, {"lineageId": lineage_id, "limit": 100}).get("listItemsByLineageAndVersion") or {}
        if page.get("nextToken"):
            raise ValueError("Story has too many versions to resolve safely.")
        rows = [row for row in page.get("items", []) if row and row.get("lineageId") == lineage_id]
        for row in rows:
            _check_tenant(self.client, row)
        return rows

    def story_get(self, principal: Principal, *, lineageId: str, bucket: str | None = None) -> dict:
        if principal.is_operator:
            from .story_commands import operator_story_show

            return operator_story_show(self.client, lineageId, bucket)
        if bucket is not None:
            raise ValueError("Invalid tool arguments.")
        return self._story_current(principal, lineageId=lineageId)

    def _story_current(self, principal: Principal, *, lineageId: str) -> dict:
        rows = [row for row in self._story_versions(lineageId) if row.get("versionState") == "current"]
        if len(rows) != 1:
            raise ValueError("Story has no unambiguous current version.")
        return {"story": _story_fields(rows[0])}

    def story_star(self, principal: Principal, *, lineageId: str, stars: int, expectedCurrentVersionId: str | None = None,
                   expectedRevision: str | None = None, dryRun: bool = False, agent: str | None = None) -> dict:
        import json
        if principal.is_operator:
            from .story_signals import set_story_stars

            return set_story_stars(self.client, lineageId, stars, apply=not dryRun, agent=agent)
        if expectedCurrentVersionId is None or expectedRevision is None or dryRun or agent is not None:
            raise ValueError("Invalid tool arguments.")
        try:
            revision = json.loads(expectedRevision)
            if not isinstance(revision, list) or len(revision) != 2 or not isinstance(revision[0], str) or (revision[1] is not None and not isinstance(revision[1], str)):
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError("Invalid Story revision.") from None
        current = self._story_current(principal, lineageId=lineageId)["story"]
        if current["id"] != expectedCurrentVersionId or current.get("revision") != expectedRevision:
            raise ValueError("stale_revision: The Story changed.")
        query = """mutation AgentStoryStars($itemId: ID!, $lineageId: ID!, $stars: Int!, $expectedUpdatedAt: String!, $expectedStarRevision: String) {
          agentSetItemStars(itemId: $itemId, lineageId: $lineageId, stars: $stars, expectedUpdatedAt: $expectedUpdatedAt, expectedStarRevision: $expectedStarRevision) {
            ok itemId lineageId stars
          }
        }"""
        result = self.client.graphql(query, {"itemId": expectedCurrentVersionId, "lineageId": lineageId, "stars": stars,
                                             "expectedUpdatedAt": revision[0], "expectedStarRevision": revision[1]})
        if not (result.get("agentSetItemStars") or {}).get("ok"):
            raise RuntimeError("The site did not confirm the Story rating.")
        return self._story_current(principal, lineageId=lineageId)

    def story_versions(self, principal: Principal, *, lineageId: str) -> dict:
        rows = self._story_versions(lineageId)
        return {"versions": [_story_fields(row) for row in sorted(rows, key=lambda r: int(r.get("versionNumber") or 0), reverse=True)]}

    def story_evidence(self, principal: Principal, *, lineageId: str, limit: int = 20, nextToken: str | None = None) -> dict:
        self._story_current(principal, lineageId=lineageId)
        if getattr(self.client, "tenant_id", None):
            raise PermissionError("Reference evidence has no tenant ownership key.")
        operation = """query StoryEvidence($subjectStateKey: String!, $limit: Int!, $nextToken: String) {
          listSemanticRelationsBySubjectState(subjectStateKey: $subjectStateKey, limit: $limit, nextToken: $nextToken) {
            items { id predicate objectKind objectLineageId metadata }
            nextToken
          }
        }"""
        page = (self.client.graphql(operation, {"subjectStateKey": f"item#{lineageId}#current", "limit": limit, "nextToken": nextToken}).get("listSemanticRelationsBySubjectState") or {})
        import json
        evidence = []
        for relation in page.get("items", []):
            if not relation or relation.get("predicate") != "uses_evidence" or relation.get("objectKind") != "reference":
                continue
            metadata = relation.get("metadata") or {}
            if isinstance(metadata, str):
                metadata = json.loads(metadata)
            evidence.append({"relationId": relation["id"], "referenceLineageId": relation.get("objectLineageId"),
                             "role": metadata.get("role", "consulted"), "note": metadata.get("note"), "citationKey": metadata.get("citationKey")})
        return {"evidence": evidence, "nextToken": page.get("nextToken")}

    def story_search(self, principal: Principal, *, query: str, limit: int = 20, nextToken: str | None = None) -> dict:
        filters: list[dict] = [{"title": {"contains": query}}, {"versionState": {"eq": "current"}}]
        tenant = getattr(self.client, "tenant_id", None)
        if tenant:
            filters.append({"tenantId": {"eq": tenant}})
        operation = """query SearchStories($limit: Int!, $nextToken: String, $filter: ModelItemFilterInput) {
          listItems(limit: $limit, nextToken: $nextToken, filter: $filter) {
            items { id lineageId versionNumber versionState updatedAt tenantId type title headline stage status starRating starRevision }
            nextToken
          }
        }"""
        page = (self.client.graphql(operation, {"limit": limit, "nextToken": nextToken, "filter": {"and": filters}}).get("listItems") or {})
        from .content_item_lifecycle import is_story_item_type
        from .editorial_context import _check_tenant
        rows = []
        for row in page.get("items", []):
            if row and is_story_item_type(row.get("type") or ""):
                _check_tenant(self.client, row)
                rows.append(_story_fields(row))
        return {"stories": rows, "nextToken": page.get("nextToken")}

    def story_next(self, principal: Principal, *, lineageId: str) -> dict:
        if principal.is_operator:
            from .story_commands import operator_story_next

            return operator_story_next(self.client, lineageId)
        from .newsroom_process import _metadata_of, assess
        rows = [row for row in self._story_versions(lineageId) if row.get("versionState") == "current"]
        if len(rows) != 1:
            raise ValueError("Story has no unambiguous current version.")
        current = rows[0]
        facts = {"lineage": lineageId, "stage": current.get("stage") or "idea", "versionId": current["id"],
                 "versionNumber": int(current.get("versionNumber") or 1), "body": current.get("bodyMarkus") or "",
                 "metadata": _metadata_of(current), "assignments": [], "assignmentsUnknown": True,
                 "checkRun": None, "checkRunError": True}
        return {"procedure": assess(facts)}

    def _assignment(self, row: dict) -> dict:
        return {key: row[key] for key in ("id", "itemLineageId", "title", "status", "assignmentTypeKey", "priority", "summary", "createdAt", "updatedAt") if key in row}

    def assignment_get(self, principal: Principal, *, id: str) -> dict:
        if principal.is_operator:
            from .assignments_commands import operator_assignment_show

            return operator_assignment_show(self.client, id)
        if getattr(self.client, "tenant_id", None):
            raise PermissionError("Assignments lack a tenant ownership key.")
        row = self.client.get_record("Assignment", id)
        if row is None or not row.get("itemLineageId"):
            raise ValueError("Assignment has no scoped Story.")
        self._story_current(principal, lineageId=row["itemLineageId"])
        return {"assignment": self._assignment(row)}

    def assignments_list(self, principal: Principal, *, storyLineageId: str | None = None, limit: int = 20, nextToken: str | None = None,
                         queue: str | None = None, status: str | None = None, type: str | None = None, section: str | None = None) -> dict:
        if principal.is_operator and storyLineageId is None:
            from .assignments_commands import operator_assignments_list

            return operator_assignments_list(self.client, queue=queue, status=status, assignment_type=type, section=section)
        if storyLineageId is None or any(value is not None for value in (queue, status, type, section)):
            raise ValueError("Invalid tool arguments.")
        self._story_current(principal, lineageId=storyLineageId)
        if getattr(self.client, "tenant_id", None):
            raise PermissionError("Assignment indexes lack a tenant ownership key.")
        operation = """query StoryAssignments($itemLineageId: ID!, $limit: Int!, $nextToken: String) {
          listAssignmentsByItemLineageAndCreatedAt(itemLineageId: $itemLineageId, limit: $limit, nextToken: $nextToken) {
            items { id itemLineageId title status assignmentTypeKey priority summary createdAt updatedAt }
            nextToken
          }
        }"""
        page = (self.client.graphql(operation, {"itemLineageId": storyLineageId, "limit": limit, "nextToken": nextToken}).get("listAssignmentsByItemLineageAndCreatedAt") or {})
        return {"assignments": [self._assignment(row) for row in page.get("items", []) if row and row.get("itemLineageId") == storyLineageId], "nextToken": page.get("nextToken")}

    def concept_get(self, principal: Principal, *, id: str) -> dict:
        self._reference_scope()  # SemanticNode, like Reference, has no tenant key.
        page = self._concept_page({"and": [{"lineageId": {"eq": id}}, {"versionState": {"eq": "current"}}]}, 100, None)
        if page.get("nextToken") or len(page.get("items", [])) != 1:
            raise ValueError("Concept has no unambiguous current version.")
        return {"concept": page["items"][0]}

    def _concept_page(self, filter_: dict, limit: int, token: str | None) -> dict:
        operation = """query Concepts($limit: Int!, $nextToken: String, $filter: ModelSemanticNodeFilterInput) {
          listSemanticNodes(limit: $limit, nextToken: $nextToken, filter: $filter) {
            items { id lineageId versionNumber versionState nodeKey nodeKind displayName status updatedAt }
            nextToken
          }
        }"""
        return self.client.graphql(operation, {"limit": limit, "nextToken": token, "filter": filter_}).get("listSemanticNodes") or {}

    def concept_search(self, principal: Principal, *, query: str, limit: int = 20, nextToken: str | None = None) -> dict:
        self._reference_scope()
        page = self._concept_page({"and": [{"displayName": {"contains": query}}, {"versionState": {"eq": "current"}}]}, limit, nextToken)
        return {"concepts": [row for row in page.get("items", []) if row], "nextToken": page.get("nextToken")}

    def _scope_review(self, principal: Principal, row: dict) -> dict:
        from .review_requests import read_review
        review = read_review(row)
        subject = review.get("subject") or {}
        if not isinstance(subject, dict):
            raise ValueError("Review subject is invalid.")
        if getattr(self.client, "tenant_id", None):
            if subject.get("type") != "story" or not subject.get("id"):
                raise PermissionError("Review has no scoped Story.")
            self._story_current(principal, lineageId=subject["id"])
        return {key: review[key] for key in ("id", "subject", "mode", "reason", "ask", "raisedBy", "raisedAt", "deadline", "state", "answer", "updatedAt", "outcome")}

    def review_get(self, principal: Principal, *, id: str) -> dict:
        if principal.is_operator:
            from .review_requests import get_review

            return {"review": get_review(self.client, id)}
        if getattr(self.client, "tenant_id", None):
            raise PermissionError("Reviews lack a tenant ownership key.")
        row = self.client.get_record("ReviewRequest", id)
        if not row:
            raise ValueError("Review not found.")
        return {"review": self._scope_review(principal, row)}

    def review_answer(self, principal: Principal, *, id: str, decision: str, expectedRevision: str | None = None,
                      feedback: str | None = None, steer: str | None = None) -> dict:
        if principal.is_operator:
            from .review_requests import operator_review_answer

            return operator_review_answer(self.client, id, decision=decision, feedback=feedback, steer=steer)
        if expectedRevision is None:
            raise ValueError("Invalid tool arguments.")
        if getattr(self.client, "tenant_id", None):
            raise PermissionError("Reviews lack a tenant ownership key.")
        from .review_requests import answer_review
        from .operator_errors import GraphQLRequestError
        client = self.client

        class ConditionalReviewClient:
            def get_record(self, model: str, record_id: str):
                return client.get_record(model, record_id)

            def update_record(self, model: str, payload: dict):
                if model != "ReviewRequest" or payload.get("id") != id:
                    raise ValueError("Unexpected review update.")
                operation = """mutation ConditionalReview($input: UpdateReviewRequestInput!, $condition: ModelReviewRequestConditionInput) {
                  updateReviewRequest(input: $input, condition: $condition) { id }
                }"""
                try:
                    result = client.graphql(operation, {"input": payload, "condition": {
                        "state": {"eq": "open"}, "updatedAt": {"eq": expectedRevision}}})
                except GraphQLRequestError as error:
                    if "ConditionalCheckFailed" in str(error):
                        raise ValueError("stale_revision: The review changed.") from error
                    raise
                if not result.get("updateReviewRequest"):
                    raise ValueError("stale_revision: The review changed.")

        row = client.get_record("ReviewRequest", id)
        if not row or row.get("state") != "open" or row.get("updatedAt") != expectedRevision:
            raise ValueError("stale_revision: The review changed.")
        self._scope_review(principal, row)
        from .publish_gate import RAISED_BY as PUBLISH_GATE_RAISER
        if row.get("raisedBy") == PUBLISH_GATE_RAISER:
            raise PermissionError("Publish approval requires a person.")
        result = answer_review(ConditionalReviewClient(), id, decision=decision, by=f"agent:{principal.subject}", feedback=feedback, steer=steer, roles=["editor"])
        return {"review": {key: result[key] for key in ("id", "subject", "mode", "reason", "ask", "raisedBy", "raisedAt", "deadline", "state", "answer", "updatedAt", "outcome")}}

    def reviews_list(self, principal: Principal, *, subjectType: str | None = None, subjectId: str | None = None, state: str | None = None, mode: str | None = None,
                     limit: int = 20, nextToken: str | None = None, raisedBy: str | None = None) -> dict:
        if principal.is_operator:
            from .review_requests import operator_reviews_list

            return operator_reviews_list(self.client, state=state, mode=mode, raised_by=raisedBy, subject_type=subjectType, subject_id=subjectId)
        if subjectType is None or subjectId is None or raisedBy is not None:
            raise ValueError("Invalid tool arguments.")
        if getattr(self.client, "tenant_id", None):
            raise PermissionError("Reviews lack a tenant ownership key.")
        from .review_requests import STATES, read_review, rows_in_state
        if state is not None and state not in STATES:
            raise ValueError("Invalid tool arguments.")
        # Read from the state index, each state's partition when none is named; nextToken is how many matching rows were already returned.
        offset = int(nextToken) if nextToken and nextToken.isdigit() else 0
        def about_the_subject(row: dict) -> bool:
            subject = read_review(row).get("subject")
            return isinstance(subject, dict) and subject.get("type") == subjectType and subject.get("id") == subjectId

        matching = [row for named in ((state,) if state else STATES) for row in rows_in_state(self.client, named)
                    if (mode is None or row.get("mode") == mode) and about_the_subject(row)]
        matching.sort(key=lambda row: str(row.get("raisedAt") or ""), reverse=True)
        page = matching[offset:offset + limit]
        following = str(offset + limit) if offset + limit < len(matching) else None
        return {"reviews": [self._scope_review(principal, row) for row in page], "nextToken": following}


class ReaderSteeringInvoke:
    """Invoke the site's existing reader function using an injected Lambda client."""

    def __init__(self, client: Any, function_name: str, publication: str):
        if not function_name or not publication:
            raise ValueError("Reader function and publication are required.")
        self.client, self.function_name, self.publication = client, function_name, publication

    def __call__(self, event: dict) -> dict:
        import json
        response = self.client.invoke(FunctionName=self.function_name, InvocationType="RequestResponse",
                                      Payload=json.dumps({**event, "publication": self.publication}).encode())
        if response.get("FunctionError"):
            raise RuntimeError("Reader Steering failed.")
        result = json.loads(response["Payload"].read())
        if not isinstance(result, dict) or not isinstance(result.get("statusCode"), int):
            raise RuntimeError("Reader Steering returned an invalid response.")
        return result
