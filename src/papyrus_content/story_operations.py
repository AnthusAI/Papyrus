"""The server side of the ``stories`` commands that need the site's own rights: the one table of Story operations (PPY-617c64, PPY-802c06).

The signed-in editor's token cannot reach S3, the Scheduler, CloudFront or the append-only ``SemanticRelation`` updates, so the ``stories`` commands that need them
ask the site's ``storyCommand`` mutation (``amplify/functions/content-actions``), which runs ``run_story_operation`` here with the function's own rights. The CLI and
the hosted ``papyrus_write`` tool reach the same table through ``call_story_operation``, so there is one rule for each command.

Who is acting is decided on the server from the token (``curation_caller.classify_caller``), never from the request: a Newsroom session is a person and may approve a
publish; a CLI or MCP session may be driven by an agent and cannot approve its own request. Every refusal is an answer, ``{"ok": False, "errors": [{"code",
"message"}]}``, written here; ``stale_version`` is a conditional write that lost, ``not-found`` is a Story that is not there.

Writes that change a current version are conditional on the exact version and revision the caller read (``require_current`` then ``conditional_update_current``, a
DynamoDB conditional write; never a read followed by an unconditional update).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable

from .console_links import story_newsroom_path

STALE_VERSION = "stale_version"
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LIFECYCLE_STAGES = {"published": "stories publish", "spiked": "stories spike", "retired": "stories retire"}
RELATION_STATES = ("current", "superseded", "rejected", "suggested")
AUDIT_PREFIX = "audit/story-deletions"


@dataclass(frozen=True)
class StoryOperation:
    name: str
    writes: bool
    schema: dict


def _operation(name: str, required: tuple[str, ...], optional: tuple[str, ...] = (), *, writes: bool = True) -> StoryOperation:
    return StoryOperation(name, writes, {"required": ("lineageId", *required), "optional": optional})


_REVISION = ("expectedCurrentVersionId", "expectedRevision")
OPERATIONS: dict[str, StoryOperation] = {operation.name: operation for operation in (
    StoryOperation("create", True, {"required": ("title",), "optional": ("type", "section", "stage", "summary", "reference", "variation")}),
    _operation("update", _REVISION, ("title", "dek", "blurb", "slug", "section", "type", "reason")),
    _operation("move_stage", (*_REVISION, "stage"), ("reason",)),
    _operation("spike", (*_REVISION, "reason")),
    _operation("retire", _REVISION, ("reason", "dryRun", "undo")),
    _operation("delete", (*_REVISION, "reason")),
    _operation("publish", ("expectedCurrentVersionId",), ("publicCorrection", "publicEvidenceUrl", "publicEvidenceLabel", "noFactualChange")),
    _operation("unpublish", ("expectedCurrentVersionId", "reason")),
    _operation("suppress_history", ("correctionId",), ("assetSha256",)),
    _operation("localize", ("language",)),
    _operation("list_localizations", (), writes=False),
    _operation("preview", (), ("version",), writes=False),
    _operation("preview_link", (), ("version",), writes=False),
    StoryOperation("preview_revision", False, {"required": ("publicId", "version"), "optional": ("revision", "mode")}),
    _operation("link_reference", ("reference",), ("role", "note", "citationKey")),
    _operation("unlink_reference", ("reference",)),
    _operation("link_concept", ("concept",), ("note", "reinstate")),
    _operation("unlink_concept", ("concept",)),
    # A Concept is not a Story: this takes no lineageId. The site runs them (it holds the rights the editor's token lacks) after the staff check.
    StoryOperation("concept_publish_page", True, {"required": ("concept",), "optional": ()}),
    StoryOperation("concept_create", True, {"required": ("name", "kind"), "optional": ("aliases", "description", "distinctFrom", "actorKind", "actorName")}),
    _operation("link_story", ("to",), ("note", "reinstate")),
    _operation("unlink_story", ("to",)),
    _operation("citation_worklist", (), ("version",), writes=False),
    _operation("record_citation_check", ("answers",), ("version",)),
    _operation("refresh_tweets", (), ("post",)),
    _operation("apply_research_packet", ("assignment", "research"), ("researchMode", "dryRun")),
    StoryOperation("merge_concepts", True, {"required": ("duplicate", "into", "expectedRevision"), "optional": ("dryRun",)}),   # a Concept's, not a Story's: no lineage
    StoryOperation("change_concept_kind", True, {"required": ("concept", "kind"), "optional": ("dryRun",)}),
)}


@dataclass
class Caller:
    """Who is acting. ``actor`` is what versions and ratings record, ``person`` the signed-in person (a Cognito sub) or None, ``lane`` the sign-in client's lane."""
    actor: str
    person: str | None
    lane: str


@dataclass
class Services:
    """What an operation needs that only the hosting function has; content-actions fills it in and tests pass fakes."""
    publish: Callable[[dict, str, str | None], dict] | None = None
    unpublish: Callable[[dict, str], dict] | None = None
    project: Callable[[Any, str], dict] | None = None
    schedule: Callable[[Any], Any] | None = None
    projector: Callable[[Any], Any] | None = None
    dynamodb: Any = None
    item_table: str = ""
    activity_table: str = ""
    media_table: str = ""
    suppression_refresh: Callable[[str], dict] | None = None
    invalidation_complete: Callable[[str, str], bool] | None = None
    media_bucket: str | None = None
    s3: Any = None
    rerender: Callable[[Any, list[str]], Any] | None = None
    preview: Callable[[Any, dict], dict] | None = None   # draws one saved version row as its article, writing nothing (projection/draft_preview.py)
    pending_preview: Callable[[Any, dict], dict] | None = None
    preview_link: Callable[[Any, dict], dict] | None = None   # where a draft is shared before publishing (projection/draft_preview.py ``preview_link``)
    pending_preview_origin: str | None = None
    tenant_id: str | None = None
    clock: Callable[[], str] | None = None


class Refused(Exception):
    """An operation's refusal, answered as ``{"ok": False, "errors": [{"code", "message"}]}``. Nothing was written unless the message says so."""

    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or {}


def _now(services: Services) -> str:
    from .publishing import utc_now_iso

    return services.clock() if services.clock else utc_now_iso()


# ---------------------------------------------------------------------------------------------------------------------------------- the client side

STORY_COMMAND_MUTATION = "mutation StoryCommand($input: AWSJSON!) { storyCommand(input: $input) }"


def call_story_operation(client: Any, name: str, arguments: dict) -> dict:
    """Ask the site's ``storyCommand`` mutation to run one operation. The answer is the operation's: ``{"ok": True, ...}`` or ``{"ok": False, "errors": [...]}``."""
    from .story_provenance import current_provenance
    payload = {"operation": name, "arguments": arguments}
    if current_provenance() is not None:
        payload["provenance"] = current_provenance()
    data = client.graphql(STORY_COMMAND_MUTATION, {"input": json.dumps(payload)})
    response = data.get("storyCommand")
    response = json.loads(response) if isinstance(response, str) else response
    if not isinstance(response, dict):
        raise ValueError("Invalid Story command response.")
    return response


# ---------------------------------------------------------------------------------------------------------------------------------- the server side

def run_story_operation(name: str, arguments: dict, client: Any, caller: Caller, services: Services) -> dict:
    """Run one operation as ``caller``. Every refusal is an answer, never an exception."""
    operation = OPERATIONS.get(name)
    if operation is None:
        return _refusal("unknown-operation", f"There is no Story operation {name!r}.")
    try:
        _validate(operation, arguments)
        result = _RUNNERS[name](client, arguments, caller, services)
    except Refused as error:
        return _refusal(error.code, error.message, error.details)
    except Exception as error:   # noqa: BLE001 - the library's own refusals are ValueErrors and PublishErrors; anything else is the site's
        return _from_exception(error)
    return {"ok": True, **result}


