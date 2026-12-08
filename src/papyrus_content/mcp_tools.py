"""Typed site-tool boundary. Authentication and transactional writes belong to the site adapter.

The adapter is bound to one verified request, not a process-wide credential. Conditional
writes must be implemented atomically by that adapter; this module never emulates them
with a read followed by an unconditional update.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from .reference_policy import REFERENCE_REJECTION_REASON_CODES


@dataclass(frozen=True)
class Principal:
    kind: str
    subject: str
    site_subject: str | None = None
    is_agent: bool = False
    delegated_by: str | None = None
    is_operator: bool = False


from .command_grammar import CommandLineError, Guide, Help, Run, parse_command, tokenize, usage_line
from .command_registry import BY_TOOL_NAME, EDITORIAL, GRAMMAR, GROUPS, REGISTRY, STAFF, Verb
from .grammar_help import guide_topic, guide_topics, render_help


class ToolError(ValueError):
    """A tool failure whose code and message are safe to show an agent verbatim (PPY-f8ebe1): written here, never taken from a library or the site API.

    ``code`` is one of not_found, invalid_argument or stale_revision; a refusal is ``ToolForbidden``. A plain ``ValueError`` from deeper code is still
    reported, but only as a generic invalid request, because its text is not known to be safe."""
    code = "invalid_argument"

    def __init__(self, message: str, field: str | None = None):
        super().__init__(message)
        self.message, self.field = message, field


class InvalidArgument(ToolError):
    code = "invalid_argument"


class NotFound(ToolError):
    code = "not_found"


class Unavailable(ToolError):
    code = "unavailable"


class StaleRevision(ToolError):
    code = "stale_revision"

    def __init__(self, message: str):
        super().__init__(f"stale_revision: {message}")
        self.message = message


class ToolForbidden(PermissionError):
    """A refusal with a message written in this module, safe to show an agent."""


def _shown(value: Any) -> str:
    """An argument echoed in a message: short and on one line, so it cannot carry a payload."""
    text = " ".join(str(value).split())
    return repr(text if len(text) <= 80 else text[:77] + "...")


#: How long one search may read before it stops and hands back a continuation token (seconds). The mcp-tools Lambda times out at 25 seconds
#: (amplify/mcp-tools/resource.ts); a search that finds nothing would otherwise read every row the site holds (PPY-cda09c).
SEARCH_SCAN_BUDGET_SECONDS = 10.0
_PARTIAL_NOTE = "The search stopped before it had read every {what}; call again with this nextToken to keep searching older ones."

#: What a Reference card carries so an agent can call the write tools: ``id`` is the expectedCurrentVersionId, ``updatedAt`` (also ``revision``) is the
#: expectedRevision, and the Cyclotron's prediction says how likely the newsroom is to accept it (PPY-f02343).
REFERENCE_FIELDS = ("id lineageId tenantId versionNumber versionState title sourceUri curationStatus starRating updatedAt "
                    "predictedAcceptProbability predictionDecidedAt")


def _reference_card(row: dict) -> dict:
    return {**row, "revision": row["updatedAt"]} if row.get("updatedAt") else dict(row)


_VERSION_KEYS = ("id", "lineageId", "versionNumber", "versionState", "versionCreatedAt", "versionCreatedBy", "changeReason", "updatedAt", "title", "headline",
                 "type", "section", "stage", "status", "starRating")


def _revision(row: dict) -> str | None:
    import json
    return json.dumps([row["updatedAt"], row.get("starRevision")], separators=(",", ":")) if row.get("updatedAt") else None


def _version_fields(row: dict) -> dict:
    """What a version listing carries: who saved it, when, why, and where it stood; never its text (PPY-d0e24e)."""
    result = {key: row[key] for key in _VERSION_KEYS if key in row}
    if _revision(row):
        result["revision"] = _revision(row)
    return result


def _editorial_fields(row: dict) -> dict:
    """The editorial metadata an editor or agent reads before deciding anything about a Story (PPY-08e5a6): its address, dek, subtitle, blurb, authors, front matter."""
    from .item_front_matter import dek_from_front_matter, front_matter, parse_object

    front = front_matter(row)
    text = parse_object(row.get("metadata")).get("frontMatterYaml")
    authors = front.get("authors") or front.get("author") or front.get("byline") or row.get("byline")
    if isinstance(authors, str):
        authors = [authors]
    fields = {"slug": row.get("slug"), "section": row.get("section"), "publishedAt": row.get("publishedAt"),
              "dek": row.get("deck") or dek_from_front_matter(front), "subtitle": front.get("subtitle"), "blurb": front.get("blurb"),
              "authors": authors or [], "frontMatter": text if isinstance(text, str) and text.strip() else None}
    if row.get("slug"):
        # The site's URL style may add a trailing slash or `.html`; the section and slug are what identify the page.
        fields["urlPath"] = f"/{row['section']}/{row['slug']}" if row.get("section") else f"/{row['slug']}"
    return fields


def _story_fields(row: dict) -> dict:
    """The card of one Story version: its metadata, editorial metadata and text."""
    result = _version_fields(row)
    if "bodyMarkus" in row:
        result["bodyMarkus"] = row["bodyMarkus"]
    return {**result, **_editorial_fields(row)}


def _story_summary(row: dict, matched: list[str]) -> dict:
    """One search hit: enough to choose a Story, without its text."""
    keys = ("id", "lineageId", "versionNumber", "type", "section", "slug", "stage", "status", "title", "headline", "publishedAt", "updatedAt", "starRating", "language")
    result = {key: row[key] for key in keys if key in row}
    result["blurb"] = _editorial_fields(row)["blurb"]
    if _revision(row):
        result["revision"] = _revision(row)
    return {**result, "matchedIn": matched}


def list_tools(principal: Principal, *, staff: Any = None, reader: Callable[[dict], dict] | None = None) -> list[dict[str, Any]]:
    _identity(principal)
    tools = [{"name": command.tool_name, "description": command.description, "inputSchema": command.input_schema}
             for command in REGISTRY if command.audience == principal.kind and command.named_tool  # CLI front end: grammar-only commands are no named tools
             and ((command.audience == "reader" and reader is not None)
                  or (command.audience == STAFF and callable(getattr(staff, command.handler, None)) and command.tool_name in getattr(staff, "available_tools", ())))]
    if principal.kind == "staff" and getattr(staff, "unified_tools", False):
        tools += _unified_definitions(staff)
    return tools


def _identity(principal: Principal) -> None:
    if principal.kind not in ("staff", "reader") or not principal.subject:
        raise ToolForbidden("A verified site identity is required.")
    if principal.kind == "reader" and not principal.site_subject:
        raise ToolForbidden("A verified site subject is required.")


def _range_hint(rule: dict) -> str:
    if "minimum" in rule and "maximum" in rule:
        return f" (a whole number from {rule['minimum']} to {rule['maximum']})"
    return ""


def _validate(schema: dict, args: Any) -> None:
    if not isinstance(args, dict):
        raise InvalidArgument("Invalid tool arguments: expected an object of named arguments.")
    unknown = sorted(set(args) - set(schema["properties"]))
    if unknown:
        raise InvalidArgument(f"Unknown argument: {_shown(unknown[0])}. This tool accepts: {', '.join(sorted(schema['properties']))}.", field=str(unknown[0])[:64])
    missing = [name for name in schema["required"] if name not in args]
    if missing:
        raise InvalidArgument(f"Missing required argument: {missing[0]}.", field=missing[0])
    for key, value in args.items():
        rule = schema["properties"][key]
        kind = rule["type"]
        if ((kind == "string" and (not isinstance(value, str) or len(value) < rule.get("minLength", 0)))
            or (kind == "integer" and (type(value) is not int or value < rule.get("minimum", value) or value > rule.get("maximum", value)))
            or (kind == "object" and not isinstance(value, dict))
            or (kind == "boolean" and type(value) is not bool)
            or ("enum" in rule and value not in rule["enum"])):
            raise InvalidArgument(f"Invalid argument: {key}{_range_hint(rule)}.", field=key)


def call_tool(principal: Principal, name: str, arguments: dict, *, staff: Any,
              reader: Callable[[dict], dict] | None = None, via_grammar: bool = False) -> dict:
    """Dispatch to authenticated site operations; writes must enforce their own conditions.

    ``staff`` implements named operations, including atomic conditional writes and the
    existing publishing/review gates. It must preserve the supplied principal's authority.
    ``reader`` invokes the site's existing Reader Steering handler, including its policy.
    """
    _identity(principal)
    if name in UNIFIED_TOOLS:
        if principal.kind != "staff" or not getattr(staff, "unified_tools", False):
            raise ToolForbidden("Tool is unavailable to this identity.")
        return call_unified_tool(principal, name, arguments, staff=staff)
    command = BY_TOOL_NAME.get(name)
    if command is None or command.audience != principal.kind or not (command.named_tool or via_grammar):   # CLI front end: grammar-only commands run by verb only
        raise ToolForbidden("Tool is unavailable to this identity.")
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
from .navigation_commands import StaffNavigation   # CLI front end (PPY-6326a5 slice): sites list and today
from .mcp_reference_curation import StaffReferenceCuration   # references and knowledge (PPY-617c64, PPY-08bb30)
from .mcp_knowledge import StaffKnowledge


class StaffReads(
    StaffStoryWrites,
    StaffNavigation,
    StaffReferenceCuration,
    StaffKnowledge,
):
    """Read through the same scoped GraphQL client used by the operator library."""

    available_tools = frozenset(command.tool_name for command in REGISTRY if command.audience == STAFF)
    # The papyrus and papyrus_write tools are offered only when the site turns them on (PAPYRUS_MCP_UNIFIED_TOOLS); site_names are the names --site may use.
    unified_tools = False
    site_names: frozenset[str] = frozenset()

    def __init__(self, client: Any, *, single_publication: bool = False):
        self.client = client
        # The backend's own declaration that it serves one publication (PAPYRUS_SINGLE_PUBLICATION_BACKEND=true, docs/multi-tenancy.md).
        self.single_publication = single_publication
        # The wall-clock budget of one search and the clock it is read from (both replaceable for tests).
        self.scan_budget = SEARCH_SCAN_BUDGET_SECONDS
        self.clock = time.monotonic

    def _reference_scope(self) -> None:
        # Knowledge rows carry no tenant authorization. A tenant-scoped backend establishes ownership only by declaring that it
        # serves one publication; a shared backend never does.
        if getattr(self.client, "tenant_id", None) and not self.single_publication:
            raise ToolForbidden("References are unavailable without a tenant ownership key.")

    def _reference_belongs(self, row: dict) -> None:
        """A row stamped for another tenant is never this backend's, whatever the declaration says."""
        tenant = getattr(self.client, "tenant_id", None)
        stamped = row.get("tenantId")
        if tenant and stamped and stamped != tenant:
            raise ToolForbidden("The Reference belongs to another publication.")

    def reference_get(self, principal: Principal, *, lineageId: str) -> dict:
        self._reference_scope()
        query = """query CurrentReference($lineageId: ID!, $limit: Int!) {
          listReferencesByLineageAndVersion(lineageId: $lineageId, limit: $limit) {
            items { %s }
            nextToken
          }
        }""" % REFERENCE_FIELDS
        result = self.client.graphql(query, {"lineageId": lineageId, "limit": 100})
        page = result.get("listReferencesByLineageAndVersion") or {}
        if page.get("nextToken"):
            raise ValueError("Reference has too many versions to resolve safely.")
        rows = [r for r in page.get("items", []) if r and r.get("lineageId") == lineageId and r.get("versionState") == "current"]
        if len(rows) != 1 or not rows[0].get("updatedAt"):
            raise NotFound(f"Reference {_shown(lineageId)} was not found, or has no single current version.")
        self._reference_belongs(rows[0])
        return {"reference": _reference_card(rows[0])}

    def reference_search(self, principal: Principal, *, query: str, limit: int | None = None, nextToken: str | None = None,
                         show: str | None = None, cursor: str | None = None) -> dict:
        if principal.is_operator:
            from .references_search_cli import operator_reference_search

            if nextToken is not None:
                raise InvalidArgument("Invalid argument: nextToken. Use --cursor to continue a References search.", field="nextToken")
            return operator_reference_search(self.client, query=query, show=show, limit=limit, cursor=cursor)
        limit = limit or 20
        self._reference_scope()
        operation = """query SearchReferences($limit: Int!, $nextToken: String, $filter: ModelReferenceFilterInput) {
          listReferences(limit: $limit, nextToken: $nextToken, filter: $filter) {
            items { %s }
            nextToken
          }
        }""" % REFERENCE_FIELDS
        tenant = getattr(self.client, "tenant_id", None) or None
        needle = query.casefold()
        page_token, skip = self._reference_cursor(nextToken)
        started = self.clock()
        matches: list[dict] = []
        while True:
            # The filter keeps only current versions; the phrase is matched here, in any letter case, in the title and the address (a `contains`
            # filter is case-sensitive and a filtered page can come back empty while more rows remain).
            result = self.client.graphql(operation, {"limit": 100, "nextToken": page_token, "filter": {"versionState": {"eq": "current"}}})
            page = result.get("listReferences") or {}
            items = page.get("items") or []
            for index in range(skip, len(items)):
                row = items[index]
                if not row or (tenant and row.get("tenantId") and row["tenantId"] != tenant):
                    continue
                if needle not in str(row.get("title") or "").casefold() and needle not in str(row.get("sourceUri") or "").casefold():
                    continue
                if len(matches) == limit:
                    # One match beyond the page: resume at this row of this page.
                    return {"references": matches, "nextToken": self._reference_token(page_token, index)}
                matches.append(_reference_card(row))
            skip = 0
            page_token = page.get("nextToken")
            if not page_token:
                return {"references": matches, "nextToken": None}
            if self.clock() - started >= self.scan_budget:
                return {"references": matches, "nextToken": self._reference_token(page_token, 0), "partial": True,
                        "note": _PARTIAL_NOTE.format(what="Reference")}

    @staticmethod
    def _reference_token(page_token: str | None, offset: int) -> str:
        import json
        return json.dumps([page_token, offset], separators=(",", ":"))

    @staticmethod
    def _reference_cursor(token: str | None) -> tuple[str | None, int]:
        import json
        if token is None:
            return None, 0
        try:
            page_token, offset = json.loads(token)
            if (page_token is None or isinstance(page_token, str)) and isinstance(offset, int) and offset >= 0:
                return page_token, offset
        except (TypeError, ValueError):
            pass
        raise InvalidArgument("Invalid argument: nextToken.", field="nextToken")

    def reference_decide(self, principal: Principal, *, lineageId: str, expectedCurrentVersionId: str,
                         expectedRevision: str, decision: str, note: str | None = None, reasonCode: str | None = None) -> dict:
        self._reference_scope()
        if decision == "reject" and not (note or "").strip():
            raise InvalidArgument("Invalid argument: note. A rejection needs a reason.", field="note")
        if reasonCode is not None and reasonCode not in REFERENCE_REJECTION_REASON_CODES:
            raise InvalidArgument(f"Invalid argument: reasonCode. Use one of: {', '.join(sorted(REFERENCE_REJECTION_REASON_CODES))}.", field="reasonCode")
        current = self.reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise StaleRevision("The Reference changed. Refresh the card and try again.")
        mutation = """mutation AgentReviewReference($referenceId: ID!, $lineageId: ID!, $expectedRevision: String!, $action: String!, $note: String, $reasonCode: String) {
          agentReviewReferenceCuration(referenceId: $referenceId, lineageId: $lineageId, expectedRevision: $expectedRevision, action: $action, note: $note, reasonCode: $reasonCode) {
            ok action referenceId status reasonCode
          }
        }"""
        result = self.client.graphql(mutation, {"referenceId": expectedCurrentVersionId, "lineageId": lineageId,
            "expectedRevision": expectedRevision, "action": decision, "note": note, "reasonCode": reasonCode})
        answer = result.get("agentReviewReferenceCuration")
        if not isinstance(answer, dict) or not answer.get("ok"):
            raise RuntimeError("The site did not confirm the Reference decision.")
        return {"decision": answer, **self.reference_get(principal, lineageId=lineageId)}

    def reference_star(self, principal: Principal, *, lineageId: str, expectedCurrentVersionId: str,
                       expectedRevision: str, stars: int) -> dict:
        self._reference_scope()
        current = self.reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise StaleRevision("The Reference changed. Refresh the card and try again.")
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
            items { id lineageId versionNumber versionState versionCreatedAt versionCreatedBy changeReason updatedAt publishedAt tenantId slug title headline deck byline type section stage status bodyMarkus metadata starRating starRevision starRatedBy starRatedAt }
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

    def story_get(self, principal: Principal, *, lineageId: str, bucket: str | None = None, version: int | None = None) -> dict:
        if principal.is_operator:
            from .story_commands import operator_story_show

            if version is not None:
                raise InvalidArgument("Invalid argument: version. On the command line, read a saved version with stories versions.", field="version")
            return operator_story_show(self.client, lineageId, bucket)
        if bucket is not None:
            raise InvalidArgument("Invalid argument: bucket. It is only available on the command line.", field="bucket")
        if version is not None:
            # A saved version's text, on demand: stories_versions lists them without it (PPY-d0e24e).
            rows = [row for row in self._story_versions(lineageId) if int(row.get("versionNumber") or 0) == version]
            if not rows:
                raise NotFound(f"Version {version} of Story {_shown(lineageId)} was not found.")
            return {"story": _story_fields(rows[0])}
        story = self._story_current(principal, lineageId=lineageId)
        links = self._story_links(lineageId)
        return {"story": {**story["story"], **links}}

    def _story_links(self, lineage_id: str) -> dict:
        """The References and Concepts linked to a Story. Both models carry no tenant key, so they are read only where References are (``_reference_scope``)."""
        try:
            self._reference_scope()
        except ToolForbidden:
            return {"links": None, "linksNote": "Linked References and Concepts are not available on a backend shared between publications."}
        operation = """query StoryLinks($subjectStateKey: String!, $limit: Int!, $nextToken: String) {
          listSemanticRelationsBySubjectState(subjectStateKey: $subjectStateKey, limit: $limit, nextToken: $nextToken) {
            items { id predicate objectKind objectLineageId metadata }
            nextToken
          }
        }"""
        relations, token = [], None
        while True:
            page = self.client.graphql(operation, {"subjectStateKey": f"item#{lineage_id}#current", "limit": 100, "nextToken": token}).get("listSemanticRelationsBySubjectState") or {}
            relations.extend(row for row in page.get("items", []) if row)
            token = page.get("nextToken")
            if not token:
                break
        import json
        from .concept_link_predicates import CONCEPT_LINK_PREDICATES
        references, concepts = [], []
        for relation in relations:
            metadata = relation.get("metadata") or {}
            if isinstance(metadata, str):
                metadata = json.loads(metadata) if metadata else {}
            target = relation.get("objectLineageId")
            if relation.get("predicate") == "uses_evidence" and relation.get("objectKind") == "reference":
                try:
                    title = self.reference_get(Principal("staff", "links"), lineageId=target)["reference"].get("title")
                except NotFound:
                    title = None   # the link names a Reference that no longer has a current version: listed by id
                references.append({"referenceLineageId": target, "title": title, "role": metadata.get("role", "consulted"), "citationKey": metadata.get("citationKey")})
            elif relation.get("objectKind") == "semanticNode" and relation.get("predicate") in CONCEPT_LINK_PREDICATES:
                page = self._concept_page({"and": [{"lineageId": {"eq": target}}, {"versionState": {"eq": "current"}}]}, 100, None)
                node = next(iter(page.get("items", [])), None) or {}
                concepts.append({"conceptLineageId": target, "name": node.get("displayName"), "kind": node.get("nodeKind"), "relation": relation["predicate"]})
        return {"links": {"references": references, "concepts": concepts}}

    def _story_current(self, principal: Principal, *, lineageId: str) -> dict:
        rows = [row for row in self._story_versions(lineageId) if row.get("versionState") == "current"]
        if not rows:
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        if len(rows) != 1:
            raise ValueError("Story has no unambiguous current version.")
        return {"story": _story_fields(rows[0])}

    def story_star(self, principal: Principal, *, lineageId: str, stars: int, expectedCurrentVersionId: str | None = None,
                   expectedRevision: str | None = None, dryRun: bool = False, agent: str | None = None) -> dict:
        import json
        if principal.is_operator:
            from .story_signals import set_story_stars

            return set_story_stars(self.client, lineageId, stars, apply=not dryRun, agent=agent)
        for name, missing in (("expectedCurrentVersionId", expectedCurrentVersionId is None), ("expectedRevision", expectedRevision is None)):
            if missing:
                raise InvalidArgument(f"Missing required argument: {name}.", field=name)
        for name, given in (("dryRun", dryRun), ("agent", agent is not None)):
            if given:
                raise InvalidArgument(f"Invalid argument: {name}. It is only available on the command line.", field=name)
        try:
            revision = json.loads(expectedRevision)
            if not isinstance(revision, list) or len(revision) != 2 or not isinstance(revision[0], str) or (revision[1] is not None and not isinstance(revision[1], str)):
                raise ValueError()
        except (ValueError, TypeError):
            raise InvalidArgument("Invalid argument: expectedRevision. Pass the revision exactly as stories_show returned it.", field="expectedRevision") from None
        current = self._story_current(principal, lineageId=lineageId)["story"]
        if current["id"] != expectedCurrentVersionId or current.get("revision") != expectedRevision:
            raise StaleRevision("The Story changed. Read it again and retry with the new revision.")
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
        if not rows:
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        return {"versions": [_version_fields(row) for row in sorted(rows, key=lambda r: int(r.get("versionNumber") or 0), reverse=True)],
                "note": "Metadata only. Read one version's text with stories_show and its version number."}

    def story_evidence(self, principal: Principal, *, lineageId: str, limit: int = 20, nextToken: str | None = None) -> dict:
        self._story_current(principal, lineageId=lineageId)
        if getattr(self.client, "tenant_id", None):
            raise ToolForbidden("Reference evidence has no tenant ownership key.")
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

    def story_search(self, principal: Principal, *, query: str, limit: int = 20, nextToken: str | None = None, includeInactive: bool = False,
                     language: str | None = None) -> dict:
        """Current Stories whose title, headline, dek, subtitle, blurb or text contain the phrase (any case), newest change first (PPY-7653f5).

        Reads the version-state index newest first and filters here, page after page, until ``limit`` matches are in hand or the Stories run out: a page is
        never returned empty while a match remains. Spiked and retired Stories are left out unless ``includeInactive``. Translations (rows with a
        ``sourceLineageId``) are left out unless ``language`` names their language, or is ``all`` (PPY-54a87e); a language code returns the Stories written
        in it, the originals included when it is theirs. The continuation token is the change time of the last Story returned, so the next page starts
        below it. A search that runs past its time budget stops with ``partial: true`` and a token at the last row read (PPY-cda09c)."""
        from .content_item_lifecycle import RETIRED_STAGE, is_story_item_type
        tenant = getattr(self.client, "tenant_id", None) or None
        if nextToken is not None and not isinstance(nextToken, str):
            raise InvalidArgument("Invalid argument: nextToken.", field="nextToken")
        if language is not None and (not isinstance(language, str) or not language.strip()):
            raise InvalidArgument("Invalid argument: language.", field="language")
        wanted = language.strip().casefold() if language else None
        needle = query.casefold()
        found: list[tuple[dict, list[str]]] = []
        more = False
        scanned: str | None = nextToken or None   # change time of the last row fully read: the next search starts below it
        started = self.clock()
        for row in self.client.iterate_newest_first("itemSearchFieldsByVersionState", "current", page_size=50, sort_before=nextToken or None):
            if scanned != (nextToken or None) and self.clock() - started >= self.scan_budget:
                return {"stories": [_story_summary(r, m) for r, m in found], "nextToken": scanned, "partial": True,
                        "note": _PARTIAL_NOTE.format(what="Story")}
            updated = row.get("updatedAt")
            if (row.get("tenantId") or None) != tenant or not is_story_item_type(row.get("type") or ""):
                scanned = updated or scanned
                continue
            if not includeInactive and row.get("stage") in ("spiked", RETIRED_STAGE):
                scanned = updated or scanned
                continue
            if wanted is None and row.get("sourceLineageId"):
                scanned = updated or scanned
                continue
            if wanted not in (None, "all") and str(row.get("language") or "").casefold() != wanted:
                scanned = updated or scanned
                continue
            editorial = _editorial_fields(row)
            matched = [name for name, text in (("title", row.get("title")), ("headline", row.get("headline")), ("subtitle", editorial["subtitle"]),
                                               ("blurb", editorial["blurb"]), ("dek", editorial["dek"]), ("body", row.get("bodyMarkus")))
                       if isinstance(text, str) and needle in text.casefold()]
            if not matched:
                scanned = updated or scanned
                continue
            if len(found) == limit:
                more = True   # one match beyond the page: there is a next page
                break
            found.append((row, matched))
            scanned = updated or scanned
        return {"stories": [_story_summary(row, matched) for row, matched in found],
                "nextToken": found[-1][0]["updatedAt"] if more else None}

    #: The MCP tool that does what a procedure step asks, where there is one. Any other step is done by a person or on the Papyrus command line.
    _STEP_TOOLS = {"draft": "stories_save-draft", "rated": "stories_set-stars", "publish": "stories_request-publish"}

    def story_next(self, principal: Principal, *, lineageId: str, verbose: bool = False) -> dict:
        if principal.is_operator:
            from .story_commands import operator_story_next

            return operator_story_next(self.client, lineageId)
        from .item_stars import item_stars
        from .newsroom_process import _metadata_of, assess
        rows = [row for row in self._story_versions(lineageId) if row.get("versionState") == "current"]
        if not rows:
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        if len(rows) != 1:
            raise ValueError("Story has no unambiguous current version.")
        current = rows[0]
        # Over MCP only the Story's own rating is known. A rating counts when a person recorded it (story_rating.rating_evidence).
        rating = {"required": True, "stars": item_stars(current), "ratedBy": str(current.get("starRatedBy") or "").strip(), "ratedAt": str(current.get("starRatedAt") or "")}
        facts = {"lineage": lineageId, "stage": current.get("stage") or "idea", "versionId": current["id"],
                 "versionNumber": int(current.get("versionNumber") or 1), "body": current.get("bodyMarkus") or "",
                 "metadata": _metadata_of(current), "assignments": [], "assignmentsUnknown": True,
                 "checkRun": None, "checkRunError": True, "rating": rating}
        assessment = assess(facts)
        offered = getattr(self, "available_tools", ())

        def brief(row: dict) -> dict:
            tool = self._STEP_TOOLS.get(row["key"])
            result = {"key": row["key"], "title": row["title"], "stage": row["stage"], "state": row["state"], "optional": row["optional"],
                      "tool": tool if tool in offered else None}
            if verbose:
                result.update(role=row["role"], status=row["status"], manual=row["manual"], versioned=row["versioned"])
            return result

        return {"procedure": {"stage": assessment["stage"], "next": brief(assessment["next"]) if assessment["next"] else None,
                              "skipped": [brief(row) for row in assessment["skipped"]], "steps": [brief(row) for row in assessment["steps"]],
                              "note": "A step with no tool is done by a person or on the Papyrus command line; this server cannot run it."}}

    def _assignment(self, row: dict) -> dict:
        return {key: row[key] for key in ("id", "itemLineageId", "title", "status", "assignmentTypeKey", "priority", "summary", "createdAt", "updatedAt") if key in row}

    def assignment_get(self, principal: Principal, *, id: str) -> dict:
        if principal.is_operator:
            from .assignments_commands import operator_assignment_show

            return operator_assignment_show(self.client, id)
        if getattr(self.client, "tenant_id", None):
            raise ToolForbidden("Assignments lack a tenant ownership key.")
        row = self.client.get_record("Assignment", id)
        if row is None or not row.get("itemLineageId"):
            raise NotFound(f"Assignment {_shown(id)} was not found.")
        self._story_current(principal, lineageId=row["itemLineageId"])
        return {"assignment": self._assignment(row)}

    def assignments_list(self, principal: Principal, *, storyLineageId: str | None = None, limit: int = 20, nextToken: str | None = None,
                         queue: str | None = None, status: str | None = None, type: str | None = None, section: str | None = None) -> dict:
        if principal.is_operator and storyLineageId is None:
            from .assignments_commands import operator_assignments_list

            return operator_assignments_list(self.client, queue=queue, status=status, assignment_type=type, section=section)
        if storyLineageId is None:
            raise InvalidArgument("Missing required argument: storyLineageId.", field="storyLineageId")
        for name, value in (("queue", queue), ("status", status), ("type", type), ("section", section)):
            if value is not None:
                raise InvalidArgument(f"Invalid argument: {name}. It is only available on the command line.", field=name)
        self._story_current(principal, lineageId=storyLineageId)
        if getattr(self.client, "tenant_id", None):
            raise ToolForbidden("Assignment indexes lack a tenant ownership key.")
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
            raise NotFound(f"Concept {_shown(id)} was not found.")
        return {"concept": page["items"][0]}

    def _concept_page(self, filter_: dict, limit: int, token: str | None) -> dict:
        operation = """query Concepts($limit: Int!, $nextToken: String, $filter: ModelSemanticNodeFilterInput) {
          listSemanticNodes(limit: $limit, nextToken: $nextToken, filter: $filter) {
            items { id lineageId versionNumber versionState nodeKey nodeKind displayName status updatedAt }
            nextToken
          }
        }"""
        return self.client.graphql(operation, {"limit": limit, "nextToken": token, "filter": filter_}).get("listSemanticNodes") or {}

    def concept_search(self, principal: Principal, *, query: str | None = None, limit: int | None = None, nextToken: str | None = None, list: bool = False) -> dict:
        """Accepted Concepts by name, and by meaning where the site has an embedding index; with ``list`` every accepted Concept, alphabetically."""
        from .concept_search import default_provider, search_concepts

        self._reference_scope()
        if not (query or "").strip() and not list:
            raise InvalidArgument("Give the words to search for, or --list.", field="query")
        if nextToken is not None:
            raise InvalidArgument("Invalid argument: nextToken. A Concept search returns its best matches in one answer; narrow the words or raise --limit.", field="nextToken")
        try:
            provider = None if list else default_provider()
        except Exception:   # noqa: BLE001 - no vector index here: the search falls back to names, and the answer says so
            provider = None
        return search_concepts(self.client, provider, query, limit=limit or 10, list_all=bool(list))

    def _scope_review(self, principal: Principal, row: dict) -> dict:
        from .review_requests import read_review
        review = read_review(row)
        subject = review.get("subject") or {}
        if not isinstance(subject, dict):
            raise ValueError("Review subject is invalid.")
        if getattr(self.client, "tenant_id", None):
            if subject.get("type") != "story" or not subject.get("id"):
                raise ToolForbidden("Review has no scoped Story.")
            self._story_current(principal, lineageId=subject["id"])
        return {key: review[key] for key in ("id", "subject", "mode", "reason", "ask", "raisedBy", "raisedAt", "deadline", "state", "answer", "updatedAt", "outcome")}

    def review_get(self, principal: Principal, *, id: str) -> dict:
        if principal.is_operator:
            from .review_requests import get_review

            return {"review": get_review(self.client, id)}
        if getattr(self.client, "tenant_id", None):
            raise ToolForbidden("Reviews lack a tenant ownership key.")
        row = self.client.get_record("ReviewRequest", id)
        if not row:
            raise NotFound(f"Review {_shown(id)} was not found.")
        return {"review": self._scope_review(principal, row)}

    def review_answer(self, principal: Principal, *, id: str, decision: str, expectedRevision: str | None = None,
                      feedback: str | None = None, steer: str | None = None) -> dict:
        if principal.is_operator:
            from .review_requests import operator_review_answer

            return operator_review_answer(self.client, id, decision=decision, feedback=feedback, steer=steer)
        if expectedRevision is None:
            raise InvalidArgument("Missing required argument: expectedRevision.", field="expectedRevision")
        if getattr(self.client, "tenant_id", None):
            raise ToolForbidden("Reviews lack a tenant ownership key.")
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
                        raise StaleRevision("The review changed. Read it again and retry.") from error
                    raise
                if not result.get("updateReviewRequest"):
                    raise StaleRevision("The review changed. Read it again and retry.")

        row = client.get_record("ReviewRequest", id)
        if not row or row.get("state") != "open" or row.get("updatedAt") != expectedRevision:
            raise StaleRevision("The review changed. Read it again and retry.")
        self._scope_review(principal, row)
        from .publish_gate import RAISED_BY as PUBLISH_GATE_RAISER
        if row.get("raisedBy") == PUBLISH_GATE_RAISER:
            raise ToolForbidden("Publish approval requires a person.")
        result = answer_review(ConditionalReviewClient(), id, decision=decision, by=f"agent:{principal.subject}", feedback=feedback, steer=steer, roles=["editor"])
        return {"review": {key: result[key] for key in ("id", "subject", "mode", "reason", "ask", "raisedBy", "raisedAt", "deadline", "state", "answer", "updatedAt", "outcome")}}

    def reviews_list(self, principal: Principal, *, subjectType: str | None = None, subjectId: str | None = None, state: str | None = None, mode: str | None = None,
                     limit: int = 20, nextToken: str | None = None, raisedBy: str | None = None) -> dict:
        if principal.is_operator:
            from .review_requests import operator_reviews_list

            return operator_reviews_list(self.client, state=state, mode=mode, raised_by=raisedBy, subject_type=subjectType, subject_id=subjectId)
        for name, missing in (("subjectType", subjectType is None), ("subjectId", subjectId is None)):
            if missing:
                raise InvalidArgument(f"Missing required argument: {name}.", field=name)
        if raisedBy is not None:
            raise InvalidArgument("Invalid argument: raisedBy. It is only available on the command line.", field="raisedBy")
        if getattr(self.client, "tenant_id", None):
            raise ToolForbidden("Reviews lack a tenant ownership key.")
        from .review_requests import STATES, read_review, rows_in_state
        if state is not None and state not in STATES:
            raise InvalidArgument(f"Invalid argument: state. Expected one of: {', '.join(STATES)}.", field="state")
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


