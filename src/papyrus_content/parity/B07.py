"""Work item B07: ``references repair-titles`` and ``references capture-thumbnails`` moved onto the caller's own site sign-in. The other two verbs of the item stay in the
ledger (see ``data/cli_only/B07.json``).

``repair-titles`` reads References through the site's own indexes and records each title with the ``correctReferenceCapture`` mutation, which admits editors and admins and checks
the title again on the server. With ``--fetch`` it also reads a page, but only through ``link_exploration.explore``, the one safe fetch: public addresses only, a size cap, no
credentials. The addresses are the ones stored on the References, never a caller's own, so a caller cannot point the server at anything new. No IAM grant, no schema field.

What this module decides:

* The least role is editor, because the site lets an editor read those models and call ``correctReferenceCapture`` today.
* A signed-in request has about 30 seconds, so a hosted call is bounded: it always carries a ``--limit`` (at most 10 References when it reads pages, at most 50 otherwise) and
  the command line is unbounded as before.
* ``--site`` is no flag of either verb: the command line reads it first, to choose the sign-in, and the verb runs on the sign-in the caller already has, on both surfaces.

``capture-thumbnails`` fetches in one of two places, and records the result with the caller's own ``correctReferenceCapture`` in both. The command line fetches on the caller's
own connection and stores with the caller's own storage credentials, as it always did, because the video platforms are known to answer there. A hosted call has neither, so
the staff door operation ``reference.capture_thumbnail`` fetches and stores for it, one video a request. The door is asked in the caller's name: an agent's call says it is an
agent and for whom. A platform that refuses the site's server records nothing, and the answer sends the caller to the command line. The bucket and identity pool flags choose
storage on the command line only.
"""
from __future__ import annotations

import json
import os
from contextvars import ContextVar
from dataclasses import replace
from uuid import uuid4

from ..grammar import references
from .adapter import module_parts, move_wrapped_verb
from .roles import EDITOR, ParityDeclaration

REPAIR_TITLES_WORDS = "references repair-titles"
LONGEST_HOSTED_BATCH_WITH_PAGE_READS = 10
LONGEST_HOSTED_BATCH_FROM_STORED_TITLES = 50
SECONDS_ON_THE_CONNECTOR = 24.0
LANE_VARIABLE = "PAPYRUS_GRAPHQL_AUTH"

CAPTURE_THUMBNAILS_WORDS = "references capture-thumbnails"
LONGEST_HOSTED_BATCH_OF_THUMBNAILS = 5
STORAGE_FLAGS_OF_THE_COMMAND_LINE = {"bucket": "bucket", "identityPoolId": "identity-pool-id"}
THUMBNAIL_DOOR_OPERATION = "reference.capture_thumbnail"
THUMBNAIL_NOT_REACHABLE = "not_reachable"
STAFF_OPERATION_MUTATION = """mutation StaffOperation($op: String!, $input: AWSJSON, $requestId: String!, $onInstructionOf: String, $quote: String, $actorKind: String) {
  staffOperation(op: $op, input: $input, requestId: $requestId, onInstructionOf: $onInstructionOf, quote: $quote, actorKind: $actorKind)
}"""

_who_asks_the_door: ContextVar[dict | None] = ContextVar("papyrus_who_asks_the_thumbnail_door", default=None)


def explore_one_public_page(address: str, **keywords):
    from ..link_exploration import explore

    return explore(address, **keywords)


def references_repair_titles(flags: list[str]) -> int:
    """The existing command, handed the caller's client so that it never opens a sign-in of its own, and leaving the process's choice of lane as it found it."""
    from ..graphql_authoring import create_authoring_client
    from ..references_titles import command

    client, _claims = create_authoring_client()
    lane_before = os.environ.get(LANE_VARIABLE)
    try:
        return command(flags, client=client, explorer=explore_one_public_page)
    finally:
        if lane_before is None:
            os.environ.pop(LANE_VARIABLE, None)
        else:
            os.environ[LANE_VARIABLE] = lane_before


def _bound_a_hosted_batch(arguments: dict) -> None:
    from ..command_runner import InvalidArgument

    largest = LONGEST_HOSTED_BATCH_WITH_PAGE_READS if arguments.get("fetch") else LONGEST_HOSTED_BATCH_FROM_STORED_TITLES
    wanted = arguments.get("limit")
    if wanted is not None and wanted > largest:
        raise InvalidArgument(f"--limit may be at most {largest} on the hosted tools, because a request ends after about 30 seconds. Run it again for the next batch, "
                              "or run it from the command line.", field="limit")
    arguments["limit"] = largest if wanted is None else wanted


