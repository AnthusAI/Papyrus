"""Typed site-tool boundary. Authentication and transactional writes belong to the site adapter.

The adapter is bound to one verified request, not a process-wide credential. Conditional
writes must be implemented atomically by that adapter; this module never emulates them
with a read followed by an unconditional update.
"""
from __future__ import annotations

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
from .command_registry import BY_PATH, EDITORIAL, GRAMMAR, GROUPS, OPERATOR_WRITE, READER_TOOLS, STAFF, STAFF_COMMAND_WORDS, SYSTEM_READ, Verb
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


class SearchNotBuilt(Unavailable):
    """The site has no search document yet (``mcp_discovery``): an operator builds it once."""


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


#: What a Reference card carries so an agent can call the write tools: ``id`` is the expectedCurrentVersionId, ``updatedAt`` (also ``revision``) is the
#: expectedRevision, and the Cyclotron's prediction says how likely the newsroom is to accept it (PPY-f02343).
REFERENCE_FIELDS = ("id lineageId tenantId versionNumber versionState title sourceUri curationStatus starRating updatedAt "
                    "predictedAcceptProbability predictionDecidedAt curationSectionId captureState")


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


def list_tools(principal: Principal, *, staff: Any = None, reader: Callable[[dict], dict] | None = None) -> list[dict[str, Any]]:
    """A staff identity is offered ``papyrus`` and, where a write is runnable, ``papyrus_write``; a reader is offered the two reader tools."""
    _identity(principal)
    if principal.kind == "staff":
        return _unified_definitions(staff)
    if reader is None:
        return []
    return [{"name": name, "description": command.description + " " + SESSION_HELP,
             "inputSchema": {**command.input_schema, "properties": {**command.input_schema["properties"], "provenance": UNIFIED_SCHEMA["properties"]["provenance"]}}} for name, command in READER_TOOLS.items()]


def _identity(principal: Principal) -> None:
    if principal.kind not in ("staff", "reader") or not principal.subject:
        raise ToolForbidden("A verified site identity is required.")
    if principal.kind == "reader" and not principal.site_subject:
        raise ToolForbidden("A verified site subject is required.")


def _range_hint(rule: dict) -> str:
    if rule.get("type") == "number" and "minimum" in rule and "maximum" in rule:
        return f" (a number from {rule['minimum']} to {rule['maximum']})"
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
            or (kind == "number" and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < rule.get("minimum", value) or value > rule.get("maximum", value)))
            or (kind == "object" and not isinstance(value, dict))
            or (kind == "boolean" and type(value) is not bool)
            or ("enum" in rule and value not in rule["enum"])):
            raise InvalidArgument(f"Invalid argument: {key}{_range_hint(rule)}.", field=key)


def call_tool(principal: Principal, name: str, arguments: dict, *, staff: Any = None,
              reader: Callable[[dict], dict] | None = None, meta: dict | None = None) -> dict:
    """The hosted entry point. A staff identity calls ``papyrus`` or ``papyrus_write``; a reader calls a reader tool. ``meta``, when given, is filled with
    what the card needs beside the result (``papyrus.availableCommands``).

    ``reader`` invokes the site's existing Reader Steering handler, including its policy.
    """
    _identity(principal)
    if principal.kind == "staff":
        if name not in UNIFIED_TOOLS:
            raise ToolForbidden("Tool is unavailable to this identity. This server offers papyrus and papyrus_write.")
        return call_unified_tool(principal, name, arguments, staff=staff, meta=meta)
    command = READER_TOOLS.get(name)
    if command is None:
        raise ToolForbidden("Tool is unavailable to this identity.")
    if not isinstance(arguments, dict):
        raise InvalidArgument("Call this tool with named arguments.")
    from .story_provenance import declaration
    try:
        declaration(arguments.get("provenance"), agent_only=principal.is_agent)
    except ValueError as error:
        raise InvalidArgument(str(error), field="provenance") from error
    arguments = {key: value for key, value in arguments.items() if key != "provenance"}
    _validate(command.schema_for(principal.is_operator), arguments)
    if reader is None:
        raise RuntimeError("Reader Steering is unavailable.")
    return reader({"siteSubject": principal.site_subject, "isStaff": False, "action": "comment" if name == "reader_comment" else "submit", "payload": arguments})


def run_command(principal: Principal, verb: "Verb | str", arguments: dict, *, staff: Any) -> dict:
    """The one internal dispatch: the papyrus tools, the CLI and tests run a grammar verb, given as a Verb or by its words, through the site's handler.
    The verb's fixed arguments are added; the site must offer the verb's words in ``staff.available_commands``."""
    found = verb if isinstance(verb, Verb) else BY_PATH.get(tuple(verb.split()))
    if found is None or not found.route:
        raise ToolForbidden("Command is unavailable.")
    return _dispatch(principal, found.command, {**arguments, **found.fixed}, staff=staff, words=found.words)