def _refusal(code: str, message: str, details: dict | None = None) -> dict:
    return {"ok": False, "errors": [{"code": code, "message": message[:1000], "line": None}], **({"details": details} if details else {})}


def _from_exception(error: Exception) -> dict:
    from .mcp_story_transaction import MISSING_PICTURE, TOO_MANY_PICTURES
    from .publishing import PublishError

    if isinstance(error, PublishError):
        if error.errors:
            return {"ok": False, "errors": [body_error.to_dict() for body_error in error.errors], **({"details": error.details} if error.details else {})}
        return _refusal(error.code, error.message, error.details)
    if isinstance(error, ValueError):
        text = str(error)
        if text.startswith(STALE_VERSION) or text.startswith("stale_revision"):
            return _refusal(STALE_VERSION, "The Story changed since you read it. Read it again and retry with the new version-id and revision.")
        for code, marker in (("picture-not-stored", MISSING_PICTURE), ("too-many-pictures", TOO_MANY_PICTURES)):
            if text.startswith(marker):
                return _refusal(code, text.split(": ", 1)[1])
        return _refusal("refused", text)
    raise error


def _validate(operation: StoryOperation, arguments: Any) -> None:
    if not isinstance(arguments, dict):
        raise Refused("invalid-input", "The arguments must be an object.")
    allowed = {*operation.schema["required"], *operation.schema["optional"]}
    unknown = sorted(set(arguments) - allowed)
    if unknown:
        raise Refused("invalid-input", f"Unknown argument {unknown[0]!r}. This operation takes: {', '.join(sorted(allowed))}.")
    for name in operation.schema["required"]:
        if name not in arguments:
            raise Refused("invalid-input", f"Missing argument: {name}.")
    for key, value in arguments.items():
        if key in ("dryRun", "undo", "reinstate") and isinstance(value, bool):
            continue
        if not isinstance(value, str) or not value.strip():
            raise Refused("invalid-input", f"Invalid argument: {key} is a non-empty text.")


# ------------------------------------------------------------------------------------------------------------------------------ reading and the guards

def _versions(client: Any, lineage: str) -> list[dict]:
    from .story_reporting import story_versions

    versions = story_versions(client, lineage)
    if not versions:
        raise Refused("not-found", f"Story {lineage!r} was not found.")
    return versions


def _revision_of(row: dict) -> str | None:
    from .command_runner import _revision

    return _revision(row)


def require_current(client: Any, lineage: str, expected_id: str, expected_revision: str | None = None) -> dict:
    """The Story's one current version row, when it is the version (and, when given, the revision) the caller read; else ``stale_version``."""
    from .story_reporting import working_rows

    current = working_rows(_versions(client, lineage))   # a Story never saved has only its first version, written as a draft
    if len(current) != 1 or current[0]["id"] != expected_id or (expected_revision is not None and _revision_of(current[0]) != expected_revision):
        raise Refused(STALE_VERSION, "The Story changed since you read it. Read it again and retry with the new version-id and revision.")
    return current[0]


def _is_published(client: Any, lineage: str) -> dict | None:
    """The published version row, or None. A Story with a PublishedItem but no published version row still counts: the row is a stand-in."""
    from .publishing import published_item_id_for
    from .story_reporting import published_story_version

    live = published_story_version(client, lineage)
    if live is not None:
        return live
    record = client.get_record("PublishedItem", published_item_id_for(lineage))
    return {"id": record.get("sourceItemId") or lineage, "lineageId": lineage} if record is not None else None


def _revision_after(client: Any, item_id: str) -> str | None:
    row = client.get_record("Item", item_id)
    return _revision_of(row) if row else None


def _encode(values: dict) -> dict:
    from boto3.dynamodb.types import TypeSerializer

    serializer = TypeSerializer()

    def safe(value):
        if isinstance(value, float):
            return Decimal(str(value))
        if isinstance(value, list):
            return [safe(item) for item in value]
        if isinstance(value, dict):
            return {key: safe(item) for key, item in value.items()}
        return value
    return {key: serializer.serialize(safe(value)) for key, value in values.items()}


def _stale_if_condition_failed(error: Exception) -> None:
    response = getattr(error, "response", {}) or {}
    reasons = response.get("CancellationReasons", [])
    if response.get("Error", {}).get("Code") == "TransactionCanceledException" and any(reason.get("Code") == "ConditionalCheckFailed" for reason in reasons):
        raise Refused(STALE_VERSION, "The Story changed since you read it. Read it again and retry with the new version-id and revision.") from error


#: The Item fields that are JSON objects, stored as maps.
JSON_ITEM_FIELDS = frozenset({"bodyIr", "metadata", "editorial", "layout"})


def conditional_update_current(services: Services, row: dict, fields: dict) -> None:
    """Change fields of a current version row only while it is still current and still has the ``updatedAt`` the caller read (one conditional DynamoDB write, as
    ``persist_agent_story_version`` does for a new version). A field whose value is None is removed."""
    if not services.item_table or not row.get("updatedAt"):
        raise ValueError("A current version revision and Item table are required.")
    names = {"#state": "versionState", "#updated": "updatedAt", "#tenant": "tenantId"}
    values: dict[str, Any] = {":current": "current", ":draft": "draft", ":expected": row["updatedAt"]}
    sets, removes = [], []
    for index, (key, value) in enumerate(item for item in fields.items() if item[0] != "id"):
        names[f"#f{index}"] = key
        if value is None:
            removes.append(f"#f{index}")
        else:
            # The row holds a JSON field as a map. Its JSON text, stored as it is, reads back as text inside text (AppSync writes the map itself; this write does not go through it).
            values[f":f{index}"] = json.loads(value) if key in JSON_ITEM_FIELDS and isinstance(value, str) else value
            sets.append(f"#f{index} = :f{index}")
    tenant = "attribute_not_exists(#tenant)"
    if services.tenant_id:
        values[":tenant"] = services.tenant_id
        tenant = "#tenant = :tenant"
    expression = " ".join(part for part in (f"SET {', '.join(sets)}" if sets else "", f"REMOVE {', '.join(removes)}" if removes else "") if part)
    from .spime_events import event_put, make_event
    from .story_reporting import STAGE_MOVES_KEY
    from .story_provenance import version_authorship
    moves = json.loads(fields.get("metadata") or "{}").get(STAGE_MOVES_KEY) or []
    move = moves[-1] if moves else {"at": fields["updatedAt"], **version_authorship()}
    event = make_event(tenant_id=services.tenant_id, lineage_id=row["lineageId"], operation_id=move["operationId"], at=move["at"],
                       kind="stage_changed", source_kind="Item", source_id=row["id"], version_id=row["id"], provenance=move.get("provenance"),
                       before={"stage": row.get("stage")}, after={"stage": fields["stage"]})
    try:
        services.dynamodb.transact_write_items(TransactItems=[{"Update": {
            "TableName": services.item_table, "Key": _encode({"id": row["id"]}), "UpdateExpression": expression,
            "ConditionExpression": f"(#state = :current OR #state = :draft) AND #updated = :expected AND {tenant}",
            "ExpressionAttributeNames": names, "ExpressionAttributeValues": _encode(values)}}, event_put(services.activity_table, event)])
    except Exception as error:   # noqa: BLE001
        _stale_if_condition_failed(error)
        raise


def _delete_current(services: Services, row: dict) -> None:
    """The commit point of a delete: the current row goes only while it is still current with the revision the caller read."""
    names = {"#state": "versionState", "#updated": "updatedAt", "#tenant": "tenantId"}
    values: dict[str, Any] = {":current": "current", ":draft": "draft", ":expected": row["updatedAt"]}
    tenant = "attribute_not_exists(#tenant)"
    if services.tenant_id:
        values[":tenant"] = services.tenant_id
        tenant = "#tenant = :tenant"
    try:
        services.dynamodb.transact_write_items(TransactItems=[{"Delete": {
            "TableName": services.item_table, "Key": _encode({"id": row["id"]}),
            "ConditionExpression": f"#updated = :expected AND (#state = :current OR #state = :draft) AND {tenant}",
            "ExpressionAttributeNames": names, "ExpressionAttributeValues": _encode(values)}}])
    except Exception as error:   # noqa: BLE001
        _stale_if_condition_failed(error)
        raise