def _moved():
    old = {verb.words: verb for verb in references.VERBS if verb.cli_function}[REPAIR_TITLES_WORDS]
    verb = replace(old, cli_function=f"{__name__}:{references_repair_titles.__name__}",
                   options={name: rule for name, rule in old.options.items() if name != "site"},
                   help=f"{old.summary} It runs on your own sign-in. Hosted calls take at most {LONGEST_HOSTED_BATCH_FROM_STORED_TITLES} References "
                        f"({LONGEST_HOSTED_BATCH_WITH_PAGE_READS} with --fetch) a call: run it again for the next batch.",
                   examples=("papyrus references repair-titles --limit 20", "papyrus references repair-titles --write --fetch --limit 5"))
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=EDITOR), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        hosted = getattr(staff, "through", None) != "cli"
        if hosted:
            _bound_a_hosted_batch(arguments)
        return move.handler(staff, principal, **arguments)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


def who_asks(principal, arguments: dict) -> dict:
    """How the door is told who acts: a person, or an agent and the person it acts for."""
    is_agent = bool(getattr(principal, "is_agent", False))
    on_instruction_of = arguments.get("onInstructionOf") or (getattr(principal, "delegated_by", None) if is_agent else None)
    return {"actorKind": "agent" if is_agent else "person", "onInstructionOf": on_instruction_of, "quote": arguments.get("quote")}


def thumbnail_obtained_through_the_door(client, asker: dict):
    from .. import signed_in_lane as lane
    from ..reference_thumbnails import NoThumbnail, Unreachable

    def obtain(row: dict, address: str) -> dict:
        answer = lane.fetch(client, STAFF_OPERATION_MUTATION, "staffOperation",
                            {"op": THUMBNAIL_DOOR_OPERATION, "requestId": str(uuid4()), "input": json.dumps({"lineageId": str(row.get("lineageId") or row["id"]), "videoAddress": address}), **asker},
                            noun="Fetching the thumbnail", forbidden=lambda: lane.Refusal(
                                "Refused: capturing thumbnails is for editors and admins; your signed-in account does not have that access."), keep_refusals=True)
        if answer.get("ok") is not True:
            message = str(answer.get("message") or "The site did not fetch the thumbnail.")
            raise Unreachable(message) if answer.get("error") == THUMBNAIL_NOT_REACHABLE else lane.Refusal(message)
        result = answer["result"]
        if result["state"] == "none":
            raise NoThumbnail(result["reason"])
        return result

    return obtain


def references_capture_thumbnails(flags: list[str]) -> int:
    """The existing command on the caller's client. ``_who_asks_the_door`` is set only for a hosted call, which fetches and stores through the staff door."""
    from ..graphql_authoring import create_authoring_client
    from ..references_thumbnails import command

    client, _claims = create_authoring_client()
    asker = _who_asks_the_door.get()
    return command(flags, client=client, obtain=thumbnail_obtained_through_the_door(client, asker) if asker else None)


def _bound_a_hosted_thumbnail_batch(arguments: dict) -> None:
    from ..command_runner import InvalidArgument

    for name, spelling in STORAGE_FLAGS_OF_THE_COMMAND_LINE.items():
        if name in arguments:
            raise InvalidArgument(f"--{spelling} is for the command line only: on the hosted tools the site stores the picture in its own media storage.", field=name)
    wanted = arguments.get("limit")
    if arguments.get("write") and wanted is not None and wanted > LONGEST_HOSTED_BATCH_OF_THUMBNAILS:
        raise InvalidArgument(f"--limit may be at most {LONGEST_HOSTED_BATCH_OF_THUMBNAILS} with --write on the hosted tools, because a request ends after about 30 seconds. "
                              "Run it again for the next batch, or run it from the command line.", field="limit")
    largest = LONGEST_HOSTED_BATCH_OF_THUMBNAILS if arguments.get("write") else LONGEST_HOSTED_BATCH_FROM_STORED_TITLES
    arguments["limit"] = largest if wanted is None else wanted


def _moved_capture_thumbnails():
    old = {verb.words: verb for verb in references.VERBS if verb.cli_function}[CAPTURE_THUMBNAILS_WORDS]
    verb = replace(old, cli_function=f"{__name__}:{references_capture_thumbnails.__name__}",
                   options={name: rule for name, rule in old.options.items() if name != "site"},
                   help=f"{old.summary} Each video's picture is copied into the site's media storage and recorded on the Reference. Previews by default; --write stores them. "
                        "The command line fetches on your own connection, so run it where the video platforms answer. On the hosted tools the site's server fetches, at most "
                        f"{LONGEST_HOSTED_BATCH_OF_THUMBNAILS} videos a call; a platform may refuse it, and then the command line is the way.",
                   examples=("papyrus references capture-thumbnails --limit 20", "papyrus references capture-thumbnails --write --limit 5"))
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=EDITOR), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        hosted = getattr(staff, "through", None) != "cli"
        if hosted:
            _bound_a_hosted_thumbnail_batch(arguments)
        token = _who_asks_the_door.set(who_asks(principal, arguments) if hosted else None)
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _who_asks_the_door.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_moved(), _moved_capture_thumbnails()))