def _dispatch(principal: Principal, command: Any, arguments: dict, *, staff: Any, words: str) -> dict:
    """Validate the arguments against the command's schema and run its handler, if the site offers ``words`` and has the handler."""
    _identity(principal)
    if command.audience != STAFF or principal.kind != "staff":
        raise ToolForbidden("Command is unavailable to this identity.")
    _validate(command.schema_for(principal.is_operator), arguments)
    operation = getattr(staff, command.handler, None)
    if words not in getattr(staff, "available_commands", ()) or not callable(operation):
        raise RuntimeError("Site operation is unavailable.")
    # a command that runs a row of the operation table is handed the row's name and the arguments
    return operation(principal, command.operation, arguments) if command.operation else operation(principal, **arguments)


from .story_reporting import working_rows
from .mcp_story_writes import StaffStoryWrites
from .navigation_commands import StaffNavigation   # CLI front end (PPY-6326a5 slice): sites list and today
from .mcp_reference_curation import StaffReferenceCuration, reference_progress   # references and knowledge (PPY-617c64, PPY-08bb30)
from .mcp_knowledge import StaffKnowledge
from .mcp_discovery import StaffDiscovery   # PPY-388a28: stories list/search, references list/search
from .mcp_automation_commands import StaffAutomationCommands   # PPY-50ce3b: procedures, monitors, announcements, assignments create
from .mcp_story_commands import StaffStoryCommands   # stories group (PPY-617c64, PPY-802c06): the commands that change a Story


from .staff_visuals import StaffFigureCommands, StaffImageCommands   # PPY-9ee137: images and figures
from .staff_guidelines import StaffGuidelineCommands   # PPY-9ee137: guidelines
from .staff_system import StaffSystemReads   # PPY-7f1d9e: system


DIRECT_REVIEW_REFERENCE_MUTATION = """mutation ReviewReference($referenceId: ID!, $action: String!, $note: String, $reasonCode: String, $agentLabel: String) {
  reviewReferenceCuration(referenceId: $referenceId, action: $action, note: $note, reasonCode: $reasonCode, agentLabel: $agentLabel) {
    ok action referenceId status reasonCode
  }
}"""
DIRECT_REFERENCE_STARS_MUTATION = """mutation SetReferenceStars($referenceId: ID!, $stars: Int, $agentLabel: String) {
  setReferenceStars(referenceId: $referenceId, stars: $stars, agentLabel: $agentLabel) {
    ok referenceId stars status
  }
}"""


def signed_in_agent_label(principal: Principal) -> str | None:
    """The agent product named in the declared provenance, for the via note ("Ryan via cli (Claude)"); None when a person runs the CLI."""
    if not principal.is_agent:
        return None
    from .story_provenance import current_provenance

    product = (current_provenance() or {}).get("agentProduct")
    return product.strip() if isinstance(product, str) and product.strip() else "an agent"


