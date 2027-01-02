"""The command runner every surface shares: the CLI, the hosted MCP tools and the tests run a grammar verb through ``run_command`` and ``StaffReads``.

Typed site-tool boundary. Authentication and transactional writes belong to the site adapter.

The adapter is bound to one verified request, not a process-wide credential. Conditional
writes must be implemented atomically by that adapter; this module never emulates them
with a read followed by an unconditional update.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .images.handlers import Caller
from .reference_policy import REFERENCE_REJECTION_REASON_CODES
from .reference_vote import acceptance_of, latest_vote


@dataclass(frozen=True)
class Principal:
    kind: str
    subject: str
    site_subject: str | None = None
    is_agent: bool = False
    delegated_by: str | None = None
    is_operator: bool = False
    is_scheduled_knowledge_run: bool = False


from .command_registry import BY_PATH, STAFF, STAFF_COMMAND_WORDS, Verb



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


def checked_type_argument(value: object, static_directory=None) -> str | None:
    """A command's or tool's ``type`` argument, checked as ``story_types.checked_story_type`` checks ``--type``: ``None`` stays ``None``, and a name the site does not offer
    (when its own ``projection.json`` list can be read) is an ``InvalidArgument`` naming the types it offers. Nothing here lists types."""
    if value is None:
        return None
    from .story_types import checked_story_type

    try:
        return checked_story_type(value, static_directory)
    except ValueError as error:
        raise InvalidArgument(str(error), field="type") from None


class NotFound(ToolError):
    code = "not_found"


class Unavailable(ToolError):
    code = "unavailable"


class SearchNotBuilt(Unavailable):
    """The site has no search document yet (``mcp_discovery``): an operator builds it once."""


class GuidanceRequired(ToolError):
    """The site's ``requireGuidanceReceipt`` setting refused an agent's picture write that quoted no receipt for the current guidance (hints/tripwire.py).
    ``finding`` holds the facts the refusal's hint is built from; nothing was written."""
    code = "guidance_required"

    def __init__(self, finding: dict):
        super().__init__("This site requires a receipt for the current picture guidance before an agent puts a picture on a Story; nothing was saved. "
                         "Read the guidance the hint names, then quote its receipt with --guidance.", field="guidance")
        self.finding = finding


class ApprovalRequired(ToolError):
    """A person must decide, and nothing changed: the publish gate filed (or found) a review request (publish_gate.py). ``code`` is the gate's
    (``approval-required`` or ``approval-rejected``), ``finding`` the request and version the refusal's hint names, ``usage`` how a person approves."""

    def __init__(self, code: str, message: str, finding: dict):
        super().__init__(message)
        self.code, self.finding = code, finding
        request = finding.get("reviewRequestId") or "the review request"
        self.usage = (f"A person approves {request} in the Notification Center (the console's home page); an agent cannot approve it. "
                      "papyrus reviews show " + str(request) + " reads it.") if code == "approval-required" else \
            "A person refused this version. Save a changed version and publish it to ask again."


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
                    "predictedAcceptProbability predictionDecidedAt curationSectionId captureState "
                    "curationStatusUpdatedBy curationStatusUpdatedAt curationStatusReason curationActorKind curationDelegation")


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
    """The editorial metadata an editor or agent reads before deciding anything about a Story (PPY-08e5a6): its address, dek, blurb, authors, front matter."""
    from .item_front_matter import dek_from_front_matter, front_matter, parse_object

    front = front_matter(row)
    text = parse_object(row.get("metadata")).get("frontMatterYaml")
    authors = front.get("authors") or front.get("author") or front.get("byline") or row.get("byline")
    if isinstance(authors, str):
        authors = [authors]
    fields = {"slug": row.get("slug"), "section": row.get("section"), "publishedAt": row.get("publishedAt"),
              "dek": row.get("deck") or dek_from_front_matter(front), "blurb": front.get("blurb"),
              "authors": authors or [], "frontMatter": text if isinstance(text, str) and text.strip() else None}
    if row.get("lineageId") or row.get("id"):
        from .console_links import story_newsroom_path

        fields["newsroomPath"] = story_newsroom_path(row)   # the newsroom link's path: /stories/<public id>, the current version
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
        if rule.get("repeatable") and isinstance(value, list):   # a flag the CLI lets be given again arrives as a list
            for each in value:
                _validate({"properties": {key: {**rule, "repeatable": False}}, "required": []}, {key: each})
            continue
        if ((kind == "string" and (not isinstance(value, str) or len(value) < rule.get("minLength", 0)))
            or (kind == "integer" and (type(value) is not int or value < rule.get("minimum", value) or value > rule.get("maximum", value)))
            or (kind == "number" and (isinstance(value, bool) or not isinstance(value, (int, float)) or value < rule.get("minimum", value) or value > rule.get("maximum", value)))
            or (kind == "object" and not isinstance(value, dict))
            or (kind == "boolean" and type(value) is not bool)
            or ("enum" in rule and value not in rule["enum"])):
            raise InvalidArgument(f"Invalid argument: {key}{_range_hint(rule)}.", field=key)