def retract_relation(client: Any, relation: dict | None, *, actor: str, now: str | None = None) -> dict:
    """Take a current edge back (it becomes ``superseded``); an edge that is absent or not current is ``{"outcome": "absent"}``. See ``reference_links.retract_relation``."""
    from .reference_links import retract_relation as retract

    return retract(client, relation, actor=actor, now=now)


def _rerender(client: Any, services: Services, lineages: list[str]) -> dict:
    """Ask the site to re-render the published Stories whose page changed (no purge). A failure is a warning: the change is saved.

    The re-render runs as a job, so the answer cannot say it worked: it says which re-renders started (with their job keys), which were refused (with the
    reason) and, for every one that started, that it is not confirmed yet and how to ask (``stories page status``)."""
    from .story_rerender import is_published

    published = [lineage for lineage in dict.fromkeys(lineages) if is_published(client, lineage)]
    if not published or services.rerender is None:
        return {"rerender": {"requested": [], "note": "no published page changed" if not published else "this site cannot re-render here"}}
    try:
        answers = services.rerender(client, published)
    except Exception as error:   # noqa: BLE001
        return {"rerender": {"requested": [], "warning": f"The re-render could not be requested ({type(error).__name__}: {str(error)[:200]}). The change is saved; run: papyrus stories page refresh {published[0]}"}}
    answers = list(answers) if isinstance(answers, (list, tuple)) and len(answers) == len(published) else [{}] * len(published)
    jobs, requested, warnings = [], [], []
    for lineage, answer in zip(published, answers):
        answer = answer if isinstance(answer, dict) else {}
        if answer.get("ok") is False:
            error = answer.get("error") or {}
            reason = (error.get("message") or error.get("code") or "the site refused the request") if isinstance(error, dict) else str(error)
            jobs.append({"lineageId": lineage, "state": "failed", "reason": reason})
            warnings.append(f"The change is saved, but the page re-render of {lineage} was not started: {reason}. Run: papyrus stories page refresh {lineage}")
            continue
        key = answer.get("jobKey")
        requested.append(lineage)
        check = f"papyrus stories page status {lineage} --job-key '{key}'" if key else None
        jobs.append({"lineageId": lineage, "state": "started", **({"jobKey": key} if key else {}), **({"check": check} if check else {})})
        warnings.append(f"The page re-render of {lineage} was started but has not been confirmed" + (f" (job {key}). Check how it ended: {check}" if key else " (this site keeps no job records, so it cannot be checked). Run papyrus stories page refresh if the page does not change within about five minutes"))
    return {"rerender": {"requested": requested, "jobs": jobs, "warning": " ".join(warnings), "note": "visible on the site within about five minutes once the re-render ends; nothing was purged"}}


# ------------------------------------------------------------------------------------------------------------------------------------ operations