class StaffReads(
    StaffStoryWrites,
    StaffNavigation,
    StaffReferenceCuration,
    StaffKnowledge,
    StaffDiscovery,   # ranked list and search from the search document (PPY-388a28)
    StaffAutomationCommands,
    StaffImageCommands,
    StaffFigureCommands,
    StaffGuidelineCommands,
    StaffSystemReads,
    StaffStoryCommands,
):
    """Read through the same scoped GraphQL client used by the operator library."""

    #: The words of the verbs this server runs; the hosted function removes what its site cannot serve (``hosted_commands``). site_names are the names --site may use.
    available_commands = STAFF_COMMAND_WORDS
    site_names: frozenset[str] = frozenset()
    # Whether the verified identity is in the site's admin group (the hosted handler sets it from the ID token; the CLI from the signed-in token). The system reads need it.
    site_admin = False

    #: True only for the CLI's signed-in lane: the session is a person's own (an editor or admin), so Reference decisions and ratings go through the
    #: person's direct routes (``reviewReferenceCuration``, ``setReferenceStars``), recorded as that person with a via note, even when the CLI is run by an
    #: agent. The agent routes belong to the hosted MCP's own agent client and refuse a CLI session by design (category-action ``requireAgentReferenceDecisions``).
    decides_as_signed_in_person = False

    def __init__(self, client: Any, *, single_publication: bool = False, decides_as_signed_in_person: bool = False):
        self.client = client
        self.decides_as_signed_in_person = decides_as_signed_in_person
        # The backend's own declaration that it serves one publication (PAPYRUS_SINGLE_PUBLICATION_BACKEND=true, docs/multi-tenancy.md).
        self.single_publication = single_publication

    def _reference_scope(self) -> None:
        # Knowledge rows carry no tenant authorization. A tenant-scoped backend establishes ownership only by declaring that it
        # serves one publication; a shared backend never does.
        if getattr(self.client, "tenant_id", None) and not self.single_publication:
            raise ToolForbidden("References are unavailable without a tenant ownership key.")

    def _rows_lack_owner(self) -> bool:
        """Whether this backend cannot show that a row with no tenant key is its own: it carries a tenant and has not declared that it serves one publication."""
        return bool(getattr(self.client, "tenant_id", None)) and not self.single_publication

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
        card = _reference_card(rows[0])
        card["section"] = self._section_of(card.get("curationSectionId"))
        card["intake"] = reference_progress(card)
        return {"reference": card}

    def _section_of(self, section_id: str | None) -> dict | None:
        """The Reference's section as ``{id, title}`` (the title is read from the site's sections, two index reads, only when it has one)."""
        if not section_id:
            return None
        from .reference_section import sections_of

        found = next((row for row in sections_of(self.client) if str(row.get("id")) == section_id), None)
        return {"id": section_id, "title": (found or {}).get("title") or (found or {}).get("shortTitle")}

    def _decide_reference(self, principal: Principal, *, lineageId: str, expectedCurrentVersionId: str,
                         expectedRevision: str, decision: str, note: str | None = None, reasonCode: str | None = None) -> dict:
        self._reference_scope()
        if decision == "reject" and not (note or "").strip():
            raise InvalidArgument("Invalid argument: note. A rejection needs a reason.", field="note")
        if reasonCode is not None and reasonCode not in REFERENCE_REJECTION_REASON_CODES:
            raise InvalidArgument(f"Invalid argument: reasonCode. Use one of: {', '.join(sorted(REFERENCE_REJECTION_REASON_CODES))}.", field="reasonCode")
        current = self.reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise StaleRevision("The Reference changed. Refresh the card and try again.")
        if self.decides_as_signed_in_person:
            direct = self.client.graphql(DIRECT_REVIEW_REFERENCE_MUTATION, {"referenceId": expectedCurrentVersionId, "action": decision, "note": note,
                                                                           "reasonCode": reasonCode, "agentLabel": signed_in_agent_label(principal)})
            answer = direct.get("reviewReferenceCuration")
            if not isinstance(answer, dict) or not answer.get("ok"):
                raise RuntimeError("The site did not confirm the Reference decision.")
            return {"decision": answer, **self.reference_get(principal, lineageId=lineageId)}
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

    def reference_approve(self, principal: Principal, **arguments: Any) -> dict:
        return self._decide_reference(principal, **arguments)

    def reference_reject(self, principal: Principal, **arguments: Any) -> dict:
        return self._decide_reference(principal, **arguments)

    def reference_set_rating(self, principal: Principal, *, lineageId: str, expectedCurrentVersionId: str,
                       expectedRevision: str, stars: int) -> dict:
        self._reference_scope()
        current = self.reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise StaleRevision("The Reference changed. Refresh the card and try again.")
        if self.decides_as_signed_in_person:
            return self._direct_stars(principal, lineageId, expectedCurrentVersionId, stars)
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

    def _direct_stars(self, principal: Principal, lineage_id: str, reference_id: str, stars: int | None) -> dict:
        """Rate (1 to 5) or clear (``None``) as the signed-in person, through the editors' own ``setReferenceStars``."""
        result = self.client.graphql(DIRECT_REFERENCE_STARS_MUTATION, {"referenceId": reference_id, "stars": stars, "agentLabel": signed_in_agent_label(principal)})
        if not (result.get("setReferenceStars") or {}).get("ok"):
            raise RuntimeError("The site did not confirm the Reference rating.")
        return {"rating": result["setReferenceStars"], **self.reference_get(principal, lineageId=lineage_id)}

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
        if version is not None:
            # A saved version's text, on demand: stories list-versions lists them without it (PPY-d0e24e).
            rows = [row for row in self._story_versions(lineageId) if int(row.get("versionNumber") or 0) == version]
            if not rows:
                raise NotFound(f"Version {version} of Story {_shown(lineageId)} was not found.")
            return {"story": _story_fields(rows[0])}
        current = working_rows(self._story_versions(lineageId))
        if not current:
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        if len(current) != 1:
            raise ValueError("Story has no unambiguous current version.")
        card = {**_story_fields(current[0]), **self._story_links(lineageId)}
        result = {"story": card, "signals": self._story_signals(current[0], bucket), **self._story_schedule(lineageId)}
        if principal.is_operator:   # the newsroom's own notes, messages and claims, which an editorial principal never carries
            from .story_commands import operator_story_show

            result["newsroom"] = operator_story_show(self.client, lineageId, bucket)
        return result

    @staticmethod
    def _story_signals(row: dict, bucket: str | None) -> dict:
        from .projection.standard.config import DEFAULT_STORY_BUCKET
        from .quality_ranking import utc_today
        from .story_signals import signals

        return signals(row, bucket or DEFAULT_STORY_BUCKET, utc_today())

    def _story_schedule(self, lineage_id: str) -> dict:
        """The Story's schedule, from the site's own scheduling operation; a site that does not schedule says so and the card still reads."""
        from .story_schedule import call_remote, refused_message

        try:
            answer = call_remote(self.client, "schedule_list", {"storyLineageId": lineage_id})
        except Exception as error:   # noqa: BLE001 - a read of the card never fails because the schedule could not be read
            return {"schedule": None, "scheduleNote": f"The schedule could not be read ({type(error).__name__})."}
        if answer.get("ok") is False:
            return {"schedule": None, "scheduleNote": refused_message(answer)[:300]}
        return {"schedule": answer.get("schedules") or [], "timeZone": answer.get("timeZone")}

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
        rows = working_rows(self._story_versions(lineageId))
        if not rows:
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        if len(rows) != 1:
            raise ValueError("Story has no unambiguous current version.")
        return {"story": _story_fields(rows[0])}

    def _checked_story(self, principal: Principal, lineageId: str, expectedCurrentVersionId: str | None, expectedRevision: str | None) -> tuple[dict, list]:
        """The Story's current card when it is the version and revision the caller read, and the revision as ``[updatedAt, starRevision]``; else StaleRevision."""
        import json
        for name, missing in (("expectedCurrentVersionId", expectedCurrentVersionId is None), ("expectedRevision", expectedRevision is None)):
            if missing:
                raise InvalidArgument(f"Missing required argument: {name}.", field=name)
        try:
            revision = json.loads(expectedRevision)
            if not isinstance(revision, list) or len(revision) != 2 or not isinstance(revision[0], str) or (revision[1] is not None and not isinstance(revision[1], str)):
                raise ValueError()
        except (ValueError, TypeError):
            raise InvalidArgument("Invalid argument: expectedRevision. Pass the revision exactly as stories show returned it.", field="expectedRevision") from None
        current = self._story_current(principal, lineageId=lineageId)["story"]
        if current["id"] != expectedCurrentVersionId or current.get("revision") != expectedRevision:
            raise StaleRevision("The Story changed. Read it again and retry with the new revision.")
        return current, revision

    def story_set_rating(self, principal: Principal, *, lineageId: str, stars: int, expectedCurrentVersionId: str | None = None,
                   expectedRevision: str | None = None, dryRun: bool = False, agentLabel: str | None = None) -> dict:
        current, revision = self._checked_story(principal, lineageId, expectedCurrentVersionId, expectedRevision)
        result = {"lineageId": lineageId, "previous": current.get("starRating") or 0, "stars": stars, "applied": False}
        if dryRun:
            return result
        from .story_provenance import current_provenance
        from uuid import uuid4

        query = """mutation AgentStoryStars($itemId: ID!, $lineageId: ID!, $stars: Int!, $expectedUpdatedAt: String!, $expectedStarRevision: String, $agentLabel: String, $provenance: StoryActorProvenanceInput!, $operationId: String!) {
          agentSetItemStars(itemId: $itemId, lineageId: $lineageId, stars: $stars, expectedUpdatedAt: $expectedUpdatedAt, expectedStarRevision: $expectedStarRevision, agentLabel: $agentLabel, provenance: $provenance, operationId: $operationId) {
            ok itemId lineageId stars
          }
        }"""
        answer = self.client.graphql(query, {"itemId": expectedCurrentVersionId, "lineageId": lineageId, "stars": stars, "expectedUpdatedAt": revision[0],
                                             "expectedStarRevision": revision[1], "agentLabel": agentLabel, "provenance": current_provenance(), "operationId": str(uuid4())})
        if not (answer.get("agentSetItemStars") or {}).get("ok"):
            raise RuntimeError("The site did not confirm the Story rating.")
        return {**self._story_current(principal, lineageId=lineageId), **result, "applied": True}

    def story_clear_rating(self, principal: Principal, *, lineageId: str, expectedCurrentVersionId: str, expectedRevision: str) -> dict:
        """Remove the Story's rating through the same atomic conditional write as ``story_set_rating``."""
        current, revision = self._checked_story(principal, lineageId, expectedCurrentVersionId, expectedRevision)
        from .story_provenance import current_provenance
        from uuid import uuid4

        query = """mutation AgentStoryClearStars($itemId: ID!, $lineageId: ID!, $expectedUpdatedAt: String!, $expectedStarRevision: String, $provenance: StoryActorProvenanceInput!, $operationId: String!) {
          agentSetItemStars(itemId: $itemId, lineageId: $lineageId, stars: 0, clear: true, expectedUpdatedAt: $expectedUpdatedAt, expectedStarRevision: $expectedStarRevision, provenance: $provenance, operationId: $operationId) {
            ok itemId lineageId stars
          }
        }"""
        answer = self.client.graphql(query, {"itemId": expectedCurrentVersionId, "lineageId": lineageId, "expectedUpdatedAt": revision[0], "expectedStarRevision": revision[1],
                                             "provenance": current_provenance(), "operationId": str(uuid4())})
        if not (answer.get("agentSetItemStars") or {}).get("ok"):
            raise RuntimeError("The site did not confirm clearing the Story rating.")
        return {**self._story_current(principal, lineageId=lineageId), "lineageId": lineageId, "previous": current.get("starRating") or 0, "stars": 0, "applied": True}

    def story_list_versions(self, principal: Principal, *, lineageId: str) -> dict:
        rows = self._story_versions(lineageId)
        if not rows:
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        return {"versions": [_version_fields(row) for row in sorted(rows, key=lambda r: int(r.get("versionNumber") or 0), reverse=True)],
                "note": "Metadata only. Read one version's text with stories show and its version number."}

    def story_list_evidence(self, principal: Principal, *, lineageId: str, limit: int = 20, nextToken: str | None = None) -> dict:
        self._story_current(principal, lineageId=lineageId)
        if self._rows_lack_owner():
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

    #: The papyrus command (grammar words) that does what a procedure step asks, where there is one; offered only where the site's available commands
    #: include it. Any other step is done by a person or on the Papyrus command line.
    _STEP_COMMANDS = {"draft": "stories save-revision", "rated": "stories set-rating", "publish": "stories request-publish"}

    def story_next_steps(self, principal: Principal, *, lineageId: str, verbose: bool = False) -> dict:
        from .item_stars import item_stars
        from .newsroom_process import _metadata_of, assess
        versions = self._story_versions(lineageId)
        rows = working_rows(versions)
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
        from .newsroom_process import procedure_of

        try:   # the site's own procedure decides which steps exist; a document that cannot be read is never guessed
            facts["procedureSpec"] = procedure_of(self.client).spec()
        except Exception as error:   # noqa: BLE001 - say why, rather than judge the Story against the default list
            raise InvalidArgument(f"The site's Story procedure could not be read: {str(error)[:300]}") from error
        assessment = assess(facts)
        stored = self._story_checklist(lineageId)
        if stored:   # the Story's own checklist decides every step it has an item for (a step marked done by complete-step reads done here)
            from .newsroom_process import resolve

            facts["versionTimes"] = {int(row.get("versionNumber") or 0): row.get("versionCreatedAt") for row in versions}
            assessment = resolve(assessment, stored, facts)
        offered = getattr(self, "available_commands", ())

        def brief(row: dict) -> dict:
            words = self._STEP_COMMANDS.get(row["key"])
            result = {"key": row["key"], "title": row["title"], "stage": row["stage"], "state": row["state"], "optional": row["optional"],
                      "command": words if words in offered else None}
            if verbose:
                result.update(role=row["role"], status=row["status"], manual=row["manual"], versioned=row["versioned"])
            return result

        from .story_next_commands import next_stage_after, suggestion_words, suggestions

        return {"procedure": {"stage": assessment["stage"], "next": brief(assessment["next"]) if assessment["next"] else None,
                              "skipped": [brief(row) for row in assessment["skipped"]], "steps": [brief(row) for row in assessment["steps"]],
                              "note": "A step with no command is done by a person or on the Papyrus command line; this server cannot run it."},
                "suggest": [line for line in suggestions(lineageId, current, assessment["steps"], next_stage=next_stage_after(assessment["stage"]))
                            if suggestion_words(line["command"]) in offered]}

    def _story_checklist(self, lineage_id: str) -> list[dict]:
        """The Story's stored checklist (one index read by parent), or nothing: a backend that holds more than one publication's rows has no tenant key on them."""
        if getattr(self.client, "tenant_id", None):
            return []
        from .story_checklist import read_steps

        try:
            return read_steps(self.client, lineage_id)
        except Exception:   # noqa: BLE001 - the evidence view still answers where the checklist cannot be read
            return []

    def _assignment(self, row: dict) -> dict:
        return {key: row[key] for key in ("id", "itemLineageId", "title", "status", "assignmentTypeKey", "priority", "summary", "createdAt", "updatedAt") if key in row}

    def assignment_get(self, principal: Principal, *, id: str) -> dict:
        if principal.is_operator:
            from .assignments_commands import operator_assignment_show

            return operator_assignment_show(self.client, id)
        if self._rows_lack_owner():
            raise ToolForbidden("Assignments lack a tenant ownership key.")
        row = self.client.get_record("Assignment", id)
        if row is None or not row.get("itemLineageId"):
            raise NotFound(f"Assignment {_shown(id)} was not found.")
        self._story_current(principal, lineageId=row["itemLineageId"])
        return {"assignment": self._assignment(row)}

    def assignments_list(self, principal: Principal, *, storyLineageId: str | None = None, limit: int = 20, nextToken: str | None = None,
                         queue: str | None = None, status: str | None = None, type: str | None = None, section: str | None = None,
                         backend: str | None = None) -> dict:
        if backend is not None:
            raise InvalidArgument("Invalid argument: backend. It is only available on the command line.", field="backend")
        if principal.is_operator and storyLineageId is None:
            from .assignments_commands import operator_assignments_list

            return operator_assignments_list(self.client, queue=queue, status=status, assignment_type=type, section=section)
        if storyLineageId is None:
            raise InvalidArgument("Missing required argument: storyLineageId.", field="storyLineageId")
        self._story_current(principal, lineageId=storyLineageId)
        if self._rows_lack_owner():
            raise ToolForbidden("Assignment indexes lack a tenant ownership key.")
        operation = """query StoryAssignments($itemLineageId: ID!, $limit: Int!, $nextToken: String) {
          listAssignmentsByItemLineageAndCreatedAt(itemLineageId: $itemLineageId, limit: $limit, nextToken: $nextToken) {
            items { id itemLineageId title status assignmentTypeKey priority summary createdAt updatedAt queueKey sectionKey sectionId }
            nextToken
          }
        }"""
        from .assignments_workflow import assignment_section_key

        page = (self.client.graphql(operation, {"itemLineageId": storyLineageId, "limit": limit, "nextToken": nextToken}).get("listAssignmentsByItemLineageAndCreatedAt") or {})
        # status, type, queue and section narrow the Story's page in memory: a Story has few Assignments, and no index serves these.
        rows = [row for row in page.get("items", []) if row and row.get("itemLineageId") == storyLineageId
                and (status is None or row.get("status") == status) and (type is None or row.get("assignmentTypeKey") == type)
                and (queue is None or row.get("queueKey") == queue) and (section is None or assignment_section_key(row) == section)]
        return {"assignments": [self._assignment(row) for row in rows], "nextToken": page.get("nextToken")}

    def knowledge_concept_show(self, principal: Principal, *, id: str) -> dict:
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

    def knowledge_concept_search(self, principal: Principal, *, query: str | None = None, limit: int | None = None, nextToken: str | None = None, list: bool = False) -> dict:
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
        if self._rows_lack_owner():
            if subject.get("type") != "story" or not subject.get("id"):
                raise ToolForbidden("Review has no scoped Story.")
            self._story_current(principal, lineageId=subject["id"])
        return {key: review[key] for key in ("id", "subject", "mode", "reason", "ask", "raisedBy", "raisedAt", "deadline", "state", "answer", "updatedAt", "outcome")}

    def review_get(self, principal: Principal, *, id: str) -> dict:
        if principal.is_operator:
            from .review_requests import get_review

            return {"review": get_review(self.client, id)}
        if self._rows_lack_owner():
            raise ToolForbidden("Reviews lack a tenant ownership key.")
        row = self.client.get_record("ReviewRequest", id)
        if not row:
            raise NotFound(f"Review {_shown(id)} was not found.")
        return {"review": self._scope_review(principal, row)}

    def review_answer(self, principal: Principal, *, id: str, decision: str, expectedRevision: str | None = None,
                      feedback: str | None = None, steer: str | None = None) -> dict:
        if principal.is_operator:
            from .review_requests import operator_review_answer

            return operator_review_answer(self.client, id, decision=decision, feedback=feedback, steer=steer, by=principal.subject if principal.subject not in ("operator", "cli") else None)
        if expectedRevision is None:
            raise InvalidArgument("Missing required argument: expectedRevision.", field="expectedRevision")
        if self._rows_lack_owner():
            raise ToolForbidden("Reviews lack a tenant ownership key.")
        from .review_requests import answer_review
        from .operator_errors import GraphQLRequestError
        client = self.client

        class ConditionalReviewClient:
            def get_record(self, model: str, record_id: str):
                return client.get_record(model, record_id)

            def update_record_if(self, model: str, payload: dict, condition: dict):
                if model != "ReviewRequest" or payload.get("id") != id:
                    raise ValueError("Unexpected review update.")
                operation = """mutation ConditionalReview($input: UpdateReviewRequestInput!, $condition: ModelReviewRequestConditionInput) {
                  updateReviewRequest(input: $input, condition: $condition) { id }
                }"""
                try:
                    result = client.graphql(operation, {"input": payload, "condition": {
                        **condition, "updatedAt": {"eq": expectedRevision}}})
                except GraphQLRequestError as error:
                    if "ConditionalCheckFailed" in str(error):
                        raise StaleRevision("The review changed. Read it again and retry.") from error
                    raise
                if not result.get("updateReviewRequest"):
                    raise StaleRevision("The review changed. Read it again and retry.")
                return True

        row = client.get_record("ReviewRequest", id)
        if not row or row.get("state") != "open" or row.get("updatedAt") != expectedRevision:
            raise StaleRevision("The review changed. Read it again and retry.")
        self._scope_review(principal, row)
        from .publish_gate import RAISED_BY as PUBLISH_GATE_RAISER
        if row.get("raisedBy") == PUBLISH_GATE_RAISER:
            raise ToolForbidden("Publish approval requires a person.")
        result = answer_review(ConditionalReviewClient(), id, decision=decision, by=f"agent:{principal.subject}" if principal.is_agent else principal.subject, feedback=feedback, steer=steer, roles=["editor"])
        return {"review": {key: result[key] for key in ("id", "subject", "mode", "reason", "ask", "raisedBy", "raisedAt", "deadline", "state", "answer", "updatedAt", "outcome")}}

    def reviews_list(self, principal: Principal, *, subjectType: str | None = None, subjectId: str | None = None, state: str | None = None, mode: str | None = None,
                     kind: str | None = None, limit: int = 20, nextToken: str | None = None, raisedBy: str | None = None) -> dict:
        from .publish_gate import RAISED_BY as PUBLISH_GATE_RAISER

        if kind is not None and mode is not None:
            raise InvalidArgument("Give kind or mode, not both: kind is flag, soft-review, hard-gate, publish-approval or handoff.", field="kind")
        if kind == "handoff":
            return self._handoffs_as_reviews(principal, subjectType=subjectType, subjectId=subjectId)
        if kind in KIND_MODES:
            mode = KIND_MODES[kind]
        if principal.is_operator:
            from .review_requests import operator_reviews_list

            found = operator_reviews_list(self.client, state=state, mode=mode, raised_by=raisedBy, subject_type=subjectType, subject_id=subjectId)
            if kind == "publish-approval":
                found = {"reviews": [row for row in found["reviews"] if row.get("raisedBy") == PUBLISH_GATE_RAISER]}
            return found
        if kind != "publish-approval":
            for name, missing in (("subjectType", subjectType is None), ("subjectId", subjectId is None)):
                if missing:
                    raise InvalidArgument(f"Missing required argument: {name}.", field=name)
        if raisedBy is not None:
            raise InvalidArgument("Invalid argument: raisedBy. It is only available on the command line.", field="raisedBy")
        if self._rows_lack_owner():
            raise ToolForbidden("Reviews lack a tenant ownership key.")
        from .review_requests import STATES, read_review, rows_in_state
        if state is not None and state not in STATES:
            raise InvalidArgument(f"Invalid argument: state. Expected one of: {', '.join(STATES)}.", field="state")
        # Read from the state index, each state's partition when none is named; nextToken is how many matching rows were already returned.
        offset = int(nextToken) if nextToken and nextToken.isdigit() else 0
        def about_the_subject(row: dict) -> bool:
            if kind == "publish-approval":
                return row.get("raisedBy") == PUBLISH_GATE_RAISER and (subjectType is None or about(row, subjectType, subjectId))
            return about(row, subjectType, subjectId)

        def about(row: dict, wanted_type: str | None, wanted_id: str | None) -> bool:
            subject = read_review(row).get("subject")
            return isinstance(subject, dict) and subject.get("type") == wanted_type and (wanted_id is None or subject.get("id") == wanted_id)

        matching = [row for named in ((state,) if state else STATES) for row in rows_in_state(self.client, named)
                    if (mode is None or row.get("mode") == mode) and about_the_subject(row)]
        matching.sort(key=lambda row: str(row.get("raisedAt") or ""), reverse=True)
        page = matching[offset:offset + limit]
        following = str(offset + limit) if offset + limit < len(matching) else None
        return {"reviews": [self._scope_review(principal, row) for row in page], "nextToken": following}

    def _handoffs_as_reviews(self, principal: Principal, *, subjectType: str | None, subjectId: str | None) -> dict:
        """``reviews list --kind handoff``: the handoffs (Assignments asking an agent for work) in place of review requests, which a handoff is not."""
        from .handoff_records import responsibility_of

        if principal.is_operator:
            from . import agent_assignments
            from .assignments_commands import operator_assignments_list

            return {"reviews": [], "handoffs": operator_assignments_list(self.client, queue=agent_assignments.QUEUE_KEY)["assignments"]}
        if subjectType != "story" or not subjectId:
            raise InvalidArgument("Give --subject-type story and --subject-id for the Story whose handoffs to list.", field="subjectType")
        listed = self.assignments_list(principal, storyLineageId=subjectId)
        return {"reviews": [], "handoffs": [{**row, "responsibility": responsibility_of(row)} for row in listed["assignments"] if responsibility_of(row)]}


