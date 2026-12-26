"""The image-service function: ``imageRead`` and ``imageWrite``, the one door to the image operations (PPY-6e05fd; design sections 3.2 and 5), and
``guidelinesRead`` and ``guidelinesWrite``, the same door for the guideline operations (PPY-8d41d7).

AppSync checks that the caller is signed in and in the editor or admin group before this function runs, and hands it the verified identity. The function
repeats the check (a caller outside the staff groups is refused), takes who is asking from that identity and never from the input, and runs the operation
with the same handlers the command line uses. It reaches the site's own data with its role, as the other core functions do; it writes only what an
operation says it writes (today: new versions of the visual style profile), recording the caller's name on them.

* ``imageRead(op, input)`` runs an operation that only reads; ``imageWrite(op, input, requestId)`` runs one that writes or spends. The wrong door is refused.
  ``guidelinesRead`` and ``guidelinesWrite`` do the same for the ``guidelines_*`` operations, and each family refuses the other's operations. Editors and admins
  read guidelines; saving is the handler's rule (an admin), because the group check at the door cannot tell the two apart.
* ``requestId`` makes a write safe to repeat: the same id from the same person gives the first answer.
* ``actorKind`` may declare the caller an agent. A declaration can only make a call stricter (an agent may not change a binding constraint); it cannot
  claim to be a person, because everyone is one by default. It rests on agents labelling themselves (design section 3.6).
Errors are the shared envelope (``{"ok": false, "error": {...}}``), never a stack trace; the cause of an unexpected failure goes to the log by type only.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Callable

from .appsync_event import NoOperation, operation_name
from .images.handlers import Caller, error_envelope, execute
from .images.operations import operation
from .images.profile_handlers import SECTION_STYLE_FIELD, with_client
from .guidelines.handlers import with_client as guidelines_with_client
from .guidelines.s3_files import S3DocumentFiles
from .staff_groups import claim_groups, has_editor_rights
from .bundled_settings import load_bundled_environment

load_bundled_environment()  # the site's settings travel in the bundle, not the 4 KB Lambda environment (bundled_settings.py)

LOG = logging.getLogger(__name__)
DOORS = {"imageRead": ("read",), "imageWrite": ("write", "spend"), "guidelinesRead": ("read",), "guidelinesWrite": ("write",), "announcementsRead": ("read",),
         "announcementsWrite": ("write",), "topicsWrite": ("write",)}
DOOR_GROUP = {"imageRead": "images", "imageWrite": "images", "guidelinesRead": "guidelines", "guidelinesWrite": "guidelines", "announcementsRead": "announcements",
              "announcementsWrite": "announcements", "topicsWrite": "topics"}
DOOR_FOR = {("images", True): "imageRead", ("images", False): "imageWrite", ("guidelines", True): "guidelinesRead", ("guidelines", False): "guidelinesWrite",
            ("announcements", True): "announcementsRead", ("announcements", False): "announcementsWrite"}
WRITE_DOORS = ("imageWrite", "guidelinesWrite", "announcementsWrite", "topicsWrite")
# Reuse the staff doors. This explicit map cannot dispatch a paid search or
# any operation outside private opportunity review.
OPPORTUNITY_REVIEW_DOORS = {
    "opportunities_inbox": ("announcementsRead", "opportunitiesInbox"),
    "opportunities_decide": ("announcementsWrite", "opportunitiesDecide"),
}


def _invoke_opportunity_review(env, field, identity, payload):
    import boto3
    target = env.get("OPPORTUNITIES_HANDLER")
    if not target:
        return {"ok": False, "error": "opportunity_inbox_unavailable", "message": "The inbox is not configured on this site."}
    event = {"fieldName": field, "identity": identity, "arguments": {"input": payload}}
    answer = boto3.client("lambda").invoke(FunctionName=target, InvocationType="RequestResponse",
                                            Payload=json.dumps(event).encode())
    if answer.get("FunctionError"):
        raise RuntimeError("Opportunity review failed")
    return json.loads(answer["Payload"].read())


def _opportunity_review(door, name, arguments, identity, dispatch):
    expected, field = OPPORTUNITY_REVIEW_DOORS[name]
    if door != expected:
        return {"ok": False, "error": "invalid_input", "message": "Use the matching editor review action."}
    if door == "announcementsWrite":
        request_id = arguments.get("requestId")
        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 128:
            return {"ok": False, "error": "invalid_input", "message": "A review request ID is required."}
    try:
        payload = _arguments(arguments.get("input"))
        if not isinstance(payload, dict):
            raise ValueError()
    except ValueError:
        return {"ok": False, "error": "invalid_input", "message": "Use a JSON object for review input."}
    try:
        return dispatch(field, identity, payload)
    except Exception as error:
        LOG.error("opportunities review unavailable: %s", type(error).__name__)
        return {"ok": False, "error": "opportunity_inbox_unavailable", "message": "The newsroom inbox is unavailable."}



def announcement_write_door_operations() -> tuple[str, ...]:
    from .announcements.learned_door import WRITE_OPERATIONS as LEARNED_WRITE_OPERATIONS
    from .announcements.review_handlers import DOOR_WRITE_OPERATIONS

    return (*DOOR_WRITE_OPERATIONS, *LEARNED_WRITE_OPERATIONS)


PICTURE_OPERATIONS = ("image_candidate_add",)


def _declared(payload: Any) -> tuple[Any, str, dict | None]:
    """The input without the reserved ``declared`` entry, and what the caller said it came through and which agent it is (images/image_function.py). Labels only: who is asking comes from the identity."""
    from .images.image_function import DECLARED_KEY, THROUGH
    from .story_provenance import AI_FIELDS

    if not isinstance(payload, dict):
        return payload, "", None
    rest = dict(payload)
    declared = rest.pop(DECLARED_KEY, None)
    declared = declared if isinstance(declared, dict) else {}
    provenance = declared.get("provenance")
    kept = {key: str(provenance[key])[:100] for key in ("actorKind", *AI_FIELDS) if isinstance(provenance, dict) and isinstance(provenance.get(key), str)}
    return rest, declared.get("through") if declared.get("through") in THROUGH else "", kept or None


def _run_picture_operation(name: str, payload: Any, caller: Caller, client: Any, files: Any, fetcher: Any) -> dict:
    from dataclasses import replace

    from .images.candidate_store import ItemCandidateStore
    from .images.uploads import PictureUploads
    from .story_provenance import editing_as

    payload, through, provenance = _declared(payload)
    store = ItemCandidateStore(client, files)
    handlers = {"image_candidate_add": PictureUploads(client, store, guideline_files=files, fetcher=fetcher).candidate_add}
    with editing_as(provenance):
        return execute(name, payload, replace(caller, through=through), handlers)


def default_client_factory(env: Any) -> Callable[[], Any]:
    def factory():
        os.environ.setdefault("PAPYRUS_GRAPHQL_AUTH", "iam")   # the function's own role signs the call
        from .graphql_authoring import PapyrusGraphQLAuthoringClient
        return PapyrusGraphQLAuthoringClient(endpoint=env.get("PAPYRUS_GRAPHQL_ENDPOINT"))
    return factory


def caller_from_identity(identity: dict, *, actor_kind: str | None = None, request_id: str | None = None) -> Caller:
    claims = identity.get("claims") or {}
    groups = [group.lower() for group in claim_groups(identity.get("groups") if identity.get("groups") is not None else claims.get("cognito:groups"))]
    subject = str(claims.get("name") or claims.get("email") or identity.get("username") or "").strip()[:100]
    return Caller(kind="agent" if actor_kind == "agent" else "person", subject=subject, is_admin="admin" in groups, request_id=request_id)


def _arguments(raw: Any) -> Any:
    if isinstance(raw, str):
        return json.loads(raw) if raw.strip() else {}
    return raw if raw is not None else {}


def site_delivery_timers(env: Any) -> Any:
    """The site's follow-up timers for its Deliveries, named by this function's environment (amplify/functions/image-service/wire.ts), so a person's change through the
    announcements write door moves a Delivery's timer with its due time (PPY-e2829f). None where the site is not named: the old timer then fires once and does nothing,
    and the new time is shown as Overdue (overdue.py)."""
    from .announcements.delivery_timers import DeliveryTimers
    from .follow_up_timers import SiteNotNamed

    try:
        return DeliveryTimers.from_environment(env, appsync_endpoint=str(env.get("PAPYRUS_GRAPHQL_ENDPOINT") or ""))
    except SiteNotNamed as missing:
        LOG.warning("announcements write door without follow-up timers: %s", missing)
        return None


APPLY_OPERATION_NAMES = ("image_apply", "image_unapply", "image_story_save")
# What the apply operations record as the way in. A site whose web, CLI and console sign in with one client ("unseparated-session", as Anthus is deployed) cannot tell the three
# apart, so it is recorded honestly as "signed-in" (as category-action's via-note does). The lanes only separate who may approve a publish; applying never publishes, so an
# editor's session on any client may apply, and who acted is the verified declaration.
APPLY_THROUGH = {"cli-session": "cli", "mcp-session": "mcp", "newsroom-session": "newsroom", "unseparated-session": "signed-in"}


def _apply_operation(name: str, payload: Any, identity: dict, caller: Caller, env: Any, client: Any, files: Any, apply_collaborators: dict) -> dict:
    """``image_apply``, ``image_unapply`` and ``image_story_save``: run with this function's own rights for the person the token names. Who they are and through what (the command line, the hosted tools or the
    newsroom) is read from the token's sign-in client, and the declared provenance is verified against it, exactly as a Story save's is."""
    from dataclasses import replace

    from .curation_caller import classify_caller
    from .images.apply_server import apply_handlers_for_function
    from .story_provenance import editing_as, verified_declaration

    lane = classify_caller(identity, env)
    through = APPLY_THROUGH.get(lane.lane)
    if through is None or not isinstance(payload, dict):
        return error_envelope(name, "not_authorized", "This sign-in is not one that may put a picture on a Story.")
    try:
        actor = verified_declaration(payload.pop("provenance", None), lane=lane.lane, subject=lane.sub, client=client)
    except ValueError as problem:
        return error_envelope(name, "invalid_input", str(problem), details={"path": "provenance"})
    handlers = apply_handlers_for_function(client, files, env, **apply_collaborators)
    with editing_as(actor):
        return execute(name, payload, replace(caller, kind="agent" if actor["actorKind"] == "agent" else "person", through=through), handlers)


def handle(event: dict, *, env: Any = None, client_factory: Callable[[], Any] | None = None, files_factory: Callable[[Any], Any] | None = None,
           delivery_files_factory: Callable[[Any], Any] | None = None, delivery_timers_factory: Callable[[], Any] | None = None,
           opportunity_dispatch: Callable[..., Any] | None = None, picture_fetcher: Any = None, apply_collaborators: dict | None = None,
           issue_persist: Callable[..., None] | None = None) -> dict:
    """AppSync resolver entry for the four door fields. Returns the envelope as the field's JSON.

    ``files_factory(client)`` supplies where guideline documents are kept (S3 by default); tests pass an in-memory one. ``apply_collaborators`` gives tests the media placer and the Story
    versions apply writes with (by default the site's media bucket and Story table named by this function's environment). ``delivery_timers_factory()`` supplies the site's
    follow-up timers for the announcements write door: by default the ones this function's environment names, and none when a test gives its own client. ``issue_persist`` is a spec's in-memory
    write of an issue Story's next version (the real one is ``issue_story_door.through_graphql``: the site's issueStorySave mutation)."""
    env = os.environ if env is None else env
    identity = event.get("identity") or {}
    claims = identity.get("claims") or {}
    groups = identity.get("groups") if identity.get("groups") is not None else claims.get("cognito:groups")
    arguments = event.get("arguments") or {}
    name = arguments.get("op")
    try:
        door = operation_name(event)
    except NoOperation as error:
        return error_envelope(str(name), "invalid_input", str(error))
    if door not in DOORS or not isinstance(name, str):
        return error_envelope(str(name), "invalid_input", "Give an op, through imageRead, imageWrite, guidelinesRead, guidelinesWrite, announcementsRead, announcementsWrite or topicsWrite.", details={"path": "op"})
    if not has_editor_rights(groups):
        return error_envelope(name, "not_authorized")
    if door == "topicsWrite":   # a signed-in session records a topic analysis and places pending References: it gets an upload address for one object (topic_write_door.py)
        from . import topic_write_door

        if name != topic_write_door.OPERATION:
            return error_envelope(name, "invalid_input", f"{name} is not run through topicsWrite: it gives an upload address for one topic object ({topic_write_door.OPERATION}).", details={"path": "op"})
        try:
            return topic_write_door.handle(_arguments(arguments.get("input")), env)
        except Exception as error:   # the browser gets a state; the cause goes to the log
            LOG.error("topic write failed: %s %s", type(error).__name__, str(error)[:300])
            return error_envelope(name, "service_unavailable")
    if name in OPPORTUNITY_REVIEW_DOORS:
        return _opportunity_review(door, name, arguments, identity, opportunity_dispatch or
                                   (lambda field, who, payload: _invoke_opportunity_review(env, field, who, payload)))
    item = operation(name)
    write_door_serves = item is None or item.group != "announcements" or item.effect == "read" or item.name in announcement_write_door_operations()
    if item is not None and (item.group != DOOR_GROUP[door] or item.effect not in DOORS[door] or not write_door_serves):
        right = DOOR_FOR.get((item.group, item.effect == "read")) if write_door_serves else None
        if right is None:   # the announcements doors serve the console's reads and a person's decision about a Delivery; the rest of what changes an announcement is the command line's
            served = "it takes only a person's decision about one Delivery" if door == "announcementsWrite" else "this door only reads"
            return error_envelope(name, "invalid_input", f"{name} is not run through {door}: {served}.", details={"path": "op"})
        return error_envelope(name, "invalid_input", f"{name} is run through {right}, not {door}.", details={"path": "op"})
    try:
        payload = _arguments(arguments.get("input"))
    except ValueError:
        return error_envelope(name, "invalid_input", "input must be JSON.", details={"path": "input"})
    actor = arguments.get("actorKind")
    caller = caller_from_identity(identity, actor_kind=actor if actor in ("agent", "person") else None,
                                  request_id=arguments.get("requestId") if door in WRITE_DOORS else None)
    try:
        client = (client_factory or default_client_factory(env))()
        files = (files_factory or (lambda built: S3DocumentFiles(built, env=env)))(client)
        if DOOR_GROUP[door] == "guidelines":
            from .story_provenance import editing_as

            payload, _, provenance = _declared(payload)   # the agent's declared provenance is recorded on the version it saves, beside the person whose session it runs in
            with editing_as(provenance):
                return execute(name, payload, caller, guidelines_with_client(client, files))
        from .announcements import learned_door

        if name in (*learned_door.READ_OPERATIONS, *learned_door.WRITE_OPERATIONS):   # the learned rules page: an admin's, read and changed through the policy function (PPY-e705a8)
            return execute(name, payload, caller, learned_door.handlers(client, files=files, environment=env, identity=identity))
        if door == "announcementsWrite":
            # A person's decision about a Delivery, which the person's own credential may not write (Delivery records are the pipeline's): the door checks who is
            # asking and writes with this function's role (announcements/review_handlers.door_write_handlers).
            from .announcements.review_handlers import door_write_handlers

            timers = delivery_timers_factory() if delivery_timers_factory else (site_delivery_timers(env) if client_factory is None else None)
            return execute(name, payload, caller, door_write_handlers(client, delivery_files_factory(client) if delivery_files_factory else None, timers, env, issue_persist=issue_persist))
        if DOOR_GROUP[door] == "announcements":
            from .announcements.list_handlers import with_client as announcements_with_client

            return execute(name, payload, caller, announcements_with_client(client, guideline_files=files, delivery_files=delivery_files_factory(client) if delivery_files_factory else None, environ=env))
        if name in PICTURE_OPERATIONS:
            return _run_picture_operation(name, payload, caller, client, files, picture_fetcher)
        if name in APPLY_OPERATION_NAMES:
            return _apply_operation(name, payload, identity, caller, env, client, files, apply_collaborators or {})
        return execute(name, payload, caller, with_client(client, section_fields=SECTION_STYLE_FIELD, files=files))
    except Exception as error:   # the browser gets a state; the cause goes to the log: its type and its message, which names a missing module (a module the bundle does not carry)
        LOG.error("image operation failed: %s %s: %s", name, type(error).__name__, str(error)[:300])
        return error_envelope(name, "service_unavailable")