def run_command(principal: Principal, verb: "Verb | str", arguments: dict, *, staff: Any) -> dict:
    """The one internal dispatch: the papyrus tools, the CLI and tests run a grammar verb, given as a Verb or by its words, through the site's handler.
    The verb's fixed arguments are added; the site must offer the verb's words in ``staff.available_commands``."""
    found = verb if isinstance(verb, Verb) else BY_PATH.get(tuple(verb.split()))
    if found is None or not found.route:
        raise ToolForbidden("Command is unavailable.")
    # --- guidance receipts (PPY-66fe84): a picture write quotes --guidance; a guidance read returns its receipt. Both stay out of the handlers. ---
    from .hints.receipts import MalformedReceipt, take_guidance, with_receipt

    try:
        arguments, quoted = take_guidance(found.words, arguments)
    except MalformedReceipt as error:
        raise InvalidArgument(str(error), field="guidance") from None
    try:
        staff.guidance_receipts = tuple(quoted)
    except AttributeError:   # a test's stand-in staff that takes no attributes
        pass
    # --- the picture-guidance tripwire (PPY-c2747f): an agent's write that puts a picture on a Story without its guidance warns, or is refused where the site says so ---
    from .hints import tripwire

    try:
        missing = tripwire.check(principal, found.words, arguments, list(quoted), staff)
    except Exception:   # noqa: BLE001 - the tripwire is advice unless the site makes it a rule; a site fact it cannot read leaves the write alone
        missing = None
    if missing is not None and tripwire.required(staff):
        raise GuidanceRequired(missing)
    result = _dispatch(principal, found.command, {**arguments, **found.fixed}, staff=staff, words=found.words)
    if missing is not None:
        result = tripwire.with_warning(result, missing)
    if found.words == "images candidates create" and isinstance(result, dict):   # one indexed read, so a hint can say when the site stores no visual style
        try:
            result = {**result, "imageStyleVersion": tripwire.image_style_version(getattr(staff, "client", None))}
        except Exception:   # noqa: BLE001 - the fact is for a hint; the candidate stands without it
            pass
    return with_receipt(found.words, arguments, result)


def _dispatch(principal: Principal, command: Any, arguments: dict, *, staff: Any, words: str) -> dict:
    """Validate the arguments against the command's schema and run its handler, if the site offers ``words`` and has the handler."""
    _identity(principal)
    if command.audience != STAFF or principal.kind != "staff":
        raise ToolForbidden("Command is unavailable to this identity.")
    schema = command.schema_for(principal.is_operator)
    _validate(schema, arguments)
    operation = getattr(staff, command.handler, None)
    if words not in getattr(staff, "available_commands", ()) or not callable(operation):
        raise RuntimeError("Site operation is unavailable.")
    # The one place a command's Story arguments are read: a public id, a public or console address or a pre-switch slug address becomes the lineage id the handlers take (PPY-1db4fe9c).
    from .story_reference import resolve_story_arguments

    arguments, resolved = resolve_story_arguments(staff, words, schema["properties"], arguments)
    # a command that runs a row of the operation table is handed the row's name and the arguments
    result = operation(principal, command.operation, arguments) if command.operation else operation(principal, **arguments)
    return {**result, "resolvedFrom": resolved} if resolved and isinstance(result, dict) else result