#: reviews list --kind: the three that are a review request's mode; publish-approval and handoff are read from who raised it and from the Assignments.
KIND_MODES = {"flag": "flag", "soft-review": "soft_review", "hard-gate": "hard_gate"}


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
SESSION_HELP = ("Supply provenance on reads and writes, or configure the X-Papyrus-Provenance HTTP header for this connection. "
                "For setup examples call papyrus guide provenance.")

UNIFIED_SCHEMA = {"type": "object",
                  "properties": {"command": {"type": "string", "maxLength": 4000}, "argv": {"type": "array", "items": {"type": "string"}, "maxItems": 64},
                                 "body": {"type": "string"}, "site": {"type": "string", "minLength": 1},
                                 "provenance": {"type": "object", "description": "Declare the actor for this call when the connection has no X-Papyrus-Provenance header.",
                                                "properties": {"actorKind": {"enum": ["agent", "person"]},
                                                               "executionMode": {"enum": ["interactive", "autonomous"]},
                                                               "agentVendor": {"type": "string"}, "agentProduct": {"type": "string"},
                                                               "modelName": {"type": "string"}, "modelVersion": {"type": "string"},
                                                               "modelVersionStatus": {"enum": ["reported", "unavailable"]}},
                                                "required": ["actorKind"], "additionalProperties": False}},
                  "additionalProperties": False}