# --- The papyrus and papyrus_write tools (PPY-b46a52) ------------------------------------------------------------------------------------------------

UNIFIED_TOOLS = ("papyrus", "papyrus_write")

UNIFIED_SCHEMA = {"type": "object",
                  "properties": {"command": {"type": "string", "maxLength": 4000}, "argv": {"type": "array", "items": {"type": "string"}, "maxItems": 64},
                                 "body": {"type": "string"}, "site": {"type": "string", "minLength": 1}},
                  "additionalProperties": False}

PAPYRUS_DESCRIPTION = (
    "Papyrus newsroom, read side. Runs one Papyrus command per call, in the papyrus CLI grammar: `<group> [<sub-noun>] <verb> [<id>] [--flag value]`. "
    "Pass `command` as one line (quoted like a shell line but never run by a shell) or `argv` as a list of words. Long Markdown goes in `body`. "
    "This tool runs [read] commands; [write] commands use the same words on papyrus_write. Groups: {groups}. "
    "Start with `help`, then `<group> --help`, then `<group> <verb> --help` for flags and examples; `guide --list` lists workflow recipes. "
    "Writes quote the `--version-id` and `--revision` that `show` returns, so read before you write. This server serves one site; `--site` is optional. "
    "Errors return `{{ok:false, error:{{code, message, usage}}}}`; `usage` is the exact line to fix the call.")