from .story_reporting import working_rows
from .story_public_mapping import PublicAddresses   # the public id and address beside the lineage id (PPY-1db4fe9c)
from .mcp_story_writes import StaffStoryWrites
from .navigation_commands import StaffNavigation   # CLI front end (PPY-6326a5 slice): sites list and today
from .reference_pdf_attachment import StaffReferencePdfCommands
from .mcp_reference_curation import StaffReferenceCuration, reference_progress   # references and knowledge (PPY-617c64, PPY-08bb30)
from .mcp_knowledge import StaffKnowledge
from .mcp_topics import StaffTopics   # PPY-5e07e7: topics model --dry-run
from .mcp_coverage import StaffCoverage   # PPY-1ef7bb: stories coverage
from .mcp_discovery import StaffDiscovery   # PPY-388a28: stories list/search, references list/search
from .mcp_automation_commands import StaffAutomationCommands   # PPY-50ce3b: procedures, monitors, announcements, assignments create
from .mcp_story_commands import StaffStoryCommands   # stories group (PPY-617c64, PPY-802c06): the commands that change a Story


from .staff_visuals import StaffFigureCommands, StaffImageCommands   # PPY-9ee137: images and figures
from .staff_guidelines import StaffGuidelineCommands   # PPY-9ee137: guidelines
from .staff_system import StaffSystemReads   # PPY-7f1d9e: system
from .skills import StaffSkillCommands   # PPY-41bb26: skills list and show
from .file_requests import StaffFileRequests   # PPY-c08b0b: files request


DECISION_ANSWER = "ok action referenceId status reasonCode"
STARS_ANSWER = "ok referenceId stars status"
DIRECT_DECISION_ARGUMENTS = {"referenceId": "ID!", "action": "String!", "note": "String", "reasonCode": "String", "agentLabel": "String"}
AGENT_DECISION_ARGUMENTS = {"referenceId": "ID!", "lineageId": "ID!", "expectedRevision": "String!", "action": "String!", "note": "String", "reasonCode": "String"}
DIRECT_STARS_ARGUMENTS = {"referenceId": "ID!", "stars": "Int", "agentLabel": "String"}
AGENT_STARS_ARGUMENTS = {"referenceId": "ID!", "lineageId": "ID!", "stars": "Int!", "expectedRevision": "String!"}


def instruction_record(principal: Any, on_instruction_of: str | None, quote: str | None) -> dict[str, str | None]:
    """Who asked for a Reference decision, their words and the agent that carried them; empty when neither was given."""
    given = {name: text.strip() for name, text in (("onInstructionOf", on_instruction_of or ""), ("quote", quote or "")) if text.strip()}
    return {**given, "agentLabel": signed_in_agent_label(principal)} if given else {}


def reference_mutation(operation: str, field: str, argument_types: dict[str, str], answer: str, instruction: dict[str, str | None]) -> str:
    """The mutation text. The instruction's arguments are declared only when there is one, so a site that does not have them yet still takes every other decision."""
    types = {**argument_types, **{name: "String" for name in instruction}}
    declared = ", ".join(f"${name}: {graphql_type}" for name, graphql_type in types.items())
    passed = ", ".join(f"{name}: ${name}" for name in types)
    return f"mutation {operation}({declared}) {{\n  {field}({passed}) {{ {answer} }}\n}}"