PAPYRUS_DESCRIPTION = (
    "Read the newsroom with one CLI command per call: `<group> [<sub-noun>] <verb> [<id>] [--flag value]`. "
    "Pass shell-quoted `command` or an `argv` array. Put long Markdown in `body`. "
    "Use papyrus_write for [write] commands. Groups: {groups}. "
    "Start with `help`, then `<group> --help`, then `<group> <verb> --help` for flags and examples; `guide --list` lists workflow recipes. "
    "For writes, quote the `--version-id` and `--revision` returned by `show`. This server serves one site; `--site` is optional. "
    "Errors return `{{ok:false, error:{{code, message, usage}}}}`; `usage` is the exact line to fix the call.")

PAPYRUS_WRITE_DESCRIPTION = (
    "Papyrus newsroom, write side: the papyrus grammar for [write] commands only (approve, reject, set-rating, save-revision, request-publish, answer). "
    "Read first with papyrus: `show` returns the `--version-id` and `--revision` every write must quote, and a stale one is refused with `stale_revision`. "
    "Configure X-Papyrus-Provenance on your connection or provide provenance for each command, including reads. AI must declare actorKind agent, executionMode interactive or autonomous, agentVendor, agentProduct, "
    "modelName and modelVersionStatus. Send modelVersion for a reported version. Use unavailable if the provider withholds it. "
    "An AI acting for a person still declares itself an agent. "
    "Pass `command` or `argv`; put Story Markdown in `body`, never in the command line. Run `<group> <verb> --help` on papyrus for flags. "
    "Errors return `{{ok:false, error:{{code, message, usage}}}}`.")