PAPYRUS_WRITE_DESCRIPTION = (
    "Papyrus newsroom, write side: the papyrus grammar for [write] commands only (approve, reject, set-rating, save-revision, request-publish, answer). "
    "Read first with papyrus: `show` returns the `--version-id` and `--revision` every write must quote, and a stale one is refused with `stale_revision`. "
    "Pass `command` or `argv`; put Story Markdown in `body`, never in the command line. Run `<group> <verb> --help` on papyrus for flags. "
    "Errors return `{{ok:false, error:{{code, message, usage}}}}`.")


def _runnable(verb: Verb, staff: Any) -> bool:
    """A verb is offered where its named tool is: not available as a named tool means not runnable, listed or shown in help."""
    if verb.lane != EDITORIAL or verb.cli_function:
        return False
    command = verb.command
    return (verb.lane == EDITORIAL and command.audience == STAFF and command.tool_name in getattr(staff, "available_tools", ())
            and callable(getattr(staff, command.handler, None)))


def _unified_definitions(staff: Any) -> list[dict]:
    runnable = [verb for verb in GRAMMAR if _runnable(verb, staff)]
    groups = ", ".join(f"{group.name} ({group.summary.rstrip('.')})" for group in GROUPS if any(verb.noun == group.name for verb in runnable))
    tools = [{"name": "papyrus", "title": "Papyrus (read)", "description": PAPYRUS_DESCRIPTION.format(groups=groups or "none"), "inputSchema": UNIFIED_SCHEMA,
              "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}}]
    if any(verb.access == "write" for verb in runnable):
        tools.append({"name": "papyrus_write", "title": "Papyrus (write)", "description": PAPYRUS_WRITE_DESCRIPTION.format(), "inputSchema": UNIFIED_SCHEMA,
                      "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": False}})
    return tools


def _unified_input(arguments: Any) -> tuple[str | None, list[str] | None, str | None, str | None]:
    usage = "papyrus help"
    if not isinstance(arguments, dict):
        raise CommandLineError("invalid_request", "Expected an object with command or argv.", usage)
    unknown = sorted(set(arguments) - set(UNIFIED_SCHEMA["properties"]))
    if unknown:
        raise CommandLineError("invalid_request", f"Unknown input {_shown(unknown[0])}. This tool accepts command, argv, body and site.", usage)
    command, argv, body, site = (arguments.get(key) for key in ("command", "argv", "body", "site"))
    if ((command is not None and not isinstance(command, str)) or (body is not None and not isinstance(body, str))
            or (site is not None and (not isinstance(site, str) or not site.strip()))
            or (argv is not None and (not isinstance(argv, list) or len(argv) > 64 or not all(isinstance(word, str) for word in argv)))):
        raise CommandLineError("invalid_request", "command, body and site are text, and argv is a list of at most 64 words.", usage)
    if command is not None and argv is not None:
        raise CommandLineError("invalid_request", "Give command or argv, not both.", usage)
    return command, argv, body, site


def _normal_site(name: str) -> str:
    return name.strip().lower().rstrip(".")


def call_unified_tool(principal: Principal, name: str, arguments: dict, *, staff: Any) -> dict:
    """Run one papyrus command through the named tool it belongs to. Every outcome the grammar can explain is an envelope; a failure from the site itself
    is raised as it is, carrying the command's usage line for the service to return."""
    try:
        command, argv, body, site = _unified_input(arguments)
        tokens = argv if argv is not None else tokenize(command or "")
        parsed = parse_command(tokens, body=body, site=site, runnable=lambda verb: _runnable(verb, staff))
        if parsed.site is not None and _normal_site(parsed.site) not in staff.site_names:
            names = sorted(staff.site_names)
            raise CommandLineError("unknown_site", f"This server serves {names[0]} only; omit --site." if names else "This server serves one site; omit --site.", "papyrus help")
        if isinstance(parsed, Help):
            return {"ok": True, "result": {"text": render_help(parsed.path, lambda verb: _runnable(verb, staff))}}
        if isinstance(parsed, Guide):
            return {"ok": True, "result": {"topics": guide_topics()} if parsed.topic is None else guide_topic(parsed.topic)}
        verb = parsed.verb
        if verb.lane != EDITORIAL:
            raise CommandLineError("forbidden", "CLI-only command.", usage_line(verb))
        if (name == "papyrus") != (verb.access == "read"):
            other = "papyrus_write" if verb.access == "write" else "papyrus"
            raise CommandLineError("wrong_tool", f"papyrus {verb.words} {'writes' if verb.access == 'write' else 'reads'}. Run it with {other}.", usage_line(verb))
    except CommandLineError as error:
        return error.envelope()
    try:
        result = call_tool(principal, verb.command.tool_name, parsed.arguments, staff=staff, via_grammar=True)
    except Exception as error:
        try:
            error.papyrus_usage = usage_line(verb)
        except AttributeError:
            pass
        raise
    return {"ok": True, "result": result}
