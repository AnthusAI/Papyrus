"""The one table of image operations (docs/images.md; design: project/wiki/image-toolchain.md section 3; PPY-1232dc).

Every image action is one ``Operation`` here: its MCP tool name, CLI command, input and result schemas, the errors it may return, who may call it and
a plain sentence about it. The CLI group ``papyrus images``, the MCP tool schema, the newsroom's TypeScript types, the skill's reference block and
docs/images.md are all generated from this table by ``scripts/generate-image-operations.py``; a test fails when any of them differs.

To add or change an operation: edit ``OPERATIONS`` below, then run ``python scripts/generate-image-operations.py``.
This module describes operations only. What they do is in ``handlers.py`` (every handler answers ``not_implemented`` until its build step).

The table also holds the guideline operations (``group="guidelines"``: ``guidelines_get`` and the rest, PPY-8d41d7). They are the same kind of thing, so the
generated MCP schema and TypeScript types cover them too; their CLI group is ``papyrus guidelines`` and their door is ``guidelinesRead`` / ``guidelinesWrite``.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID
from typing import Literal

from papyrus_content.agent_rungs import PERSON_ONLY, RUNGS

# --- schema helpers (JSON Schema, camelCase properties, kept to the small subset the MCP table and the validator understand) ------------------------


def text(description: str | None = None, **extra) -> dict:
    return {"type": "string", "minLength": 1, **({"description": description} if description else {}), **extra}


def whole(description: str | None = None, minimum: int = 1) -> dict:
    return {"type": "integer", "minimum": minimum, **({"description": description} if description else {})}


def flag(description: str | None = None) -> dict:
    return {"type": "boolean", **({"description": description} if description else {})}


def choice(*values: str, description: str | None = None) -> dict:
    return {"type": "string", "enum": list(values), **({"description": description} if description else {})}


def many(item: dict, description: str | None = None) -> dict:
    return {"type": "array", "items": item, **({"description": description} if description else {})}


def anything(description: str | None = None) -> dict:
    return {"description": description} if description else {}


def obj(properties: dict, required: tuple[str, ...] = (), description: str | None = None, **extra) -> dict:
    """A closed object: input shapes refuse properties they do not list."""
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False,
            **({"description": description} if description else {}), **extra}


def record(properties: dict, required: tuple[str, ...] = (), description: str | None = None) -> dict:
    """An open object: result shapes may grow without breaking readers."""
    return {"type": "object", "properties": properties, "required": list(required), **({"description": description} if description else {})}


def one_of(*names: str) -> dict:
    """Exactly one of these properties must be present."""
    return {"oneOf": [{"required": [name]} for name in names]}


# --- shared pieces ---------------------------------------------------------------------------------------------------------------------------------

USES = ("cover", "inline", "social")
STATUSES = ("queued", "pending", "running", "ready", "failed", "rejected", "applied", "unapplied", "expired")

TARGET = obj({"kind": choice("story", "reference"), "lineageId": text("The lineage id of the Story or Reference.")}, ("kind", "lineageId"),
             "What the picture is for: a Story or a Reference.")
USE = choice(*USES, description="Where the picture goes: the cover, inline in the body, or a social card.")
VERSION_GUARD = text("The Story's current version id when you read it. The write is refused with stale_version if the Story has moved on.")
REASON = text("Why, in plain words. It is recorded with who and when.")
IMAGE_TYPE = text("A key from the profile's imageTypes, such as cover-illustration. Omit for a cover or social card to get the publication's default; "
                  "inside the article you must name one.")
TYPE_CHOSEN_BY = choice("request", "default-for-use", description="Whether the caller named the image type or the use's default supplied it.")
IMAGE_TYPE_CHOICE = record({"key": text(), "label": text(), "description": text(), "sources": many(text())}, ("key",))
PROFILE_DOCUMENT = {"type": "object", "description": "The visual style document: a full or partial profile (design section 5.2)."}

COST_ESTIMATE = record({"priced": flag("False means the model has no price on file yet. Unpriced is never free."), "usd": {"type": "number"},
                        "perCandidate": {"type": "number"}, "basis": text()}, ("priced",), "What it would cost; spends nothing.")
SELECTION = record({"by": text(), "byKind": choice("human", "agent"), "delegatedBy": text(), "at": text(), "reason": text()}, ("by", "byKind", "at", "reason"))
CANDIDATE_SUMMARY = record({
    "id": text(), "position": whole(minimum=0), "status": choice(*STATUSES), "treatment": text(), "imageType": text(),
    "origin": choice("generated", "stock", "figure", "upload", "url"), "lane": choice("standard", "batch"),
    "reviewStatus": choice("unreviewed", "human-verified"), "previewUrl": text("Short-lived signed address of the picture."),
    "retryOf": text(), "error": record({"code": text(), "message": text(), "retryable": flag()}, ("code", "message")),
}, ("id", "position", "status"))
STOCK_CANDIDATE = record({
    "candidateRef": text("Opaque reference to pass to image_select or image_apply."), "id": text(), "source": text(), "sourceLabel": text(), "title": text(),
    "description": {"type": "string"}, "creator": text(), "licence": record({"kind": text(), "name": text(), "url": {"type": ["string", "null"]}}),
    "sourceUrl": text(), "imageUrl": text(), "width": whole(), "height": whole(),
}, ("candidateRef", "id", "source", "title", "creator", "licence", "sourceUrl", "imageUrl"))
#: What an agent adds to a guideline save to act for an admin: the person, their words and its own name (the delegation rule of ``agent_policy/delegation.py``).
ACTING_FOR = {"onInstructionOf": text("For an agent only: the admin it acts for. In that admin's own signed-in session it is that admin; on the operator lane (--auth iam) it is the person who asked."),
              "quote": text("For an agent only: that person's own words, recorded with the version."),
              "agent": text("For an agent only: its name, recorded as the one who saved the version. Left out, the declared provenance names it.")}
PAGE = {"nextToken": text("Pass this to get the next page. Absent when there is no more.")}

# image_generate and image_prompt_preview take the same input.
GENERATE_INPUT = obj({
    "target": TARGET, "sectionId": text("A section id; worked out from the Story when left out. With no target it is the only place the section layer comes from."), "use": USE, "imageType": IMAGE_TYPE, "brief": text("What the picture should show. The publication's style rules are added by the service, never written here."),
    "count": whole("How many to make (default 1). More than 1 is for a person choosing; an agent asking for more gets set_needs_person."),
    "spread": choice("variations", "types", description="Four takes of one image type, or one take of each type the use allows that can be generated."),
    "imageTypes": many(text(), "Image types to spread across, from the profile."),
    "model": text("A configured, approved model. Recorded as requested and never swapped."),
    "acceptFallback": text("Id of a fallback offered in a capability_unsupported error, to use instead."),
    "references": many(text(), "Example ids of the chosen image type to send as style references. Nothing else is accepted."),
    "speed": choice("auto", "standard", "batch", description="Which lane: auto picks by who is asking (a person standard, an agent batch at half price)."),
}, ("use", "brief"), "target may be left out: with no Story or Reference the round is private, there is nothing to apply, and it is for ad assets and section art.")
GENERATE_ONLY_INPUT = {**GENERATE_INPUT, "properties": {**GENERATE_INPUT["properties"], "requestId": text("Your own id for this request. Asking again with the same id gives the first round back and makes and charges nothing more; use a new id to make new pictures.")}}
ROUND_RESULT = record({
    "roundId": text(), "imageType": text(), "imageTypeChosenBy": TYPE_CHOSEN_BY, "candidates": many(CANDIDATE_SUMMARY), "estimate": COST_ESTIMATE,
}, ("roundId", "candidates"), "Returned at once; the pictures arrive later (image_round_get).")

# --- the table ------------------------------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Example:
    input: dict
    result: dict


# What the table says is the command of an operation that no `papyrus` command runs yet: an agent calls it as a tool operation (and the commands it names would be removed words).
NOT_ON_THE_COMMAND_LINE = "papyrus images (no command offers it yet)"


@dataclass(frozen=True)
class Operation:
    name: str                              # the MCP tool name, for example "image_generate"
    cli: tuple[str, ...]                   # the words after "papyrus images", for example ("profile", "get")
    summary: str                           # one plain sentence: MCP description, CLI help, docs, skill
    effect: Literal["read", "write", "spend"]
    input: dict                            # JSON Schema, camelCase properties
    result: dict                           # JSON Schema of the success result
    errors: tuple[str, ...]                # codes from ERRORS this operation may return, beyond COMMON_ERRORS
    examples: tuple[Example, ...]          # input and result pairs: docs, skill and the parity tests
    permission: Literal["editor"] = "editor"   # editor: an editor or admin of this site. Spend also needs the site's approved generation.
    agent_rung: str = ""                   # the lowest rung of the site's agent policy that lets an agent call it, or "person" when no rung does (see below)
    agent_refusal: Literal["human_required", "blocked"] = "human_required"   # what the gate answers an agent that may never call it
    audience: Literal["staff"] = "staff"   # readers get no image operations
    positional: tuple[str, ...] = ()       # input properties the CLI takes as plain words, in order
    flags: tuple[tuple[str, str], ...] = ()    # (input property, CLI flag name) where the flag is not the property in kebab-case
    pairs: tuple[tuple[str, str, tuple[tuple[str, str], ...], bool], ...] = ()   # (list-of-records property, CLI flag, (key word, record field) pairs, numbered): `--flag key=value key=value` makes one record; numbered flags start with the record's number
    document_flags: tuple[tuple[str, str], ...] = ()   # (input property, CLI flag): the flag names a JSON or YAML file that fills the property
    file_field: str | None = None          # the property the CLI fills from --file (a JSON or YAML document)
    picture_field: str | None = None       # the property the CLI fills by uploading the picture --file names (an id the upload step returns)
    notes: str = ""                        # anything a reader needs that the schemas cannot say
    delegable: bool = False                # an agent working in a person's own signed-in session (no run gate) may call it on that person's named instruction; a gated run never may
    group: Literal["images", "guidelines", "announcements", "ratings", "handoffs", "agents", "translations", "stories", "references"] = "images"   # the CLI group (papyrus <group> ...) and the door family the operation is run through
    command_line: str = ""                 # the command that runs it when it is not ``papyrus <group> <cli>`` (the style profile is read and saved with ``papyrus guidelines ... --kind image``)

    def __post_init__(self) -> None:
        # A read names no rung and is allowed from `observe`. Every operation that writes or spends must say its rung: there is no default to forget.
        if not self.agent_rung and self.effect == "read":
            object.__setattr__(self, "agent_rung", "observe")
        if self.agent_rung != PERSON_ONLY and self.agent_rung not in RUNGS[1:]:
            raise ValueError(f"{self.name} must name the lowest rung that lets an agent call it ({', '.join(RUNGS[1:])}), or {PERSON_ONLY!r}")

    @property
    def agent_allowed(self) -> bool:
        """Whether any rung lets an agent call it. False: only a person may; the gate answers an agent ``agent_refusal`` at every rung."""
        return self.agent_rung != PERSON_ONLY

    @property
    def mcp_name(self) -> str:
        return self.name

    @property
    def command(self) -> str:
        return self.command_line or " ".join(("papyrus", self.group, *self.cli))


@dataclass(frozen=True)
class ErrorCode:
    code: str
    message: str      # plain words; the default message of an error with this code
    retryable: bool = False
    details: str = ""  # what `details` carries, if anything


ERRORS = (
    ErrorCode("invalid_input", "The request does not fit the operation's input.", details="path names the field"),
    ErrorCode("unknown_operation", "There is no image operation by that name.", details="operation, or command for the CLI"),
    ErrorCode("not_implemented", "This operation is described but not built yet.", details="operation"),
    ErrorCode("not_authorized", "You are not an editor or admin of this site, or the grant lacks the permission."),
    ErrorCode("human_required", "An unattended agent run reached something its rung does not let it through. A review request is raised and the run ends asked. A person, or an agent in a signed-in session, is never refused this way."),
    ErrorCode("would_do", "The agent is at the rung observe, the dry run: the call did not happen, and the run records it as what it would have done. No review request is raised."),
    ErrorCode("blocked", "No agent may do this at any rung: it changes policy, budget or accounts."),
    ErrorCode("set_needs_person", "Unattended work gets one picture; an agent in a signed-in session may ask for a set."),
    ErrorCode("not_found", "No such Story, Reference, round or picture in this publication."),
    ErrorCode("constraint_conflict", "The request asks for something one of the publication's rules forbids.", details="the constraint"),
    ErrorCode("image_type_required", "This request has to name an image type: an inline picture, or a use with no default, did not.",
              details="choices lists the publication's image types for that use, with their descriptions"),
    ErrorCode("image_type_unknown", "There is no such image type in this publication's profile, or it has been retired.",
              details="choices lists the publication's image types for that use, with their descriptions"),
    ErrorCode("source_not_allowed", "This image type does not allow that way of getting a picture.",
              details="allowed lists the type's sources in order, and where their rules live"),
    ErrorCode("checks_failed", "A check failed, so the picture cannot be applied.", details="checks lists which"),
    ErrorCode("generation_not_configured", "No approved image model is set up for this site, so nothing was made.", details="how to configure it"),
    ErrorCode("capability_unsupported", "The configured model cannot do what was asked.", details="alternatives lists fallbacks the caller may opt into"),
    ErrorCode("provider_failed", "The image provider refused or failed.", retryable=True, details="providerMessage, retryable"),
    ErrorCode("provider_busy", "The image provider is busy. Try again shortly.", retryable=True, details="retryAfterSeconds"),
    ErrorCode("spend_ceiling_exceeded", "The site's spending ceiling for a round or a day, or its AI budget, is reached or would be exceeded, so this picture was not made.", details="the ceiling"),
    ErrorCode("batch_expired", "The picture was not ready within the batch window (24 hours). Nothing was charged.", retryable=True),
    ErrorCode("stale_version", "The Story or the Delivery has a newer version than the one you named. Read it again.",
              details="for a Delivery, replacedBy names the version that replaced the one you read (number, by, at) and head the newest version"),
    ErrorCode("locked", "The Delivery is locked for sending, so a late edit is refused until a person unlocks it.", details="lockedAt, lockedVersion"),
    ErrorCode("candidate_not_ready", "The picture is still being made."),
    ErrorCode("candidate_closed", "The picture was already discarded, expired or applied."),
    ErrorCode("settings_refused", "The announcement settings break a rule, so nothing was saved.", details="code names the rule"),
    ErrorCode("search_refused", "The site did not run the X search, and nothing was posted. The code says why: not granted, not enabled, over the allowance, a Reference that does not qualify, a repeated request id, or X's refusal.",
              details="code names the reason"),
    ErrorCode("unknown_kind", "There is no such kind of guidelines.", details="kinds lists the kinds this site knows"),
    ErrorCode("resolver_not_available", "This kind of guidelines is resolved by its own command, not this one.", details="use names the command"),
    ErrorCode("document_hash_mismatch", "The stored guideline document does not match its recorded hash, so it was not used.", details="itemId"),
    ErrorCode("service_unavailable", "A permission or storage check could not be made. Nothing was changed.", retryable=True),
)
ERROR_BY_CODE = {error.code: error for error in ERRORS}
# Any operation may return these, so the per-operation lists leave them out.
COMMON_ERRORS = ("invalid_input", "not_authorized", "service_unavailable", "not_implemented")

# Example ids below are made up. There are no real people, sites or addresses in this file.
_STORY = {"kind": "story", "lineageId": "story-containment-note"}
_GUARD = "item-story-containment-note-v7"
_CANDIDATE = {"id": "candidate-1", "position": 0, "status": "ready", "treatment": "editorial-illustration", "imageType": "cover-illustration", "origin": "generated", "lane": "standard", "reviewStatus": "unreviewed"}
_ESTIMATE = {"priced": False}
_TYPE_CHOICE = {"key": "cover-illustration", "label": "Cover illustration", "description": "A calm editorial illustration for the cover.", "sources": ["generated", "stock"]}
_PROFILE_REF = {"itemId": "item-editorial-doctrine-visual-style-v3", "versionNumber": 3, "contentHash": "sha256:0f3a"}

OPERATIONS: tuple[Operation, ...] = (
    # --- style profile
    Operation(
        "image_profile_get", ("show-style",), "Read the publication's visual style profile, the current version or an older one.", "read",
        obj({"version": whole("A version number; the current version when left out.")}),
        record({"profile": PROFILE_DOCUMENT, "itemId": text(), "versionNumber": whole(), "updatedAt": text(), "updatedBy": text(), "contentHash": text()},
               ("profile", "itemId", "versionNumber", "contentHash")),
        ("not_found",),
        (Example({}, {"profile": {"schemaVersion": 1, "identity": {"summary": "Flat, calm editorial illustration."}}, "itemId": "item-editorial-doctrine-visual-style-v3",
                      "versionNumber": 3, "updatedAt": "2026-11-07T17:51:39Z", "updatedBy": "account-1", "contentHash": "sha256:0f3a"}),),
        command_line="papyrus guidelines show --kind image",
    ),
    Operation(
        "image_profile_resolve", ("style", "resolve"),
        "Show the style that would apply to a Story, section and use, with the layer every field came from.", "read",
        obj({"target": TARGET, "sectionId": text("A section id; worked out from the Story when left out."), "use": USE,
             "imageType": IMAGE_TYPE}, ("use",)),
        record({"resolutionHash": text(), "profile": {"type": ["object", "null"], "description": "Which profile version; null when the publication has none."},
                "layers": many(record({"layer": text()}, ("layer",))), "effective": {"type": "object"}, "fieldSources": {"type": "object"},
                "imageType": text(), "imageTypeChosenBy": TYPE_CHOSEN_BY, "availableTypes": many(IMAGE_TYPE_CHOICE),
                "constraints": many({"type": "object"}), "warnings": many(record({"code": text(), "message": text()}, ("code", "message")))},
               ("resolutionHash", "profile", "layers", "effective", "fieldSources", "imageType", "imageTypeChosenBy", "availableTypes", "constraints", "warnings"),
               "The effective guidance. A publication with no profile gets the profile_missing warning, not an error."),
        ("constraint_conflict", "image_type_required", "image_type_unknown", "not_found"),
        (Example({"target": _STORY, "use": "cover", "imageType": "cover-illustration"}, {
            "resolutionHash": "sha256:91bc", "profile": _PROFILE_REF, "layers": [{"layer": "publication"}, {"layer": "use"}, {"layer": "image-type"}],
            "effective": {"aspectRatio": "16:9"}, "fieldSources": {"aspectRatio": "use:cover"}, "imageType": "cover-illustration", "imageTypeChosenBy": "request",
            "availableTypes": [_TYPE_CHOICE], "constraints": [], "warnings": []}),),
        flags=(("sectionId", "section"),),
    ),
    Operation(
        "image_profile_diff", ("diff-style",), "Show what saving a style document would change, without saving it.", "read",
        obj({"document": PROFILE_DOCUMENT}, ("document",)),
        record({"changes": many(record({"path": text(), "from": anything(), "to": anything()}, ("path",))),
                "constraintChanges": many({"type": "object"}), "wouldCreateVersion": whole()}, ("changes", "constraintChanges", "wouldCreateVersion")),
        ("constraint_conflict",), (Example({"document": {"identity": {"mood": ["calm"]}}}, {"changes": [{"path": "identity.mood", "from": ["calm", "precise"], "to": ["calm"]}],
                                                                   "constraintChanges": [], "wouldCreateVersion": 4}),),
        file_field="document",
        command_line="papyrus guidelines versions diff --kind image",
    ),
    Operation(
        "image_profile_save", ("save-style",), "Save a style document as a new profile version.", "write",
        obj({"document": PROFILE_DOCUMENT, "reason": REASON, "expectedCurrentVersionId": text("The profile's current version id when you read it."), **ACTING_FOR},
            ("document", "reason", "expectedCurrentVersionId")),
        record({"itemId": text(), "versionNumber": whole(), "contentHash": text()}, ("itemId", "versionNumber", "contentHash")),
        ("human_required", "stale_version", "constraint_conflict"),
        (Example({"document": {"identity": {"mood": ["calm"]}}, "reason": "Dropped one mood word.", "expectedCurrentVersionId": "item-editorial-doctrine-visual-style-v3"},
                 {"itemId": "item-editorial-doctrine-visual-style-v4", "versionNumber": 4, "contentHash": "sha256:7d21"}),),
        file_field="document",
        notes="Adding, changing or removing a binding constraint needs an admin, a person or an agent in that admin's session. The document is laid over the current profile "
              "(objects merge, lists replace, null removes a key). For the very first profile pass none as expectedCurrentVersionId. Saving a document that changes nothing makes no version.",
        agent_rung="prepare",
        command_line="papyrus guidelines save-revision --kind image",
    ),
    Operation(
        "image_profile_history", ("list-style-versions",), "List the profile's versions, newest first, with who changed it and why.", "read",
        obj({"limit": whole("How many versions to return."), "nextToken": PAGE["nextToken"]}),
        record({"versions": many(record({"versionNumber": whole(), "at": text(), "by": text(), "byKind": choice("human", "agent"), "delegatedBy": text("The person an agent saved it for."), "reason": text(),
                                         "contentHash": text()}, ("versionNumber", "at", "by", "byKind", "contentHash"))), **PAGE}, ("versions",)),
        (), (Example({"limit": 2}, {"versions": [{"versionNumber": 3, "at": "2026-11-07T17:51:39Z", "by": "account-1", "byKind": "human", "reason": "First profile.",
                                                   "contentHash": "sha256:0f3a"}]}),),
        command_line="papyrus guidelines versions list --kind image",
    ),
    Operation(
        "image_profile_init", ("style", "create"), "Draft a starting style document from the site's brand, for an editor to correct and save. Saves nothing.", "read",
        obj({"brand": record({"name": text("The publication's name."), "palette": many(record({"name": text(), "hex": text("Like #1f2a44."), "token": text(), "role": text()},
                                                                                              ("name", "hex")), "The brand colours, if known.")},
                             (), "What the site's brand files say. Everything in it is optional.")}),
        record({"document": PROFILE_DOCUMENT, "expectedCurrentVersionId": text("Pass this to image_profile_save when saving the draft."),
                "notes": many(text(), "What an editor still has to write."), "profileExists": flag()}, ("document", "expectedCurrentVersionId", "notes", "profileExists")),
        (),
        (Example({"brand": {"name": "Example Daily", "palette": [{"name": "Ink blue", "hex": "#1f2a44", "token": "brand"}]}},
                 {"document": {"schemaVersion": 2, "identity": {"palette": [{"name": "Ink blue", "hex": "#1f2a44", "token": "brand"}]}}, "expectedCurrentVersionId": "none",
                  "notes": ["Write identity.summary and identity.masterPrompt."], "profileExists": False}),),
        file_field="brand",
        notes="The draft holds the shape of a profile and the colours the brand names, and no style wording: an editor writes that. Nothing is saved; save the draft "
              "with image_profile_save after correcting it.",
    ),
    Operation(
        "image_profile_example_add", ("examples", "create"), "Add an example or an avoid-this picture to the profile, as a new version.", "write",
        obj({"attachmentId": text("The id of a picture already uploaded through the newsroom's upload step (PNG, JPEG or WebP, at most 10 MB)."),
             "kind": choice("exemplar", "negative"),
             "note": text("Why this picture is a good example, or what to avoid."),
             "imageType": text("The image type this example belongs to, or identity for a brand-wide example."),
             "sendToProvider": flag("Send it to the image model as a style reference. Default false."), "reason": REASON,
             "expectedCurrentVersionId": text("The profile's current version id when you read it.")},
            ("attachmentId", "imageType", "kind", "note", "reason", "expectedCurrentVersionId")),
        record({"attachmentId": text(), "sha256": text(), "versionNumber": whole(), "imageType": text()}, ("attachmentId", "sha256", "versionNumber")),
        ("human_required", "image_type_unknown", "not_found", "stale_version"),
        (Example({"attachmentId": "model-attachment-1", "imageType": "cover-illustration", "kind": "exemplar", "note": "The calm we want.", "reason": "Cover from the containment Story.",
                  "expectedCurrentVersionId": "item-editorial-doctrine-visual-style-v3"},
                 {"attachmentId": "model-attachment-1", "sha256": "sha256:aa10", "versionNumber": 4, "imageType": "cover-illustration"}),),
        picture_field="attachmentId",
        notes="From the command line, --file PICTURE uploads the picture first (the same three steps the newsroom takes) and fills in attachmentId. "
              "sendToProvider is allowed to whoever may save the profile, because the service cannot tell whether a picture shows identifiable "
              "people or logos. An example belongs to one image type; a child type does not inherit its parent's examples.",
        agent_rung="prepare",
    ),
    Operation(
        "image_profile_example_remove", ("examples", "delete"), "Remove an example picture from the profile, as a new version.", "write",
        obj({"attachmentId": text(), "imageType": text("Remove it from this image type only (or identity). Left out, it is removed from every list that has it."),
             "reason": REASON, "expectedCurrentVersionId": text("The profile's current version id when you read it.")},
            ("attachmentId", "reason", "expectedCurrentVersionId")),
        record({"versionNumber": whole(), "removedFrom": many(text(), "The image types (or identity) it was removed from.")}, ("versionNumber",)),
        ("not_found", "stale_version"),
        (Example({"attachmentId": "model-attachment-1", "reason": "Too photographic.", "expectedCurrentVersionId": "item-editorial-doctrine-visual-style-v4"},
                 {"versionNumber": 5, "removedFrom": ["cover-illustration"]}),),
        positional=("attachmentId",),
        notes="The file stays for older profile versions, so a picture made from an older version keeps the examples it was made with.",
        agent_rung="prepare",
    ),
    # --- planning
    Operation(
        "image_capabilities", ("capabilities", "show"), "Say which image models this site can use and whether spending is approved.", "read",
        obj({}),
        record({"configured": flag(), "models": many({"type": "object"}), "approvedForSpend": flag(), "unreviewedMayPublish": flag(),
                "spendCeilings": record({"perRoundUsd": {"type": ["number", "null"]}, "perDayUsd": {"type": ["number", "null"]}}), "spentTodayUsd": {"type": "number"}},
               ("configured", "models", "approvedForSpend")),
        (), (Example({}, {"configured": False, "models": [], "approvedForSpend": False}),),
    ),
    Operation(
        "image_brief_draft", ("brief",), "Work out a starting brief and stock search from a Story's title and deck.", "read",
        obj({"target": TARGET, "use": USE, "imageType": IMAGE_TYPE}, ("target", "use")),
        record({"brief": text(), "searchTarget": text(), "imageType": text(), "imageTypeChosenBy": TYPE_CHOSEN_BY, "typeChoices": many(IMAGE_TYPE_CHOICE),
                "derivedFrom": many(text()), "workedOut": flag()}, ("brief", "searchTarget", "derivedFrom", "workedOut")),
        ("image_type_required", "not_found"),
        (Example({"target": _STORY, "use": "cover", "imageType": "cover-illustration"},
                 {"brief": "A locked filing cabinet with one drawer ajar", "searchTarget": "filing cabinet", "imageType": "cover-illustration",
                  "imageTypeChosenBy": "request", "typeChoices": [_TYPE_CHOICE], "derivedFrom": ["title", "deck"], "workedOut": True}),),
     command_line=NOT_ON_THE_COMMAND_LINE,),
    Operation(
        "image_prompt_preview", ("prompt", "preview"), "Show exactly what would be asked of the image model, and what it would cost, without making anything.", "read",
        GENERATE_INPUT,
        record({"plans": many({"type": "object"}), "estimate": COST_ESTIMATE, "capabilityCheck": {"type": "object"}}, ("plans", "estimate", "capabilityCheck")),
        ("capability_unsupported", "constraint_conflict", "generation_not_configured", "image_type_required", "image_type_unknown", "not_found",
         "set_needs_person", "source_not_allowed"),
        (Example({"target": _STORY, "use": "cover", "imageType": "cover-illustration", "brief": "A locked filing cabinet with one drawer ajar"},
                 {"plans": [{"planVersion": "image-prompt/v2", "imageType": "cover-illustration", "segments": [], "avoid": []}], "estimate": _ESTIMATE, "capabilityCheck": {"ok": True}}),),
        flags=(("sectionId", "section"),),
    ),
    # --- finding and making
    Operation(
        "image_search", ("search",), "Find stock pictures for a Story, four at a time.", "read",
        obj({"target": TARGET, "use": USE, "imageType": IMAGE_TYPE, "query": text("Search words; worked out from the Story when left out."), "source": text("A stock source, for example wikimedia-commons."),
             "cursor": text("The nextCursor of the previous page."), "exclude": many(text(), "Candidate ids already shown, which never come back.")}, ("target",)),
        record({"imageType": text(), "imageTypeChosenBy": TYPE_CHOSEN_BY, "candidates": many(STOCK_CANDIDATE), "nextCursor": {"type": ["string", "null"]}, "searched": text(), "searchedFromStory": flag()},
               ("candidates", "nextCursor", "searched", "searchedFromStory")),
        ("image_type_required", "image_type_unknown", "not_found", "source_not_allowed"),
        (Example({"target": _STORY, "use": "cover", "imageType": "cover-illustration"},
                 {"imageType": "cover-illustration", "imageTypeChosenBy": "request", "candidates": [], "nextCursor": None, "searched": "filing cabinet", "searchedFromStory": True}),),
        notes="Nothing is stored until a picture is selected or applied.",
     command_line=NOT_ON_THE_COMMAND_LINE,),
    Operation(
        "image_generate", ("generate",), "Make pictures from a brief in the publication's style. The pictures arrive later.", "spend",
        GENERATE_ONLY_INPUT, ROUND_RESULT,
        ("capability_unsupported", "constraint_conflict", "generation_not_configured", "image_type_required", "image_type_unknown", "not_found", "provider_busy",
         "set_needs_person", "source_not_allowed", "spend_ceiling_exceeded"),
        (Example({"target": _STORY, "use": "cover", "imageType": "cover-illustration", "brief": "A locked filing cabinet with one drawer ajar"},
                 {"roundId": "round-1", "imageType": "cover-illustration", "imageTypeChosenBy": "request",
                  "candidates": [{"id": "candidate-1", "position": 0, "status": "running", "imageType": "cover-illustration", "origin": "generated", "lane": "standard"}],
                  "estimate": _ESTIMATE}),),
        flags=(("imageTypes", "image-types"), ("sectionId", "section"), ("requestId", "request-id")),
        notes="Spends only when the site's image generation is configured and approved. Every refusal (no model, spending not approved, a ceiling, the style's rules) is answered before anything is made. "
              "Over the connector the round is recorded with its pictures running and made by the site's background runner; read it with image_round_get until done. A round that cannot be made ends failed with a reason, never running.",
        agent_rung="draft",
    ),
    Operation(
        "image_figure_add", ("figure", "add"),
        "Record a figure drawn with the publication's figure system as a picture to preview, review and apply. It draws and generates nothing.", "write",
        obj({"target": TARGET, "imageType": text("The image type the figure is for, such as cover-diagram. It must allow the figure-system source."),
             "uploadIds": obj({"light": text("The id of the uploaded light PNG."), "dark": text("The id of the uploaded dark PNG.")}, ("light",),
                              "Pictures already uploaded through the newsroom's upload step."),
             "figureId": text("The id of the figure record, once the backend stores figures (PPY-cd4585)."),
             "figure": obj({"audience": text(), "shows": text(), "complements": text(), "approvedBy": text()}, ("audience", "shows", "complements"),
                           "The figure.json acceptance fields.")},
            ("target", "imageType", "figure"), **one_of("uploadIds", "figureId")),
        record({"candidateId": text(), "origin": choice("figure"), "checks": many({"type": "object"})}, ("candidateId", "origin", "checks")),
        ("checks_failed", "image_type_unknown", "not_found", "source_not_allowed"),
        (Example({"target": _STORY, "imageType": "cover-diagram", "uploadIds": {"light": "upload-2", "dark": "upload-3"},
                  "figure": {"audience": "Editors deciding what to publish.", "shows": "Which checks run before a picture is applied.",
                             "complements": "The paragraph on review."}},
                 {"candidateId": "candidate-7", "origin": "figure", "checks": [{"name": "alt-text", "passed": True}]}),),
        notes="Needs an image type whose sources include figure-system. The figure is drawn and rendered elsewhere; this only records it. The pictures are brought in the way "
              "image_candidate_add brings one in (an upload slot each, then the same checks on the stored bytes); a figure is ours, so it carries no credit. On the command line it is "
              "`papyrus images candidates create --figure figure.json` with --file and --dark-file (or --upload and --dark-upload); figure.json holds the acceptance fields.",
        agent_rung="draft",
        command_line="papyrus images candidates create --figure PATH",),
    Operation(
        "image_upload_create", ("uploads", "create"), "Ask for an upload address for one picture of a Story or Reference. Put the bytes there, then add the candidate. Nothing is stored yet.", "write",
        obj({"target": TARGET, "filename": text("The file's own name, such as cover.png. It is kept with the candidate as the picture's original name."),
             "mediaType": text("The picture's type: image/png, image/jpeg, image/gif, image/webp, image/avif or image/svg+xml. The stored bytes must be this type."),
             "byteSize": whole("The file's length in bytes. The address is good for exactly this many."), "sha256": text("The file's SHA-256, 64 hexadecimal digits. It names the stored file, so the same picture is kept once."),
             "imageType": text("The image type the picture will be filed under, from the profile's imageTypes. Given, it is checked before any address is issued, so a wrong one takes no slot."),
             "forFigure": flag("The picture is a drawn figure: the image type must take figures drawn with the figure system. Checked with imageType, before any address is issued.")},
            ("target", "filename", "mediaType", "byteSize", "sha256")),
        record({"uploadId": text("Pass this to image_candidate_add once the bytes are stored."), "uploadUrl": text("PUT the file here."),
                "requiredHeaders": {"type": "object", "description": "Send these headers with the PUT, as they are."}, "expiresAt": text("The address stops working then, ten minutes after it was issued.")},
               ("uploadId", "uploadUrl", "requiredHeaders", "expiresAt")),
        ("image_type_unknown", "not_found", "source_not_allowed"),
        (Example({"target": _STORY, "filename": "cover.png", "mediaType": "image/png", "byteSize": 2097152, "sha256": "0f3a" * 16, "imageType": "cover-illustration"},
                 {"uploadId": "picture-upload-eyJieXRlU2l6ZSI6MjA5NzE1Mn0", "uploadUrl": "https://example.invalid/upload/cover.png",
                  "requiredHeaders": {"content-type": "image/png", "content-length": "2097152"}, "expiresAt": "2026-12-11T18:10:00.000Z"}),),
        flags=(("byteSize", "bytes"),),
        notes="The address is private storage, never the site's media: the file is stored under a key built from the Story and the SHA-256, signed for this type and length. "
              "The hosted tools never take a file path, so an agent puts the bytes to the address itself. On the command line, `images candidates create --file` does all of it. "
              "A slot nobody uses expires a day after it was issued: its catalog row is removed and its upload id is refused from then on.",
        agent_rung="draft",
    ),
    Operation(
        "image_candidate_add", ("candidates", "create"), "Bring a picture in as a candidate for a Story or Reference, with its dark twin and its credit. Put the bytes to an upload address first.", "write",
        obj({"target": TARGET, "imageType": text("A key from the profile's imageTypes, such as cover-illustration. The picture is filed under it."),
             "upload": text("The uploadId of the picture, from image_upload_create, after its bytes were put to the address. Give this or url."),
             "darkUpload": text("The uploadId of the picture's dark twin, the same picture for dark mode. Its shape must match the light picture's within 0.5%."),
             "url": text("The https address of the picture, which the server fetches itself. Give this or upload. It needs a credit, and the address is recorded as the source. SVG is refused from an address."),
             "darkUrl": text("The https address of the picture's dark twin, fetched the same way. Goes with url."),
             "credit": text("Who made the picture. Needed unless it is ours; always needed for a picture from an address."), "licence": text("The licence it may be used under."),
             "sourceUrl": text("Where the picture came from. Not for a picture from an address: that address is the source."),
             "ours": flag("The picture is ours (made by us or paid for), so it needs no credit. Not for a picture from an address.")},
            ("target", "imageType"), **one_of("upload", "url")),
        record({"candidateId": text(), "roundId": text(), "origin": choice("upload", "url"), "imageType": text(), "width": whole(), "height": whole(),
                "darkTwin": flag("Whether the candidate has a dark twin."), "checks": many({"type": "object"})}, ("candidateId", "roundId", "origin", "imageType", "width", "height", "darkTwin", "checks")),
        ("image_type_unknown", "not_found"),
        (Example({"target": _STORY, "imageType": "cover-illustration", "upload": "picture-upload-eyJieXRlU2l6ZSI6MjA5NzE1Mn0", "ours": True},
                 {"candidateId": "candidate-upload-1a2b3c4d5e6f", "roundId": "round-upload-1a2b3c4d5e6f", "origin": "upload", "imageType": "cover-illustration", "width": 1920, "height": 1088,
                  "darkTwin": False, "checks": [{"name": "format", "passed": True}, {"name": "decodes", "passed": True}, {"name": "size", "passed": True}]}),
         Example({"target": _STORY, "imageType": "cover-photo", "url": "https://images.example/a.jpg", "credit": "Photo: A. Person"},
                 {"candidateId": "candidate-url-9f8e7d6c5b4a", "roundId": "round-url-9f8e7d6c5b4a", "origin": "url", "imageType": "cover-photo", "width": 1920, "height": 1088,
                  "darkTwin": False, "checks": [{"name": "format", "passed": True}, {"name": "decodes", "passed": True}, {"name": "size", "passed": True}]})),
        notes="Completes the upload and judges the stored bytes, not what the caller said: the type is read from the first bytes (PNG, JPEG, GIF, WebP, AVIF or SVG), the picture must decode and be "
              "within the size and pixel limits, and a dark twin must have the light picture's shape. A file that fails is deleted and nothing is recorded; the same picture brought in twice is one file and "
              "one candidate, and what is said the second time about whose it is (ours, credit, licence, source) replaces what was said the first. The candidate records who added it, through what (cli or mcp), which agent, when, the SHA-256, the source address, the credit and licence, and whether it is ours. "
              "On the command line only, --file and --dark-file take the pictures from this machine and do the upload address, the PUT and this call in one command; --figure PATH records a drawn figure "
              "(image_figure_add) instead. With url (and darkUrl) the server fetches the address itself, in the image function, through the one safe fetch (https only, public addresses only, every redirect "
              "checked, the size limit, no SVG, the type read from the bytes), and the candidate has origin url with the address as its source; it always needs a credit. --dry-run says what would be fetched "
              "and where the candidate would go, and fetches nothing.",
        agent_rung="draft",
    ),
    Operation(
        "image_round_get", ("candidates", "list"), "Read a round of pictures and say whether they are all done.", "read",
        obj({"roundId": text()}, ("roundId",)),
        record({"roundId": text(), "target": TARGET, "use": USE, "imageType": text(), "brief": {"type": "string"}, "candidates": many(CANDIDATE_SUMMARY), "done": flag()},
               ("roundId", "use", "candidates", "done"), "target is absent for a private round."),
        ("not_found",),
        (Example({"roundId": "round-1"}, {"roundId": "round-1", "target": _STORY, "use": "cover", "imageType": "cover-illustration", "brief": "A locked filing cabinet with one drawer ajar",
                                          "candidates": [_CANDIDATE], "done": True}),),
        positional=("roundId",),
    ),
    Operation(
        "image_candidate_get", ("candidates", "show"), "Read one picture's full record, with a short-lived preview address.", "read",
        obj({"candidateId": text()}, ("candidateId",)),
        record({"candidate": {"type": "object", "description": "The full ImageCandidate record."}, "previewUrl": text()}, ("candidate",)),
        ("not_found",),
        (Example({"candidateId": "candidate-1"}, {"candidate": dict(_CANDIDATE), "previewUrl": "https://example.invalid/preview/candidate-1"}),),
        positional=("candidateId",),
    ),
    Operation(
        "image_list", ("list",), "List the rounds and pictures made for a Story or Reference, newest first.", "read",
        obj({"target": TARGET, "status": choice(*STATUSES), "nextToken": PAGE["nextToken"]}, ("target",)),
        record({"rounds": many(record({"roundId": text(), "use": USE, "imageType": text(), "brief": {"type": "string"}, "createdAt": text(), "candidates": many(CANDIDATE_SUMMARY)},
                                      ("roundId", "candidates"))), **PAGE}, ("rounds",)),
        ("not_found",),
        (Example({"target": _STORY}, {"rounds": [{"roundId": "round-1", "use": "cover", "imageType": "cover-illustration", "brief": "A locked filing cabinet", "createdAt": "2026-11-07T18:00:00Z",
                                                  "candidates": [_CANDIDATE]}]}),),
     command_line=NOT_ON_THE_COMMAND_LINE,),
    Operation(
        "image_retry", ("retry",), "Make a new picture to replace one that failed. The ones that worked stay.", "spend",
        obj({"candidateId": text("A failed picture."), "speed": choice("auto", "standard", "batch", description="Lane for the new picture; a batch failure retries as batch by default.")},
            ("candidateId",)),
        record({"roundId": text(), "candidate": CANDIDATE_SUMMARY, "estimate": COST_ESTIMATE}, ("roundId", "candidate"), "The new picture, with retryOf naming the failed one."),
        ("candidate_closed", "candidate_not_ready", "capability_unsupported", "generation_not_configured", "not_found", "provider_busy"),
        (Example({"candidateId": "candidate-3"}, {"roundId": "round-1", "candidate": {"id": "candidate-5", "position": 4, "status": "queued", "retryOf": "candidate-3"},
                                                   "estimate": _ESTIMATE}),),
        positional=("candidateId",),
        notes="The design lists only candidateId; speed is added because it says a retry can choose standard (section 7.4).",
        agent_rung="draft",
     command_line=NOT_ON_THE_COMMAND_LINE,),
    Operation(
        "image_iterate", ("iterate",), "Make new pictures from one you have, with an instruction such as 'less busy'.", "spend",
        obj({"candidateId": text(), "instruction": text("What to change, in plain words."),
             "count": whole("How many to make (default 1). More than 1 is for a person choosing."),
             "useAsReference": flag("Send the picture to the model as a reference. Default true when the model can edit.")}, ("candidateId", "instruction")),
        ROUND_RESULT,
        ("candidate_closed", "candidate_not_ready", "capability_unsupported", "constraint_conflict", "generation_not_configured", "not_found", "provider_busy",
         "set_needs_person"),
        (Example({"candidateId": "candidate-1", "instruction": "less busy, subject lower"},
                 {"roundId": "round-2", "candidates": [{"id": "candidate-6", "position": 0, "status": "queued", "lane": "batch"}], "estimate": _ESTIMATE}),),
        positional=("candidateId",),
        notes="The profile and its rules are resolved again and put back into the request; an instruction cannot remove them.",
        agent_rung="draft",
     command_line=NOT_ON_THE_COMMAND_LINE,),
    # --- deciding
    Operation(
        "image_select", ("candidates", "select"), "Record a picture as the pick. It changes no Story and is not approval.", "write",
        obj({"candidateId": text(), "candidateRef": text("A stock picture's reference from image_search."), "reason": REASON}, ("reason",), **one_of("candidateId", "candidateRef")),
        record({"candidateId": text(), "selection": SELECTION}, ("candidateId", "selection")),
        ("candidate_closed", "candidate_not_ready", "not_found"),
        (Example({"candidateId": "candidate-1", "reason": "Calmest of the four."},
                 {"candidateId": "candidate-1", "selection": {"by": "account-1", "byKind": "agent", "at": "2026-11-07T18:05:00Z", "reason": "Calmest of the four."}}),),
        positional=("candidateId",),
        agent_rung="draft",
    ),
    Operation(
        "image_unapply", ("unapply",), "Undo an applied picture: the Story gets a newer version with the cover it replaced, or no cover, or the inline picture taken out.", "write",
        obj({"target": TARGET, "mediaAssetId": text("The id of the applied picture's MediaAsset row, from the apply answer."), "expectedCurrentVersionId": VERSION_GUARD, "reason": REASON},
            ("target", "mediaAssetId", "expectedCurrentVersionId", "reason")),
        record({"mediaAssetId": text(), "restored": choice("previous-cover", "placeholder", "inline-removed"), "savedVersion": record({"versionId": text(), "versionNumber": whole()})},
               ("mediaAssetId", "restored", "savedVersion")),
        ("not_found", "stale_version"),
        (Example({"target": _STORY, "mediaAssetId": "media-asset-1", "expectedCurrentVersionId": _GUARD, "reason": "Looks like a photograph."},
                 {"mediaAssetId": "media-asset-1", "restored": "previous-cover", "savedVersion": {"versionId": "item-story-containment-note-v9", "versionNumber": 9}}),),
        flags=(("mediaAssetId", "media-asset"),),
        notes="Runs in the image function, like apply. A cover goes back to the picture, alt text and credit it replaced (the apply recorded them on its row); a cover that replaced nothing leaves "
              "the Story with no cover; an inline picture's line is taken out. The files and the picture's rows stay with the earlier versions. It never publishes. Any editor or agent may unapply.",
        agent_rung="draft",
    ),
    Operation(
        "image_review", ("review",), "Keep or remove a picture that was added without a person looking at it.", "write",
        obj({"mediaAssetId": text(), "decision": choice("keep", "remove"), "note": text(),
             "expectedCurrentVersionId": text("Needed to remove: the Story's current version id when you read it.")}, ("mediaAssetId", "decision")),
        record({"mediaAssetId": text(), "decision": choice("keep", "remove"), "reviewStatus": choice("unreviewed", "human-verified"),
                "savedVersion": record({"versionId": text(), "versionNumber": whole()})}, ("mediaAssetId", "decision", "reviewStatus")),
        ("human_required", "not_found", "stale_version"),
        (Example({"mediaAssetId": "media-asset-1", "decision": "keep"}, {"mediaAssetId": "media-asset-1", "decision": "keep", "reviewStatus": "human-verified"}),),
        positional=("mediaAssetId",),
        notes="Keep marks the picture human-verified with who and when. Remove runs image_unapply. Either answers the linked review request.",
        agent_rung=PERSON_ONLY,
     command_line=NOT_ON_THE_COMMAND_LINE,),
    Operation(
        "image_review_queue", ("review-queue",), "List the pictures that were added without a person, oldest first.", "read",
        obj({"nextToken": PAGE["nextToken"]}),
        record({"items": many(record({"mediaAssetId": text(), "target": TARGET, "candidateId": text(), "appliedAt": text(), "appliedBy": text(),
                                      "reviewRequestId": text(), "previewUrl": text()}, ("mediaAssetId", "target"))), **PAGE}, ("items",)),
        (), (Example({}, {"items": [{"mediaAssetId": "media-asset-1", "target": _STORY, "candidateId": "candidate-1", "appliedAt": "2026-11-07T18:10:00Z",
                                     "appliedBy": "account-1", "reviewRequestId": "review-1"}]}),),
     command_line=NOT_ON_THE_COMMAND_LINE,),
    Operation(
        "image_apply", ("apply",), "Put a candidate picture on a Story as its cover or an inline picture: copy it into the site's media and record where it came from. It never publishes.", "write",
        obj({"candidateId": text(), "candidateRef": text("A stock picture's reference from image_search."), "target": TARGET, "use": USE,
             "imageType": IMAGE_TYPE, "alt": text("Alt text written by someone who has seen the picture. Required: it describes what the picture shows, and is refused when empty or when it equals or contains the generation brief."),
             "reviewed": flag("Someone says they looked at the picture. Without it the picture stays unreviewed."),
             "caption": text(),
             "afterHeading": text("An inline picture only: put it right below the heading with this text (case does not matter). Without this and afterParagraph it goes at the end of the first section."),
             "afterParagraph": {"type": "integer", "minimum": 1, "description": "An inline picture only: put it after this paragraph of the text, counting prose paragraphs from 1. Not with afterHeading."},
             "expectedCurrentVersionId": VERSION_GUARD},
            ("target", "use", "alt", "expectedCurrentVersionId"), **one_of("candidateId", "candidateRef")),
        record({"patch": record({"bodyDirective": text(), "frontMatter": {"type": "object"},
                                 "placement": {"type": "object", "description": "Where an inline picture went: after a heading, after a paragraph, or at the end of the first section."}}, ("bodyDirective", "frontMatter")),
                "mediaAsset": {"type": "object"},
                "darkMediaAsset": {"type": "object", "description": "The row of the dark twin, when the candidate has one."},
                "replaced": {"type": "object", "description": "What a cover apply put aside, for images unapply: the front matter values and the body line the new cover took the place of."},
                "imageType": text(), "reviewStatus": choice("unreviewed", "human-verified"),
                "savedVersion": record({"versionId": text(), "versionNumber": whole()})}, ("patch", "mediaAsset", "reviewStatus", "savedVersion")),
        ("candidate_closed", "candidate_not_ready", "checks_failed", "human_required", "image_type_unknown", "not_found", "source_not_allowed", "stale_version"),
        (Example({"candidateId": "candidate-1", "target": _STORY, "use": "cover", "imageType": "cover-illustration", "alt": "A locked steel filing cabinet in an empty room.",
                  "expectedCurrentVersionId": _GUARD},
                 {"patch": {"bodyDirective": "::image{src=\"assets/containment/cover.png\"}", "frontMatter": {"image": "assets/containment/cover.png"}},
                  "mediaAsset": {"id": "media-asset-1"}, "imageType": "cover-illustration", "reviewStatus": "unreviewed",
                  "savedVersion": {"versionId": "item-story-containment-note-v8", "versionNumber": 8}}),),
        positional=("candidateId",),
        notes="Runs in the image function with the site's own rights for every caller, so the person needs only their sign-in. The candidate's file, and its dark twin, are copied to "
              "media/assets/<story slug>/ (numbered -2, -3 when the name holds other content, never overwritten; the same content keeps its path) and the Story's next draft version is saved with the "
              "picture's MediaAsset rows in one conditional step: a stale --version-id changes nothing. A cover sets front matter image, imageDark, imageAlt and coverImage; an inline picture "
              "adds an ::image line at the end of the first section, or below --after-heading, or after paragraph --after-paragraph. A third-party picture is applied with its credit, our own figure with none; a site that requires dark figures refuses a figure with no dark twin. "
              "Alt text is required and must describe the picture: never copy the brief, which is an instruction to the model. A picture is human-verified only when a person passes reviewed "
              "(recorded with who and when). Every other apply, an agent's always, leaves it unreviewed and records the site's imageReview setting on the picture's row. "
              "If the copy succeeds and the save is refused, the copied file stays: it is named by its content, a retry reuses it and no row points at it.",
        agent_rung="draft",
    ),
    Operation(
        "image_story_save", ("story-save",), "Save a Story's next version with its text and the pictures it names, uploaded through upload slots, in one step. It never publishes.", "write",
        obj({"target": TARGET, "expectedCurrentVersionId": VERSION_GUARD,
             "body": {"type": "string", "description": "The Markdown of the new version. Each new picture is named by its upload id where its address goes; the server puts the stored address there."},
             "frontMatter": {"type": "string", "description": "The YAML front matter of the new version, which may name an upload id too. Left out, the current front matter is kept."},
             "reason": REASON, "stage": text("The stage the Story moves to with this save. Left out, it stays where it is."),
             "rewrite": {"type": "boolean", "description": "True when the claims, the argument or the structure changed: the copy edit, the review lenses and skips reopen. Left out, the version is a tweak and keeps them."},
             "pictures": many(obj({"upload": text("The upload id of the picture, from image_upload_create, after its bytes were put to the address."),
                                   "darkUpload": text("The upload id of its dark-mode twin, which must have the same shape."),
                                   "figure": {"type": "object", "description": "What the figure system recorded about a figure: embeddedText and textLabels."}}, ("upload",)),
                              "The new pictures. A picture already stored for the Story is named in the text by its stored address and is not listed.")},
            ("target", "expectedCurrentVersionId", "body", "reason", "pictures")),
        record({"versionId": text(), "versionNumber": whole(), "stage": text(), "measurements": {"type": "object"},
                "pictures": many(record({"filename": text(), "role": choice("light", "dark"), "srcPath": text(), "outcome": choice("stored", "kept")}, ("filename", "srcPath", "outcome")))},
               ("versionId", "versionNumber", "pictures")),
        ("not_found", "stale_version"),
        (Example({"target": _STORY, "expectedCurrentVersionId": _GUARD, "body": "::image{src=\"picture-upload-eyJ\" alt=\"A chart\"}\n", "reason": "Add the chart.",
                  "pictures": [{"upload": "picture-upload-eyJ"}]},
                 {"versionId": "item-story-containment-note-v8", "versionNumber": 8, "stage": "reporting",
                  "pictures": [{"filename": "chart.png", "role": "light", "srcPath": "assets/containment/chart.png", "outcome": "stored"}]}),),
        notes="What `papyrus stories save-revision-from-files --images` runs once it has put each new picture to an upload slot. It runs in the image function with the site's own "
              "rights. The Story is read first and a stale version is refused before anything else. Each upload is then checked from the stored bytes (type, decoding, size, the dark "
              "twin's shape); one failure refuses the whole save, deletes what this request completed and records nothing. Each picture is copied to media/assets/<story slug>/<its file "
              "name> (numbered -2, -3 when the name holds other content, never overwritten; the same content keeps its path), each upload id in the text becomes the stored address, "
              "and the version is saved with the new pictures' MediaAsset rows, and the rows of the stored pictures the text names, in one conditional step. An upload the text does not "
              "name is refused.",
        agent_rung="draft",
     command_line=NOT_ON_THE_COMMAND_LINE,),
    Operation(
        "image_discard", ("candidates", "discard"), "Reject a picture, or a whole round (which keeps the placeholder). The private file is deleted; the record stays.", "write",
        obj({"candidateId": text(), "roundId": text(), "reason": REASON}, ("reason",), **one_of("candidateId", "roundId")),
        record({"discarded": many(text(), "The ids of the pictures that were discarded.")}, ("discarded",)),
        ("candidate_closed", "not_found"),
        (Example({"roundId": "round-1", "reason": "Kept the placeholder."}, {"discarded": ["candidate-1", "candidate-2"]}),),
        positional=("candidateId",), flags=(("roundId", "round"),),
        agent_rung="draft",
    ),
)

# --- guidelines (PPY-8d41d7; design: docs/plans/guidelines-as-data.md) -----------------------------------------------------------------------------
KIND = text("The kind of guidelines: writing, image or video, or any kind the site has registered. An unknown kind is refused with the list of known ones.")
SECTION = text("A section key. Leave it out for the publication's own guidelines.")
LANGUAGE = text("A language overlay (en, es, es-419, zh-Hans ...): only what is particular to that language, laid over the guidelines every language shares. "
                "Leave it out for the shared guidelines.")
RESOLVE_LANGUAGE = text("The language of the text the guidelines are for: its overlays (a variant's base language first) are laid over the shared guidelines. "
                        "Leave it out for the guidelines every language shares.")
GUIDELINE_DOCUMENT = {"type": "object", "description": "A guideline document of that kind: schemaVersion and the fields the kind allows."}
GUIDELINE_FILES = {"type": "object", "additionalProperties": {"type": "string"},
                   "description": "Guideline files by path, such as plain-claims/GUIDELINE.md: the exact text of each file of the set. Writing guidelines are stored as this set."}
GUIDELINE_GUARD = text("The current version id of that guideline lineage when you read it (guidelines_get returns it as expectedCurrentVersionId), "
                       "or none for the first save.")
GUIDELINE_CHANGES = many(record({"path": text(), "from": anything(), "to": anything()}, ("path",)))
_GUIDELINE_REF = {"itemId": "item-editorial-doctrine-writing-v2", "versionNumber": 2, "contentHash": "sha256:5c1e"}
_GUIDELINE_DOCUMENT = {"schemaVersion": 2, "audience": "General readers", "tone": ["Warm and plain."], "constraints": [{"id": "no-hype", "text": "No hype."}]}

GUIDELINE_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "guidelines_get", ("show",), "Read a kind of guidelines for the publication or one section, the current version or an older one.", "read",
        obj({"kind": KIND, "section": SECTION, "language": LANGUAGE, "version": whole("A version number; the current version when left out.")}, ("kind",)),
        record({"kind": text(), "section": text(), "language": text(), "document": GUIDELINE_DOCUMENT, "files": GUIDELINE_FILES, "itemId": text(), "versionNumber": whole(), "contentHash": text(), "updatedAt": text(),
                "updatedBy": text(), "changeReason": {"type": "string"}, "isCurrent": flag(),
                "expectedCurrentVersionId": text("What to pass to guidelines_save to replace this lineage's current version.")},
               ("kind", "document", "itemId", "versionNumber", "contentHash", "expectedCurrentVersionId")),
        ("not_found", "unknown_kind"),
        (Example({"kind": "writing"}, {"kind": "writing", "document": _GUIDELINE_DOCUMENT, **_GUIDELINE_REF, "updatedAt": "2026-11-10T10:00:00Z", "updatedBy": "Ada Admin",
                                       "changeReason": "Narrowed the audience.", "isCurrent": True, "expectedCurrentVersionId": "item-editorial-doctrine-writing-v2"}),),
        group="guidelines",
        notes="Nothing stored yet gives not_found with expectedCurrentVersionId none in details: pass that to the first save.",
    ),
    Operation(
        "guidelines_resolve", ("resolve",), "Show the effective guidelines for the publication or a section laid over it, and for one language, with where every field came from.", "read",
        obj({"kind": KIND, "section": SECTION, "language": RESOLVE_LANGUAGE,
             "channel": text("The channel the text is for (x, linkedin, email): a rule file scoped to channel/<name> is in the answer only for that channel.")}, ("kind",)),
        record({"kind": text(), "section": text(), "language": text(), "channel": text(), "found": flag("False when the publication has no guidelines of this kind yet."), "document": GUIDELINE_DOCUMENT,
                "fieldSources": {"type": "object", "description": "For every field, the layers it came from: publication, section, language or section-language (with the language)."},
                "layers": many(record({"scope": choice("publication", "section", "language", "section-language"), "language": text(), "itemId": text(), "slug": text(),
                                       "versionNumber": whole(), "contentHash": text()},
                                      ("scope", "itemId", "versionNumber"))),
                "warnings": many(record({"code": text(), "message": text()}, ("code", "message")))},
               ("kind", "found", "document", "fieldSources", "layers", "warnings")),
        ("unknown_kind", "resolver_not_available", "document_hash_mismatch"),
        (Example({"kind": "writing", "section": "news"}, {"kind": "writing", "section": "news", "found": True, "document": _GUIDELINE_DOCUMENT,
                                                          "fieldSources": {"audience": "publication", "tone": "publication"},
                                                          "layers": [{"scope": "publication", **{**_GUIDELINE_REF, "slug": "editorial-doctrine-writing"}}], "warnings": []}),),
        group="guidelines",
        notes="A publication with no guidelines of the kind gets found false and the warning <kind>_guidelines_missing, not an error. Image guidelines are resolved by "
              "papyrus images style resolve.",
    ),
    Operation(
        "guidelines_diff", ("versions", "diff"), "Show what saving a guideline document would change, without saving it.", "read",
        obj({"kind": KIND, "section": SECTION, "language": LANGUAGE, "document": GUIDELINE_DOCUMENT, "files": GUIDELINE_FILES}, ("kind",)),
        record({"kind": text(), "section": text(), "language": text(), "changes": GUIDELINE_CHANGES, "constraintChanges": many({"type": "object"}), "wouldCreateVersion": whole(minimum=0),
                "fileChanges": many(record({"path": text(), "change": choice("added", "changed", "removed")}, ("path", "change")))},
               ("kind", "changes", "constraintChanges", "wouldCreateVersion")),
        ("unknown_kind",),
        (Example({"kind": "writing", "document": _GUIDELINE_DOCUMENT}, {"kind": "writing", "changes": [{"path": "audience", "from": "Engineers", "to": "General readers"}],
                                                                     "constraintChanges": [], "wouldCreateVersion": 3}),),
        file_field="document", group="guidelines",
        notes="Give a document, or for guidelines stored as files (writing) the files. A document is compared with the current one field by field, and a writing "
              "document's field files over the rule files the current version holds; fileChanges lists the files that would be added, changed or removed. An image document "
              "is laid over the current profile, as image_profile_diff does.",
    ),
    Operation(
        "guidelines_save", ("save-revision",), "Save a guideline document as the next version of its kind and scope.", "write",
        obj({"kind": KIND, "section": SECTION, "language": LANGUAGE, "document": GUIDELINE_DOCUMENT, "files": GUIDELINE_FILES, "reason": REASON, "expectedCurrentVersionId": GUIDELINE_GUARD, **ACTING_FOR},
            ("kind", "reason", "expectedCurrentVersionId")),
        record({"kind": text(), "section": text(), "language": text(), "itemId": text(), "versionNumber": whole(), "contentHash": text(),
                "unchanged": flag("True when the document equals the current version, so no version was made."),
                "repeated": flag("True when this is the first answer to the same request id, returned again.")}, ("kind", "itemId", "versionNumber", "contentHash")),
        ("human_required", "stale_version", "unknown_kind"),
        (Example({"kind": "writing", "document": _GUIDELINE_DOCUMENT, "reason": "Narrowed the audience.", "expectedCurrentVersionId": "item-editorial-doctrine-writing-v1"},
                 {"kind": "writing", **_GUIDELINE_REF}),),
        file_field="document", group="guidelines",
        notes="Only an admin may save; an editor gets not_authorized. An agent saves for an admin: in that admin's signed-in session (the token is in the admin group), or on the operator "
              "lane (--auth iam) by naming the person (onInstructionOf), their words (quote) and itself (agent); the version records the agent and the person with their words, and history shows both. Adding, changing or removing a binding constraint needs an admin, a person or an agent in that admin's session. "
              "human_required and nothing is saved. The first save of a lineage passes none as expectedCurrentVersionId. Give a document, or for writing guidelines the "
              "files (papyrus guidelines files save-revision DIR): the set is stored exactly as given and exports back byte for byte. Saving structured fields keeps the rule files "
              "the current version holds. Saving what equals the current version makes no version. Every problem with a document is listed by field in details.problems.",
        agent_rung="prepare",
    ),
    Operation(
        "guidelines_history", ("versions", "list"), "List the versions of a kind of guidelines, newest first, with who changed it and why.", "read",
        obj({"kind": KIND, "section": SECTION, "language": LANGUAGE}, ("kind",)),
        record({"kind": text(), "section": text(), "language": text(),
                "versions": many(record({"itemId": text(), "versionNumber": whole(), "isCurrent": flag(), "at": text(), "by": text(), "byKind": choice("human", "agent"),
                                         "reason": {"type": "string"}, "contentHash": text()}, ("itemId", "versionNumber", "contentHash")))},
               ("kind", "versions")),
        ("unknown_kind",),
        (Example({"kind": "writing"}, {"kind": "writing", "versions": [{"itemId": "item-editorial-doctrine-writing-v2", "versionNumber": 2, "isCurrent": True,
                                                                         "at": "2026-11-10T10:00:00Z", "by": "Ada Admin", "byKind": "human",
                                                                         "reason": "Narrowed the audience.", "contentHash": "sha256:5c1e"}]}),),
        group="guidelines",
    ),
)

OPERATIONS = OPERATIONS + GUIDELINE_OPERATIONS

# --- announcements (PPY-09ee86): the same table serves `papyrus announcements ...`, the MCP tools and the console ----------------------------------------
STORY_LINEAGE = text("The lineage id of the Story.")
EDIT_WINDOW = record({"kind": text("The kind of Announcement, such as story_published or roundup. Absent: every kind."), "channel": text("The channel, such as x or email. Absent: every channel."),
                      "windowMinutes": whole("Minutes from the Delivery's creation to its release: how long it stays a draft that people edit.", minimum=0),
                      "lockLeadMinutes": whole("Minutes before the release that the Delivery locks for the send job. At most the window; 0 is no separate lock.", minimum=0)}, ("windowMinutes",))
RULE = record({"storyTypes": many(choice("article", "post"), "The Story types the rule announces: article, post. References are never announced."),
               "sections": many(text(), "Limit the rule to these sections. Empty: every section."),
               "minStars": whole("The lowest star rating the rule announces, 3 to 5 (never below the quality floor of 3 stars; the floors still apply on top: a 5 counts only from a person)."),
               "effectiveFrom": text("Set by the server, never by you: when the rule was added or last changed. A Story is announced under the rule only if it was published, or reached the bar, at or after this time.")},
              ("storyTypes", "minStars"))
RULE_CHANGE = record({"rule": whole("The rule's number, from 1, as `settings show` lists them."),
                      "storyTypes": many(choice("article", "post"), "Replace the rule's Story types."), "sections": many(text(), "Replace the rule's sections (an empty list: every section)."),
                      "minStars": whole("Replace the rule's bar, 3 to 5.")}, ("rule",))
#: How the command line spells a rule: `--add-rule types=post min-stars=4 sections=security,ai`. (key word, rule field)
RULE_WORDS = (("types", "storyTypes"), ("sections", "sections"), ("min-stars", "minStars"))
SETTINGS = record({
    "mode": choice("off", "dry_run", "on"), "rules": many(RULE, "The announcement rules, in order. A Story is announced when any rule matches; each rule has its own bar for the Story types it names."),
    "requireNativeImage": flag("On: each automatic single-Story X post carries the Story's verified cover as an uploaded picture, or is not sent. Off by default."),
    "budget": {"type": ["number", "null"], "description": "Dollars for each X billing cycle. No default."}, "billingCycleDay": {"type": ["integer", "null"]},
    "prices": {"type": "object", "description": "X's price list: createPost, createPostWithUrl, deletePost, readPost in dollars, and asOf, the date it was copied."},
    "labelConfirmed": flag(), "spacing": {"type": "object", "description": "Minutes between posts on each channel account, by <channel>#<account>. Empty: no spacing."},
    "pause": {"type": "object", "description": "paused, reason (budget, disconnected or manual), detail, by and at; and, once a pause was lifted, lastPause (the pause that was lifted: reason, detail, by, at) and lastResume (who resumed it, when and why)."},
    "editWindows": many(EDIT_WINDOW),
}, ("mode",))
_EX_SETTINGS = {"mode": "dry_run", "rules": [{"storyTypes": ["article"], "sections": [], "minStars": 5, "effectiveFrom": "2026-11-12T10:00:00Z"}], "budget": 10, "billingCycleDay": 1,
                "prices": {"createPost": 0.015, "createPostWithUrl": 0.2, "deletePost": 0.01, "readPost": 0.005, "asOf": "2026-11-12"}, "labelConfirmed": True,
                "editWindows": [{"kind": "story_published", "channel": "x", "windowMinutes": 20, "lockLeadMinutes": 5}],
                "pause": {"paused": False, "reason": None, "detail": None, "by": None, "at": None}}

_RULE_PAIRS = (("addRules", "--add-rule", RULE_WORDS, False), ("changeRules", "--change-rule", RULE_WORDS, True))
_SETTINGS_CHANGES = {
    "mode": choice("off", "dry_run", "on", description="Off (default), Dry run (builds the post, sends nothing) or On."),
    "rules": many(RULE, "Replace the whole list of rules (`--rules-file`). Give it on its own, without the changes below. Each rule's `effectiveFrom` is set by the server."),
    "addRules": many(RULE, "Rules to add at the end: storyTypes, optional sections and minStars (3 to 5). They take effect now."),
    "changeRules": many(RULE_CHANGE, "Changes to existing rules by number. A rule whose types, sections or bar change takes effect now."),
    "removeRules": many(whole("A rule's number, from 1, as `settings show` lists them."), "Rules to remove, by number."),
    "requireNativeImage": flag("On: each automatic single-Story X post carries the Story's verified cover as an uploaded picture, and is not sent without it (no text-only post). "
                               "Refused until the connected X account has the permission to upload media and the prices hold a mediaUpload price. Off by default."),
    "budget": text("Dollars for each X billing cycle, such as 10.00. No default."), "billingCycleDay": whole("The day of the month your X billing cycle starts."),
    "prices": {"type": "object", "description": "X's price list in dollars: createPost, createPostWithUrl, deletePost, readPost, and asOf (YYYY-MM-DD, the date you copied it)."},
    "labelConfirmed": flag("The account shows X's Automated label, managed by a person's account."),
    "spacing": {"type": "object", "description": "Minutes between one post and the next on a channel account, by account (<channel>#<account>, such as x#handle). A number sets it, null takes it away; "
                                                  "an account that is not named keeps what it has. Empty by default: no spacing."},
    "editWindows": many(EDIT_WINDOW, "How long a Delivery stays a draft that people edit, and how long before its release it locks, for each kind of Announcement and channel. "
                                     "The narrowest entry that fits wins. This replaces the whole list; an empty list means no window."),
}

ANNOUNCEMENT_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "announcements_dry_run", ("preview",), "Build the exact post a Story would get (text, link with its UTM tags, length, every check) without sending or recording anything.", "read",
        obj({"story": STORY_LINEAGE}, ("story",)),
        record({"lineageId": text(), "eligible": flag(), "reason": text(), "ruleWords": text("The rule that matched, or why none did, in words."), "text": text(), "post": text(), "link": text(), "weight": whole(minimum=0),
                "checks": many({"type": "object"}), "passed": flag(), "failures": many(text()), "sent": flag()}, ("lineageId", "post", "weight", "passed", "sent")),
        ("not_found",), (Example({"story": "story-1"}, {"lineageId": "story-1", "eligible": True, "reason": "eligible", "text": "A look at secrets.", "post": "A look at secrets.\n\nhttps://example.org/s?utm_source=x",
                                                          "link": "https://example.org/s?utm_source=x", "weight": 45, "checks": [], "passed": True, "failures": [], "sent": False}),),
        positional=("story",), group="announcements",
        notes="Makes one model call to draft the text. Works for any Story, announced or not, in any mode; `eligible` and `reason` say whether the site's rules would announce it.",
    ),
    Operation(
        "announcements_pause", ("pause",), "Pause announcements: nothing is posted, and an X Delivery that comes due waits as Blocked: paused.", "write",
        obj({"reason": text("Why it is paused, in a few words. It is kept beside who paused and when.")}),
        record({"paused": flag(), "pausedBy": text(), "pausedAt": text(), "pauseReason": text()}, ("paused",)), (),
        (Example({}, {"paused": True, "pausedBy": "Ada Admin", "pausedAt": "2026-11-13T10:02:00Z", "pauseReason": "Paused by hand."}),), group="announcements",
        notes="The site's announcements function lets only an admin change the pause. Announcements also pause by themselves, for the budget or a broken X connection, and say why.",
        agent_rung="propose",
    ),
    Operation(
        "announcements_resume", ("resume",), "Resume announcements and put back the X Deliveries that waited.", "write",
        obj({"reason": text("Why it is resumed, in a few words. It is kept with who resumed and when (`settings show` lists it as the pause's lastResume).")}),
        record({"released": many({"type": "object"}), "paused": flag(), "lastResume": {"type": ["object", "null"], "description": "Who resumed, when and why: by, at and detail."}}, ("released", "paused")), (),
        (Example({}, {"released": [], "paused": False}),), group="announcements",
        agent_rung=PERSON_ONLY,
    ),
    Operation(
        "announcements_resume_deliveries", ("resume-deliveries",), "Put the named X Deliveries that wait on a pause or the budget back to ready, as the site's own role: what `resume` and `settings set --budget` do after they lift the guard.", "write",
        obj({"deliveries": many(text(), "The ids of the Deliveries the caller read as blocked on a pause or the budget."), "now": text("The time they are due again, as an ISO timestamp.")}, ("deliveries",)),
        record({"resumed": many({"type": "object"})}, ("resumed",)), ("constraint_conflict",),
        (Example({"deliveries": [], "now": "2026-12-23T22:00:00Z"}, {"resumed": []}),), group="announcements", command_line=NOT_ON_THE_COMMAND_LINE, agent_rung=PERSON_ONLY,
        notes="The announcements write door's step behind `resume` and a bigger budget, because a person's own token may not write a Delivery. A Delivery that is no longer blocked on a pause or the budget is left as it is.",
    ),
    Operation(
        "announcements_settings_show", ("settings", "show"), "Show the site's announcement settings: mode, the rules (numbered, each with its Story types, sections, bar and when it took effect), account, budget, prices and the pause.", "read",
        obj({}), record({"settings": SETTINGS, "connection": {"type": "object", "description": "The X connection's status: connection, handle, accountId and refresh health. Never a secret."}}, ("settings", "connection")), (),
        (Example({}, {"settings": _EX_SETTINGS, "connection": {"connection": "connected", "handle": "@mom_test", "accountId": "mom"}}),), group="announcements",
    ),
    Operation(
        "announcements_settings_set", ("settings", "update"), "Change announcement settings. Every rule is checked and every problem listed; nothing is saved when any fails.", "write",
        obj(_SETTINGS_CHANGES), record({"settings": SETTINGS, "released": many({"type": "object"})}, ("settings", "released")), ("settings_refused", "blocked"),
        (Example({"addRules": [{"storyTypes": ["post"], "minStars": 4}]}, {"settings": _EX_SETTINGS, "released": []}),), group="announcements",
        pairs=_RULE_PAIRS, document_flags=(("rules", "--rules-file"),), flags=(("removeRules", "remove-rule"),),
        notes="An admin, a person or an agent in the admin's session: it sets what the publication says in public and how much it may spend. Human review is not here: it is the announce rung of the agent policy (announcements_review_set). "
              "Rules are numbered from 1 as `settings show` lists them. `--add-rule types=post min-stars=4` adds a rule (types and sections are comma lists: `types=article,post sections=ai,security`); "
              "`--change-rule 2 min-stars=4` changes the keys it names and keeps the rest; `--remove-rule 2` removes it; `--rules-file rules.json` replaces the whole list with the rules in the file. "
              "Changes use the numbers as they were before this command, and apply as changes, then removals, then additions. A new rule, or a rule whose types, sections or bar change, takes effect now: "
              "only Stories published, or rated up to its bar, from then on are announced under it (no backlog). A rule you leave alone keeps its time. "
              "`--dry-run` checks everything and shows the rules as they would be (`settings check`), saving nothing. prices, spacing and editWindows are given with --input-file. "
              "The X account is connected in the browser, never here. Raising the budget, or any change while Deliveries wait on a guard, puts the Deliveries that waited back to ready.",
        agent_rung=PERSON_ONLY, agent_refusal="blocked",
    ),
    Operation(
        "announcements_settings_check", ("settings", "check"), "Check a settings change and show the settings as they would be, saving nothing: the same checks as `settings update`, the same refusals.", "read",
        obj(_SETTINGS_CHANGES), record({"settings": SETTINGS}, ("settings",)), ("settings_refused",),
        (Example({"addRules": [{"storyTypes": ["post"], "minStars": 4}]}, {"settings": _EX_SETTINGS}),), group="announcements",
        pairs=_RULE_PAIRS, document_flags=(("rules", "--rules-file"),), flags=(("removeRules", "remove-rule"),),
        notes="What `settings update --dry-run` runs. A new rule's `effectiveFrom` shows the time it would take effect if saved now.",
    ),
    Operation(
        "announcements_account_status", ("budget", "show"), "Show mode, pause, the cycle's spend against the budget, and the connected account.", "read",
        obj({}), record({"mode": text(), "paused": flag(), "accountId": text(), "accountHandle": text(), "standing": text("For example $0.60 spent of $10.00 this cycle."),
                         "postCount": whole("Our count of the posts this account sent in the current billing cycle, a post later deleted included (X charged for it). X's own count is read beside it on the page.", minimum=0),
                         "suggestion": record({"eligibleCount": whole(minimum=0), "windowDays": whole(), "postsPerMonth": {"type": "number"}, "dollarsPerMonth": {"type": "number"}, "sentence": text()},
                                              ("sentence",)),
                         "pauseReason": text(), "pricesAsOf": text()}, ("mode", "paused")), (),
        (Example({}, {"mode": "dry_run", "paused": False, "accountId": "mom", "standing": "$0.00 spent of $10.00 this cycle"}),), group="announcements",
        notes="Connecting an X account needs the browser (OAuth): the newsroom's Administration > Announcements page (`announcements account connect` prints the link). The app's keys are saved with `announcements account set-app`; the secret is never a flag. "
              "`suggestion` is the site's own pace over the last 60 days at the link price, shown as a pace and never applied as a limit; it is left out until the prices are entered.",
    ),
    Operation(
        "announcements_account_connect", ("connection", "show"), "Print the newsroom page where the X account is connected. Connecting is a browser step (OAuth): nothing is connected from here.", "read",
        obj({}), record({"url": text("The address of Administration > Announcements in the newsroom."), "words": text()}, ("url", "words")), ("service_unavailable",),
        (Example({}, {"url": "https://news.example.test/newsroom/administration/announcements", "words": "Open this page in the newsroom and choose Connect X account. Connecting needs the browser; no secret is ever typed here."}),),
        group="announcements",
        notes="The address is built from the console's own address (PAPYRUS_CONSOLE_URL, or the one the signed-in site publishes), never guessed: without one it says so and prints nothing. It reads nothing "
              "from the site and writes nothing.",
    ),
    Operation(
        "announcements_account_set_app", ("save-x-app-keys",), "Save the X developer app's client ID and client secret: the secret into SSM SecureString and the ID into the connection record, together.", "write",
        obj({"clientId": text("The OAuth 2.0 client ID of the X app."), "clientSecret": text("The OAuth 2.0 client secret. On the command line it is read from PAPYRUS_X_CLIENT_SECRET or from standard input, never from a flag.")},
            ("clientId", "clientSecret")),
        record({"status": record({"connection": text()}, ("connection",)), "saved": flag("True when both the secret and the client ID were saved.")}, ("saved",)), (),
        (Example({"clientId": "client-id-1", "clientSecret": "client-secret-1"}, {"status": {"connection": "not_connected"}, "saved": True}),), group="announcements",
        agent_rung=PERSON_ONLY, agent_refusal="blocked",
        notes="An admin of the site, a person or an agent in the admin's session. It saves the app keys the console's Save keys button saves, and the answer never carries the secret: a --dry-run shows it as (hidden). "
              "At a terminal, run it with no flags: it asks for the client ID and the secret (hidden). The secret is never a flag: set PAPYRUS_X_CLIENT_SECRET, or pipe it in (`printf %s \"$SECRET\" | papyrus announcements save-x-app-keys --client-id ID`). "
              "Connecting the account itself is still the browser step (`announcements connection show`).",
    ),
    Operation(
        "announcements_linkedin_status", ("linkedin", "show"), "Show the LinkedIn connection: who posts (a company page or a member), whether it is connected, the permissions granted, how many days of access are left and a warning before they run out.", "read",
        obj({}), record({"status": {"type": "object", "description": "authorType, authorId, authorUrn, connection, scopes, connectedAt, accessExpiresAt, accessDaysLeft, refreshesItself, warning and clientId. Never a secret."}}, ("status",)), (),
        (Example({}, {"status": {"authorType": "organization", "authorId": "5515715", "authorUrn": "urn:li:organization:5515715", "connection": "connected", "accessDaysLeft": 41, "refreshesItself": False, "warning": None}}),), group="announcements",
        notes="LinkedIn access lasts sixty days and only approved partners get a refresh token, so the owner signs in again before the days run out: `warning` says so ten days before. "
              "The app's keys are saved with `announcements save-linkedin-app-keys`, the author is chosen with `announcements linkedin author`, and the sign-in is `announcements linkedin connect` then `announcements linkedin complete`.",
    ),
    Operation(
        "announcements_linkedin_save_app", ("save-linkedin-app-keys",), "Save the LinkedIn developer app's client ID and client secret: the secret into SSM SecureString and the ID into the connection record, together.", "write",
        obj({"clientId": text("The client ID of the LinkedIn app."), "clientSecret": text("The client secret. On the command line it is read from PAPYRUS_LINKEDIN_CLIENT_SECRET or from standard input, never from a flag.")},
            ("clientId", "clientSecret")),
        record({"status": record({"connection": text()}, ("connection",)), "saved": flag("True when both the secret and the client ID were saved.")}, ("saved",)), (),
        (Example({"clientId": "client-id-1", "clientSecret": "client-secret-1"}, {"status": {"connection": "not_connected"}, "saved": True}),), group="announcements",
        agent_rung=PERSON_ONLY, agent_refusal="blocked",
        notes="An admin of the site, a person or an agent in the admin's session. The answer never carries the secret: a --dry-run shows it as (hidden). At a terminal, run it with no flags: it asks for the client ID and the secret (hidden). "
              "The secret is never a flag: set PAPYRUS_LINKEDIN_CLIENT_SECRET, or pipe it in (`printf %s \"$SECRET\" | papyrus announcements save-linkedin-app-keys --client-id ID`).",
    ),
    Operation(
        "announcements_linkedin_set_author", ("linkedin", "author"), "Choose who posts on LinkedIn: a company page (give its numeric id) or the member who signs in.", "write",
        obj({"authorType": {"type": "string", "enum": ["organization", "person"], "description": "organization posts as a company page (scope w_organization_social); person posts as the member who signs in (w_member_social)."},
             "authorId": text("The company page's numeric id, the number in its admin address (linkedin.com/company/<number>/admin). Not used for a person: LinkedIn tells us who signed in.")}, ("authorType",)),
        record({"status": {"type": "object", "description": "The connection as `linkedin show` shows it."}}, ("status",)), (),
        (Example({"authorType": "organization", "authorId": "5515715"}, {"status": {"authorType": "organization", "authorId": "5515715", "connection": "not_connected"}}),), group="announcements",
        agent_rung=PERSON_ONLY, agent_refusal="blocked",
        notes="Changing the author forgets the earlier connection, so the owner signs in again. Company page is the default.",
    ),
    Operation(
        "announcements_linkedin_set_mode", ("linkedin", "mode"), "Choose whether Stories are announced on LinkedIn: off (the default), dry run (drafts and checks, sends nothing) or on.", "write",
        obj({"mode": {"type": "string", "enum": ["off", "dry_run", "on"], "description": "off announces nothing on LinkedIn; dry_run builds and checks the posts and sends nothing; on sends them."}}, ("mode",)),
        record({"status": {"type": "object", "description": "The connection as `linkedin show` shows it."}}, ("status",)), (),
        (Example({"mode": "dry_run"}, {"status": {"mode": "dry_run", "connection": "connected"}}),), group="announcements",
        agent_rung=PERSON_ONLY, agent_refusal="blocked",
        notes="LinkedIn has its own mode: X's mode does not turn it on. Dry run and On need a connected LinkedIn author. The site's announcement rules (types, sections and the star bar) decide which Stories qualify, the same as on X; LinkedIn has no budget of its own.",
    ),
    Operation(
        "announcements_linkedin_connect", ("linkedin", "connect"), "Start signing in to LinkedIn: print the address to open as the page's admin, the redirect address to register at LinkedIn and the state to bring back.", "write",
        obj({"redirectUri": text("The redirect address registered at LinkedIn. Left out, it is the newsroom's callback page.")}),
        record({"authorizeUrl": text("Open this address, signed in to LinkedIn as the company page's admin or as the member, and approve."), "state": text("Bring this back to `linkedin complete` with the code LinkedIn puts in the address it sends you to."),
                "redirectUri": text("The address LinkedIn sends you to afterwards. It must be registered exactly in the LinkedIn app's authorized redirect URLs.")}, ("authorizeUrl", "state", "redirectUri")), ("service_unavailable",),
        (Example({}, {"authorizeUrl": "https://www.linkedin.com/oauth/v2/authorization?response_type=code", "state": "nonce.mac", "redirectUri": "https://news.example.test/newsroom/settings/announcements/linkedin/callback"}),), group="announcements",
        agent_rung=PERSON_ONLY, agent_refusal="blocked",
        notes="Needs the app's keys and the author. It writes nothing; the state only proves the sign-in began here.",
    ),
    Operation(
        "announcements_linkedin_complete", ("linkedin", "complete"), "Finish signing in to LinkedIn with the code LinkedIn gave and the state from `linkedin connect`.", "write",
        obj({"code": text("The `code` in the address LinkedIn sent you to."), "state": text("The state `linkedin connect` printed."), "redirectUri": text("The same redirect address `linkedin connect` printed.")}, ("code", "state", "redirectUri")),
        record({"status": {"type": "object", "description": "The connection as `linkedin show` shows it."}}, ("status",)), (),
        (Example({"code": "code-1", "state": "nonce.mac", "redirectUri": "https://news.example.test/newsroom/settings/announcements/linkedin/callback"}, {"status": {"connection": "connected", "accessDaysLeft": 60}}),), group="announcements",
        agent_rung=PERSON_ONLY, agent_refusal="blocked",
        notes="Checks the permission LinkedIn granted, stores the tokens in SSM and lifts a pause for a disconnected account. A code works once.",
    ),
    Operation(
        "announcements_linkedin_disconnect", ("linkedin", "disconnect"), "Forget the LinkedIn tokens and pause LinkedIn announcements.", "write",
        obj({}), record({"status": {"type": "object", "description": "The connection as `linkedin show` shows it."}}, ("status",)), (),
        (Example({}, {"status": {"connection": "not_connected"}}),), group="announcements", agent_rung=PERSON_ONLY, agent_refusal="blocked",
    ),
    Operation(
        "announcements_hashtags", ("hashtags", "list"), "List a Story's accepted tagged concepts as hashtags, most-used first: the context the announcement draft proposes its own hashtags from.", "read",
        obj({"story": STORY_LINEAGE}, ("story",)),
        record({"lineageId": text(), "hashtags": many(text("A hashtag with its #, in CamelCase, for example #VoiceCloning."))}, ("lineageId", "hashtags")), (),
        (Example({"story": "story-1"}, {"lineageId": "story-1", "hashtags": ["#VoiceCloning", "#Newsrooms"]}),), positional=("story",), group="announcements",
        notes="Reads only. These are context for the announcement draft, not a menu: it proposes its own searchable hashtags and keeps at most two that X shows real activity for. A Story with no accepted concept has none. The order is how many Stories use the concept.",
    ),
    Operation(
        "announcements_blocked", ("blocked", "list"), "List the Stories that qualified for X and are waiting, each with its reason (paused, budget reached, the account needs connecting again, a failed check) and the next step that moves it.", "read",
        obj({}), record({"blocked": many(record({"delivery": text(), "announcementId": text(), "stories": many(record({"lineageId": text()}, ("lineageId",))), "reason": text(), "words": text(),
                                                  "nextStep": text(), "since": text()}, ("delivery", "announcementId", "stories", "reason", "words")))}, ("blocked",)), (),
        (Example({}, {"blocked": [{"delivery": "announcement-1#x#handle-1#g1", "announcementId": "announcement-1", "stories": [{"lineageId": "slow-water"}], "reason": "paused",
                                   "words": "Blocked: paused", "nextStep": "Run `papyrus announcements resume`: it puts the paused Deliveries back to ready.", "since": "2026-11-17T09:00:00Z"}]}),), group="announcements",
        notes="One entry for each blocked X Delivery of the connected account, newest first, read from the account's Deliveries index. A Story that never qualified is not listed: `explain` says why it did not. "
              "Resuming (a bigger budget, `resume`, a reconnected account) puts the Deliveries back to ready.",
    ),
    Operation(
        "announcements_retry", ("retry",), "Try a failed Delivery again: it goes back to ready, and the next try is the next attempt. The attempts so far stay in its log.", "write",
        obj({"delivery": text("The Delivery's id.")}, ("delivery",)),
        record({"id": text(), "state": text("The Delivery's state afterwards: ready.")}, ("id", "state")), ("not_found", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle-1#g1"}, {"id": "announcement-1#x#handle-1#g1", "state": "ready"}),), positional=("delivery",), group="announcements", agent_rung=PERSON_ONLY,
        notes="Only a failed Delivery is retried; any other state is refused as "
              "constraint_conflict with the state named. A Delivery whose draft was blocked by a failed check is not retried: change its words or answer its review request.",
    ),
    Operation(
        "announcements_recheck", ("recheck",), "Run the facts check on the newest words of an X Delivery. A pass takes a Delivery that a failed check blocked back to ready; a failure says which sentence of this version the Story does not support.", "write",
        obj({"delivery": text("The Delivery's id.")}, ("delivery",)),
        record({"id": text(), "version": whole(minimum=1), "state": text("The Delivery's state afterwards."), "passed": flag(), "unblocked": flag("Whether a Delivery blocked by a failed check went back to ready."),
                "problems": many(text("A sentence of this version the Story does not support, or another check's problem, in plain words.")),
                "checks": many(record({"name": text(), "passed": flag()}, ("name", "passed")))}, ("id", "version", "state", "passed", "unblocked", "problems")),
        ("not_found", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle-1#g1"}, {"id": "announcement-1#x#handle-1#g1", "version": 2, "state": "ready", "passed": True, "unblocked": True, "problems": [],
                                                              "checks": [{"name": "length", "passed": True}, {"name": "facts", "passed": True}]}),),
        positional=("delivery",), group="announcements", agent_rung="draft", delegable=True,
        notes="Makes the one model call a draft's facts check makes, on the words as they are now, counted against the site's AI budget (a site at its budget makes no call and says so); nothing is sent and no review changes. Saving new words on an X Delivery (save-revision) runs the same check on the saved version, "
              "so this is for a Delivery whose words were saved before, or to run the check again. Only an X Delivery that has not gone is checked. The answer never carries an older version's result: `version` is the one judged.",
    ),
    Operation(
        "announcements_opportunities_search", ("opportunities", "search"),
        "Run one bounded public X Recent Search (one page of ten posts) for any query, on the site's connected X account and its opted-in search allowance, and return the exact post links, "
        "their context and a receipt. Nothing is posted.", "spend",
        obj({"query": text("The X Recent Search query, at most 4096 characters."),
             "reference": text("Optional: the id of an accepted Reference rated 4 or 5 stars, when the search is seeded from it. Refused before anything is reserved if it is not. Leave it out for any other search."),
             "requestId": text("A UUID naming this request; made for you when left out. The site admits one request id once: a repeat is refused before any money is reserved.")},
            ("query",)),
        record({"runId": text("The saved receipt's run id."), "query": text(), "reference": text("Echoed when the search was seeded from a Reference."),
                "posts": many(record({"id": text(), "url": text("The post's exact address on X."), "text": text(), "conversationId": text(), "createdAt": text(),
                                      "links": many(text(), "Addresses the post links to.")}, ("id", "url", "text")), "Public posts only, in X's order."),
                "moreAvailable": flag("X had another page; none was asked for."),
                "receipt": record({"publicPosts": whole(minimum=0), "postsReturnedByX": whole(minimum=0), "usersReturnedByX": whole(minimum=0), "reservedUsd": text(), "reservedThisCycleUsd": text(),
                                   "estimatedUsd": text()}, ("publicPosts", "reservedUsd", "estimatedUsd"), "reservedUsd is the worst case held from the allowance; estimatedUsd is the cost of what X returned. Neither is an X invoice.")},
               ("runId", "query", "posts", "receipt")),
        ("search_refused",),
        (Example({"query": "independent audit -is:retweet"},
                 {"runId": f"20261213T150000000000Z-{UUID(int=1)}", "query": "independent audit -is:retweet",
                  "posts": [{"id": "100", "url": "https://x.com/i/web/status/100", "text": "Can we get an independent audit?", "conversationId": "100", "createdAt": "2026-12-13T14:00:00Z", "links": []}],
                  "moreAvailable": False, "receipt": {"publicPosts": 1, "postsReturnedByX": 4, "usersReturnedByX": 3, "reservedUsd": "0.150", "reservedThisCycleUsd": "0.15", "estimatedUsd": "0.050"}}),),
        group="announcements", agent_rung=PERSON_ONLY, delegable=True,
        notes="Spends from the site's separate X search allowance, which an admin opts in to in the newsroom (Administration, Announcements, Opportunities search). A signed-in editor or admin runs it, and so does an agent in that session (the command line or the hosted tools), for any query, as the newsroom console does; there is no other grant. "
              "The server makes one public-only GET and keeps the receipt in the search history; it never gives a credential, never retries and never "
              "posts. A request id is admitted once, so repeating a request (or a transport retry) reserves nothing and does not reach X; to search again, run the command again. The site's search allowance bounds the spend for every caller. If a Reference is given, one that is not accepted and "
              "rated 4 or 5 stars is refused before anything is reserved.",
    ),
    Operation(
        "announcements_scheduled", ("scheduled", "list"), "The Deliveries waiting for a time, soonest first: Story, channel, release time, state and words.", "read",
        obj({"limit": whole("The size of a page, 1 to 100; 25 when left out.") | {"maximum": 100}, "before": text("Only Deliveries due before this time."),
             "after": text("Only Deliveries due after this time: pass the `next` of the last page to continue.")}),
        record({"scheduled": many({"type": "object"}), "next": {"type": ["string", "null"], "description": "Pass as after for the next page; null on the last page."}}, ("scheduled",)), (),
        (Example({}, {"scheduled": [], "next": None}),), group="announcements",
        notes="Read from the sparse due index, so only a Delivery with something pending is listed; one that is already overdue is on `history`. Each line is the Delivery's own line "
              "with the Stories it announces and its words.",
    ),
    Operation(
        "announcements_missed", ("missed", "list"), "The Stories that meet an announcement rule and have no Delivery a day after they could be announced. Lists only: it wakes nothing and posts nothing.", "read",
        obj({"days": whole("How far back to look, in days; 14 when left out.", minimum=1), "quietHours": whole("How long a Story may wait with no Delivery before it is listed, in hours; 24 when left out.", minimum=0)}),
        record({"since": text("The start of the window."),
                "missed": many(record({"story": text(), "title": text(), "stars": whole(minimum=0), "channel": text(), "words": text("The rule that matches and that nothing stops it."),
                                       "becameAnnounceableAt": {"type": ["string", "null"]}, "command": text("The command that explains this Story.")},
                                      ("story", "title", "channel", "words", "command")))}, ("since", "missed")), (),
        (Example({}, {"since": "2026-12-11T00:00:00Z", "missed": [{"story": "slow-water", "title": "Slow water", "stars": 5, "channel": "x",
                                                                   "words": "Matches rule 1, the rule for articles: 5 stars or more. Nothing stops it: it is announced on x when the announce agent next runs (soft review).",
                                                                   "becameAnnounceableAt": "2026-12-14T09:00:00Z", "command": "papyrus announcements explain --story slow-water"}]}),), group="announcements",
        notes="Reads the published head rows newest first from the head-stage index down to the window, then each Story's answer as `explain` gives it. A line is a Story and channel whose answer is still "
              "would_announce after the quiet period: the cause can be a failed run, a wake that never arrived or a run that found nothing to do. Nothing is woken or posted.",
    ),
)

OPERATIONS = OPERATIONS + ANNOUNCEMENT_OPERATIONS

# --- review: the announce rung, its overrides, and what an agent may do with a Delivery (PPY-97c0f2) ---------------------------------------------------------
_APPROVAL = choice("none", "soft", "hard", description="none: fully automatic. soft: a person may edit or stop it before its lock time; silence lets it go. hard: a person must release it.")
_REVIEW_SCOPE = {"channel": text("Narrow to one channel, such as linkedin."), "kind": text("Narrow to one kind of Announcement, such as roundup or story_published."),
                 "list": text("Narrow to one newsletter list.")}
_REVIEW_RESULT = record({"policyVersion": whole(minimum=0), "approval": {"type": ["string", "null"]}, "rung": text(), "scope": {"type": ["object", "null"]}, "changed": flag()},
                        ("policyVersion", "changed"))

_DRAFT_RESULT = record({"id": text(), "status": choice("saved", "preferred", "unchanged", "dropped", "candidate", description="saved: a new version. preferred: saved while an attempt is open, so it never changes that attempt. "
                                                      "unchanged: the words are the ones you read. dropped: a machine's redraft that the person's newer version outranks. candidate: kept beside the draft."),
                        "version": whole(), "replaces": {"type": ["integer", "null"]}, "reason": text(), "candidate": text("The candidate's id, when one was kept."),
                        "approvedVersion": {"type": ["integer", "null"]}, "lockedVersion": {"type": ["integer", "null"]}, "preferredVersion": {"type": ["integer", "null"]},
                        "blocks": many({"type": "object"}, "Each block's owner (human or machine) and whether it is pinned.")}, ("id", "status"))

REVIEW_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "announcements_review_show", ("review", "show"), "Show the publication's announcement review and each override, and what a channel and kind would get.", "read",
        obj({"channel": _REVIEW_SCOPE["channel"], "kind": _REVIEW_SCOPE["kind"], "list": _REVIEW_SCOPE["list"]}),
        record({"policyVersion": whole(minimum=0), "approval": {"type": ["string", "null"]}, "rung": text(), "overrides": many({"type": "object"}),
                "chosen": {"type": ["object", "null"], "description": "With a channel and kind: the approval, the rung and where it came from."}}, ("policyVersion", "rung", "overrides")), (),
        (Example({"channel": "linkedin", "kind": "roundup"}, {"policyVersion": 3, "approval": "soft", "rung": "publish_soft", "overrides": [{"scope": {"kind": "roundup"}, "approval": "hard", "rung": "prepare"}],
                                                              "chosen": {"approval": "hard", "rung": "prepare", "policy": "override: kind roundup (agent policy version 3)"}}),), group="announcements",
        notes="announcementReview is the rung of the announce responsibility in the site's agent policy: hard is prepare, soft is publish_soft, none is publish_auto. "
              "Narrowest wins: the publication, then a channel, then an Announcement kind, then a list.",
    ),
    Operation(
        "announcements_review_set", ("set-review",), "Set the announcement review for the publication, or for one channel, kind or list. Applies to Announcements made afterwards.", "write",
        obj({"approval": choice("none", "soft", "hard", "inherit", description=f"{_APPROVAL['description']} inherit takes an override away, so that scope follows the next wider one."), **_REVIEW_SCOPE,
             "reason": REASON,
             "onInstructionOf": text("For an agent only: the person whose signed-in admin session it runs in, on whose instruction it acts."),
             "quote": text("For an agent only: that person's own words."), "agent": text("For an agent only: its name, recorded as the one who entered the change.")}, ("approval", "reason")),
        _REVIEW_RESULT, ("constraint_conflict",),
        (Example({"approval": "hard", "kind": "roundup", "reason": "Roundups wait for a person."}, {"policyVersion": 4, "approval": "hard", "rung": "prepare", "scope": {"kind": "roundup"}, "changed": True}),),
        group="announcements", agent_rung=PERSON_ONLY, agent_refusal="blocked", delegable=True,
        notes="An admin, a person or an agent in that admin's session (an unattended run under the ladder's gate never calls it): onInstructionOf (the person), quote and agent are optional and recorded; "
              "the change is recorded as the person's via the agent, with their words in the reason. Each change is a new version of the agent policy with who, when and why. An Announcement already planned keeps the review it was "
              "made under unless an editor changes that one (announcements_delivery_review_set). none is the rung publish_auto, which the ladder's hard floor refuses until the doubt gate exists (PPY-36e7c9).",
    ),
    Operation(
        "announcements_delivery_review_set", ("set-delivery-review",), "Change the review of one Delivery that has not gone. The publication's policy and the other Deliveries do not change.", "write",
        obj({"delivery": text("The Delivery's id."), "approval": _APPROVAL,
             "onInstructionOf": text("For an agent only: the person whose signed-in admin session it runs in, on whose instruction it acts."),
             "quote": text("For an agent only: that person's own words."), "agent": text("For an agent only: its name, recorded as the one who entered the change.")}, ("delivery", "approval")),
        record({"id": text(), "approval": text(), "approvalPolicy": text(), "approvedBy": {"type": ["string", "null"]}}, ("id", "approval", "approvalPolicy")), ("not_found",),
        (Example({"delivery": "announcement-1#linkedin#page#g1", "approval": "hard"}, {"id": "announcement-1#linkedin#page#g1", "approval": "hard", "approvalPolicy": "set for this Delivery by Ada Admin", "approvedBy": None}),),
        group="announcements", positional=("delivery",), agent_rung=PERSON_ONLY, delegable=True,
        notes="An editor or an admin, a person or an agent in that session (onInstructionOf, quote and agent are optional and recorded; never a gated run): "
              "the person chose this one Delivery's review, recorded as theirs via the agent with their words. none approves the current version, so the person should have read it. "
              "An agent that names nobody gets human_required.",
    ),
    Operation(
        "announcements_draft", ("save-revision",), "Save a Delivery's words as the next version, or keep a text or picture beside the draft as a candidate.", "write",
        obj({"delivery": text("The Delivery's id."), "replaces": whole("The version of the Delivery you read. Refused as stale_version, naming the version that replaced it, when the Delivery has moved on."),
             "text": text("The words. A person's save marks the blocks it changed as theirs and pinned; an agent's redraft keeps every pinned block as it is."),
             "imageKey": text("The picture of the version, or of the candidate."),
             "candidate": flag("Keep this text or picture beside the draft as a candidate (nothing goes out differently) instead of saving a version. No replaces is needed.")}, ("delivery",)),
        _DRAFT_RESULT, ("not_found", "stale_version", "locked", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle#g1", "replaces": 1, "text": "The tide tables are out."},
                 {"id": "announcement-1#x#handle#g1", "status": "saved", "version": 2, "replaces": 1, "approvedVersion": None, "lockedVersion": None}),),
        group="announcements", positional=("delivery",), agent_rung="draft",
        notes="Every save is a new version and no version is overwritten. A person's edit while an attempt is open does not change that attempt: it is saved as the next version, flagged preferred (status preferred). "
              "After the lock a late edit is refused (locked) until a person unlocks the Delivery. An agent's redraft that is stale, late or against an attempt in flight is dropped (status dropped, nothing written) because "
              "the person's version is newer. Sending it is not part of saving: it goes at its release time as its review says.",
    ),
    Operation(
        "announcements_candidate_choose", ("candidates", "select"), "Choose one candidate as the Delivery's words: a new version. The other candidates are kept.", "write",
        obj({"delivery": text("The Delivery's id."), "candidate": text("The candidate's id, such as c1."), "replaces": whole("The version of the Delivery you read.")}, ("delivery", "candidate", "replaces")),
        _DRAFT_RESULT, ("not_found", "stale_version", "locked"),
        (Example({"delivery": "announcement-1#x#handle#g1", "candidate": "c1", "replaces": 2},
                 {"id": "announcement-1#x#handle#g1", "status": "saved", "version": 3, "replaces": 2, "approvedVersion": None, "lockedVersion": None}),),
        group="announcements", positional=("delivery", "candidate"), agent_rung="draft",
        notes="A save like any other: it names the version it replaces, is refused after the lock, and an agent's choice keeps every pinned block.",
    ),
    Operation(
        "announcements_versions", ("versions", "list"), "List a Delivery's versions and candidates: who saved each, when, what it replaced and which blocks are pinned. With a version or a candidate, its words.", "read",
        obj({"delivery": text("The Delivery's id."), "version": whole("Show the words of this version."), "candidate": text("Show the words of this candidate.")}, ("delivery",)),
        record({"id": text(), "version": whole(), "approvedVersion": {"type": ["integer", "null"]}, "lockedVersion": {"type": ["integer", "null"]}, "lockedAt": {"type": ["string", "null"]},
                "preferredVersion": {"type": ["integer", "null"]}, "versions": many({"type": "object"}), "candidates": many({"type": "object"}), "text": text("The words asked for."),
                "channel": text("The Delivery's channel."), "state": text("Where the Delivery is: drafted, ready, sending, sent, blocked and so on."),
                "releaseAt": {"type": ["string", "null"], "description": "When it goes out."}, "lockAt": {"type": ["string", "null"], "description": "When it locks."},
                "thread": flag("True for an X Delivery whose version is a thread of posts: it is edited with threads show and threads save-revision.")},
               ("id", "version", "versions", "candidates")), ("not_found",),
        (Example({"delivery": "announcement-1#x#handle#g1"},
                 {"id": "announcement-1#x#handle#g1", "version": 2, "approvedVersion": None, "lockedVersion": None, "lockedAt": None, "preferredVersion": None,
                  "versions": [{"number": 1, "by": "announce", "owner": "machine", "at": "2026-11-16T14:00:00Z", "replaces": None, "blocks": [{"owner": "machine", "pinned": False}]},
                               {"number": 2, "by": "ellie", "owner": "human", "at": "2026-11-16T14:05:00Z", "replaces": 1, "blocks": [{"owner": "human", "pinned": True}]}],
                  "candidates": []}),),
        group="announcements", positional=("delivery",),
        notes="Read this to know the version to name when you save: a save names the version it replaces.",
    ),
    Operation(
        "announcements_preview", ("deliveries", "preview"), "Show a Delivery's words (or words you have not saved) the way their channel will show them, with the checks that apply to that channel.", "read",
        obj({"delivery": text("The Delivery's id."), "version": whole("Show this saved version; the newest when left out."),
             "text": text("Show these words instead, before they are saved. Nothing is saved."),
             "posts": many({"type": "object"}, "Show this thread instead, before it is saved: each post is text, kind and picture, as threads save-revision takes them. For a thread Delivery only. Nothing is saved."), "language": text("The language the words are written in, so rule files for that language are decided."),
             "emailSettings": {"type": "object", "description": "For an issue of a roundup list: the site's email as it looks, so the preview can render the whole message. siteName and siteUrl (the public address), theme (the email theme, accent, text and background colours as the site's notifications settings hold them) and postalAddress (placeholder text when left out). An issue is refused without siteName and siteUrl."}}, ("delivery",)),
        record({"id": text(), "channel": text(), "version": whole(), "saved": flag("False when the words shown are the ones given, not a saved version."),
                "rendering": {"type": "object", "description": "How the channel shows it: kind (x, email or plain), words, lines; X adds weight, limit, over and card; email adds subject, preview and url; an issue of a roundup list adds intro, entries (title, url, text), html and text, the whole message as the site would send it with placeholder reader links."},
                "checks": many({"type": "object"}, "Each check with its name, passed and problems: length for X and rules for every channel."),
                "rules": {"type": "object", "description": "The channel's rule files laid over the writing guidelines: applied (name, severity, scope), findings (what a program decided) and notChecked (what needs judgement)."},
                "passed": flag("False when a check failed, which a finding at error severity or a post over X's limit does."), "guidelines": many({"type": "object"}, "The guideline layers read."),
                "thread": {"type": "object", "description": "For a thread: posts (each numbered label N/M with weight, limit, over, picture, checks and passed), checks of the whole (count, link, duplicates, alt), estimate and estimateWords (the cost, or the price that is missing), link and passed."}},
               ("id", "channel", "rendering", "checks", "rules", "passed")), ("not_found", "invalid_input"),
        (Example({"delivery": "announcement-1#x#handle#g1", "text": "The tide tables are out."},
                 {"id": "announcement-1#x#handle#g1", "channel": "x", "version": 1, "saved": False,
                  "rendering": {"kind": "x", "weight": 24, "limit": 280, "over": 0, "card": None, "lines": ["The tide tables are out."], "words": "24 of 280"},
                  "checks": [{"name": "length", "passed": True, "problems": []}, {"name": "rules", "passed": True, "problems": []}],
                  "rules": {"applied": [], "findings": [], "notChecked": []}, "passed": True, "guidelines": []}),),
        group="announcements", positional=("delivery",),
        notes="Reads only. The rule files are the publication's writing guidelines scoped to the Delivery's channel (channel/x, channel/linkedin, channel/email), laid over the section's; a rule a program can decide "
              "(a word to avoid, a pattern, a length) is decided here and the rest are listed as needing judgement. The newsroom's editor and this command show the same answer.",
    ),
    Operation(
        "announcements_pinned_change", ("pins", "update"), "Change or unpin a block a person pinned, as the next version.", "write",
        obj({"delivery": text("The Delivery's id."), "replaces": whole("The version of the Delivery you read."), "block": whole("The block, counting from 1."),
             "text": text("The block's new words, one paragraph. It stays pinned."), "unpin": flag("Unpin the block, so a later redraft may rewrite it.")}, ("delivery", "replaces", "block")),
        _DRAFT_RESULT, ("not_found", "stale_version", "locked", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle#g1", "replaces": 2, "block": 1, "unpin": True},
                 {"id": "announcement-1#x#handle#g1", "status": "saved", "version": 3, "replaces": 2, "approvedVersion": None, "lockedVersion": None}),),
        group="announcements", positional=("delivery",), agent_rung=PERSON_ONLY, agent_refusal="blocked",
        notes="A pinned block is changed or unpinned by whoever holds the session; an unattended redraft never changes it.",
    ),
    Operation(
        "announcements_release", ("release",), "Release a Delivery: hand it to its channel now.", "write",
        obj({"delivery": text("The Delivery's id."),
             "onInstructionOf": text("For an agent only, and only for a Delivery the copy edit held: the person whose signed-in admin session it runs in, on whose instruction it acts."),
             "quote": text("For an agent only: that person's own words about this post."), "agent": text("For an agent only: its name, recorded as the one who entered the release.")}, ("delivery",)),
        record({"id": text()}, ("id",)), ("not_found", "human_required"), (Example({"delivery": "announcement-1#x#handle#g1"}, {"id": "announcement-1#x#handle#g1"}),),
        group="announcements", positional=("delivery",), agent_rung="publish_auto",
        notes="A Delivery the copy edit held (its words broke a site writing rule, or could not be checked) goes only on a person's own decision: a person releases it, recorded as theirs; an agent must give onInstructionOf and the person's own quote about this post, recorded with it; otherwise human_required. "
              "Only that version goes: any edit afterwards is checked again. Under none the policy released it, so an agent at publish_auto may. Under soft or hard an unattended agent is told human_required; a person or an agent in a signed-in session may always release it. "
              "Releasing approves the version that would go, as the caller; the announce agent wakes for that approval and sends it through the channel. Releasing one already approved changes nothing.",
    ),
    Operation(
        "announcements_unlock", ("unlock",), "Unlock a Delivery after its lock time, so it can be edited again.", "write",
        obj({"delivery": text("The Delivery's id."), "lockAt": text("When it locks again (UTC), after now and no later than the release. By default the release time."),
             "releaseAt": text("A new release time (UTC), when the old one has passed.")}, ("delivery",)),
        record({"id": text(), "lockAt": text(), "releaseAt": text(), "lockedVersion": {"type": ["integer", "null"]}}, ("id", "lockAt", "releaseAt")), ("not_found", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle#g1", "lockAt": "2026-11-17T08:55:00Z"},
                 {"id": "announcement-1#x#handle#g1", "lockAt": "2026-11-17T08:55:00Z", "releaseAt": "2026-11-17T09:00:00Z", "lockedVersion": None}),),
        group="announcements", positional=("delivery",), agent_rung=PERSON_ONLY,
        notes="Unlocking is an event, not a lease: nothing expires, and a Delivery nobody unlocks stays as locked. The version that was approved stays approved; "
              "an edit makes a new, unapproved version. Refused while an attempt is open (an edit then is saved as a preferred version) and after the Delivery went.",
    ),
    Operation(
        "announcements_thread_show", ("threads", "show"), "Show a thread Delivery as the posts a person edits: each post's words, kind and picture, the Story's link, and the illustrations a post may carry.", "read",
        obj({"delivery": text("The Delivery's id."), "version": whole("Show this saved version; the newest when left out.")}, ("delivery",)),
        record({"id": text(), "version": whole(), "headVersion": whole("The newest version: the one a save names as replaces."), "link": {"type": ["string", "null"], "description": "The Story's link, in the last post."},
                "posts": many({"type": "object"}, "Each post: text, kind (lead, illustration, summary or link) and picture (source, sourceDark, alt, caption, or null)."),
                "illustrations": many({"type": "object"}, "The Story's published illustrations a post may carry: source, sourceDark, alt, caption and usedByPost."),
                "yaml": text("The document to edit: delivery, version, link, posts and illustrations, as YAML. threads save-revision reads its posts.")},
               ("id", "version", "headVersion", "posts", "illustrations", "yaml")), ("not_found", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle#g1"},
                 {"id": "announcement-1#x#handle#g1", "version": 2, "headVersion": 2, "link": "https://machines.example/slow-water?utm_source=x&utm_medium=social&utm_campaign=announcement",
                  "posts": [{"text": "Slow water is on shelves.", "kind": "lead", "picture": None},
                            {"text": "Read the full story.\n\nhttps://machines.example/slow-water?utm_source=x&utm_medium=social&utm_campaign=announcement", "kind": "link", "picture": None}],
                  "illustrations": [{"source": "slow-water.png", "sourceDark": None, "alt": "A tide table", "caption": "", "usedByPost": None}],
                  "yaml": "delivery: announcement-1#x#handle#g1\nversion: 2\n"}),),
        group="announcements", positional=("delivery",),
        notes="Read this before threads save-revision: a save names the version it replaces. A thread drafted before structured posts is shown the same way, from its words and its recorded plan. A single post is refused: its words are read with versions list.",
    ),
    Operation(
        "announcements_thread_save", ("threads", "save-revision"), "Save the whole thread as the Delivery's next version: its posts as given, refused with every problem in words (and nothing saved) when a rule is broken.", "write",
        obj({"delivery": text("The Delivery's id."), "replaces": whole("The version of the Delivery you read (threads show). Refused as stale_version, naming the version that replaced it, when the Delivery has moved on."),
             "posts": many({"type": "object"}, "The whole thread, in order: each post is text, kind (lead, illustration, summary or link) and picture (source, sourceDark, alt, caption, or null for none)."),
             "version": whole("Ignored: the version the document was read at (use replaces)."), "link": {"type": ["string", "null"], "description": "Ignored: the Story's link, as threads show prints it."},
             "illustrations": many({"type": "object"}, "Ignored: the pictures threads show offers."),
             "agent": text("For an agent only: its name, recorded with the signed-in person it acts for ({person} via cli (NAME)).")}, ("delivery", "replaces", "posts")),
        _DRAFT_RESULT, ("not_found", "stale_version", "locked", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle#g1", "replaces": 2,
                  "posts": [{"text": "Slow water is on shelves.", "kind": "lead", "picture": None},
                            {"text": "Read the full story.\n\nhttps://machines.example/slow-water?utm_source=x&utm_medium=social&utm_campaign=announcement", "kind": "link", "picture": None}]},
                 {"id": "announcement-1#x#handle#g1", "status": "saved", "version": 3, "replaces": 2, "approvedVersion": None, "lockedVersion": None, "posts": 2}),),
        group="announcements", positional=("delivery",), agent_rung="draft",
        notes="Each save is one new version of the whole thread; lock, edit window, approval and version history are as for save-revision. It is refused, with every problem named and nothing saved, when: there are fewer than two posts; "
              "the Story's link is anywhere but once in the last post; a picture is not one of the Story's published illustrations, has no alt text (at most 1000 characters) or is used twice; a post is over X's weight. "
              "The Story's link is its published canonical URL, as threads show prints it (link), so a thread that carries another link is corrected by saving this one. "
              "Posts may be added, removed and reordered and pictures attached, replaced or removed. The words are derived from the posts. An agent acting for the signed-in person (give agent, its name: recorded as the person via cli (NAME)) "
              "replaces what an agent or threads create wrote and keeps what a person pinned word for word; the thread as it would be saved is the one checked, so a pinned post that breaks a rule refuses the save. "
              "A save against a version that is no longer the newest is refused as stale_version, never dropped. A draft whose Story is already published is ready once it meets every rule, and waits for its review.",
    ),
    Operation(
        "announcements_thread_start", ("threads", "create"), "Write the X thread for a Story before it publishes: the Story's X Delivery as a draft, made by a person or by an agent for them, that goes out when the Story publishes.", "write",
        obj({"story": text("The Story's lineage id."),
             "posts": many({"type": "object"}, "The whole thread, in order, as for threads save-revision: text, kind (lead, illustration, summary or link) and picture. Leave it out to start with only the post that carries the Story's link, and write the posts before it."),
             "agent": text("For an agent only: its name, recorded with the signed-in person it acts for ({person} via cli (NAME)).")},
            ("story",)),
        record({"id": text("The Delivery's id."), "announcement": text("The Story's one Announcement."), "version": whole(), "state": text("drafted."), "link": text("The Story's link, in the last post."),
                "replaced": {"type": ["string", "null"], "description": "The single post this thread replaced, which can no longer send; null when there was none."},
                "releaseAt": {"type": ["string", "null"]}, "words": text("What was done, in a sentence.")}, ("id", "announcement", "version", "state", "link")),
        ("not_found", "constraint_conflict", "human_required", "service_unavailable"),
        (Example({"story": "slow-water"},
                 {"id": "announcement-1#x#handle#g1", "announcement": "announcement-1", "version": 1, "state": "drafted",
                  "link": "https://machines.example/slow-water?utm_source=x&utm_medium=social&utm_campaign=announcement", "replaced": None, "releaseAt": "2026-12-09T14:00:00Z",
                  "words": "The X thread for slow-water is a draft. Delivery id: announcement-1#x#handle#g1. It goes out when the Story publishes."}),),
        group="announcements", positional=("story",), agent_rung="draft",
        notes="A signed-in person, or an agent acting for them (give agent, its name: recorded as the person via cli (NAME)); with nobody signed in it is human_required. The agent writes the posts the person asks for; it does not decide whether they go out, which the publication's review does. The thread is the Story's X Delivery (drafted, made by the person) on the Story's one Announcement: "
              "when the Story publishes, the announce agent finds it, drafts nothing for X, and releases it at its send time (set with schedule) under the publication's review, whatever the Story's rating. "
              "An automatic single post that has not gone is replaced by it (superseded, so it can no longer send); a Story already announced on X is refused in words, with the post's address, because a thread would be a second announcement; "
              "so is a Story whose X announcement was withdrawn, and a Story that already has a thread draft (edit it with threads show and threads save-revision). Edit the draft, check it with deliveries preview and set its time with schedule.",
    ),
    Operation(
        "announcements_schedule", ("schedule",), "Move a Delivery's release to a time, and say which other posts of the account are closer than its post spacing.", "write",
        obj({"delivery": text("The Delivery's id."), "at": text("When it goes out: an ISO time with its offset (2026-12-14T09:00-05:00, or Z), or 2026-12-14 09:00 with zone."),
             "zone": text("The time zone a time with no offset is read in, such as America/New_York."),
             "agent": text("For an agent only: its name, recorded with the signed-in person it acts for ({person} via cli (NAME)).")}, ("delivery", "at")),
        record({"id": text(), "releaseAt": text(), "lockAt": text(), "previousReleaseAt": {"type": ["string", "null"]}, "lockedVersion": {"type": ["integer", "null"]},
                "spacing": {"type": "object", "description": "minutes: the account's post spacing (null for none); conflicts: each post of the account nearer than that, in words."},
                "words": text("What was done, in a sentence, with the spacing conflicts.")}, ("id", "releaseAt", "lockAt", "spacing", "words")),
        ("not_found", "constraint_conflict", "human_required"),
        (Example({"delivery": "announcement-1#x#handle#g1", "at": "2026-12-14T09:00:00-05:00"},
                 {"id": "announcement-1#x#handle#g1", "releaseAt": "2026-12-14T14:00:00Z", "lockAt": "2026-12-14T13:55:00Z", "previousReleaseAt": "2026-12-12T14:00:00Z", "lockedVersion": None,
                  "spacing": {"minutes": 60, "conflicts": []}, "words": "announcement-1#x#handle#g1 will go out at 2026-12-14T14:00:00Z (it was 2026-12-12T14:00:00Z). It is at least 60 minutes from every other post of the account."}),),
        group="announcements", positional=("delivery",), agent_rung="draft",
        notes="A signed-in person, or an agent acting for them (give agent, its name: recorded as the person via cli (NAME)); with nobody signed in it is human_required. Whether the Delivery then goes out is still the publication's review: soft at its lock time unless a person stops it, hard when a person releases it. Refused for a time that has passed, a time with no offset and no zone, and a Delivery that has gone, is going out or was stopped. Post spacing is reported, not refused: "
              "a post within the account's spacing of this one is named in words, and the spacing holds the later one back when it goes. The lock time keeps its distance from the release; a locked Delivery stays locked. "
              "A newsletter issue that was blocked for being more than three hours late is ready again at its new time, under the same review; a Delivery blocked for another reason stays blocked. "
              "A time without an offset is read in the zone you name (there is no publication zone to default to here).",
    ),
    Operation(
        "announcements_example", ("examples", "create"), "Say how far what a person changed in an announcement should reach, so later drafts can follow it.", "write",
        obj({"delivery": text("The Delivery's id: one that went out, or one with a preferred version."),
             "scope": choice("this_one", "channel", "kind", "publication", description="How far the change reaches: just this one, this channel, this kind of announcement on this channel, or the whole publication. Leave it out to keep the edit as a candidate."),
             "reason": text("One line on why, kept with the words in S3 and never in the catalog. It goes with a scope.")}, ("delivery",)),
        record({"id": text(), "recorded": {"type": "boolean"}, "exampleState": {"type": ["string", "null"]}, "exampleScope": {"type": ["string", "null"]}, "machineVersion": {"type": ["integer", "null"]},
                "finalVersion": {"type": ["integer", "null"]}, "reason": {"type": ["string", "null"]}}, ("id", "recorded")),
        ("not_found", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle#g1", "scope": "channel", "reason": "Lead with the place, not the title."},
                 {"id": "announcement-1#x#handle#g1", "recorded": True, "exampleState": "active", "exampleScope": "channel", "machineVersion": 1, "finalVersion": 2, "reason": None}),),
        group="announcements", positional=("delivery",), agent_rung=PERSON_ONLY,
        notes="With no scope the edit is a candidate and changes nothing about any later draft; a scope of this_one also changes nothing. "
              "Nothing is recorded for a Delivery whose final version has no words a person changed.",
    ),
    Operation(
        "announcements_preferred", ("set-preferred-version",), "Save how a Delivery that went out should have read, as a preferred version that is never sent. It teaches; it changes no public text.", "write",
        obj({"delivery": text("The Delivery's id: one that went out, or has an attempt open."), "replaces": whole("The version of the Delivery you read."), "text": text("How it should have read."),
             "scope": choice("this_one", "channel", "kind", "publication", description="Also record how far it reaches, in the same step. Leave it out to keep it as a candidate."),
             "reason": text("One line on why. It goes with a scope.")}, ("delivery", "replaces", "text")),
        _DRAFT_RESULT, ("not_found", "stale_version", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle#g1", "replaces": 1, "text": "Slow water has landed.", "scope": "channel"},
                 {"id": "announcement-1#x#handle#g1", "status": "preferred", "version": 2, "replaces": 1, "approvedVersion": None, "lockedVersion": 1, "preferredVersion": 2}),),
        group="announcements", positional=("delivery",), agent_rung=PERSON_ONLY,
        notes="It sends nothing and changes no public text: an email cannot be recalled and a new post costs money and attention. Whether to also correct the public post is a separate choice "
              "(announcements correct, a superseding Delivery where the channel can delete); teaching and correcting are decided one at a time.",
    ),
    Operation(
        "announcements_correct", ("correct",), "Correct a Delivery that went with a new public text: the next generation, which supersedes the one that went.", "write",
        obj({"delivery": text("The id of the Delivery that went and is to be corrected."), "text": text("The corrected public text. It is checked like the text of a new Delivery.")}, ("delivery", "text")),
        record({"id": text("The new Delivery's id."), "generation": {"type": "integer", "description": "The new Delivery's generation."}, "supersedes": text("The id of the Delivery it replaces."),
                "state": text("The new Delivery's state."), "approval": text("The review the new Delivery goes under: the one the old Delivery had."),
                "checks": many(obj({"name": text(), "passed": {"type": "boolean"}}, ("name", "passed")), "The checks the new text passed.")}, ("id", "generation", "supersedes", "state", "approval", "checks")),
        ("not_found", "constraint_conflict", "checks_failed"),
        (Example({"delivery": "announcement-1#x#handle#g1", "text": "A look at how slow water shapes stone, corrected."},
                 {"id": "announcement-1#x#handle#g2", "generation": 2, "supersedes": "announcement-1#x#handle#g1", "state": "ready", "approval": "none",
                  "checks": [{"name": "length", "passed": True}, {"name": "markup", "passed": True}, {"name": "facts", "passed": True}]}),),
        group="announcements", positional=("delivery",), agent_rung="prepare",
        notes="An agent follows that Delivery's review value: the correction is made at prepare, and it goes only as its own approval says. Only a Delivery that went is corrected, and only once an "
              "attempt has an answer: a Delivery that never went is edited, an open attempt is settled first, another person's different correction is a conflict, and a Delivery that "
              "already has a correction is refused, each as constraint_conflict with the reason in plain words. The text goes through the checks of a new Delivery before anything is "
              "written; a check that fails is checks_failed and nothing is written. The old post on X is deleted as part of the correction when the site's own X channel makes it, and otherwise when the corrected Delivery is sent; the deletion cost is written on the old Delivery.",
    ),
    Operation(
        "announcements_record_manual", ("posts", "create"), "Record the address of a post a person made by hand for a manual Delivery: the Delivery becomes sent and its attempt names that person.", "write",
        obj({"delivery": text("The Delivery's id."), "url": text("The address of the post, an http or https URL.")}, ("delivery", "url")),
        record({"id": text(), "state": text(), "resultUrl": text(), "attempt": {"type": "object", "description": "The attempt that was written: number, at, outcome, by and url."}}, ("id", "state", "resultUrl", "attempt")),
        ("not_found", "constraint_conflict"),
        (Example({"delivery": "announcement-1#x#handle#g1", "url": "https://example.org/status/1"},
                 {"id": "announcement-1#x#handle#g1", "state": "sent", "resultUrl": "https://example.org/status/1",
                  "attempt": {"number": 1, "at": "2026-11-17T09:05:00Z", "outcome": "sent", "by": "Ada Admin", "url": "https://example.org/status/1"}}),),
        group="announcements", positional=("delivery",), agent_rung=PERSON_ONLY,
        notes="The attempt names the signed-in person who posted it. Only a manual Delivery that is ready (its words drafted and checked) is recorded, "
              "once. No channel ever sends a manual Delivery.",
    ),
    Operation(
        "announcements_withdraw", ("withdraw",), "Withdraw a Delivery: stop one that has not gone, or take back one that went where the channel can (a post on X is deleted).", "write",
        obj({"delivery": text("The Delivery's id.")}, ("delivery",)),
        record({"id": text(), "state": text("The Delivery's state afterwards: withdrawn, or withdrawal_requested while the site's runner deletes a post that went on X."), "withdrawnBy": text("Who withdrew it."), "cost": {"type": ["string", "null"], "description": "What Caducus has charged for the post in all, deletion included, when a post was deleted."},
                "announcementState": text("The Announcement's state afterwards: withdrawn once every Delivery is, cancelled when none had gone."),
                "note": text("Said when the post that went on X is being deleted by the site's runner: what happens next, or why the last request failed.")}, ("id", "state", "withdrawnBy", "announcementState")),
        ("not_found", "constraint_conflict", "human_required", "service_unavailable"),
        (Example({"delivery": "announcement-1#x#handle#g1"},
                 {"id": "announcement-1#x#handle#g1", "state": "withdrawn", "withdrawnBy": "Ada Admin", "cost": "0.210", "announcementState": "withdrawn"}),),
        group="announcements", positional=("delivery",), agent_rung="prepare",
        notes="A person or an agent in a signed-in session may withdraw. A Delivery that has not "
              "gone is stopped and nothing public changes. A post on X is deleted (never blocked by a pause or the budget), and the Delivery records who withdrew it and what the post cost. A "
              "channel that cannot take its message back (a sent email, a post made by hand) is refused as constraint_conflict and the Delivery stays sent: send a correction. A post "
              "that went on X is deleted by the site's runner, which holds the X channel, so this command (on the command line and over the connector alike) records the request, hands it over and answers "
              "withdrawal_requested; ask again to read how it ended: withdrawn with who withdrew it and the cost, or, if X refused, a note with the reason (also written on the Delivery and flagged for a person), "
              "after which asking again sends the request again. A lane without the runner's wiring says service_unavailable. A Delivery a correction replaced is not "
              "withdrawn: its post is deleted with the correction.",
    ),
)

OPERATIONS = OPERATIONS + REVIEW_OPERATIONS

# --- the Announcements list, the Story drawer's lines and "why not announced" (PPY-e4ae3a) ---------------------------------------------------------------
_MARKED = record({"words": text("The words a person reads."), "mark": text("The name of a Lucide icon drawn beside the words; the words always carry the meaning.")}, ("words", "mark"))
_ATTENTION = record({"kind": choice("overdue", "outcome_unknown", "check_failed"), "words": text(), "mark": text(), "since": text("When it began, as a UTC time.")}, ("kind", "words", "mark"))
DELIVERY_LINE = record({
    "id": text("The Delivery's id."), "announcementId": text(), "channel": text(), "accountId": text(), "generation": whole(), "state": text("The Delivery's state."),
    "words": text("The state in words, such as Sent or Blocked: check failed."), "mark": text("The Lucide icon of the state."),
    "text": {"type": ["string", "null"], "description": "The Delivery's own words, when the list was asked for them; null for one that has none yet."},
    "approval": {"type": ["object", "null"], "description": "The review in words and a mark: words, mark and approval (none, soft or hard). Null for a Delivery that will not go."},
    "releaseAt": {"type": ["string", "null"]}, "lockAt": {"type": ["string", "null"]}, "dueAt": {"type": ["string", "null"], "description": "The earliest time it is still waiting for."},
    "waitingFor": {"type": ["string", "null"]}, "nextAttemptAt": {"type": ["string", "null"]}, "blockedReason": {"type": ["string", "null"]},
    "attempts": whole("How many attempts were opened.", minimum=0), "lastAttempt": {"type": ["object", "null"], "description": "The last attempt: number, at, outcome, code, words and mark."},
    "attemptLog": many({"type": "object"}, "Every attempt, oldest first: number, at, outcome, words, mark, message (the provider's own message when it refused), postId and url."),
    "cost": {"type": ["object", "null"], "description": "What the Delivery cost X: amount (decimal dollars) and words. Null while nothing was charged."},
    "checksPassed": many({"type": "object"}, "The checks the words passed, in the order they ran: name and words."),
    "resultUrl": {"type": ["string", "null"]},
    "editing": {"type": "object", "description": "The edit window in words and a mark: state (open, locked or closed), words, mark and until (the lock time, else the release time, while open)."},
    "lastEditor": {"type": ["object", "null"], "description": "Who saved the newest version: by, owner (human or machine), version, at and words. Null for a draft with no words yet."},
    "humanTouched": {"type": "object", "description": "Whether any person has changed the words, in words and a mark: touched, words and mark."},
    "attention": many(_ATTENTION, "What needs a person's eye: Overdue (due, with no attempt), Outcome unknown (an attempt with no answer yet, until Caducus settles it), "
                                  "or a failed check."),
}, ("id", "announcementId", "channel", "accountId", "state", "words", "mark", "attempts", "attention"))
ANNOUNCEMENT_ENTRY = record({
    "id": text(), "kind": text(), "state": text("The stored lifecycle: planned, released, cancelled or withdrawn."), "status": text("What it honestly is: blocked when every live Delivery is blocked, otherwise its state."),
    "statusWords": text("The status in words, with the reason when blocked."), "releaseAt": text(), "trigger": {"type": ["string", "null"]}, "createdBy": {"type": ["string", "null"]},
    "versionLookedAt": {"type": ["integer", "null"], "description": "The version of the Story the Announcement looked at."},
    "reviewFlag": {"type": ["object", "null"], "description": "The one open review flag for a blocked draft, once for each Announcement: id, words, mark, reason and ask."},
    "deliveries": many(DELIVERY_LINE, "One line for each live Delivery, in channel order."),
    "stories": many({"type": "object"}, "In the list: the Stories it is about, each with lineageId and title."),
}, ("id", "kind", "state", "releaseAt", "deliveries"))
_EX_LINE = {"id": "announcement-1#x#handle-1#g1", "announcementId": "announcement-1", "channel": "x", "accountId": "handle-1", "generation": 1, "state": "ready", "words": "Ready",
            "mark": "calendar-check", "approval": {"words": "Goes at its lock time unless a person stops it (publication policy)", "mark": "hourglass", "approval": "soft"},
            "releaseAt": "2026-11-17T09:00:00Z", "lockAt": "2026-11-17T09:00:00Z", "dueAt": "2026-11-17T09:00:00Z", "waitingFor": None, "nextAttemptAt": None, "blockedReason": None,
            "attempts": 0, "lastAttempt": None, "resultUrl": None, "attention": [{"kind": "overdue", "words": "Overdue", "mark": "clock-alert", "since": "2026-11-17T09:00:00Z"}]}
_EX_ENTRY = {"id": "announcement-1", "kind": "story_published", "state": "planned", "releaseAt": "2026-11-17T09:00:00Z", "trigger": "story published", "createdBy": "announce",
             "versionLookedAt": 3, "reviewFlag": None, "deliveries": [_EX_LINE]}

LIST_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "announcements_where", ("stories", "list"), "Where a Story was announced: each Announcement that announces it, with one line for each live Delivery.", "read",
        obj({"story": STORY_LINEAGE}, ("story",)), record({"story": text(), "announcements": many(ANNOUNCEMENT_ENTRY)}, ("story", "announcements")), (),
        (Example({"story": "slow-water"}, {"story": "slow-water", "announcements": [_EX_ENTRY]}),), positional=("story",), group="announcements",
        notes="Read through the announces relation from the Story's side, then each Announcement's Deliveries from its index; nothing lists a table. A Story that was never announced answers with no "
              "Announcements. Each line says its state, its review and what needs a person (Overdue, Outcome unknown) in words, with a mark. A blocked draft shows its one review flag once for each Announcement.",
    ),
    Operation(
        "announcements_recent", ("history", "list"), "The Announcements list: Announcements newest first, one line for each live Delivery, and every Delivery that is overdue.", "read",
        obj({"limit": whole("The size of a page; 25 when left out. A page never splits Announcements released at the same moment."),
             "before": text("The next value of the last page: shows the Announcements released before that time."),
             "text": flag("Add each Delivery's words: the words that went for one that was sent or is locked to go, the newest draft for any other. Each one is a file read, so ask for a short page.")}),
        record({"announcements": many(ANNOUNCEMENT_ENTRY), "overdue": many(DELIVERY_LINE, "Every Delivery that is due and has no attempt, read from the sparse due index."),
                "next": {"type": ["string", "null"], "description": "Pass as before for the next page; null on the last page."}}, ("announcements", "overdue", "next")), (),
        (Example({}, {"announcements": [_EX_ENTRY], "overdue": [_EX_LINE], "next": None}),), group="announcements",
        notes="Newest release first from the planned-by-release-time index, one partition for each state; overdue from the due index. Each line says what it waits for, in words and a mark: "
              "Overdue for a due Delivery with no attempt, Outcome unknown for an attempt left open until Caducus settles it. Each line also has the account, the time and outcome of every attempt with the channel's own words, the checks its "
              "words passed, the cost and the post's address; with text, the words themselves. Nothing is subscribed to.",
    ),
    Operation(
        "announcements_explain", ("explain",), "Why a Story was or was not announced, for each channel, naming the rule; or what a Delivery's draft read. Reads the rules; writes nothing.", "read",
        obj({"story": STORY_LINEAGE, "delivery": text("Ask instead about a Delivery: the guideline layers (scope, item, version, hash) and the examples its draft read.")}),
        record({"story": text(), "title": text(), "stars": whole(minimum=0),
                "channels": many(record({"channel": text(), "announced": flag(), "rule": text("The answer's code: announced, off, not_published, no_rules, type_not_announced, section_not_announced, below_bar, before_rule, time_unknown, "
                                                                                                 "below_floor, machine_five, story_not_reviewed, no_delivery or would_announce."),
                                         "words": text(), "delivery": text(),
                                         "matchedRule": whole("The number of the announcement rule that matched the Story (from 1), when one did."),
                                         "ruleWords": text("The matching rule in words, such as Matched the rule for posts: 4 stars or more.")}, ("channel", "announced", "rule", "words"))),
                "runsThatNeedAPerson": many(record({"runId": text(), "responsibility": text(), "outcome": text(), "reason": {"type": ["string", "null"]}, "at": {"type": ["string", "null"]},
                                                    "error": {"type": ["string", "null"]}, "command": text()}, ("runId", "responsibility", "outcome", "command")),
                                            "The Story's announce or newsletter runs that failed and still need a person, newest first. A Story that qualifies and has none announced may have one of these."),
                "delivery": text("The Delivery asked about."), "recorded": flag(), "words": text(), "storyVersion": {"type": ["integer", "null"]}, "model": {"type": ["string", "null"]},
                "guidelineLayers": many({"type": "object"}, "Each guideline layer the draft read: scope, itemId, versionNumber, contentHash."),
                "examples": many(record({"delivery": text(), "state": text(), "scope": {"type": ["string", "null"]}}, ("delivery", "state")), "The examples the draft read, and whether each is still on.")}, ()),
        ("not_found", "invalid_input"),
        (Example({"story": "slow-water"}, {"story": "slow-water", "title": "Slow water", "stars": 2,
                                           "channels": [{"channel": "x", "announced": False, "rule": "below_bar", "words": "Its rating is below the bar of the rule for articles: 2 stars, and the bar is 5."}]}),
         Example({"delivery": "announcement-1#x#handle#g1"}, {"delivery": "announcement-1#x#handle#g1", "recorded": True, "storyVersion": 3, "model": "gpt-6-luna",
                                                                "guidelineLayers": [{"scope": "publication", "itemId": "item-1", "versionNumber": 4, "contentHash": "ab12"}],
                                                                "examples": [{"delivery": "announcement-0#x#handle#g1", "state": "active", "scope": "channel"}],
                                                                "words": "announcement-1#x#handle#g1 was drafted from version 3 of the Story under 1 guideline layer and 1 example."})),
        group="announcements",
        notes="The one question that is not a row: nothing is written for a Story that was not announced. The answer follows the order the announce path runs its rules.",
    ),
)

OPERATIONS = OPERATIONS + LIST_OPERATIONS

_LIST_ID = text("The list's id: lowercase letters, digits and hyphens, starting with a letter (at most 40 characters).")
_LIST_ENTRY = {"type": "object", "description": "One list's settings, as a whole: name, cadence (each, daily or weekly), sendAt and timeZone for a periodic list, rule (sections, types, tags, minStars of 3 or more), "
               "workingDocument, template, agent, optionally rung, issueType (a story list), and emptyPeriod. The entry replaces the list."}
_LISTS_RESULT = record({"version": whole(minimum=0, description="The list settings' version; 0 is a site that has never saved one."), "lists": {"type": "object", "description": "The lists by id, each as stored."},
                        "changed": flag("Whether this call saved a new version."),
                        "retired": {"type": "object", "description": "Present only while the stored document still carries a field that was removed (requireReviewedSource): the field, with the lists that carry it. "
                                                                    "`lists` is shown as the next save stores it, without the field; any `lists update` rewrites the whole document that way."}}, ("version", "lists"))

LIST_SETTINGS_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "announcements_lists_show", ("lists", "show"), "Show the site's newsletter and subscription lists: each list's cadence, time, time zone, rule, working document and rung.", "read",
        obj({"list": _LIST_ID}), _LISTS_RESULT, ("not_found", "constraint_conflict"),
        (Example({}, {"version": 2, "lists": {"weekly": {"name": "Weekly", "cadence": "weekly", "sendAt": {"day": "monday", "time": "04:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": ["article"], "tags": [], "minStars": 3},
                                                       "workingDocument": "delivery", "template": "roundup", "agent": "assembler", "emptyPeriod": "nothing"}}}),),
        group="announcements", positional=("list",),
        notes="The `lists` document of the site: one version for every change, each with who, when and why. A site that has never saved one is version 0 with no lists.",
    ),
    Operation(
        "announcements_lists_check", ("lists", "check"), "Check a list's settings without saving them: every check a save makes, and what would change.", "read",
        obj({"list": _LIST_ID, "entry": _LIST_ENTRY}, ("list", "entry")),
        record({"version": whole(minimum=0), "list": text(), "action": choice("add", "change", "remove"), "changed": {"type": "object", "description": "Each field that would change, with its value now and after."},
                "unchanged": flag(), "entry": {"type": ["object", "null"]},
                "retired": {"type": "object", "description": "Present only while the stored document still carries a removed field: the field, with the lists that carry it."}}, ("version", "list", "action", "changed", "unchanged")), ("constraint_conflict",),
        (Example({"list": "daily", "entry": {"name": "Daily summary", "cadence": "daily", "sendAt": {"time": "07:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": ["article"], "tags": [], "minStars": 3},
                                            "workingDocument": "delivery", "template": "roundup", "agent": "assembler", "rung": "prepare"}},
                 {"version": 2, "list": "daily", "action": "add", "changed": {"name": {"from": None, "to": "Daily summary"}}, "unchanged": False, "entry": {"name": "Daily summary"}}),),
        group="announcements", positional=("list",), document_flags=(("entry", "--entry-file"),),
        notes="What `lists update --dry-run` runs. A rule under three stars is refused (constraint_conflict); an every-item list that names a time, or a story working document on a daily list is refused in words.",
    ),
    Operation(
        "announcements_lists_switch_check", ("lists", "switch-check"), "Show what switching a weekly list to an issue Story would produce for the current period, and what stops it. Reads and writes nothing.", "read",
        obj({"list": _LIST_ID, "issueType": text("The Story type of the issue Story, a lowercase name the site's Story types hold, for example roundup_issue.")}, ("list",)),
        record({"list": text(), "version": whole(minimum=0), "issueType": {"type": ["string", "null"]}, "ok": flag("True when nothing stops the switch."),
                "blockers": many(record({"code": text(), "words": text()}, ("code", "words")), "What stops the switch, each in words."), "notes": many(text(), "What the switch carries or changes."),
                "period": {"type": ["object", "null"], "description": "The current period: its once-only key, when it goes and the issue Story's id."},
                "issue": {"type": ["object", "null"], "description": "Whether the period already has an Announcement and an issue Story."},
                "delivery": {"type": ["object", "null"], "description": "The period's Delivery now: state, version, approval, blocks, entries and the blocks people wrote or pinned."},
                "adopts": {"type": ["object", "null"], "description": "What the Story would start with from the Delivery: its blocks, entries, people's blocks, pins and removals."},
                "inserter": {"type": ["object", "null"], "description": "The Stories the inserter would offer the issue, and those the list's rule refuses with why."}}, ("list", "ok", "blockers", "notes")),
        ("constraint_conflict", "not_found"),
        (Example({"list": "weekly", "issueType": "roundup_issue"},
                 {"list": "weekly", "version": 3, "issueType": "roundup_issue", "ok": True, "blockers": [], "notes": [], "period": {"key": "roundup:weekly:2026-W50", "sendsAt": "2026-12-14T09:00:00Z", "lineage": "content-item-roundup-weekly-2026-w50"},
                  "issue": {"announcement": None, "story": False}, "delivery": None, "adopts": None, "inserter": {"wouldOffer": ["tide-tables"], "refused": {}, "words": "1 Stories would be offered to the issue; 0 the list's rule refuses."}}),),
        group="announcements", positional=("list",),
        notes="Run it before `lists update` sets workingDocument to story. A period whose issue already went blocks the switch; a Delivery with words is adopted by the Story, which keeps each block's owner and pin and each removal by a person.",
    ),
    Operation(
        "announcements_lists_assemble", ("lists", "assemble"),
        "Make or refill the coming issue of one list now, instead of waiting for a Story to go live: the assembler's own run for that list, at the rung draft. It writes the issue's Announcement and a draft email Delivery and says what it made. A draft that is over its size limit is rebuilt to fit: the machine's own unpinned Stories leave it, worst ranked first, and are listed as left out for size; a Story a person wrote or pinned stays, and an issue a person approved is not touched. --dry-run says what it would do and writes nothing. Nothing is approved or sent.",
        "write",
        obj({"list": _LIST_ID, "dryRun": flag("Check only: say what the issue would keep, take out for size and leave out, and write nothing.")}, ("list",)),
        record({"list": text(), "issue": text("The coming issue's once-only key, for example roundup:weekly:2026-W51."),
                "wouldTrim": many(text(), "A dry run: the Stories a refill would take out of the issue because it is over its size limit."), "wouldKeep": many(text(), "A dry run: the Stories the issue would hold afterwards."), "delivery": text("The draft email Delivery's id; to approve it, `announcements release` it."),
                "entries": many({"type": "object"}, "The issue's entries now, in order: story, title, url, owner (machine or person) and pinned."),
                "added": many(text(), "The Stories this run added."), "removed": many(text(), "The Stories this run took out."),
                "leftOut": {"type": "object", "description": "Each Story the run left out, with the reason."}, "version": whole("The Delivery version this run saved; left out when nothing changed."),
                "code": text("filled, nothing_new, no_items_reached_bar, rung_below_draft, dropped or approved: why the run wrote what it did."), "note": text("The run's own words when it wrote nothing."),
                "wouldAdd": many(text(), "At a list rung below draft: the Stories that would have been added."), "sent": flag("Always false: this never sends.")}, ("list", "sent")),
        ("invalid_input", "constraint_conflict"),
        (Example({"list": "weekly"}, {"list": "weekly", "issue": "roundup:weekly:2026-W51", "delivery": "announcement-roundup-weekly-2026-w51#email#site#g1", "added": ["tide-tables"],
                                     "entries": [{"story": "tide-tables", "title": "Tide tables", "url": "https://machines.example/articles/tide-tables/", "owner": "machine", "pinned": False}], "leftOut": {}, "version": 1, "code": "filled", "sent": False}),),
        group="announcements", positional=("list",), agent_rung="draft",
        notes="The same fill as a wake of the assembler (best rated first, never over a person's slot or a removed Story), asked for by hand and always at the rung draft: the site's agent policy does not decide it, and a list's own "
              "rung can still narrow it (below draft the run only says what it would add). A list that never sent an issue reads one cadence period (7 days weekly, 1 day daily). Release the draft with `announcements release`; "
              "look at it with `deliveries preview`.",
    ),
    Operation(
        "announcements_lists_update", ("lists", "update"), "Add a list or replace one whole. A new list with a cadence and a time needs this and nothing else: no code and no deploy beyond the schedule reconcile.", "write",
        obj({"list": _LIST_ID, "entry": _LIST_ENTRY, "reason": REASON}, ("list", "entry", "reason")), _LISTS_RESULT, ("constraint_conflict", "stale_version"),
        (Example({"list": "daily", "entry": {"name": "Daily summary", "cadence": "daily", "sendAt": {"time": "07:00"}, "timeZone": "America/New_York", "rule": {"sections": [], "types": ["article"], "tags": [], "minStars": 3},
                                            "workingDocument": "delivery", "template": "roundup", "agent": "assembler", "rung": "prepare"}, "reason": "The Machines on Machines daily summary."},
                 {"version": 3, "lists": {"daily": {"name": "Daily summary"}}, "changed": True}),),
        group="announcements", positional=("list",), document_flags=(("entry", "--entry-file"),), agent_rung="prepare",
        notes="An editor or an admin, a person or an agent acting for one. Every change is a new version of the lists with who, when and why, checked against the version it started from "
              "(stale_version when someone saved first). A stored document that still carries the removed `requireReviewedSource` is rewritten without it by the first save. Changing a list's time changes the schedule at the next reconcile and the next send, never what was already decided. `--dry-run` is `lists check`. "
              "A new list starts empty: nobody is enrolled by it (consent is per reader, `papyrus readers`).",
    ),
    Operation(
        "announcements_lists_delete", ("lists", "delete"), "Remove a list from the site's settings. Its schedule entry goes at the next reconcile; what it already decided stays.", "write",
        obj({"list": _LIST_ID, "reason": REASON}, ("list", "reason")), _LISTS_RESULT, ("stale_version",),
        (Example({"list": "daily", "reason": "Not wanted."}, {"version": 4, "lists": {}, "changed": True}),),
        group="announcements", positional=("list",), agent_rung="prepare",
        notes="An editor or an admin, a person or an agent acting for one. Readers' memberships live in the notifications records and are not changed here.",
    ),
)

OPERATIONS = OPERATIONS + LIST_SETTINGS_OPERATIONS

_RULE_ID = text("The learned rule's id, as `learned show` lists it.")
_LEARNED_RULE = {"type": "object", "description": "One learned rule: id, channel, kind, guidance, severity, reason, evidence and against (Delivery ids), state (proposed, accepted, rejected or retired) and its history of who, when and why."}
_LEARNED_RULES_RESULT = record({"version": whole(minimum=0, description="The learned rules' version; 0 is a site that has never saved one."), "rules": many(_LEARNED_RULE, "The rules asked for."),
                                "accepted": whole("How many accepted rules the drafter reads now.", minimum=0)}, ("version", "rules", "accepted"))
_LEARNED_RULE_EXAMPLE = {"id": "rule-0123456789abcdef0123", "channel": "x", "kind": "story_published", "guidance": "Open with what changed, not with the company's name.", "severity": "guidance",
                         "reason": "Two people made the same change.", "evidence": ["announcement-a#x#site#g1", "announcement-b#x#site#g1"], "against": [], "state": "proposed",
                         "history": [{"state": "proposed", "by": "announce-learner", "at": "2026-12-24T07:00:00Z", "note": "Two people made the same change."}]}

LEARNED_RULE_OPERATIONS_TABLE: tuple[Operation, ...] = (
    Operation(
        "announcements_learned_list", ("learned", "list"), "List everything the drafter has learned for a channel: the active examples and the learned rules, each with who, when and how it is doing (drafts sent unedited and changed by a person).", "read",
        obj({"channel": choice("x"), "kind": text("The kind of announcement, default story_published.")}),
        record({"examples": many({"type": "object", "description": "An active example: delivery, scope, by, at, reason and health."}, "The active examples, newest first."),
                "rules": many({"type": "object", "description": "An accepted or retired learned rule: id, state, channel, guidance, severity, accepted, retired and health."}, "The learned rules in force or retired.")}, ("examples", "rules")),
        ("constraint_conflict", "invalid_input"),
        (Example({"channel": "x"}, {"examples": [{"delivery": "announcement-1#x#handle#g1", "scope": "channel", "by": "ellie", "at": "2026-12-20T10:00:00Z", "reason": "Open with the verb.",
                                                  "health": {"drafts": 4, "sentUnedited": 3, "changedByAPerson": 1, "notSent": 0}}], "rules": []}),),
        group="announcements",
        notes="Health is read from the stored Deliveries each time, newest first through the account index, back to the oldest item listed. A draft is under an example when it recorded reading it, and under a rule "
              "when it recorded a writing guideline version that held the rule's file. A rule not yet accepted is not listed here (`learned show` lists every rule).",
    ),
    Operation(
        "announcements_example_stop", ("examples", "stop"), "Turn an example off: the next draft does not read it. It is recorded in the Delivery's history with who and why.", "write",
        obj({"delivery": text("The Delivery that is the example."), "reason": REASON}, ("delivery", "reason")),
        record({"id": text(), "exampleState": {"type": ["string", "null"]}, "exampleScope": {"type": ["string", "null"]}}, ("id", "exampleState")), ("not_found", "constraint_conflict", "human_required"),
        (Example({"delivery": "announcement-1#x#handle#g1", "reason": "It no longer matches how we write."}, {"id": "announcement-1#x#handle#g1", "exampleState": "off", "exampleScope": "channel"}),),
        group="announcements", positional=("delivery",), agent_rung=PERSON_ONLY,
        notes="A person's decision, or an agent in an admin's session. Only an active example is turned off. To retire a learned rule use `learned retire`, which saves a guideline version without it.",
    ),
    Operation(
        "announcements_learned_rules_show", ("learned", "show"), "Show the site's learned rules: what the announce drafter learned from people's edits, with the Deliveries that show each and where it stands.", "read",
        obj({"state": choice("proposed", "accepted", "rejected", "retired"), "rule": _RULE_ID}), _LEARNED_RULES_RESULT, ("not_found",),
        (Example({"state": "proposed"}, {"version": 3, "rules": [_LEARNED_RULE_EXAMPLE], "accepted": 0}),),
        group="announcements",
        notes="Only an accepted rule reaches the drafter. A proposed one waits for an admin; a rejected one is remembered, so the same words are not proposed again unless new Deliveries show them.",
    ),
    Operation(
        "announcements_learned_rules_propose", ("learned", "propose"), "Propose a rule the drafter should follow, with the Deliveries that show it and any that argue against it. It has no effect until an admin accepts it.", "write",
        obj({"channel": text("The channel the rule is for, for example x, or * for every channel."), "kind": text("The kind of announcement, for example story_published, or * for every kind."),
             "guidance": text("What the drafter should do, in plain words (at most 600 characters)."), "severity": choice("guidance", "warn"),
             "reason": REASON, "evidence": text("The Deliveries whose edits show this rule, their ids separated by commas."), "against": text("Deliveries that argue against it, their ids separated by commas.")},
            ("channel", "kind", "guidance", "reason", "evidence")),
        _LEARNED_RULES_RESULT, ("constraint_conflict", "invalid_input", "stale_version"),
        (Example({"channel": "x", "kind": "story_published", "guidance": "Open with what changed, not with the company's name.", "reason": "Two people made the same change.",
                  "evidence": "announcement-a#x#site#g1,announcement-b#x#site#g1"}, {"version": 3, "rules": [_LEARNED_RULE_EXAMPLE], "accepted": 0}),),
        group="announcements", agent_rung="prepare",
        notes="On the signed-in lane the proposal is a request to the site's function, which takes an admin's sign-in. A rule starts as guidance or warn and is never a check that refuses a post: the floors and the checks every draft passes are not changed by it. The same words for the same channel and kind are one rule. "
              "A rule an admin rejected is refused (constraint_conflict) unless a Delivery not seen before shows it.",
    ),
    Operation(
        "announcements_learned_rules_learn", ("learned", "learn"), "Run the learner now: read what people changed in earlier posts, and propose the rules those edits teach, each tested against the posts people approved unchanged.", "write",
        obj({"channel": choice("x"), "kind": text("The kind of announcement, default story_published.")}),
        record({"proposed": many(text(), "The ids of the rules proposed."), "skipped": many({"type": "object"}, "Each candidate it did not propose, with why."),
                "narrowing": many(text(), "The ids of the proposals to narrow or retire an accepted rule that later edits undid (one for a rule; a later edit strengthens it)."),
                "notNarrowed": many({"type": "object"}, "Each accepted rule it looked at and left alone, with why."),
                "editsRead": whole("How many recorded edits it read.", minimum=0), "approvedPostsTested": whole("How many unchanged approved posts it tested the rules against.", minimum=0),
                "version": whole("The learned rules' version after the run.", minimum=0)}, ("proposed", "skipped", "narrowing", "notNarrowed", "editsRead", "approvedPostsTested", "version")),
        ("constraint_conflict", "invalid_input"),
        (Example({"channel": "x"}, {"proposed": ["rule-0123456789abcdef0123"], "skipped": [], "narrowing": [], "notNarrowed": [], "editsRead": 3, "approvedPostsTested": 12, "version": 4}),),
        group="announcements", agent_rung="prepare",
        notes="On the signed-in lane it proposes through the site's function, which takes an admin's sign-in. It also holds each accepted rule to the evidence that made it: when people changed drafts written under it in a way that undoes it, it proposes narrowing or retiring that rule, once, and a later edit strengthens the same proposal. It only proposes. One edit with no stated reason proposes nothing; a rule that more unchanged approved posts argue against than edits support is left out and said in `skipped`. "
              "Nothing it proposes has any effect until an admin accepts it.",
    ),
    Operation(
        "announcements_learned_rules_accept", ("learned", "accept"), "Accept a proposed rule: it is written into the writing guidelines as a new version, so from the next draft the drafter for its channel reads it.", "write",
        obj({"rule": _RULE_ID, "reason": REASON}, ("rule", "reason")), _LEARNED_RULES_RESULT, ("not_found", "constraint_conflict", "human_required"),
        (Example({"rule": "rule-0123456789abcdef0123", "reason": "Matches how we write."}, {"version": 4, "rules": [{**_LEARNED_RULE_EXAMPLE, "state": "accepted"}], "accepted": 1}),),
        group="announcements", positional=("rule",), agent_rung=PERSON_ONLY,
        notes="An admin only, a person or an agent in that admin's session; an unattended run is told human_required. Only a proposed rule is accepted. It saves a new version of the writing guidelines with the rule as a rule file "
              "(the publication needs writing guidelines first) and records that version in the rule's history; the drafter reads the guidelines and nothing else.",
    ),
    Operation(
        "announcements_learned_rules_reject", ("learned", "reject"), "Reject a proposed rule. It is remembered, so the same words are not proposed again unless new Deliveries show them.", "write",
        obj({"rule": _RULE_ID, "reason": REASON}, ("rule", "reason")), _LEARNED_RULES_RESULT, ("not_found", "constraint_conflict", "human_required"),
        (Example({"rule": "rule-0123456789abcdef0123", "reason": "Too narrow."}, {"version": 4, "rules": [{**_LEARNED_RULE_EXAMPLE, "state": "rejected"}], "accepted": 0}),),
        group="announcements", positional=("rule",), agent_rung=PERSON_ONLY,
        notes="An admin only, a person or an agent in that admin's session; an unattended run is told human_required.",
    ),
    Operation(
        "announcements_learned_rules_retire", ("learned", "retire"), "Retire an accepted rule at any time: the next draft does not read it.", "write",
        obj({"rule": _RULE_ID, "reason": REASON}, ("rule", "reason")), _LEARNED_RULES_RESULT, ("not_found", "constraint_conflict", "human_required"),
        (Example({"rule": "rule-0123456789abcdef0123", "reason": "No longer wanted."}, {"version": 5, "rules": [{**_LEARNED_RULE_EXAMPLE, "state": "retired"}], "accepted": 0}),),
        group="announcements", positional=("rule",), agent_rung=PERSON_ONLY,
        notes="An admin only, a person or an agent in that admin's session. It saves a new version of the writing guidelines without the rule's file. Drafts already made keep their text; what the rule changed is not undone.",
    ),
)

OPERATIONS = OPERATIONS + LEARNED_RULE_OPERATIONS_TABLE

RATING_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "ratings_set", ("set",), "Give a Story a star rating, 1 to 5. A person or an agent in a signed-in session rates; an unattended agent suggests with ratings_suggest.", "write",
        obj({"story": STORY_LINEAGE, "stars": whole("The rating, 1 to 5.")}, ("story", "stars")),
        record({"lineageId": text(), "previous": whole("The rating before this one: 0 when the Story had none.", minimum=0), "stars": whole(), "ratedBy": text()},
               ("lineageId", "stars")),
        ("not_found", "not_authorized"),
        (Example({"story": "story-1", "stars": 4}, {"lineageId": "story-1", "previous": 0, "stars": 4, "ratedBy": "an editor"}),), positional=("story",), group="ratings",
        notes="A person's rating is the editor's value and replaces any earlier one. An unattended run under the site's agent policy never writes a rating, and its call is refused with "
              "not_authorized at every rung (PPY-e61642); an agent in a signed-in session rates as that person may.",
        agent_rung="person",
     command_line="papyrus stories set-rating",),
    Operation(
        "ratings_suggest", ("suggest",), "Suggest stars for a Story nobody has rated: three or four, or five for a five-star candidate. It sits beside the rating and is never the rating.", "write",
        obj({"story": STORY_LINEAGE, "stars": whole("3 or 4, or 5 for a five-star candidate a person decides.")}, ("story", "stars")),
        record({"lineageId": text(), "stars": whole(), "candidate": flag(), "suggestedBy": text(), "run": {"type": ["string", "null"]}}, ("lineageId", "stars", "candidate")),
        ("not_found", "invalid_input", "constraint_conflict"),
        (Example({"story": "story-1", "stars": 4}, {"lineageId": "story-1", "stars": 4, "candidate": False, "suggestedBy": "agent:rate", "run": "run-1"}),),
        positional=("story",), group="ratings",
        notes="A Story somebody rated is refused with constraint_conflict: a person's rating always wins. The suggestion records who made it and the run whose "
              "record holds the reason. A signed-in editor (a person, or an agent in that person's session) confirms it with ratings_confirm, rates other stars, or leaves it.",
        agent_rung="propose",
     command_line="papyrus stories rating suggest",),
    Operation(
        "ratings_confirm", ("confirm",), "Make a Story's suggested stars your rating, or give other stars instead.", "write",
        obj({"story": STORY_LINEAGE, "stars": whole("Other stars, 1 to 5, instead of the suggested ones. Leave out to confirm the suggestion.")}, ("story",)),
        record({"lineageId": text(), "stars": whole(), "suggested": whole(), "changed": flag(), "ratedBy": text()}, ("lineageId", "stars", "suggested", "changed")),
        ("not_found", "constraint_conflict", "not_authorized"),
        (Example({"story": "story-1"}, {"lineageId": "story-1", "stars": 4, "suggested": 4, "changed": False, "ratedBy": "an editor"}),), positional=("story",), group="ratings",
        notes="A person or an agent in a signed-in session decides a suggestion. A Story with no suggestion is not_found; one already rated is constraint_conflict (rate it with ratings_set).",
        agent_rung="person",
     command_line="papyrus stories rating confirm",),
    Operation(
        "ratings_suggestions_review", ("suggestions-review",), "Raise the day's one review of suggested ratings, or add Stories to it while it is open.", "write",
        obj({"day": text("The day, YYYY-MM-DD, in the site's time zone."),
             "suggestions": many(record({"story": STORY_LINEAGE, "title": text(), "stars": whole(), "reason": text("The agent's one-line reason for these stars.")}, ("story", "stars")),
                                 "The Stories suggested, with their stars and the reason for each.")},
            ("day", "suggestions")),
        record({"request": text(), "reason": text(), "state": text(), "stories": many(text(), "Every Story the request links.")}, ("request", "reason", "state", "stories")),
        ("invalid_input",),
        (Example({"day": "2026-11-21", "suggestions": [{"story": "story-1", "title": "Slow water", "stars": 4, "reason": "Better sourced than the usual Story."}]},
                 {"request": "rr-ratings-2026-11-21", "reason": "1 rating suggested, 0 five-star candidates", "state": "open", "stories": ["story-1"]}),),
        group="ratings",
        notes="One soft review per day: a second call that day adds its Stories to the open request and recounts it; an answered request is left as it is. "
              "Each Story's link carries its title, suggested stars, five-star-candidate flag and reason, and later the person's answer to that row.",
        agent_rung="propose",
     command_line="papyrus stories raise-rating-review",),
)

OPERATIONS = OPERATIONS + RATING_OPERATIONS

# The translation agent's write (PPY-98f88e; agent_definitions/core/translate.yaml). It is done inside the Story translation procedure (papyrus.story.localize),
# which saves through localize/record.py; the row is here so the agent's definition names the rung it needs and the site's policy can give or withhold it.
TRANSLATION_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "translations_save", ("save",), "Save a translation of a published Story into one language as an unpublished version: the translation the translator agent declared done.", "write",
        obj({"story": STORY_LINEAGE, "language": text("The BCP 47 tag of the language, such as es-419 or zh-Hans.")}, ("story", "language")),
        record({"lineage": text("The translation's lineage, <story>--<language>."), "version": whole(), "state": choice("saved", "unchanged"),
                "reason": text("The translator agent's summary of what it changed and what it dismissed, and why.")}, ("lineage", "version", "state")),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "language": "es-419"}, {"lineage": "story-1--es-419", "version": 3, "state": "saved"}),),
        positional=("story",), group="translations",
        notes="Run by the translation procedure, not called on its own: start a translation with papyrus stories localizations create. A saved version is never published by this "
              "operation, and no translation is held or failed: the run ends with the translation its agent declared done. A block a person corrected is kept as they wrote it while its English is unchanged.",
        agent_rung="draft",
    ),
)

OPERATIONS = OPERATIONS + TRANSLATION_OPERATIONS

HANDOFF_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "handoffs_request", ("request",), "Ask another responsibility for one piece of work on a Story. It appears on the Story as an Assignment that says who asked and why, and wakes the responsible agent once.", "write",
        obj({"story": STORY_LINEAGE, "responsibility": text("The responsibility asked, as the agent catalogue names it, such as research."),
             "why": text("What is needed and why, in plain words. It is the Assignment's brief and what the responsible agent reads.")}, ("story", "responsibility", "why")),
        record({"assignmentId": text(), "responsibility": text(), "story": text(), "status": text(), "askedBy": text(), "created": flag("False when the same ask was already made: nothing new was written and nobody is woken again.")},
               ("assignmentId", "responsibility", "story", "status", "askedBy", "created")),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "responsibility": "research", "why": "Claim 3 cites no source. Find one."},
                 {"assignmentId": "handoff-3f9a1c5e7b2d4a60", "responsibility": "research", "story": "story-1", "status": "open", "askedBy": "agent:fact_check", "created": True}),),
        positional=("story",), group="handoffs",
        notes="An Assignment is the request between responsibilities: never a Message, and never a chat. An agent asking again with the same words gets the Assignment it already made. The responsible agent's own rung "
              "decides what it may do about it. A person files the same request with the same command; their request is always new. The Assignment closes when the responsible agent's run ends: completed, or failed with one flag for a person.",
        agent_rung="propose",
     command_line="papyrus assignments create --kind handoff",),
)

OPERATIONS = OPERATIONS + HANDOFF_OPERATIONS

# The Story operations (PPY-0b0f90). Every Tactus tool that writes a Story (papyrus_newsroom.tactus_tools, STORY_WRITE_OPERATIONS) asks the gate for the operation named here
# before it writes, so an agent's rung says what its procedures may do to Stories. A person's own run is never limited by a rung.
STORY_VERSION = text("The id of a saved version of the Story.")
AUTHOR_LABEL = text("The name recorded on what is written.")

STORY_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "stories_create", ("create",), "Create a Story at the idea or reporting stage, with its first draft version.", "write",
        obj({"title": text(), "section": text("The section's id, slug or name."), "stage": choice("idea", "reporting"), "authorLabel": AUTHOR_LABEL,
             "basedOnReferences": many(text(), "Reference ids the Story is based on; each is linked. A Reference that already has a Story based on it is refused, naming that Story."),
             "variation": text("The id of an offered or accepted StoryVariation of the Story that already holds the source: the one way to ask for another Story from it.")}, ("title", "section", "authorLabel")),
        record({"lineageId": text(), "versionId": text(), "stage": text()}, ("lineageId", "versionId")),
        ("not_found", "constraint_conflict"),
        (Example({"title": "In re Wemby Corporation", "section": "rulings", "stage": "reporting", "authorLabel": "TTAB ruling analyst"},
                 {"lineageId": "content-item-in-re-wemby-corporation-3f9a1c", "versionId": "item-in-re-wemby-corporation-v1", "stage": "reporting"}),),
        group="stories", command_line="papyrus stories create",
        notes="A new Story is a draft and is never published by this operation.", agent_rung="draft",
    ),
    Operation(
        "stories_save_version", ("save-revision",), "Save the next draft version of a Story: its front matter and Markus body. It never publishes.", "write",
        obj({"story": STORY_LINEAGE, "bodyMarkus": text(), "reason": REASON, "authorLabel": AUTHOR_LABEL, "frontMatterYaml": {"type": "string"}}, ("story", "bodyMarkus", "reason", "authorLabel")),
        record({"versionId": text(), "versionNumber": whole(), "status": text()}, ("versionId", "versionNumber")),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "bodyMarkus": "The Board held.", "reason": "Corrected a pin cite.", "authorLabel": "TTAB fact checker"},
                 {"versionId": "item-story-1-v2", "versionNumber": 2, "status": "draft"}),),
        positional=("story",), group="stories", command_line="papyrus stories save-revision",
        notes="The same operation covers the copy-edit tool, which saves its mechanical fixes as one new version.", agent_rung="draft",
    ),
    Operation(
        "stories_set_slug", ("set-slug",), "Give a Story's draft its page address: lowercase letters, digits and single hyphens.", "write",
        obj({"story": STORY_LINEAGE, "slug": text(), "authorLabel": AUTHOR_LABEL}, ("story", "slug", "authorLabel")),
        record({"slug": text()}, ("slug",)),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "slug": "in-re-wemby-corporation", "authorLabel": "TTAB ruling analyst"}, {"slug": "in-re-wemby-corporation"}),),
        positional=("story",), group="stories", command_line="papyrus stories update",
        notes="A published Story's address on a site that addresses Stories by slug is an editor's decision: the command refuses it.", agent_rung="draft",
    ),
    Operation(
        "stories_set_stage", ("set-stage",), "Move a Story to another board stage before publication. It never publishes.", "write",
        obj({"story": STORY_LINEAGE, "stage": choice("idea", "reporting", "review", "held", "spiked"), "reason": REASON}, ("story", "stage")),
        record({"changed": flag(), "stage": text(), "from": text()}, ("changed", "stage")),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "stage": "review", "reason": "Development is done."}, {"changed": True, "stage": "review", "from": "reporting"}),),
        positional=("story",), group="stories", command_line="papyrus stories set-stage",
        notes="Moving to review is refused while a development step (research, outline, draft, copy edit, illustration) is open: close each one first, or mark it skipped or not applicable with a reason. Moving to published is not this operation: a page goes live only by publishing, which needs a person or a higher rung. The move is recorded on the version, with who and why, and is "
              "undone by moving the Story back. It changes no public page and sends nothing, so it needs the rung of any other change to a draft.", agent_rung="draft",
    ),
    Operation(
        "stories_register_source", ("register-source",), "Find the publication's Reference for a source address, registering it as pending in a corpus when it is new.", "write",
        obj({"url": text(), "title": text(), "corpus": text("The id of the KnowledgeCorpus."), "authorLabel": AUTHOR_LABEL, "mediaType": text(), "rationale": text()}, ("url", "title", "corpus", "authorLabel")),
        record({"id": text()}, ("id",)),
        ("not_found",),
        (Example({"url": "https://ttabvue.uspto.gov/opinion.pdf", "title": "In re Wemby Corporation", "corpus": "knowledge-corpus-1", "authorLabel": "TTAB ruling analyst"}, {"id": "reference-1"}),),
        group="stories", command_line=NOT_ON_THE_COMMAND_LINE,
        notes="A new Reference is pending: a person or the site's auto-accept rules accept it. Registering the same address again returns the Reference it made.", agent_rung="draft",
    ),
    Operation(
        "stories_link_reference", ("link-reference",), "Link a Reference to a Story with an optional role label. Every linked, accepted Reference shows on the Story's Related findings rail unless its citations list has it.", "write",
        obj({"story": STORY_LINEAGE, "reference": text(), "role": {"type": "string", "description": "An optional label: consulted, cited, based_on, see_also or any short label."}, "authorLabel": AUTHOR_LABEL, "note": {"type": "string"}, "citationKey": {"type": "string"}},
            ("story", "reference", "authorLabel")),
        record({"story": text(), "reference": text(), "role": text()}, ()),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "reference": "reference-1", "role": "cited", "authorLabel": "TTAB ruling analyst"}, {"story": "story-1", "reference": "reference-1", "role": "cited"}),),
        positional=("story",), group="stories", command_line="papyrus stories references link", agent_rung="draft",
    ),
    Operation(
        "stories_link_related", ("link-related",), "Link a Story to other Stories for its See also block. A Reference is linked with stories_link_reference.", "write",
        obj({"story": STORY_LINEAGE, "seeAlsoStories": many(text()), "authorLabel": AUTHOR_LABEL, "note": {"type": "string"}}, ("story", "seeAlsoStories", "authorLabel")),
        record({"story": text(), "links": many(record({"outcome": text()}))}, ("story", "links")),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "seeAlsoStories": ["story-2"], "authorLabel": "Linker"}, {"story": "story-1", "links": [{"outcome": "write"}]}),),
        positional=("story",), group="stories", command_line="papyrus stories related link",
        notes="A published Story whose page changed is re-rendered at once; that is the same page refresh a person's link makes.", agent_rung="draft",
    ),
    Operation(
        "stories_link_concepts", ("link-concepts",), "Tag a Story or a Reference with existing accepted Concepts. A Concept is never created.", "write",
        obj({"targetKind": choice("story", "reference"), "target": text(), "concepts": many(text()), "authorLabel": AUTHOR_LABEL, "note": {"type": "string"}}, ("targetKind", "target", "concepts", "authorLabel")),
        record({"target": text(), "concepts": many(record({"outcome": text()}))}, ("target", "concepts")),
        ("not_found", "constraint_conflict"),
        (Example({"targetKind": "story", "target": "story-1", "concepts": ["trademark-law"], "authorLabel": "Linker"}, {"target": "story-1", "concepts": [{"outcome": "write"}]}),),
        group="stories", command_line="papyrus stories concepts link", agent_rung="draft",
    ),
    Operation(
        "stories_record_review", ("record-review",), "Record an editor's review on the Story version it reviewed. It writes the version's metadata only: never a stage change, never publishing.", "write",
        obj({"story": STORY_LINEAGE, "version": STORY_VERSION, "review": {"type": "object"}, "model": text(), "contextHash": text()}, ("story", "version", "review", "model", "contextHash")),
        record({"version": text(), "hold": flag(), "verdict": text()}, ("version", "hold")),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "version": "item-story-1-v2", "review": {"verdict": "approve"}, "model": "gpt-6-luna", "contextHash": "sha256:0f3a"},
                 {"version": "item-story-1-v2", "hold": False, "verdict": "approve"}),),
        positional=("story",), group="stories", command_line=NOT_ON_THE_COMMAND_LINE, agent_rung="draft",
    ),
    Operation(
        "announcements_compose", ("compose",), "Compose a Story's announcements as the announce agent does: one Announcement for the Story and one Delivery for each channel and list that qualifies, written as a draft or as ready by the review rule. Nothing is written below the rung prepare.", "write",
        obj({"story": STORY_LINEAGE, "version": {"type": "string"}, "change": {"type": "string"}}, ("story",)),
        record({"story": text(), "announcement": {"type": ["string", "null"]}, "created": flag()}, ("story",)),
        ("not_found",),
        (Example({"story": "story-1", "change": "stage_entered"}, {"story": "story-1", "announcement": "announcement-1", "created": True}),),
        positional=("story",), group="announcements", command_line=NOT_ON_THE_COMMAND_LINE, agent_rung="prepare",
        notes="Run only by the announce agent's wake. The records it writes are the Announcement and the Deliveries of the Story, and the Delivery's follow-up timers.",
    ),
    Operation(
        "announcements_assemble_issue", ("assemble-issue",), "Fill the coming issue of each periodic list from the Stories that qualified since the list's last sent issue, as the newsletter assembler does: the issue's Delivery and its working document, as a draft. It never approves, locks or sends.", "write",
        obj({"story": {"type": "string"}, "change": {"type": "string"}}),
        record({"lists": many(record({}))}, ("lists",)),
        ("not_found",),
        (Example({"story": "story-1", "change": "stage_entered"}, {"lists": []}),),
        group="announcements", command_line=NOT_ON_THE_COMMAND_LINE, agent_rung="draft",
        notes="Run only by the newsletter assembler's wake.",
    ),
    Operation(
        "announcements_deliver", ("deliver",), "Hand to its channel a Delivery that is due and already allowed to go by its own review (approved, or the soft review's silence at the lock time), and write the attempt on it. A Delivery that is not allowed to go is not handed over.", "write",
        obj({"delivery": text()}, ("delivery",)),
        record({"delivery": text(), "state": text()}, ("delivery",)),
        ("not_found",),
        (Example({"delivery": "announcement-1#x#handle-1#g1"}, {"delivery": "announcement-1#x#handle-1#g1", "state": "sent"}),),
        positional=("delivery",), group="announcements", command_line=NOT_ON_THE_COMMAND_LINE, agent_rung="prepare",
        notes="The review rule on the Delivery decides whether it may go; the rung only sets the lowest rung an agent writes the attempt at. A person's own release is announcements_release.",
    ),
    Operation(
        "stories_complete_step", ("complete-step",), "Mark one step of a Story's checklist done, as this agent, with the findings note the step needs. The checklist's own rules apply: the records close a step they prove.", "write",
        obj({"story": STORY_LINEAGE, "step": text(), "note": text(), "authorLabel": AUTHOR_LABEL}, ("story", "step", "note", "authorLabel")),
        record({"story": text(), "step": text(), "state": text()}, ("story", "step", "state")),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "step": "concepts", "note": "Tagged trademark-law; left out a broader concept as too general.", "authorLabel": "Ruling finisher"},
                 {"story": "story-1", "step": "concepts", "state": "done"}),),
        positional=("story",), group="stories", command_line="papyrus stories steps complete", agent_rung="draft",
    ),
    Operation(
        "stories_open_assignment", ("open-assignment",), "Open the research Assignment of a Story made from a finding: its instructions are the direction, and it works on that Story.", "write",
        obj({"story": STORY_LINEAGE, "direction": text(), "authorLabel": AUTHOR_LABEL, "title": {"type": "string"}}, ("story", "direction", "authorLabel")),
        record({"assignmentId": text(), "story": text()}, ("assignmentId", "story")),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "direction": "Analyze the Board's decision in proceeding 97752244", "authorLabel": "Ruling analyst"}, {"assignmentId": "assignment-research-story-1", "story": "story-1"}),),
        positional=("story",), group="stories", command_line="papyrus assignments create", agent_rung="draft",
    ),
    Operation(
        "stories_record_research", ("record-research",), "Record what a run found, and the sources it read, as the research packet of the Story's Assignment.", "write",
        obj({"assignment": text(), "summary": text(), "sources": many(record({"url": text(), "title": text()}, ("url",))), "authorLabel": AUTHOR_LABEL}, ("assignment", "summary", "sources", "authorLabel")),
        record({"assignmentId": text(), "messageId": text()}, ("assignmentId", "messageId")),
        ("not_found", "constraint_conflict"),
        (Example({"assignment": "assignment-1", "summary": "The Board affirmed the refusal.", "sources": [{"url": "https://example.test/opinion.pdf", "title": "Opinion"}], "authorLabel": "Ruling analyst"},
                 {"assignmentId": "assignment-1", "messageId": "message-research-packet-ab12"}),),
        positional=("assignment",), group="stories", command_line="papyrus assignments apply-research-packet", agent_rung="draft",
    ),
    Operation(
        "stories_record_citation_check", ("record-citation-check",),
        "Check the answers of a citation check against a Story version and its sources and, when every one holds, record the check on that version and close its fact-check step. It writes the version's metadata and the step only: never a stage change, never publishing.", "write",
        obj({"story": STORY_LINEAGE, "version": STORY_VERSION, "answers": {"type": "object"}, "authorLabel": AUTHOR_LABEL}, ("story", "answers", "authorLabel")),
        record({"version": text(), "passed": flag(), "step": text(), "findings": many(record({"scope": text(), "check": text(), "message": text()}))}, ("version", "passed", "findings")),
        ("not_found", "constraint_conflict"),
        (Example({"story": "story-1", "answers": {"textDigest": "f6e6cb14", "sources": {}, "passages": []}, "authorLabel": "Ruling fact checker"},
                 {"version": "item-story-1-v2", "passed": True, "step": "step done", "findings": []}),),
        positional=("story",), group="stories", command_line="papyrus stories citations record", agent_rung="draft",
        notes="Code checks that each quoted line is in the source as read, and ties the record to the text by a digest: any later change to the text leaves the step open.",
    ),
    Operation(
        "stories_check_version", ("check-version",), "Run the editorial checks on one saved version of a Story and read the findings.", "read",
        obj({"story": STORY_LINEAGE, "version": STORY_VERSION, "versionNumber": whole()}),
        record({"versionId": text(), "status": choice("checked", "skipped", "pending"), "clean": flag()}, ("versionId", "status", "clean")),
        ("not_found",),
        (Example({"story": "story-1", "versionNumber": 2}, {"versionId": "item-story-1-v2", "status": "checked", "clean": True}),),
        group="stories", command_line=NOT_ON_THE_COMMAND_LINE,
        notes="A read of the Story: the version's check result is stored beside it and its text never changes.",
    ),
)

OPERATIONS = OPERATIONS + STORY_OPERATIONS

REFERENCE_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "references_curate", ("curate",), "Curate one Reference before an editor is asked about it: capture its text, store the completeness facts, and write a summary (and, for a paper, its structure).", "spend",
        obj({"reference": text("The Reference id."), "force": flag("Curate again a Reference whose curation is finished.")}, ("reference",)),
        record({"outcome": text(), "stages": {"type": "object"}}, ("outcome",)),
        ("not_found",),
        (Example({"reference": "reference-1"}, {"outcome": "ready", "stages": {"capture": "done", "summary": "done"}}),),
        positional=("reference",), group="references", command_line="papyrus references curate",
        notes="It writes the Reference's curation card beside the Reference and calls a model for the summary. It never accepts, rejects or changes the Reference, and a person can run it again. "
              "The rung is propose: like a rating suggestion it adds facts beside a record for a person's decision and changes nothing a reader sees.", agent_rung="propose",
    ),
    Operation(
        "references_section_assign", ("assign-section",), "Give one accepted Reference the Section the site's cyclotron is sure of, when its confidence is at or above the threshold learned from the site's approved Section proof.", "write",
        obj({"reference": text("The Reference's lineage id.")}, ("reference",)),
        record({"id": text(), "section": {"type": ["string", "null"]}}, ("id",)),
        ("not_found", "constraint_conflict"),
        (Example({"reference": "reference-1"}, {"id": "reference-1", "section": "site#security"}),),
        positional=("reference",), group="references", command_line=NOT_ON_THE_COMMAND_LINE,
        notes="Only the section agent calls it, on a Reference's accept. A Section a person set or cleared is never changed (the site function refuses it again at the write). "
              "The Section carries the evidence and the decision it came from, and a person can change or clear it with `papyrus references set-section`. The rung is publish_soft: "
              "the Section is what the public pages group by, and an editor can change it at any time.", agent_rung="publish_soft",
    ),

)

OPERATIONS = OPERATIONS + REFERENCE_OPERATIONS

# The poke-in operations (PPY-e6f31e, slice H3; agent_poke_in.py). The newsroom's Automation page and `papyrus procedures pause|resume|list-pauses|wake` run the same code.
PAUSE_AGENT = text("The agent's name in the agent policy (its responsibility, such as announce). Leave it out for every agent on the site.")
PAUSE_SHOWN = record({"paused": flag(), "reason": text(), "pausedAt": text(), "pausedBy": text()}, ("paused",))
POLICY_VERSIONS = record({"before": whole(minimum=0), "after": whole(minimum=0)}, ("before", "after"), "The agent policy's version before and after; the same when nothing changed.")
CAUGHT_UP = record({"agent": text(), "subject": text(), "wakeKey": text(), "repeats": text("The key of the wake the pause stopped.")}, ("agent", "subject", "wakeKey", "repeats"))

AGENT_OPERATIONS: tuple[Operation, ...] = (
    Operation(
        "agents_pause", ("pause",), "Pause one agent, or every agent on the site, with a reason: its next run starts nothing and its run record says why.", "write",
        obj({"agent": PAUSE_AGENT, "reason": REASON}, ("reason",)),
        record({"scope": choice("agent", "site"), "agent": {"type": ["string", "null"]}, "paused": flag(), "reason": text(), "pausedAt": text(), "pausedBy": text(),
                "changed": flag(), "policyVersion": POLICY_VERSIONS}, ("scope", "paused", "changed", "policyVersion")),
        ("blocked", "human_required", "stale_version"),
        (Example({"agent": "announce", "reason": "Checking the X drafts"},
                 {"scope": "agent", "agent": "announce", "paused": True, "reason": "Checking the X drafts", "pausedAt": "2026-11-23T15:00:00Z", "pausedBy": "Ada Admin",
                  "changed": True, "policyVersion": {"before": 4, "after": 5}}),),
        group="agents",
        notes="An admin, a person or an agent in that admin's session: it is a new version of the agent policy, saved by the site's agent-policy function "
              "(the operator's AWS lane writes it directly). The runner reads the policy at the start of every run, so the pause stops the next run; a wake that arrives meanwhile "
              "has a run record that says nothing to do (paused) and keeps the wake, so resuming can send it again. Pausing what is already paused keeps when it began.",
        agent_rung=PERSON_ONLY, agent_refusal="blocked",
     command_line="papyrus procedures pause",),
    Operation(
        "agents_resume", ("resume",), "Resume one agent, or the site, with a reason, and send once each change wake the pause stopped.", "write",
        obj({"agent": PAUSE_AGENT, "reason": REASON}, ("reason",)),
        record({"scope": choice("agent", "site"), "agent": {"type": ["string", "null"]}, "paused": flag(), "changed": flag(), "policyVersion": POLICY_VERSIONS,
                "caughtUp": many(CAUGHT_UP, "The wakes sent again: one for each subject whose latest wake the pause stopped."),
                "notes": many(text(), "What was not caught up and why, in words.")}, ("scope", "paused", "changed", "policyVersion", "caughtUp", "notes")),
        ("blocked", "human_required", "stale_version", "service_unavailable"),
        (Example({"agent": "announce", "reason": "Drafts checked"},
                 {"scope": "agent", "agent": "announce", "paused": False, "changed": True, "policyVersion": {"before": 5, "after": 6},
                  "caughtUp": [{"agent": "announce", "subject": "story-1", "wakeKey": "announce|story-1|story-1-v3|stage_entered:published+resumed-v6",
                                "repeats": "announce|story-1|story-1-v3|stage_entered:published"}], "notes": []}),),
        group="agents",
        notes="An admin, as agents_pause. A timer's skipped ticks stay skipped. For each agent the pause is lifted from that listens for changes, the runs since "
              "the pause began are read through the run index by agent, and each subject whose latest wake was stopped gets that wake once more, under a key made from the "
              "stopped wake and this resume's policy version, so a repeat sends nothing new. An agent still paused itself, or under a paused site, is left for its own resume.",
        agent_rung=PERSON_ONLY, agent_refusal="blocked",
     command_line="papyrus procedures resume",),
    Operation(
        "agents_pauses", ("pauses",), "Show what is paused on the site: the site and each agent the agent policy names, with who paused it, when and why.", "read",
        obj({}),
        record({"policyVersion": whole(minimum=0), "site": PAUSE_SHOWN, "agents": {"type": "object", "description": "By agent: paused, and while paused its reason, when and who."}},
               ("policyVersion", "site", "agents")),
        (),
        (Example({}, {"policyVersion": 5, "site": {"paused": False},
                      "agents": {"announce": {"paused": True, "reason": "Checking the X drafts", "pausedAt": "2026-11-23T15:00:00Z", "pausedBy": "Ada Admin"}}}),),
        group="agents",
        notes="Read by an admin: the command line reads the policy document itself, the newsroom through the agent-policy function.",
     command_line="papyrus procedures pauses list",),
    Operation(
        "agents_wake", ("wake",), "Wake one agent now for one subject: its latest wake for that subject goes on the site's wake queue again, and runs once.", "write",
        obj({"agent": text("The agent's id, such as announce."), "subject": text("What it is woken for: a Story's lineage id, or the record its wakes name, such as a Delivery's id."),
             "reason": REASON}, ("agent", "subject", "reason")),
        record({"agent": text(), "subject": text(), "wakeKey": text(), "repeats": text("The key of the wake sent again."), "requestedBy": text(), "reason": text()},
               ("agent", "subject", "wakeKey", "repeats", "requestedBy", "reason")),
        ("not_found", "human_required", "constraint_conflict"),
        (Example({"agent": "announce", "subject": "story-1", "reason": "The X draft should be made today"},
                 {"agent": "announce", "subject": "story-1", "wakeKey": "announce|story-1|story-1-v3|rated:4+woken-r1", "repeats": "announce|story-1|story-1-v3|rated:4",
                  "requestedBy": "Ada Editor", "reason": "The X draft should be made today"}),),
        group="agents",
        notes="An editor or admin, a person or an agent in that session. The run re-reads the subject as it is now and checks the policy as every run does, so a paused agent still starts nothing. "
              "An agent never woken for the subject has no wake to send again (not_found). The run record's summary names who woke it and why.",
        agent_rung=PERSON_ONLY,
     command_line="papyrus procedures wake",),
    Operation(
        "agents_redirect", ("redirect",),
        "Redirect one agent for one subject: its latest wake for that subject goes on the site's wake queue again with your instruction, and the run takes the instruction as steering.", "write",
        obj({"agent": text("The agent's id, such as announce."), "subject": text("What it is redirected for: a Story's lineage id, or the record its wakes name."),
             "say": text("The instruction, in your own words. The run is given it as written, never as a summary.")}, ("agent", "subject", "say")),
        record({"agent": text(), "subject": text(), "wakeKey": text(), "repeats": text("The key of the wake sent again."), "requestedBy": text(),
                "say": text("The instruction, as written.")},
               ("agent", "subject", "wakeKey", "repeats", "requestedBy", "say")),
        ("not_found", "human_required", "constraint_conflict"),
        (Example({"agent": "announce", "subject": "story-1", "say": "Lead with the benchmark result, not the author"},
                 {"agent": "announce", "subject": "story-1", "wakeKey": "announce|story-1|story-1-v3|rated:4+redirected-r1", "repeats": "announce|story-1|story-1-v3|rated:4",
                  "requestedBy": "Ada Editor", "say": "Lead with the benchmark result, not the author"}),),
        group="agents",
        notes="An editor or admin, a person or an agent in that session. It is wake now with words: the wake goes out again under its own key, so it is one run, and the run is given the instruction "
              "as its `steering` input (what was said, who said it and when) and re-reads the subject as it is now. The instruction is carried by that one wake; the run record keeps "
              "the wake without the words, so waking it again later does not repeat the instruction, and its summary names who redirected it. The policy and any pause are checked as for every run, so a paused agent "
              "starts nothing and an instruction asks for nothing above the agent's rung. An agent never woken for the subject has no wake to send again (not_found).",
        agent_rung=PERSON_ONLY,
     command_line="papyrus procedures redirect",),
    Operation(
        "agents_wake_overdue", ("wake-overdue",),
        "Wake now one Overdue record (a Delivery, or a soft review's deadline) that a follow-up timer wakes: its timer's wake goes on the site's wake queue again, "
        "with the same key, and runs once.", "write",
        obj({"record": choice("Delivery", "ReviewRequest", description="The kind of record, as Today names it."), "id": text("The record's id, as Today lists it."),
             "reason": REASON}, ("record", "id", "reason")),
        record({"record": text(), "id": text(), "dueAt": text("The due time it missed."), "waitingFor": {"type": ["string", "null"]},
                "wakeKey": text("The key of the timer's wake; the same key the timer used."), "requestedBy": text(), "reason": text(),
                "shown": text("What happened, in words.")},
               ("record", "id", "dueAt", "wakeKey", "requestedBy", "reason", "shown")),
        ("not_found", "human_required", "constraint_conflict", "service_unavailable"),
        (Example({"record": "Delivery", "id": "announcement-daily#email#site#g1", "reason": "The daily email did not go out"},
                 {"record": "Delivery", "id": "announcement-daily#email#site#g1", "dueAt": "2026-11-16T11:00:00Z", "waitingFor": "release",
                  "wakeKey": "deliver|announcement-daily#email#site#g1|2026-11-16T11:00:00Z|due", "requestedBy": "Ada Editor",
                  "reason": "The daily email did not go out",
                  "shown": "Delivery announcement-daily#email#site#g1 was woken now by Ada Editor: the wake its timer sends for 2026-11-16T11:00:00Z went on the site's queue again, with the same key, so it runs once."}),),
        group="agents",
        notes="An editor or admin, a person or an agent in that session. A Delivery or a soft review's deadline is woken by the engine's follow-up timer, not by an adopted agent, so agents_wake cannot reach it. "
              "This is overdue.recover for one record (overdue.wake_now): the record is read by its id and must be Overdue (still waiting for a due time the queue's own limits "
              "are used up after), else constraint_conflict and nothing is sent. The wake is the timer's own request with the same key, so a repeat inside the queue's "
              "window is dropped and one after it is answered duplicate by the runner: the work is done once. Its trigger says who sent it again and why, and so does the run record's summary.",
        agent_rung=PERSON_ONLY,
     command_line="papyrus procedures overdue wake",),
    Operation(
        "agents_run_writes", ("writes",), "List what one run wrote, in the order it wrote it and in words: the records it changed, from the run's own record. Changes nothing.", "read",
        obj({"run": text("The run's id, as Today and the Automation page list it.")}, ("run",)),
        record({"runId": text(), "agent": {"type": ["string", "null"]}, "subject": {"type": ["string", "null"]}, "outcome": {"type": ["string", "null"]},
                "writes": many(record({"kind": text(), "id": text(), "operation": text(), "says": text()}, ("kind", "id", "operation", "says"))),
                "undone": many(record({"by": text(), "at": text(), "reason": text()}), "Each time a person undid the run: who, when and why.")},
               ("runId", "writes", "undone")),
        ("not_found", "constraint_conflict"),
        (Example({"run": "run-for-announce|story-1|story-1-v3|rated:4"},
                 {"runId": "run-for-announce|story-1|story-1-v3|rated:4", "agent": "announce", "subject": "story-1", "outcome": "acted",
                  "writes": [{"kind": "delivery_created", "id": "story-published-story-1#x#acct#g1", "operation": "announce", "says": "Drafted Delivery story-published-story-1#x#acct#g1 (x); nothing had gone."}],
                  "undone": []}),),
        group="agents",
        notes="The list is the run record's own `writes`: names and ids, never text. A run that did not complete, or whose agent does not list its writes, has none to show (constraint_conflict). "
              "`papyrus procedures runs undo RUN --dry-run` shows this list instead of changing anything.",
     command_line="papyrus procedures runs show",),
    Operation(
        "agents_runbook", ("runbook",), "Show one agent's runbook, generated from its definition, this site's agent policy and the operation table: what wakes it, how far it may go here and what that allows, what it may write and must never do, "
        "how to pause it, how to undo a run, what Outcome unknown means for it and who it asks. Leave the id out to list the site's agents. Changes nothing.", "read",
        obj({"id": text("The agent's id, such as announce. Leave it out to list the agents the site has.")}),
        record({"agents": many(record({"id": text(), "responsibility": text(), "rung": text(), "paused": flag(), "running": flag("False when the agent is off or paused: nothing starts.")},
                                      ("id", "responsibility", "rung", "paused", "running")), "Every agent registered on the site."),
                "runbook": record({"agent": text(), "responsibility": text(), "rung": text(), "paused": flag(), "running": flag(),
                                   "sections": many(record({"key": text(), "title": text(), "lines": many(text())}, ("key", "title", "lines")), "The runbook in order, in words and marks."),
                                   "text": text("The same runbook as plain lines to print.")},
                                  ("agent", "responsibility", "rung", "paused", "running", "sections", "text"), "Present when an id was given.")},
               ("agents",)),
        ("not_found",),
        (Example({}, {"agents": [{"id": "announce", "responsibility": "announce", "rung": "draft", "paused": False, "running": True}]}),),
        group="agents",
        notes="Read by an admin: the runbook names the site's rung and pauses, which are in the agent policy document, so the command line reads that document and the registered definitions itself and the "
              "hosted MCP tools read it with the tools function's own role. The commands in it are the operation table's own (pause, resume, wake, writes and undo), so it cannot name one that is not there. "
              "Its text is the definition's own words and the table's, never a model's.",
     command_line="papyrus procedures runbook show",),
    Operation(
        "agents_evidence", ("evidence",), "Show what a person sees before raising an agent's rung: how many of its proposals people accepted, changed or rejected, the agreement with its 95% interval and the verdict. "
        "For the rating agent, also the breakdown by direction and by section. Changes nothing, and never changes a rung.", "read",
        obj({"id": text("The agent's id, such as rate."),
             "target": {"type": "number", "exclusiveMinimum": 0, "exclusiveMaximum": 1,
                        "description": "The agreement the lower bound must meet, as a share such as 0.9. Left out: the site's automatic-acceptance precision (90%)."},
             "allRungs": flag("Count the decisions made under every rung the agent has had, not only since its current rung began.")}, ("id",)),
        record({"agent": text("The agent's responsibility."), "rung": text(), "since": {"type": ["string", "null"], "description": "When the current rung began; null when all rungs are counted."},
                "target": {"type": "number"}, "accepted": whole(minimum=0), "changed": whole(minimum=0), "rejected": whole(minimum=0), "decided": whole(minimum=0),
                "agreement": record({"agreed": whole(minimum=0), "decided": whole(minimum=0), "rate": {"type": ["number", "null"]}, "lower": {"type": ["number", "null"]},
                                     "upper": {"type": ["number", "null"]}, "verdict": choice("no decisions yet", "ready to promote", "too little evidence", "below target")},
                                    ("agreed", "decided", "verdict")),
                "readyToPromote": flag("True only when the lower bound meets the target. Nothing is promoted by it: a person raises the rung."),
                "says": text("The same verdict in a sentence."),
                "ratings": record({}, (), "Present for the rating agent: suggested, pending and gone counts, agreement overall, by direction of change and by section, each with its interval.")},
               ("agent", "rung", "target", "accepted", "changed", "rejected", "decided", "agreement", "readyToPromote", "says")),
        ("not_found",),
        (Example({"id": "rate"}, {"agent": "rate", "rung": "propose", "since": "2026-12-01T00:00:00Z", "target": 0.9, "accepted": 18, "changed": 2, "rejected": 0, "decided": 20,
                                  "agreement": {"agreed": 18, "decided": 20, "rate": 0.9, "lower": 0.699, "upper": 0.972, "verdict": "too little evidence"}, "readyToPromote": False,
                                  "says": "18 of 20 agreed, 95% interval 70% to 97%: the interval still reaches the 90% target but its lower bound does not. Too little evidence."}),),
        group="agents",
        notes="Read by an admin: the evidence names the site's rung and when it began, which are in the agent policy document. The decisions are the answers people recorded to the review requests the agent raised, "
              "and for the rating agent each Story a person rated that it had suggested stars for; both are read by index. The page of an agent in the newsroom shows the same figures from this operation. "
              "The system never promotes: a person raises the rung with `papyrus procedures set-rung`, and a demotion is the same command.",
     command_line="papyrus procedures evidence show",),
    Operation(
        "agents_undo", ("undo",), "Undo one run: take back what it wrote where the records still stand as it left them, and list what cannot be taken back.", "write",
        obj({"run": text("The run's id, as Today and the Automation page list it."), "reason": REASON}, ("run", "reason")),
        record({"runId": text(), "agent": {"type": ["string", "null"]}, "subject": {"type": ["string", "null"]}, "undoneBy": text(), "reason": text(),
                "changes": many(record({"kind": text(), "id": text(), "status": choice("restored", "already_undone", "changed_since", "cannot_undo"), "says": text()},
                                       ("kind", "id", "status", "says"))),
                "counts": record({"restored": whole(minimum=0), "already_undone": whole(minimum=0), "changed_since": whole(minimum=0), "cannot_undo": whole(minimum=0)}),
                "says": text("The whole answer in one sentence.")},
               ("runId", "undoneBy", "reason", "changes", "counts", "says")),
        ("not_found", "human_required", "constraint_conflict"),
        (Example({"run": "run-for-rate|schedule|2026-11-23T08:30:00Z", "reason": "The ratings were suggested from the wrong guidelines"},
                 {"runId": "run-for-rate|schedule|2026-11-23T08:30:00Z", "agent": "rate", "subject": None, "undoneBy": "Ada Editor", "reason": "The ratings were suggested from the wrong guidelines",
                  "changes": [{"kind": "rating_suggestion", "id": "story-1", "status": "restored", "says": "Took the 4-star suggestion off story-1."},
                              {"kind": "rating_suggestion", "id": "story-2", "status": "changed_since",
                               "says": "A person rated story-2 3 stars since; their rating stands and the suggestion stays as the record of what was suggested."}],
                  "counts": {"restored": 1, "already_undone": 0, "changed_since": 1, "cannot_undo": 0},
                  "says": "Of 2 writes: 1 restored, 0 already undone, 1 left alone because they changed since, 0 cannot be undone."}),),
        group="agents",
        notes="An editor or admin, a person or an agent in that session. It reads the writes the run recorded (agents_run_writes) and goes through them in order: a record that still stands as the run left it is restored "
              "(a rating suggestion taken off the Story, a Story taken out of the day's review, a Delivery that had not gone withdrawn); one somebody changed since is left as it is and said to have "
              "changed; one that went out (an email, a post), was cancelled or is not described by the run record is listed and not attempted. Each reversal is conditional on the record "
              "still being as the run left it, so running undo again changes nothing more. Who undid the run and why are kept on the run record. A run that did not complete, or whose agent "
              "does not list its writes, is refused (constraint_conflict) and nothing is changed.",
        agent_rung=PERSON_ONLY,
     command_line="papyrus procedures runs undo",),
)

# --- the issue Story (PPY-2c29e5, PPY-4108ef, PPY-849bf1): a weekly issue that is a Story, read and steered -----------------------------------------------------

_ISSUE_ENTRY = record({"story": text("The Story's lineage id."), "title": text(), "url": text("The Story's own page."), "blurb": text("The entry's words."), "owner": choice("machine", "human"),
                       "pinned": flag("True when a person wrote or pinned it: the inserter never changes it."), "block": whole("Its place in the Story body, counting from 1.")},
                      ("story", "title", "url", "blurb", "owner", "pinned", "block"))
_ISSUE_LEFT_OUT = record({"story": text(), "title": text(), "kind": choice("excluded", "below_floor", "retired", "duplicate", "already_sent", "other"), "reason": text("Why, in words."),
                          "by": text("Who removed it, for a removal."), "at": text("When, for a removal.")}, ("story", "title", "kind", "reason"))
_ISSUE = "The issue: the issue Story's lineage id, or the Delivery's id when the list keeps its issue in the Delivery (announcements issues list gives it)."
_ISSUE_RESULT = record({"issue": text(_ISSUE), "key": {"type": ["string", "null"], "description": "The issue's once-only key, roundup:<list>:<period>."}, "title": text(),
                        "version": whole("The Story's newest version: the one a change names as replaces."), "status": choice("draft", "approved", "sent"),
                        "approvedBy": {"type": ["string", "null"]}, "sendsAt": {"type": ["string", "null"], "description": "When the issue goes (UTC)."},
                        "inserter": choice("running", "paused"), "entries": many(_ISSUE_ENTRY), "leftOut": many(_ISSUE_LEFT_OUT, "Each Story not in the issue, with the reason."),
                        "note": {"type": ["string", "null"], "description": "Why the issue last returned to draft."}},
                       ("issue", "version", "status", "entries", "leftOut"))
_ISSUE_EXAMPLE = {"issue": "content-item-roundup-weekly-2026-w48", "key": "roundup:weekly:2026-W48", "title": "Weekly: 2026-W48", "version": 3, "status": "draft", "approvedBy": None,
                  "sendsAt": "2026-11-23T09:00:00Z", "inserter": "running",
                  "entries": [{"story": "tide-tables", "title": "Tide tables", "url": "https://machines.example/tide-tables", "blurb": "[Tide tables](https://machines.example/tide-tables) The tables are out.",
                               "owner": "machine", "pinned": False, "block": 1}],
                  "leftOut": [{"story": "slow-water", "title": "Slow water", "kind": "excluded", "reason": "off topic this week", "by": "ellie", "at": "2026-11-18T10:00:00Z"}], "note": None}
_ISSUE_ID = {"issue": text(_ISSUE), "replaces": whole("The version you read (show gives it).")}

ISSUE_OPERATIONS = (
    Operation(
        "announcements_issue_show", ("issues", "show"), "Show a newsletter issue: its entries and who owns each, what was left out and why, what a person removed, and whether it is approved.", "read",
        obj({"issue": text(_ISSUE)}, ("issue",)), _ISSUE_RESULT, ("not_found",), (Example({"issue": "content-item-roundup-weekly-2026-w48"}, _ISSUE_EXAMPLE),),
        group="announcements", positional=("issue",),
        notes="Read this to know the version to name when you change the issue: a change names the version it replaces. An issue is approved for one Story version; an edit after it returns the issue to draft.",
    ),
    Operation(
        "announcements_issue_remove", ("issues", "remove"), "Take an entry out of the issue, saying why in one line. The inserter never adds it back to this issue; it is listed as left out, with who, when and why.", "write",
        obj({**_ISSUE_ID, "story": text("The entry's Story."), "reason": text("Why, in one line. Required.")}, ("issue", "replaces", "story", "reason")), _ISSUE_RESULT,
        ("not_found", "stale_version", "constraint_conflict"), (Example({"issue": "content-item-roundup-weekly-2026-w48", "replaces": 3, "story": "slow-water", "reason": "off topic this week"}, _ISSUE_EXAMPLE),),
        group="announcements", positional=("issue",), agent_rung="draft",
        notes="An edit after approval returns the issue to draft: it needs approving again.",
    ),
    Operation(
        "announcements_issue_restore", ("issues", "restore"), "Bring back an entry a person removed. A new record says it was restored; the removal stays in the history.", "write",
        obj({**_ISSUE_ID, "story": text("The Story a person removed.")}, ("issue", "replaces", "story")), _ISSUE_RESULT, ("not_found", "stale_version", "constraint_conflict"),
        (Example({"issue": "content-item-roundup-weekly-2026-w48", "replaces": 4, "story": "slow-water"}, _ISSUE_EXAMPLE),), group="announcements", positional=("issue",), agent_rung="draft",
        notes="Only a Story a person removed can be restored. A Story under the floor, a duplicate or an already-sent one is the inserter's rule, not a removal.",
    ),
    Operation(
        "announcements_issue_rewrite", ("issues", "rewrite"), "Rewrite an entry's words. The entry is then a person's and pinned: the inserter never changes, moves or removes it for ordinary reasons.", "write",
        obj({**_ISSUE_ID, "story": text("The entry's Story."), "blurb": text("The entry's new words, one paragraph that links the Story's own page.")}, ("issue", "replaces", "story", "blurb")), _ISSUE_RESULT,
        ("not_found", "stale_version", "constraint_conflict"), (Example({"issue": "content-item-roundup-weekly-2026-w48", "replaces": 3, "story": "tide-tables", "blurb": "[Tide tables](https://machines.example/tide-tables) Mine."}, _ISSUE_EXAMPLE),),
        group="announcements", positional=("issue",), agent_rung="draft",
        notes="An agent in a signed-in session rewrites any entry, as the person may.",
    ),
    Operation(
        "announcements_issue_approve", ("issues", "approve"), "Approve the issue as it reads now, for its send time. The inserter waits; an edit after this returns the issue to draft.", "write",
        obj({"issue": text("The issue Story's lineage id.")}, ("issue",)), _ISSUE_RESULT, ("not_found", "constraint_conflict", "human_required"), (Example({"issue": "content-item-roundup-weekly-2026-w48"}, _ISSUE_EXAMPLE),),
        group="announcements", positional=("issue",), agent_rung=PERSON_ONLY,
        notes="An admin only, a person or an agent in that admin's session; an unattended run is told human_required. An issue with no entries cannot be approved.",
    ),
)

OPERATIONS = OPERATIONS + ISSUE_OPERATIONS + AGENT_OPERATIONS

BY_NAME = {operation.name: operation for operation in OPERATIONS}
BY_CLI = {(operation.group, operation.cli): operation for operation in OPERATIONS}


def operation(name: str) -> Operation | None:
    return BY_NAME.get(name)