def _create(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .story_reporting import create_story, link_reference_to_story
    from .story_types import require_story_type

    item_type = require_story_type(arguments["type"], "type") if arguments.get("type") else None
    wanted = [arguments["reference"]] if arguments.get("reference") else []
    if wanted:
        from .story_reporting import current_reference
        from .story_source_dedupe import StoryAlreadyBasedOnSource, ensure_source_unclaimed

        rows = [current_reference(client, reference) for reference in wanted]
        try:
            ensure_source_unclaimed(client, [str(row.get("lineageId") or row["id"]) for row in rows if row], variation=arguments.get("variation") or None)
        except StoryAlreadyBasedOnSource as error:   # before anything is created
            raise Refused("source-has-story", str(error)) from error
    item = create_story(client, title=arguments["title"], section_key=arguments.get("section"), stage=arguments.get("stage") or "idea",
                        summary=arguments.get("summary"), actor=caller.actor, item_type=item_type, now=_now(services))
    lineage = item["lineageId"]
    answer: dict[str, Any] = {"lineageId": lineage, "versionId": item["id"], "revision": _revision_after(client, item["id"]), "newsroomPath": story_newsroom_path(item)}
    if arguments.get("reference"):
        try:
            link = link_reference_to_story(client, lineage, arguments["reference"], role="based_on", actor=caller.actor, story=item)
            answer["reference"] = {"referenceLineageId": link["referenceLineageId"], "role": "based_on", "outcome": link["outcome"]}
        except ValueError as error:   # the Story exists; say which link did not
            answer["reference"] = {"error": str(error)[:300]}
    try:
        from .story_triggers import deliver_from_environment

        answer["triggers"] = deliver_from_environment(client, lineage)
    except Exception as error:   # noqa: BLE001 - a Story is never un-created by its triggers
        answer["triggers"] = {"error": f"{type(error).__name__}: {str(error)[:200]}"}
    return {**answer, **_follow_up(client, lineage)}


def _follow_up(client: Any, lineage: str) -> dict:
    """The Story's checklist brought up to date and the next step, after a write that changes its stage or starts it (never a reason to refuse the write)."""
    from .story_next_commands import follow_up

    try:
        return follow_up(client, lineage)
    except Exception as error:   # noqa: BLE001 - the write has happened; the reminder is advice
        return {"nextSteps": {"error": f"{type(error).__name__}: {str(error)[:200]}"}}


def _front_matter_text(row: dict) -> str | None:
    from .item_front_matter import parse_object

    text = parse_object(row.get("metadata")).get("frontMatterYaml")
    return text if isinstance(text, str) else None


def _merged_front_matter(row: dict, changes: dict[str, str]) -> str | None:
    """The version's YAML front matter with ``title``, ``dek`` or ``blurb`` replaced; keys keep their order."""
    import yaml

    text = _front_matter_text(row)
    loaded = yaml.safe_load(text) if text and text.strip() else {}
    front = dict(loaded) if isinstance(loaded, dict) else {}
    if all(front.get(key) == value for key, value in changes.items()):
        return text
    front.update(changes)
    if "dek" in changes:
        front.pop("deck", None)   # one dek key: the older spelling would be read after `dek`, never instead of it
    return yaml.safe_dump(front, sort_keys=False, allow_unicode=True, width=1000)


def _update(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .editorial_context import find_section
    from .mcp_story_transaction import persist_agent_story_version
    from .story_reporting import save_story_version
    from .story_types import require_story_type

    lineage = arguments["lineageId"]
    fields = {key: arguments[key] for key in ("title", "dek", "blurb", "slug", "section", "type") if arguments.get(key)}
    if not fields:
        raise Refused("invalid-input", "Give at least one of title, dek, blurb, slug, section or type to change.")
    row = require_current(client, lineage, arguments["expectedCurrentVersionId"], arguments["expectedRevision"])
    section = row.get("section")
    if "section" in fields:
        found = find_section(client, fields["section"])
        if not found:
            raise Refused("unknown-section", f"There is no section {fields['section']!r}.")
        section = found["id"]
    overrides: dict[str, Any] = {"section": section}
    if "slug" in fields:
        if not SLUG_PATTERN.match(fields["slug"]):
            raise Refused("invalid-slug", "The slug is lowercase letters, digits and single hyphens (for example my-story-title).")
        clash = next((other for other in client.list_by_index("itemBySlug", fields["slug"])
                      if other.get("section") == section and (other.get("lineageId") or other["id"]) != lineage), None)
        if clash is not None:
            raise Refused("slug-taken", f"The slug {fields['slug']!r} is already used by {clash.get('lineageId') or clash['id']} in this section.")
        overrides["slug"] = fields["slug"]
    item_type = require_story_type(fields["type"], "type") if "type" in fields else None
    front_changes = {key: fields[key] for key in ("title", "dek", "blurb") if key in fields}
    front_matter = _merged_front_matter(row, front_changes) if front_changes else _front_matter_text(row)
    same_text = not front_changes or front_matter == _front_matter_text(row)
    same_address = overrides.get("slug", row.get("slug")) == row.get("slug") and section == row.get("section")
    if same_text and same_address and (item_type is None or item_type == row.get("type")):
        return {"changed": False, "lineageId": lineage, "versionId": row["id"], "revision": _revision_of(row)}
    updated_at = row["updatedAt"]

    def persist(lineage_id: str, current_id: str, record: dict) -> None:
        try:
            persist_agent_story_version(client, services.item_table, services.dynamodb, lineage_id, current_id, updated_at, record,
                                       activity_table=services.activity_table, media_table=services.media_table)
        except ValueError as error:
            if str(error).startswith(STALE_VERSION):
                raise Refused(STALE_VERSION, "The Story changed since you read it. Read it again and retry with the new version-id and revision.") from error
            raise

    record = save_story_version(client, lineage, front_matter_yaml=front_matter, body_markus=row.get("bodyMarkus") or "", actor=caller.actor,
                                change_reason=arguments.get("reason") or "metadata updated", item_type=item_type, overrides=overrides,
                                expected_current_id=row["id"], atomic_persist=persist, now=_now(services))
    published = _is_published(client, lineage)
    answer = {"changed": True, "lineageId": lineage, "versionId": record["id"], "versionNumber": record["versionNumber"], "revision": _revision_after(client, record["id"]),
              "newsroomPath": story_newsroom_path(record)}
    if published and ("slug" in overrides and overrides["slug"] != row.get("slug") or section != row.get("section") or item_type):
        from .story_types import stories_addressed_by_id

        slug_only = section == row.get("section") and not item_type
        if slug_only and stories_addressed_by_id():
            answer["note"] = "This Story is published. Its address is its id, which does not change; the new slug is shown in it once this new version is published, and the old slug keeps working."
        else:
            answer["note"] = "This Story is published. Its address moves only when this new version is published."
    return answer


def _move(client: Any, lineage: str, arguments: dict, caller: Caller, services: Services, stage: str) -> dict:
    from .content_item_lifecycle import require_content_item_stage
    from .story_reporting import move_story_stage

    require_content_item_stage(stage)
    row = require_current(client, lineage, arguments["expectedCurrentVersionId"], arguments["expectedRevision"])
    from .newsroom_process import PITCH_COMMITTED_STAGES

    if (row.get("stage") or "idea") == "idea" and stage in PITCH_COMMITTED_STAGES:   # committing the pitch: the coverage check comes first
        from .story_checklist import require_coverage_recorded

        require_coverage_recorded(client, lineage)
    result = move_story_stage(client, lineage, stage, actor=caller.actor, reason=arguments.get("reason"), now=_now(services),
                              persist=lambda fields: conditional_update_current(services, row, fields))
    answer = {"changed": result["changed"], "from": result["from"], "stage": result["stage"], "lineageId": lineage, "versionId": row["id"]}
    answer["revision"] = _revision_after(client, row["id"])
    if result["changed"]:
        try:
            from .story_triggers import deliver_from_environment

            deliver_from_environment(client, lineage)
        except Exception as error:   # noqa: BLE001 - a stage change is never undone by its triggers
            answer["triggers"] = {"error": f"{type(error).__name__}: {str(error)[:200]}"}
    return {**answer, **_follow_up(client, lineage)}


def _move_stage(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    stage = arguments["stage"]
    if stage in LIFECYCLE_STAGES:
        raise Refused("use-verb", f"Moving a Story to {stage} is its own command: papyrus {LIFECYCLE_STAGES[stage]} {arguments['lineageId']}.")
    return _move(client, arguments["lineageId"], arguments, caller, services, stage)


def _spike(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    lineage = arguments["lineageId"]
    require_current(client, lineage, arguments["expectedCurrentVersionId"], arguments["expectedRevision"])
    live = _is_published(client, lineage)
    if live is not None:
        raise Refused("story-published", f"This Story is published. Unpublish it first: papyrus stories unpublish {lineage} --version-id {live['id']} --reason <why>.")
    return _move(client, lineage, arguments, caller, services, "spiked")


def _retire(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .story_retire import RetireRefused, apply_retire, plan_retire, withdraw_announcements

    lineage = arguments["lineageId"]
    require_current(client, lineage, arguments["expectedCurrentVersionId"], arguments["expectedRevision"])
    try:
        plan = plan_retire(client, lineage, undo=bool(arguments.get("undo")))
    except RetireRefused as error:
        raise Refused("retire-refused", str(error)) from error
    if plan.unchanged:
        return {"unchanged": True, "lineageId": lineage}
    if arguments.get("dryRun"):
        return {"lineageId": lineage, "applied": False, "scheduled": plan.scheduled,
                "changes": [{"label": label, "text": text} for label, text in plan.changes]}
    if plan.scheduled:
        services.schedule(client).clear_through(plan.lineage_id, None)
    republish, plan.republish = plan.republish, False   # the publish below is the site's own publish, with the signed-in session's approval, not apply_retire's bare one
    apply_retire(client, plan, actor=caller.actor, now=_now(services))
    if republish:   # un-retiring the version that was live puts its page back, as stories publish does (the site's approval setting applies to a call with no session)
        published = services.publish({"id": plan.head_id, "async": True}, caller.actor, signed_in_approver(caller))
        print(json.dumps({"event": "papyrus_story_unretired", "lineageId": lineage, "actor": caller.actor, "lane": caller.lane, "reason": arguments.get("reason")}))
        return {key: value for key, value in published.items() if key != "ok"} | {"lineageId": lineage, "versionId": plan.head_id, "republished": True}
    withdraw_announcements(client, lineage, caller.actor)
    answer: dict[str, Any] = {"lineageId": lineage, "unscheduled": plan.scheduled}
    if services.project is not None:
        answer["projection"] = services.project(client, plan.head_id)
    print(json.dumps({"event": "papyrus_story_retired", "lineageId": lineage, "actor": caller.actor, "lane": caller.lane, "reason": arguments.get("reason")}))
    return answer


SIGNED_IN_LANES = ("newsroom-session", "unseparated-session", "cli-session", "mcp-session")   # a person's own sign-in, however it is driven (curation_caller.py)


def signed_in_approver(caller: Caller) -> str | None:
    """Who approves a publish the caller makes: the person at the Newsroom, or the name a CLI or MCP session records (``agent:<sub>`` for an agent's). Nothing for a caller with no
    signed-in session (a lane such as IAM or an unreadable client): an unattended run under the site's agent policy is gated by that policy, never by its own say-so."""
    if caller.lane not in SIGNED_IN_LANES:
        return None
    return caller.person or caller.actor or None


def _publish(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    lineage = arguments["lineageId"]
    row = require_current(client, lineage, arguments["expectedCurrentVersionId"])
    approver = signed_in_approver(caller)   # anyone in a signed-in session approves their own publish, as an editor pressing Publish in the console does
    publish_arguments = {"id": row["id"], "async": True}
    publish_arguments.update({key: arguments[key] for key in ("publicCorrection", "publicEvidenceUrl", "publicEvidenceLabel", "noFactualChange") if key in arguments})
    # A refusal of the gate (approval-required, approval-rejected) is the gate's own words with the review request it filed (publish_gate.py), as is.
    result = services.publish(publish_arguments, caller.actor, approver)
    return {key: value for key, value in result.items() if key != "ok"} | {"lineageId": lineage, "versionId": row["id"]}


def _unpublish(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    lineage = arguments["lineageId"]
    _versions(client, lineage)
    live = _is_published(client, lineage)
    if live is None:
        raise Refused("not-published", f"Story {lineage!r} is not published.")
    if live["id"] != arguments["expectedCurrentVersionId"]:
        raise Refused(STALE_VERSION, f"The published version is {live['id']}; quote that one with --version-id.")
    newer_drafts = sorted(
        (int(row.get("versionNumber") or 0) for row in _versions(client, lineage) if row["id"] != live["id"] and int(row.get("versionNumber") or 0) > int(live.get("versionNumber") or 0)),
    )
    result = services.unpublish({"id": live["id"], "async": True}, caller.actor)
    recorded = _record_takedown(client, live["id"], caller, arguments["reason"], services)
    print(json.dumps({"event": "papyrus_story_unpublished", "lineageId": lineage, "versionId": live["id"], "actor": caller.actor, "lane": caller.lane,
                      "reason": arguments["reason"]}))
    answer = {key: value for key, value in result.items() if key != "ok"} | {"lineageId": lineage, "versionId": live["id"], "tookDownVersionNumber": live.get("versionNumber"),
                                                                              "publicPage": "The public page is now a draft preview, not the published Story.", "takedownRecorded": recorded}
    if newer_drafts:
        answer["note"] = (f"Version {live.get('versionNumber')} was the live one and is now taken down. Newer drafts exist (version {', '.join(str(number) for number in newer_drafts)}); "
                          "preparing, staging or scheduling a revision never needs an unpublish, because the published version keeps serving until a newer one is published. "
                          f"To put the page back, publish the version you want live: papyrus stories publish {lineage}.")
    return answer


TAKEDOWN_KEY = "takedown"


def _record_takedown(client: Any, version_id: str, caller: Caller, reason: str, services: Services) -> bool:
    """Writes who took the version down, through which lane, when and why into its metadata, so the Story itself answers the question next time. Never fails the takedown."""
    from .item_front_matter import metadata_to_change
    from .story_reporting import to_aws_json

    try:
        row = client.get_record("Item", version_id) or {}
        metadata = metadata_to_change(row)
        metadata[TAKEDOWN_KEY] = {"at": _now(services), "by": caller.actor, "lane": caller.lane, "reason": reason}
        client.update_record("Item", {"id": version_id, "metadata": to_aws_json(metadata)})
        return True
    except Exception:   # noqa: BLE001 - the page is already down; the record is advice
        return False


def _settings(client: Any) -> dict:
    from .editorial_checks import GraphQLEditorialStore, settings_from

    return settings_from(GraphQLEditorialStore(execute=client.graphql, tenant_id=getattr(client, "tenant_id", None)))


def _serving(client: Any) -> tuple[dict, Any]:
    from .language_serving import serving_languages

    settings = _settings(client)
    return settings, serving_languages(settings)


def _localize(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .editorial_languages import canonical
    from .localize import desired_state
    from .story_reporting import published_story_version

    lineage = arguments["lineageId"]
    _versions(client, lineage)
    live = published_story_version(client, lineage)
    if live is None:
        raise Refused("not-published", f"Story {lineage!r} is not published. Only a published Story can be translated.")
    settings, serving = _serving(client)
    others = [tag for tag in serving.enabled if tag != serving.primary]
    try:
        language = canonical(arguments["language"])
    except Exception:   # noqa: BLE001 - a tag Humanus has no pack for is not a language the site translates into
        language = arguments["language"]
    if language not in others:
        raise Refused("language-not-enabled", f"{arguments['language']!r} is not a language this site translates into. Enabled: {', '.join(others) or 'none'}.")
    automation = serving.auto.automation if serving.auto else ((settings.get("languages") or {}).get("auto") or {}).get("automation")
    if not automation:
        raise Refused("no-translation-automation", "This site has no translation automation (languages.auto.automation), so nothing would run the translation.")
    publish = bool(serving.auto.publish) if serving.auto else False   # the site's choice, as for a translation requested by a publish: nobody reviews a translation, so a site that publishes clean ones publishes this one too
    record = desired_state.want(client, source=live, language=language, requested_by=caller.actor, automation_id=automation, publish=publish, now=_now(services))
    return {"lineageId": lineage, "language": language, "request": {"id": record["id"], "state": record["state"], "sourceVersionId": record["sourceVersionId"],
                                                                    "sourceVersionNumber": record["sourceVersionNumber"], "automation": automation}}


def _list_localizations(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .authored_editions import current_companion
    from .localize import desired_state
    from .story_reporting import published_story_version

    lineage = arguments["lineageId"]
    _versions(client, lineage)
    live = published_story_version(client, lineage)
    _, serving = _serving(client)
    rows = []
    for language in (tag for tag in serving.enabled if tag != serving.primary):
        request = desired_state.current(client, lineage, language)
        companion = current_companion(client, lineage, language)
        stale = desired_state.stale_reason(request, live) if live else "the Story is not published"
        rows.append({"language": language,
                     "request": {"state": request.get("state"), "sourceVersionNumber": request.get("sourceVersionNumber"), "reason": request.get("reason")} if request else None,
                     "translation": {"lineageId": companion.get("lineageId"), "versionId": companion["id"], "status": companion.get("status")} if companion else None,
                     "upToDate": bool(request and live and stale is None and request.get("state") in desired_state.DONE_STATES
                                      and int(request.get("sourceVersionNumber") or 0) == int(live.get("versionNumber") or 0))})
    return {"lineageId": lineage, "published": live is not None, "languages": rows}


def _preview(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """One saved version of a Story drawn as its article by the site's projector: the Story's working version, or ``version``. Reads and draws; nothing is written."""
    from .projection.draft_preview import PreviewUnavailable
    from .story_reporting import working_rows

    lineage = arguments["lineageId"]
    owned = [row for row in _versions(client, lineage) if (row.get("tenantId") or None) == (getattr(client, "tenant_id", None) or None)]
    if not owned:
        raise Refused("not-found", f"Story {lineage!r} was not found.")
    wanted = arguments.get("version")
    if wanted is None:
        row = (working_rows(owned) or owned)[0]
    else:
        if not wanted.isdigit():
            raise Refused("invalid-input", "Invalid argument: version is a whole number.")
        found = [candidate for candidate in owned if int(candidate.get("versionNumber") or 0) == int(wanted)]
        if not found:
            raise Refused("not-found", f"Version {wanted} of Story {lineage!r} was not found.")
        row = found[0]
    if services.preview is None:
        raise Refused("unavailable", "This site does not draw previews.")
    try:
        drawn = services.preview(client, row)
    except PreviewUnavailable as error:
        raise Refused("unavailable", str(error)) from None
    return {"lineageId": lineage, "versionNumber": int(row.get("versionNumber") or 0), "versionId": row["id"], **drawn}


def _preview_revision(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """Staff-only pinned preview on the production publication, never the public canonical."""
    from .projection.draft_preview import PreviewUnavailable
    from .projection.pending_review import find_pending_review

    review = find_pending_review(client, arguments)
    if not arguments.get("revision"):
        return {"revision": review.revision}
    draw = services.pending_preview
    if draw is None:
        raise Refused("unavailable", "This site does not draw previews.")
    try:
        drawn = draw(client, review.draft)
    except PreviewUnavailable as error:
        raise Refused("unavailable", str(error)) from None
    return {"revision": review.revision, "publishedVersion": review.live["versionNumber"],
            "version": review.draft["versionNumber"], "changes": review.changes() if arguments.get("mode") == "changes" else [], **drawn}


def _preview_link(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """The public address of a Story's draft preview, or why it has none. Reads only."""
    from .projection.draft_preview import PreviewUnavailable
    from .story_reporting import working_rows

    lineage = arguments["lineageId"]
    owned = [row for row in _versions(client, lineage) if (row.get("tenantId") or None) == (getattr(client, "tenant_id", None) or None)]
    if not owned:
        raise Refused("not-found", f"Story {lineage!r} was not found.")
    if "version" in arguments:
        from .projection.pending_review import pending_review_link

        row = next((row for row in owned if str(row.get("versionNumber")) == arguments["version"]), None)
        if not row:
            raise Refused("not-found", "No pending review at this address.")
        return {"lineageId": lineage, **pending_review_link(client, row, services.pending_preview_origin)}
    if services.preview_link is None:
        raise Refused("unavailable", "This site does not make preview links.")
    try:
        return {"lineageId": lineage, **services.preview_link(client, (working_rows(owned) or owned)[0])}
    except PreviewUnavailable as error:
        raise Refused("unavailable", str(error)) from None


def _link_reference(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .story_reporting import link_reference_to_story

    lineage = arguments["lineageId"]
    _versions(client, lineage)
    result = link_reference_to_story(client, lineage, arguments["reference"], role=arguments.get("role"), actor=caller.actor, note=arguments.get("note"),
                                     citation_key=arguments.get("citationKey"), now=_now(services))
    # The Related findings rail shows every linked Reference, so a link changes the public page: ask the site to render it again, as unlink does.
    return {"lineageId": lineage, **result, **_rerender_if(client, services, [lineage], result.get("outcome") in ("created", "updated"))}


def _unlink_reference(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .story_reporting import STORY_REFERENCE_PREDICATE, current_reference

    lineage = arguments["lineageId"]
    _versions(client, lineage)
    reference = current_reference(client, arguments["reference"])
    wanted = {arguments["reference"], *( [reference.get("lineageId"), reference["id"]] if reference else [])}
    relation = next((row for row in client.list_by_index("semanticRelationsBySubjectState", f"item#{lineage}#current")
                     if row.get("predicate") == STORY_REFERENCE_PREDICATE and row.get("objectKind") == "reference"
                     and (row.get("objectLineageId") in wanted or row.get("objectId") in wanted)), None)
    done = retract_relation(client, relation, actor=caller.actor, now=_now(services))
    return {"lineageId": lineage, "reference": arguments["reference"], "outcome": done["outcome"], **_rerender_if(client, services, [lineage], done["outcome"] == "retracted")}


def _rerender_if(client: Any, services: Services, lineages: list[str], changed: bool) -> dict:
    return _rerender(client, services, lineages) if changed else {}


def _provenance(caller: Caller) -> str:
    return "derived" if caller.lane == "mcp-session" else "human"


def _link_concept(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .concept_tags import tag_with_concepts

    lineage = arguments["lineageId"]
    _versions(client, lineage)
    result = tag_with_concepts(client, "story", lineage, [arguments["concept"]], actor=caller.actor, provenance=_provenance(caller), note=arguments.get("note"),
                               publish_page=_page_publisher(client, caller, services),
                               reinstate=bool(arguments.get("reinstate")))
    wrote = any(row.get("outcome") == "write" for row in result["concepts"])
    return {"lineageId": lineage, "concepts": result["concepts"], **_rerender_if(client, services, [lineage], wrote)}


def _page_publisher(client: Any, caller: Caller, services: Services):
    """What a tag calls to give a page-less Concept its page: the site's own publish, or nothing where this process cannot publish."""
    from .concept_pages import publish_concept_page

    if services.publish is None:
        return None
    return lambda node: publish_concept_page(client, node, actor=caller.actor, publish=services.publish)


def _concept_publish_page(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .concept_tags import resolve_concept_exact
    from .concept_pages import publish_concept_page

    if services.publish is None:
        raise Refused("unavailable", "This site cannot publish pages from here.")
    try:
        node = resolve_concept_exact(client, arguments["concept"])
        return {"concept": node.get("nodeKey"), **publish_concept_page(client, node, actor=caller.actor, publish=services.publish)}
    except ValueError as error:
        raise Refused("refused", str(error)) from None


def _lineage_of(node: dict) -> str:
    return str(node.get("lineageId") or node["id"])


def _concept_create(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """Create an accepted Concept of any kind (person, organization, ...), or find the one that has the name, with its other names and its description.
    The same plan as the operator command ``add_plan`` (the site holds the rights an editor's token lacks), checked against the Concepts that answer to the names given, found through the indexes: exact, leading-article and shared-key duplicates, alias clashes and cross-kind ambiguity, and the fuzzy rules (acronym, surname, containment) through the match keys of ``concept_match_keys`` (``ConceptMatchKey`` rows). No whole-table read."""
    from .concept_candidates import candidates_for_create, find_current_node
    from .concept_match_keys import record_distinct
    from .knowledge_snapshot.actors import make_actor
    from .knowledge_snapshot.entity_add import add_plan
    from .knowledge_snapshot.entity_review import EntityReviewError, describe_patches
    from .knowledge_snapshot.review_writes import migration_changes
    from .records import apply_record_changes

    now = _now(services)
    who = make_actor(arguments.get("actorKind") or "ai", arguments.get("actorName"), now[:10])
    aliases = [part for part in str(arguments.get("aliases") or "").split(";") if part.strip()]
    try:
        names = [arguments["name"], *aliases]
        distinct = [_lineage_of(find_current_node(client, key.strip())) for key in str(arguments.get("distinctFrom") or "").split(";") if key.strip()]
        plan = add_plan(arguments["kind"], arguments["name"], aliases, candidates_for_create(client, arguments["kind"], arguments["name"], names), actor=who, now=now, distinct_from=distinct)
        if plan.created and distinct:
            record_distinct(client, arguments["kind"], arguments["name"], distinct, now=now)
        apply_record_changes(client, migration_changes(client, plan.records, plan.patches))
        node = dict(client.get_record("SemanticNode", plan.node["id"]) or plan.node)
        description = str(arguments.get("description") or "").strip()
        if description:
            apply_record_changes(client, migration_changes(client, [], describe_patches(node, description, actor=who, now=now)))
            node = dict(client.get_record("SemanticNode", node["id"]) or node)
    except EntityReviewError as error:
        raise Refused("refused", str(error)) from None
    return {"concept": {"nodeKey": node.get("nodeKey"), "name": node.get("displayName"), "kind": node.get("nodeKind"), "aliases": node.get("aliases") or [], "description": node.get("description")},
            "created": plan.created, "ambiguous": [{"name": item.name, "also": [str(other.get("nodeKey")) for other in item.others]} for item in plan.ambiguities]}


def _unlink_concept(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .concept_tags import retract_concept_tag

    lineage = arguments["lineageId"]
    _versions(client, lineage)
    result = retract_concept_tag(client, "story", lineage, arguments["concept"], note=None, actor=caller.actor, now=_now(services))
    return {"lineageId": lineage, "concept": result["concept"], **_rerender_if(client, services, [lineage], result["concept"]["outcome"] == "retracted")}


def _link_story(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .story_links import link_story_set, resolve_link_targets

    story, others = resolve_link_targets(client, arguments["lineageId"], [arguments["to"]])
    rows = link_story_set(client, story, others, actor=caller.actor, provenance=_provenance(caller), note=arguments.get("note"), apply=True, reinstate=bool(arguments.get("reinstate")))
    lineage = story.get("lineageId") or story["id"]
    changed = [lineage, *(row["lineageId"] for row in rows if row["outcome"] == "write")] if any(row["outcome"] == "write" for row in rows) else []
    return {"lineageId": lineage, "links": rows, **_rerender_if(client, services, changed, bool(changed))}


def _unlink_story(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .story_links import resolve_story, story_link_relation_id

    story, other = resolve_story(client, arguments["lineageId"]), resolve_story(client, arguments["to"])
    lineage, other_lineage = story.get("lineageId") or story["id"], other.get("lineageId") or other["id"]
    relation = client.get_record("SemanticRelation", story_link_relation_id(lineage, other_lineage))
    done = retract_relation(client, relation, actor=caller.actor, now=_now(services))
    return {"lineageId": lineage, "to": other_lineage, "outcome": done["outcome"], **_rerender_if(client, services, [lineage, other_lineage], done["outcome"] == "retracted")}


# ----------------------------------------------------------------------------------------------------------------------------------------- delete

def _list_keys(s3: Any, bucket: str, prefix: str) -> list[str]:
    keys: list[str] = []
    token = None
    while True:
        page = s3.list_objects_v2(Bucket=bucket, Prefix=prefix, **({"ContinuationToken": token} if token else {}))
        keys.extend(entry["Key"] for entry in page.get("Contents") or [])
        token = page.get("NextContinuationToken") if page.get("IsTruncated") else None
        if not token:
            return keys


def _delete_keys(s3: Any, bucket: str, keys: list[str]) -> int:
    deleted = 0
    for start in range(0, len(keys), 1000):
        chunk = keys[start:start + 1000]
        answer = s3.delete_objects(Bucket=bucket, Delete={"Objects": [{"Key": key} for key in chunk], "Quiet": False})
        if answer.get("Errors"):
            raise ValueError(f"{len(answer['Errors'])} stored files could not be deleted: {answer['Errors'][0].get('Key')}.")
        deleted += len(answer.get("Deleted") or chunk)
    return deleted


def _delete(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    from .authored_editions import current_companion
    from .localize import desired_state
    from .model_attachments import attachment_safe_id
    from .search_document_hooks import story_removed
    from .story_checklist import INDEX as CHECKLIST_INDEX, SUB_TASK_TYPE

    lineage = arguments["lineageId"]
    versions = _versions(client, lineage)                                                                       # 1
    row = require_current(client, lineage, arguments["expectedCurrentVersionId"], arguments["expectedRevision"])   # 2
    live = _is_published(client, lineage)                                                                       # 3
    if live is not None:
        raise Refused("story-published", f"This Story is published. Unpublish it first: papyrus stories unpublish {lineage} --version-id {live['id']} --reason <why>.")
    _, serving = _serving(client)
    translations = []                                                                                           # 4
    for language in (tag for tag in serving.enabled if tag != serving.primary):
        companion = current_companion(client, lineage, language)
        if companion is not None:
            translations.append(companion["id"])
    if translations:
        raise Refused("has-translations", f"This Story has translations: {', '.join(translations)}. Delete or unpublish those first.", {"translations": translations})
    reason = (arguments.get("reason") or "").strip()                                                            # 5
    if not reason:
        raise Refused("missing-reason", "Say why the Story is deleted (--reason).")
    version_ids = [version["id"] for version in versions]
    at = _now(services)
    audit = {"lineageId": lineage, "title": row.get("headline") or row.get("title"), "actor": caller.actor, "person": caller.person, "lane": caller.lane,
             "reason": reason, "at": at, "versionIds": version_ids}
    audit_key = f"{AUDIT_PREFIX}/{lineage}/{at}.json"
    try:                                                                                                        # 6: the record first; if it cannot be kept, nothing is deleted
        if not services.media_bucket or services.s3 is None:
            raise ValueError("no media bucket is configured for the audit record")
        services.s3.put_object(Bucket=services.media_bucket, Key=audit_key, Body=json.dumps(audit, ensure_ascii=False).encode("utf-8"), ContentType="application/json")
    except Exception as error:   # noqa: BLE001
        raise Refused("audit-failed", f"The deletion could not be recorded, so nothing was deleted ({type(error).__name__}: {str(error)[:200]}).") from error
    print(json.dumps({"event": "papyrus_story_deleted", **audit, "audit": audit_key}))
    unscheduled = services.schedule(client).clear_through(lineage, None) if services.schedule else []           # a schedule must not outlive its Story
    _delete_current(services, row)                                                                              # 7: the commit point
    counts: dict[str, int] = {"versions": 1}
    for version in versions:                                                                                    # 8
        if version["id"] != row["id"]:
            client.delete_record("Item", version["id"])
            counts["versions"] += 1
    steps = [step for step in client.list_by_index(CHECKLIST_INDEX, lineage) if step.get("type") == SUB_TASK_TYPE]
    for step in steps:
        client.delete_record("Item", step["id"])
    counts["checklistSteps"] = len(steps)
    media = [asset for version_id in version_ids for asset in client.list_by_index("mediaAssetsByItemAndSortKey", version_id)]
    for asset in media:
        client.delete_record("MediaAsset", asset["id"])
    counts["mediaAssets"] = len(media)
    owners = [*version_ids, lineage]
    attachments = {attachment["id"]: attachment for owner in owners for attachment in client.list_by_index("modelAttachmentsByOwnerRoleAndSortKey", owner)}
    for attachment_id in attachments:
        client.delete_record("ModelAttachment", attachment_id)
    counts["attachments"] = len(attachments)
    payloads = [key for owner in owners for key in _list_keys(services.s3, services.media_bucket, f"newsroom/payloads/item/{attachment_safe_id(owner)}/")]
    counts["payloadFiles"] = _delete_keys(services.s3, services.media_bucket, payloads) if payloads else 0
    relations: dict[str, dict] = {}
    for state in RELATION_STATES:
        key = f"item#{lineage}#{state}"
        for found in (*client.list_semantic_relations_by_subject_state(key), *client.list_semantic_relations_by_object_state(key)):
            relations[found["id"]] = found
    for relation_id in relations:
        client.delete_record("SemanticRelation", relation_id)
    counts["relations"] = len(relations)
    requests = [found for language in (tag for tag in serving.enabled if tag != serving.primary) if (found := desired_state.current(client, lineage, language))]
    for found in requests:
        client.delete_record("LocalizationRequest", found["id"])
    counts["localizationRequests"] = len(requests)
    counts["schedules"] = len(unscheduled)
    projection = services.project(client, row["id"]) if services.project else {}                                # 9
    search = story_removed(client, lineage)                                                                     # 10
    return {"lineageId": lineage, "deleted": counts, "projection": projection, "searchDocument": search, "audit": {"bucket": services.media_bucket, "key": audit_key}}   # 11


from .spime_suppression import suppress_history


def _citation_version(client: Any, lineage: str, version: Any) -> dict:
    from .story_reporting import current_story_version

    rows = _versions(client, lineage)
    if version is None:
        return current_story_version(client, lineage)
    found = next((row for row in rows if int(row.get("versionNumber") or 0) == int(version)), None)
    if found is None:
        raise Refused("not-found", f"Story {lineage!r} has no version {version}.")
    return found


def _citation_worklist(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """The citation check's worklist for a version as data: each cited source and passage with its answers empty, and the digest that ties answers to this text."""
    from .story_citation_check import carried_record, story_version_facts, worklist

    lineage = arguments["lineageId"]
    row = _citation_version(client, lineage, arguments.get("version"))
    metadata, entries, body, number = story_version_facts(row)
    return worklist(lineage=lineage, version_id=row["id"], version_number=number, body=body, entries=entries, carried=carried_record(metadata))


def _record_citation_check(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """Check the answers against the version's text and its sources, and record the check on the version and close the fact-check step only when every one holds.
    The answers are the filled-in worklist, as JSON (or YAML) text in ``answers``. Code proves each quoted line is in the source as read."""
    import yaml

    from .story_checklist import ACTOR_AGENT, ACTOR_PERSON
    from .story_citation_check import CitationCheckError, check_and_record

    lineage = arguments["lineageId"]
    try:
        answers = yaml.safe_load(arguments["answers"]) if isinstance(arguments["answers"], str) else arguments["answers"]
    except yaml.YAMLError as error:
        raise Refused("invalid-input", f"The answers are not valid JSON or YAML: {error}") from error
    if not isinstance(answers, dict):
        raise Refused("invalid-input", "The answers must be the worklist with its answers filled in (an object).")
    row = _citation_version(client, lineage, arguments.get("version"))
    actor = {"kind": ACTOR_PERSON if caller.person else ACTOR_AGENT, "label": caller.actor}
    try:
        outcome, step = check_and_record(client, lineage, row, answers, actor=actor, checked_at=_now(services))
    except CitationCheckError as error:
        raise Refused("invalid-input", str(error)) from error
    number = int(row.get("versionNumber") or 1)
    if not outcome.passed:
        lines = "\n".join("\t".join(["finding", finding["scope"], finding["check"], finding["message"]]) for finding in outcome.findings)
        raise Refused("citation-check-not-passed", f"The citation check of version {number} did not pass: {len(outcome.findings)} findings, nothing recorded. "
                      f"Fix or cut each claim named, or answer what is missing, and record again.\n{lines}", {"findings": outcome.findings})
    return {"lineageId": lineage, "versionNumber": number, "passed": True, "findings": [], "step": step}


def _refresh_tweets(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """Fetch the embedded X posts again (every one, or the post ``post``) and save the Story's next version with the new snapshots; a post that cannot be
    fetched keeps the snapshot it had. Nothing is saved when no snapshot changed."""
    from .markus_renderer.tweet import post_id_of
    from .publishing import PublishError, with_tweet_snapshots
    from .story_reporting import save_story_version
    from .tweet_snapshot import embedded_post_warnings, embedded_posts

    lineage = arguments["lineageId"]
    row = _citation_version(client, lineage, None)
    body, front_matter = row.get("bodyMarkus") or "", _front_matter_text(row)
    posts = embedded_posts(body)
    if not posts:
        raise Refused("no-embedded-posts", "This Story embeds no X post (::tweet).")
    wanted = str(arguments.get("post") or "").strip()
    if wanted:
        wanted = post_id_of(wanted) or wanted   # an address is accepted as well as an id
        if wanted not in {post.post_id for post in posts}:
            raise Refused("unknown-post", f"This Story does not embed the post {wanted}. It embeds: {', '.join(post.post_id for post in posts)}.")
    refreshed = with_tweet_snapshots(front_matter, body, None, refresh={wanted} if wanted else {"*"}, language=row.get("language"))
    warnings = embedded_post_warnings(refreshed, body, row.get("language"))
    from .tweet_translation import LAST_FAILURE_REASONS

    reasons = LAST_FAILURE_REASONS.get()
    for warning in warnings:
        post_id = next((post.post_id for post in posts if post.post_id in warning["message"]), None)
        if warning["code"] == "tweet-translation-missing" and post_id in reasons:
            warning["message"] += f" Why: {reasons[post_id]}."
    said = {"warnings": warnings} if warnings else {}
    if refreshed == front_matter:
        return {**said, "changed": False, "lineageId": lineage, "versionId": row["id"], "posts": [post.post_id for post in posts],
                "note": "Nothing changed: the posts could not be fetched again, or they read the same."}
    try:
        saved = save_story_version(client, lineage, front_matter_yaml=refreshed, body_markus=body, actor=caller.actor, change_reason="refreshed the embedded X posts")
    except (ValueError, PublishError) as error:
        raise Refused("story-not-saved", str(error)) from error
    return {**said, "changed": True, "lineageId": lineage, "versionId": saved["id"], "versionNumber": saved.get("versionNumber"), "posts": [wanted] if wanted else [post.post_id for post in posts]}


def _apply_research_packet(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """Apply a finished research packet to its Assignment's Story, as ``assignments apply-research-packet`` always did. The Message and the relation it writes are the site function's
    to write, so a signed-in editor's session (a person's, or an agent working in it) asks here; the editor check is the function's (``_require_agent_staff``)."""
    import contextlib
    import io

    from .assignments_workflow import apply_research_packet

    lineage = arguments["lineageId"]
    _versions(client, lineage)
    assignment = client.get_record("Assignment", arguments["assignment"])
    if not assignment:
        raise Refused("not-found", f"Assignment {arguments['assignment']!r} was not found.")
    if str(assignment.get("itemLineageId") or "") != lineage:
        raise Refused("refused", f"Assignment {arguments['assignment']!r} is not work on Story {lineage!r}.")
    try:
        packet = json.loads(arguments["research"])
    except ValueError as error:
        raise Refused("invalid-input", "research must be the packet as JSON text.") from error
    if not isinstance(packet, dict):
        raise Refused("invalid-input", "research must be one JSON object, the packet.")
    options = {"assignment": arguments["assignment"], "research-json": json.dumps(packet), "actor-label": caller.actor}   # JSON text, so nothing is read from a file path
    if arguments.get("researchMode"):
        options["research-mode"] = arguments["researchMode"]
    if arguments.get("dryRun"):
        options["dry-run"] = True
    with contextlib.redirect_stdout(io.StringIO()):
        result = apply_research_packet(client, options)
    print(json.dumps({"event": "papyrus_research_packet_applied", "lineageId": lineage, "assignment": arguments["assignment"], "actor": caller.actor, "lane": caller.lane}))
    return {"lineageId": lineage, **result}


def _concept_structure_result(run: Callable[[], dict]) -> dict:
    from .concept_structure import ConceptStructureError

    try:
        return run()
    except ConceptStructureError as error:
        raise Refused("stale_version" if str(error).startswith("The Concept changed") else "refused", str(error)) from None


def _merge_concepts(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """Merge a duplicate Concept into the one that stays, as ``knowledge concepts merge`` always did. It retires a node and moves its links, which only the site's function may write, so a
    signed-in editor's session (a person's, or an agent working in it) asks here; the editor check is the function's. The Concept graph is written as the site's, never as the caller."""
    from .concept_structure import merge_concepts

    result = _concept_structure_result(lambda: merge_concepts(client, arguments["duplicate"], arguments["into"], arguments["expectedRevision"], dry_run=bool(arguments.get("dryRun")),
                                                              actor_kind="human"))
    print(json.dumps({"event": "papyrus_concepts_merged", "duplicate": result["duplicate"], "into": result["into"], "dryRun": result["dryRun"], "actor": caller.actor, "lane": caller.lane}))
    return result


def _change_concept_kind(client: Any, arguments: dict, caller: Caller, services: Services) -> dict:
    """Give a Concept another kind, as ``knowledge concepts change-kind`` always did; the site's function writes it for a signed-in editor's session."""
    from .concept_structure import change_concept_kind

    result = _concept_structure_result(lambda: change_concept_kind(client, arguments["concept"], arguments["kind"], dry_run=bool(arguments.get("dryRun")),
                                                                  actor_kind="human"))
    print(json.dumps({"event": "papyrus_concept_kind_changed", "concept": result["concept"], "newKey": result["newKey"], "dryRun": result["dryRun"], "actor": caller.actor, "lane": caller.lane}))
    return result


_RUNNERS: dict[str, Callable[[Any, dict, Caller, Services], dict]] = {
    "merge_concepts": _merge_concepts,
    "change_concept_kind": _change_concept_kind,
    "apply_research_packet": _apply_research_packet,
    "suppress_history": suppress_history,
    "create": _create, "update": _update, "move_stage": _move_stage, "spike": _spike, "retire": _retire, "delete": _delete, "publish": _publish,
    "unpublish": _unpublish, "localize": _localize, "list_localizations": _list_localizations, "preview": _preview, "preview_link": _preview_link, "preview_revision": _preview_revision, "link_reference": _link_reference,
    "unlink_reference": _unlink_reference, "link_concept": _link_concept, "unlink_concept": _unlink_concept, "concept_publish_page": _concept_publish_page, "concept_create": _concept_create, "link_story": _link_story,
    "unlink_story": _unlink_story, "citation_worklist": _citation_worklist, "record_citation_check": _record_citation_check,
    "refresh_tweets": _refresh_tweets,
}