def _runnable(verb: Verb, staff: Any) -> bool:
    """A verb runs, is listed and is shown in help only where the site's available commands include its words and the site has its handler. A system read
    parses for anyone and is refused to a person outside the site's admin group."""
    if verb.lane not in (EDITORIAL, SYSTEM_READ) or verb.cli_function:
        return False
    command = verb.command
    return (command.audience == STAFF and verb.words in getattr(staff, "available_commands", ())
            and callable(getattr(staff, command.handler, None)))


def _listed(verb: Verb, staff: Any) -> bool:
    """Shown in help and in the tool description: a system read only to the site's admin group."""
    return _runnable(verb, staff) and (verb.lane == EDITORIAL or bool(getattr(staff, "site_admin", False)))


def _unified_definitions(staff: Any) -> list[dict]:
    runnable = [verb for verb in GRAMMAR if _listed(verb, staff)]
    groups = ", ".join(f"{group.name} ({group.summary.rstrip('.')})" for group in GROUPS if any(verb.noun == group.name for verb in runnable))
    tools = [{"name": "papyrus", "title": "Papyrus (read)", "description": PAPYRUS_DESCRIPTION.format(groups=groups or "none") + " " + SESSION_HELP, "inputSchema": UNIFIED_SCHEMA,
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
        raise CommandLineError("invalid_request", f"Unknown input {_shown(unknown[0])}. This tool accepts command, argv, body, site and provenance.", usage)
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


#: The verbs whose result the MCP Apps card renders, and the commands the card may offer (``lib/mcp/cards.ts`` ``cardCommands`` lists the same words).
CARD_VERBS = {("stories", "show"), ("references", "show")}
CARD_COMMANDS = ("stories show", "stories list-evidence", "stories next-steps", "stories set-rating",
                 "references show", "references approve", "references reject", "references set-rating",
                 "reviews list", "reviews show", "reviews answer")


def card_commands(staff: Any) -> list[str]:
    """The card commands this site runs, for the card to decide which buttons to draw."""
    return [words for words in CARD_COMMANDS if _runnable(BY_PATH[tuple(words.split())], staff)]


def call_unified_tool(principal: Principal, name: str, arguments: dict, *, staff: Any, meta: dict | None = None) -> dict:
    """Run one papyrus command on the tool it belongs to (papyrus reads, papyrus_write writes). Every outcome the grammar can explain is an envelope; a failure from the site itself
    is raised as it is, carrying the command's usage line for the service to return."""
    try:
        command, argv, body, site = _unified_input(arguments)
        tokens = argv if argv is not None else tokenize(command or "")
        parsed = parse_command(tokens, body=body, site=site, runnable=lambda verb: _runnable(verb, staff), tool=name)
        if parsed.site is not None and _normal_site(parsed.site) not in staff.site_names:
            names = sorted(staff.site_names)
            raise CommandLineError("unknown_site", f"This server serves {names[0]} only; omit --site." if names else "This server serves one site; omit --site.", "papyrus help")
        if isinstance(parsed, Help):
            return {"ok": True, "result": {"text": render_help(parsed.path, lambda verb: _listed(verb, staff))}}
        if isinstance(parsed, Guide):
            listed = lambda verb: _listed(verb, staff)
            return {"ok": True, "result": {"topics": guide_topics(listed)} if parsed.topic is None else guide_topic(parsed.topic, listed)}
        verb = parsed.verb
        if verb.lane == OPERATOR_WRITE:
            raise CommandLineError("forbidden", "CLI-only command.", usage_line(verb))
        if verb.lane == SYSTEM_READ and not getattr(staff, "site_admin", False):
            raise CommandLineError("forbidden", f"papyrus {verb.words} is for the site's admin group (admin). Ask an admin, or run it on the command line with operator credentials.", usage_line(verb))
    except CommandLineError as error:
        return error.envelope()
    try:
        from .story_provenance import declaration, editing_as
        try:
            actor = declaration(arguments.get("provenance"), agent_only=principal.is_agent)
        except ValueError as error:
            return CommandLineError("invalid_provenance", str(error), usage_line(verb)).envelope()
        if actor["actorKind"] == "agent" and not principal.is_agent:
            from dataclasses import replace

            principal = replace(principal, is_agent=True)
        with editing_as(actor):
            result = run_command(principal, verb, parsed.arguments, staff=staff)
    except Exception as error:
        try:
            error.papyrus_usage = usage_line(verb)
        except AttributeError:
            pass
        raise
    if meta is not None and verb.path in CARD_VERBS:
        meta["papyrus"] = {"availableCommands": card_commands(staff)}
    return {"ok": True, "result": result}