def caller_from_principal(principal: Any) -> Caller:
    """A staff principal as a caller: an agent when the principal says so (``is_agent``), a person otherwise."""
    return Caller(kind="agent" if getattr(principal, "is_agent", False) else "person", subject=getattr(principal, "subject", "") or "",
                  delegated_by=getattr(principal, "delegated_by", None))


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
    StaffReferencePdfCommands,
    StaffKnowledge,
    StaffTopics,   # topics model --dry-run (PPY-5e07e7)
    StaffCoverage,   # what the newsroom already covers about a lead (PPY-1ef7bb)
    StaffDiscovery,   # ranked list and search from the search document (PPY-388a28)
    StaffAutomationCommands,
    StaffImageCommands,
    StaffFigureCommands,
    StaffGuidelineCommands,
    StaffSystemReads,
    StaffStoryCommands,
    StaffSkillCommands,
    StaffFileRequests,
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
        return self._reference_get(principal, lineageId=lineageId, vote_neighbours=True)

    def _reference_get(self, principal: Principal, *, lineageId: str, vote_neighbours: bool = False) -> dict:
        self._reference_scope()
        query = """query CurrentReference($lineageId: ID!, $limit: Int!, $nextToken: String) {
          listReferencesByLineageAndVersion(lineageId: $lineageId, limit: $limit, nextToken: $nextToken) {
            items { %s }
            nextToken
          }
        }""" % REFERENCE_FIELDS
        field = "curationNeighbours"
        list_field = "listReferencesByLineageAndVersion"
        if vote_neighbours:
            query = query.replace(REFERENCE_FIELDS, f"{REFERENCE_FIELDS} {field}")
        every_version = self._every_page_of_lineage_versions(query, list_field, lineageId, kind="Reference")
        rows = [r for r in every_version if r and r.get("lineageId") == lineageId and r.get("versionState") == "current"]
        if len(rows) != 1 or not rows[0].get("updatedAt"):
            raise NotFound(f"Reference {_shown(lineageId)} was not found, or has no single current version.")
        self._reference_belongs(rows[0])
        card = _reference_card(rows[0])
        card["acceptance"] = acceptance_of(rows[0])   # automatic or a person's, and who: from the recorded actor kind
        if vote_neighbours:
            vote = latest_vote(rows[0])
            card["neighbours"] = vote["neighbours"] if vote else None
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
                         expectedRevision: str, decision: str, note: str | None = None, reasonCode: str | None = None,
                         onInstructionOf: str | None = None, quote: str | None = None) -> dict:
        self._reference_scope()
        if decision == "reject" and not (note or "").strip():
            raise InvalidArgument("Invalid argument: note. A rejection needs a reason.", field="note")
        if reasonCode is not None and reasonCode not in REFERENCE_REJECTION_REASON_CODES:
            raise InvalidArgument(f"Invalid argument: reasonCode. Use one of: {', '.join(sorted(REFERENCE_REJECTION_REASON_CODES))}.", field="reasonCode")
        current = self._reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise StaleRevision("The Reference changed. Refresh the card and try again.")
        instruction = instruction_record(principal, onInstructionOf, quote)
        if self.decides_as_signed_in_person:
            direct = self.client.graphql(
                reference_mutation("ReviewReference", "reviewReferenceCuration", DIRECT_DECISION_ARGUMENTS, DECISION_ANSWER, instruction),
                {"referenceId": expectedCurrentVersionId, "action": decision, "note": note, "reasonCode": reasonCode,
                 "agentLabel": signed_in_agent_label(principal), **instruction})
            answer = direct.get("reviewReferenceCuration")
            if not isinstance(answer, dict) or not answer.get("ok"):
                raise RuntimeError("The site did not confirm the Reference decision.")
            return {"decision": answer, **self._reference_get(principal, lineageId=lineageId)}
        result = self.client.graphql(
            reference_mutation("AgentReviewReference", "agentReviewReferenceCuration", AGENT_DECISION_ARGUMENTS, DECISION_ANSWER, instruction),
            {"referenceId": expectedCurrentVersionId, "lineageId": lineageId, "expectedRevision": expectedRevision, "action": decision, "note": note,
             "reasonCode": reasonCode, **instruction})
        answer = result.get("agentReviewReferenceCuration")
        if not isinstance(answer, dict) or not answer.get("ok"):
            raise RuntimeError("The site did not confirm the Reference decision.")
        return {"decision": answer, **self._reference_get(principal, lineageId=lineageId)}

    def reference_approve(self, principal: Principal, **arguments: Any) -> dict:
        return self._decide_reference(principal, **arguments)

    def reference_reject(self, principal: Principal, **arguments: Any) -> dict:
        return self._decide_reference(principal, **arguments)

    def reference_set_rating(self, principal: Principal, *, lineageId: str, expectedCurrentVersionId: str,
                       expectedRevision: str, stars: int, onInstructionOf: str | None = None, quote: str | None = None) -> dict:
        self._reference_scope()
        current = self._reference_get(principal, lineageId=lineageId)["reference"]
        if current["id"] != expectedCurrentVersionId or current["updatedAt"] != expectedRevision:
            raise StaleRevision("The Reference changed. Refresh the card and try again.")
        instruction = instruction_record(principal, onInstructionOf, quote)
        if self.decides_as_signed_in_person:
            return self._direct_stars(principal, lineageId, expectedCurrentVersionId, stars, instruction)
        result = self.client.graphql(
            reference_mutation("AgentReferenceStars", "agentSetReferenceStars", AGENT_STARS_ARGUMENTS, STARS_ANSWER, instruction),
            {"referenceId": expectedCurrentVersionId, "lineageId": lineageId, "stars": stars, "expectedRevision": expectedRevision, **instruction})
        if not (result.get("agentSetReferenceStars") or {}).get("ok"):
            raise RuntimeError("The site did not confirm the Reference rating.")
        return {"rating": result["agentSetReferenceStars"], **self._reference_get(principal, lineageId=lineageId)}

    def _direct_stars(self, principal: Principal, lineage_id: str, reference_id: str, stars: int | None, instruction: dict[str, str | None] | None = None) -> dict:
        """Rate (1 to 5) or clear (``None``) as the signed-in person, through the editors' own ``setReferenceStars``."""
        result = self.client.graphql(
            reference_mutation("SetReferenceStars", "setReferenceStars", DIRECT_STARS_ARGUMENTS, STARS_ANSWER, instruction or {}),
            {"referenceId": reference_id, "stars": stars, "agentLabel": signed_in_agent_label(principal), **(instruction or {})})
        if not (result.get("setReferenceStars") or {}).get("ok"):
            raise RuntimeError("The site did not confirm the Reference rating.")
        return {"rating": result["setReferenceStars"], **self._reference_get(principal, lineageId=lineage_id)}

    def _every_page_of_lineage_versions(self, operation: str, list_field: str, lineage_id: str, *, kind: str) -> list[dict]:
        """Every version row of one lineage, following the index's pages until the store has no more: the store ends a page at a size limit, so a lineage with long bodies spans several pages well before it reaches the row limit. A page token seen twice is a loop and is refused."""
        rows: list[dict] = []
        next_token = None
        seen_tokens: set[str] = set()
        while True:
            page = self.client.graphql(operation, {"lineageId": lineage_id, "limit": 100, "nextToken": next_token}).get(list_field) or {}
            rows.extend(row for row in page.get("items", []) if row)
            next_token = page.get("nextToken")
            if not next_token:
                return rows
            if next_token in seen_tokens:
                raise ValueError(f"{kind}'s version index repeated a page token, so it cannot be read to the end.")
            seen_tokens.add(next_token)

    def _story_versions(self, lineage_id: str, *, ignore_other_tenants: bool = False) -> list[dict]:
        """Every saved version of a Story. A row of another tenant is refused as a mismatch, or with ``ignore_other_tenants`` is left out (so the Story reads as not there)."""
        from .editorial_context import _check_tenant
        operation = """query StoryVersions($lineageId: ID!, $limit: Int!, $nextToken: String) {
          listItemsByLineageAndVersion(lineageId: $lineageId, limit: $limit, nextToken: $nextToken) {
            items { id lineageId versionNumber versionState versionCreatedAt versionCreatedBy changeReason updatedAt publishedAt tenantId slug title headline deck byline type section stage status bodyMarkus metadata starRating starRevision starRatedBy starRatedAt language languageGroupId }
            nextToken
          }
        }"""
        every_version = self._every_page_of_lineage_versions(operation, "listItemsByLineageAndVersion", lineage_id, kind="Story")
        rows = [row for row in every_version if row and row.get("lineageId") == lineage_id]
        if ignore_other_tenants:
            rows = [row for row in rows if (row.get("tenantId") or None) == (getattr(self.client, "tenant_id", None) or None)]
        for row in rows:
            _check_tenant(self.client, row)
        return rows

    def story_get(self, principal: Principal, *, lineageId: str, bucket: str | None = None, version: int | None = None) -> dict:
        if version is not None:
            # A saved version's text, on demand: stories versions list lists them without it (PPY-d0e24e).
            rows = [row for row in self._story_versions(lineageId) if int(row.get("versionNumber") or 0) == version]
            if not rows:
                raise NotFound(f"Version {version} of Story {_shown(lineageId)} was not found.")
            return {"story": {**_story_fields(rows[0]), **PublicAddresses().fields(rows[0])}}
        current = working_rows(self._story_versions(lineageId))
        if not current:
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        if len(current) != 1:
            raise ValueError("Story has no unambiguous current version.")
        card = {**_story_fields(current[0]), **PublicAddresses().fields(current[0]), **self._story_links(lineageId)}   # the lineage id, the public id and the address a reader sees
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
                    title = self._reference_get(Principal("staff", "links"), lineageId=target)["reference"].get("title")
                except NotFound:
                    title = None   # the link names a Reference that no longer has a current version: listed by id
                references.append({"referenceLineageId": target, "title": title, "role": metadata.get("role", "consulted"), "citationKey": metadata.get("citationKey")})
            elif relation.get("objectKind") == "semanticNode" and relation.get("predicate") in CONCEPT_LINK_PREDICATES:
                node = next((row for row in self.client.list_by_index("semanticNodesByLineage", target) if row.get("versionState", "current") == "current"), {})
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

    def story_versions_list(self, principal: Principal, *, lineageId: str) -> dict:
        rows = self._story_versions(lineageId)
        if not rows:
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        return {"versions": [_version_fields(row) for row in sorted(rows, key=lambda r: int(r.get("versionNumber") or 0), reverse=True)],
                "note": "Metadata only. Read one version's text with stories show and its version number."}

    def story_preview_show(self, principal: Principal, *, lineageId: str, version: int | None = None, full: bool = False) -> dict:
        """A saved version of a Story drawn in the site's layout. The Story is read here with the caller's own token (a Story of another site is not found), then
        the site draws that version with its projector (the ``preview`` operation of ``storyCommand``), which writes nothing. ``full`` only asks the command line to print the markup."""
        _identity(principal)
        if principal.kind != "staff":
            raise ToolForbidden("Only the site's staff can preview a draft.")
        rows = self._story_versions(lineageId, ignore_other_tenants=True)
        if not rows:
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        if version is None:
            row = (working_rows(rows) or rows)[0]
        else:
            found = [candidate for candidate in rows if int(candidate.get("versionNumber") or 0) == version]
            if not found:
                raise NotFound(f"Version {version} of Story {_shown(lineageId)} was not found.")
            row = found[0]
        drawn = self._story_operation(principal, "preview", {"lineageId": lineageId, "version": str(int(row.get("versionNumber") or 0))})
        fields = _story_fields(row)
        from .console_links import ConsoleLinkError, resolve_console_url, story_newsroom_path, story_url

        try:   # the Story's address in the newsroom console, for a host that cannot draw the layout; absent where the site does not say where its console is
            console = story_url(resolve_console_url(published=lambda _key: None), story_newsroom_path(row))
        except ConsoleLinkError:
            console = None
        return {"preview": {"lineageId": lineageId, "title": row.get("title") or row.get("headline"), "dek": fields.get("dek"), "versionNumber": int(row.get("versionNumber") or 0),
                            "versionId": row["id"], "versionState": row.get("versionState"), "revision": _revision(row), "markup": drawn["markup"],
                            "stylesheets": drawn["stylesheets"], "bodyClass": drawn.get("bodyClass", ""), "origin": drawn["origin"],
                            **({"consoleUrl": console} if console else {})}}

    def story_preview_link(self, principal: Principal, *, lineageId: str, version: int | None = None) -> dict:
        """Where to send a person to read a Story before it is published: its public draft-preview address, or why it has none (``preview_link``)."""
        _identity(principal)
        if principal.kind != "staff":
            raise ToolForbidden("Only the site's staff can make a preview link.")
        if not self._story_versions(lineageId, ignore_other_tenants=True):
            raise NotFound(f"Story {_shown(lineageId)} was not found.")
        args = {"lineageId": lineageId, **({"version": str(version)} if version is not None else {})}
        return {"previewLink": self._story_operation(principal, "preview_link", args)}

    def story_evidence_list(self, principal: Principal, *, lineageId: str, limit: int = 20, nextToken: str | None = None) -> dict:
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
    _STEP_COMMANDS = {"coverage": "stories coverage", "draft": "stories save-revision", "rated": "stories set-rating", "publish": "stories publish"}

    def _illustration_inputs(self, current: dict) -> dict:
        """What the Illustration step reads, as the command line reads it (``newsroom_process.story_facts``): the type, the site's policy and, for a type that
        needs a cover, the Story's media. Whatever cannot be read leaves the pictures unread (``unknown``); a type needing no cover still reads ``not_applicable``."""
        from .newsroom_process import _metadata_of
        from .story_illustration import inputs_for_item, type_only_inputs

        try:
            return inputs_for_item(self.client, current, _metadata_of(current))
        except Exception:   # noqa: BLE001 - never guess: the type alone is judged
            return type_only_inputs(current)

    def story_procedure_show(self, principal: Principal, *, lineageId: str, verbose: bool = False) -> dict:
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
                 "checkRun": None, "checkRunError": True, "rating": rating,
                 "illustration": self._illustration_inputs(current)}   # without it the step reads unknown, and a Story type needing no cover would block publishing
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
            from .newsroom_process import _text_fingerprints

            facts["textFingerprints"] = _text_fingerprints(versions)
            from .newsroom_process import _rewrite_versions

            facts["rewrites"] = _rewrite_versions(versions)
            assessment = resolve(assessment, stored, facts)
        offered = getattr(self, "available_commands", ())

        def brief(row: dict) -> dict:
            words = self._STEP_COMMANDS.get(row["key"])
            result = {"key": row["key"], "title": row["title"], "stage": row["stage"], "state": row["state"], "optional": row["optional"],
                      "command": words if words in offered else None}
            if verbose:
                result.update(role=row["role"], status=row["status"], manual=row["manual"], versioned=row["versioned"])
            return result

        from .newsroom_process import CLOSED_STATES
        from .story_next_commands import hint_facts, next_stage_after

        open_steps = [{"key": row["key"], **({"historic": True} if row.get("historic") else {})} for row in assessment["steps"]
                      if row["status"] == "live" and not row["optional"] and row["key"] != "publish" and row["state"] not in CLOSED_STATES]
        return {"procedure": {"stage": assessment["stage"], "next": brief(assessment["next"]) if assessment["next"] else None,
                              "openSteps": open_steps, "publishing": self._publishing_judgement(current, lineageId, open_steps),
                              "skipped": [brief(row) for row in assessment["skipped"]], "steps": [brief(row) for row in assessment["steps"]],
                              "note": "A step with no command is done by a person or on the Papyrus command line; this server cannot run it.",
                              **hint_facts(lineageId, current, assessment["steps"], next_stage=next_stage_after(assessment["stage"]))}}   # the next-step hints read these

    def _publishing_judgement(self, current: dict, lineage: str, open_steps: list[dict]) -> dict:
        """How publishing the Story's current version would be judged and which open steps would block it (``story_checklist.publication_kind``): a tweak of a Story
        that is public now is held only by what it changed (its cover, a changed cited sentence); a first publication, a rewrite and a Story that is not public meet every
        open required step. Reads only."""
        from .newsroom_process import procedure_of as site_procedure
        from .story_checklist import NOT_PUBLIC, TWEAK, _tweak_problems, publication_kind

        try:
            kind, live = publication_kind(self.client, current, lineage)
            if kind == TWEAK:
                blocked = [key for key, _, _ in _tweak_problems(self.client, current, live, lineage, site_procedure(self.client))]
                words = "a tweak of the live Story: only what it changed is judged"
            else:
                blocked = [row["key"] for row in open_steps]
                words = ("not public now (a first publication, or unpublished or retired): the whole checklist applies" if kind == NOT_PUBLIC
                         else "a rewrite of the live Story: the whole checklist applies")
        except Exception as error:   # noqa: BLE001 - say that it could not be judged, never guess
            return {"judgedAs": None, "blockedBy": None, "note": f"Not computed: {str(error)[:160]}"}
        return {"judgedAs": kind, "blockedBy": blocked, "note": words}

    def _story_checklist(self, lineage_id: str) -> list[dict]:
        """The Story's stored checklist (one index read by parent). A tenant's client reads its own rows: every sub-task carries the tenant key, so a shared backend shows the stored steps, not the records' guess."""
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

    CONCEPT_SHOW_FIELDS = ("id", "lineageId", "versionNumber", "versionState", "nodeKey", "nodeKind", "displayName", "status", "updatedAt")

    def _current_concepts(self, identifier: str) -> list[dict]:
        """The current Concept rows a record id, node key or lineage id names: a get and two index queries, never a list of the concept table."""
        found: dict[str, dict] = {}
        row = self.client.get_record("SemanticNode", identifier)
        for candidate in ([row] if row else []) + list(self.client.list_by_index("semanticNodesByNodeKey", identifier)) + list(self.client.list_by_index("semanticNodesByLineage", identifier)):
            if candidate.get("versionState", "current") == "current":
                found[candidate["id"]] = candidate
        return list(found.values())

    def knowledge_concept_show(self, principal: Principal, *, id: str) -> dict:
        """One Concept, named by any id the other commands print: its node key (``editor_concept--privacy``), its lineage id or its record id."""
        self._reference_scope()  # SemanticNode, like Reference, has no tenant key.
        rows = self._current_concepts(id)
        if not rows:
            raise NotFound(f"Concept {_shown(id)} was not found.")
        if len(rows) > 1:
            raise InvalidArgument(f"{_shown(id)} names more than one Concept; use its node key.", field="id")
        return {"concept": {name: rows[0].get(name) for name in self.CONCEPT_SHOW_FIELDS}}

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
        return {key: review[key] for key in ("id", "subject", "mode", "reason", "ask", "raisedBy", "raisedAt", "deadline", "state", "answer", "links", "updatedAt", "outcome")}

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
                      feedback: str | None = None, steer: str | None = None, onInstructionOf: str | None = None, quote: str | None = None) -> dict:
        if principal.is_operator:
            from .review_requests import operator_review_answer

            return operator_review_answer(self.client, id, decision=decision, feedback=feedback, steer=steer, by=principal.subject if principal.subject not in ("operator", "cli") else None,
                                          on_instruction_of=onInstructionOf, quote=quote)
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
        result = answer_review(ConditionalReviewClient(), id, decision=decision, by=f"agent:{principal.subject}" if principal.is_agent else principal.subject, feedback=feedback, steer=steer, roles=["editor"],
                               on_instruction_of=onInstructionOf, quote=quote)
        return {"review": {key: result[key] for key in ("id", "subject", "mode", "reason", "ask", "raisedBy", "raisedAt", "deadline", "state", "answer", "updatedAt", "outcome")}}

    def review_reopen(self, principal: Principal, *, id: str, note: str | None = None, onInstructionOf: str | None = None, quote: str | None = None) -> dict:
        from .review_requests import reopen_review

        row = self.client.get_record("ReviewRequest", id)
        if not row:
            raise NotFound(f"Review {_shown(id)} was not found.")
        self._scope_review(principal, row)
        reopened = reopen_review(self.client, id, by=f"agent:{principal.subject}" if principal.is_agent else principal.subject, note=note,
                                 agent=bool(principal.is_agent), on_instruction_of=onInstructionOf, quote=quote)
        return {"review": {key: reopened[key] for key in ("id", "subject", "mode", "reason", "ask", "raisedBy", "raisedAt", "deadline", "state", "answer", "updatedAt", "outcome")}}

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
        names_no_subject = subjectType is None and subjectId is None
        if kind != "publish-approval" and not (names_no_subject and self._sees_every_open_review_on_today(principal)):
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
            return subjectType is None or about(row, subjectType, subjectId)

        def about(row: dict, wanted_type: str | None, wanted_id: str | None) -> bool:
            subject = read_review(row).get("subject")
            return isinstance(subject, dict) and subject.get("type") == wanted_type and (wanted_id is None or subject.get("id") == wanted_id)

        matching = [row for named in ((state,) if state else STATES) for row in rows_in_state(self.client, named)
                    if (mode is None or row.get("mode") == mode) and about_the_subject(row)]
        matching.sort(key=lambda row: str(row.get("raisedAt") or ""), reverse=True)
        page = matching[offset:offset + limit]
        following = str(offset + limit) if offset + limit < len(matching) else None
        return {"reviews": [self._scope_review(principal, row) for row in page], "nextToken": following}

    def _sees_every_open_review_on_today(self, principal: Principal) -> bool:
        """Whether the site itself shows this caller every open review: the backend answers Today only for an editor or admin of this site, so its answer is the
        authority here, never the caller's own claims. Anything but an answer (refused, unreachable, another tenant) means no, and the caller names a record as before."""
        try:
            self.today(principal)
        except Exception:  # noqa: BLE001 - whatever the reason, the site did not show this caller its open reviews
            return False
        return True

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


# --- parity modules: the handlers of verbs moved onto the caller's token are put on the adapter, behind the role gate and with an audit record ---
from .command_registry import PARITY as _PARITY  # noqa: E402
from .parity import install_handlers as _install_parity_handlers  # noqa: E402

_install_parity_handlers(StaffReads, _PARITY)
# --- end parity modules ---
