"""Work item B07: ``references repair-titles`` and ``references enrich-images`` moved onto the caller's own site sign-in. ``reviews mark-submission-handled`` is in ``B07_door``; the remaining verb stays in the ledger (see
``data/cli_only/B07.json``).

``repair-titles`` reads References through the site's own indexes and records each title with the ``correctReferenceCapture`` mutation, which admits editors and admins and checks
the title again on the server. With ``--fetch`` it also reads a page, but only through ``link_exploration.explore``, the one safe fetch: public addresses only, a size cap, no
credentials. The addresses are the ones stored on the References, never a caller's own, so a caller cannot point the server at anything new. No IAM grant, no schema field.

What this module decides:

* The least role is editor, because the site lets an editor read those models and call ``correctReferenceCapture`` today.
* A signed-in request has about 30 seconds, so a hosted call is bounded: it always carries a ``--limit`` (at most 10 References when it reads pages, at most 50 otherwise) and
  the command line is unbounded as before.
* ``--site`` is gone: the verb runs on the sign-in the caller already has, on both surfaces.

``enrich-images`` lists the References with the caller's token and sends each one that needs a preview to the staff door operation ``reference.preview``
(``door_ops/b07.py``), which reads the page, checks the picture and writes the one attachment. The caller names a Reference, never an address.

* The least role is editor: grant 5 is approved for editors and admins, and the door checks the token again.
* A title that is still an address takes the page's title through ``correctReferenceCapture``, as ``repair-titles`` does.
* The copies of a preview that the Reference row holds for public cards are outside the approved right. The command says when some no longer match, and which command fills them in.
* A command line that names the AWS lane runs the function it always ran, because a door admits only a person's token.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import sys
import uuid
from dataclasses import replace

from ..grammar import references
from .adapter import module_parts, move_wrapped_verb
from .roles import EDITOR, ParityDeclaration

REPAIR_TITLES_WORDS = "references repair-titles"
LONGEST_HOSTED_BATCH_WITH_PAGE_READS = 10
LONGEST_HOSTED_BATCH_FROM_STORED_TITLES = 50
SECONDS_ON_THE_CONNECTOR = 24.0
ENRICH_IMAGES_WORDS = "references enrich-images"
LONGEST_HOSTED_BATCH_OF_PREVIEWS = 5
LISTING_PAGE_ROWS = 1000
PREVIEW_LISTING = {
    "Reference": {"fields": "id tenantId lineageId versionState corpusId title sourceUri", "page_size": LISTING_PAGE_ROWS},
    "ReferenceAttachment": {"fields": "id referenceVersionKey role", "page_size": LISTING_PAGE_ROWS},
}
STAFF_DOOR_MUTATION = """mutation StaffOperation($op: String!, $input: AWSJSON, $requestId: String!, $actorKind: String) {
  staffOperation(op: $op, input: $input, requestId: $requestId, actorKind: $actorKind)
}"""
REFUSALS_OF_ONE_REFERENCE = ("not_found", "failed")
LANE_VARIABLE = "PAPYRUS_GRAPHQL_AUTH"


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


_CALL_IS_HOSTED: contextvars.ContextVar[bool] = contextvars.ContextVar("papyrus_preview_command_is_hosted", default=True)
_CALLER_IS_AN_AGENT: contextvars.ContextVar[bool] = contextvars.ContextVar("papyrus_preview_command_is_an_agents", default=True)


def _ask_the_staff_door(client, operation: str, fields: dict) -> dict:
    from ..command_runner import ToolError, ToolForbidden

    answer = client.graphql(STAFF_DOOR_MUTATION, {"op": operation, "input": json.dumps(fields), "requestId": uuid.uuid4().hex,
                                                  "actorKind": "agent" if _CALLER_IS_AN_AGENT.get() else "person"}).get("staffOperation")
    answer = json.loads(answer) if isinstance(answer, str) else answer
    if not isinstance(answer, dict):
        raise ToolError("The site's staff door gave no answer.")
    if answer.get("ok"):
        return answer["result"]
    if answer.get("error") in REFUSALS_OF_ONE_REFERENCE:
        return {"action": answer["error"]}
    message = str(answer.get("message") or "The site's staff door refused the request.")
    raise ToolForbidden(message) if answer.get("error") == "not_authorized" else ToolError(message)


def _give_an_address_titled_reference_its_pages_title(client, reference: dict, page_title) -> None:
    from ..operator_errors import GraphQLRequestError
    from ..reference_titles import needs_title, usable_title
    from ..references_titles import CORRECT_MUTATION

    title = usable_title(page_title)
    if title is None or not needs_title(reference):
        return
    with contextlib.suppress(GraphQLRequestError):
        client.graphql(CORRECT_MUTATION, {"input": json.dumps({"referenceId": reference["id"], "pageTitle": title})})


def references_enrich_images(flags: list[str]) -> None:
    from .. import reference_images
    from ..graphql_authoring import create_authoring_client
    from ..operator_errors import GraphQLRequestError, GraphQLTimeoutError
    from ..projection_trigger import SERVER_TIMEOUT
    from ..user_auth_mode import iam_requested

    if not _CALL_IS_HOSTED.get() and iam_requested():
        return reference_images.references_enrich_images(flags)
    options = reference_images.enrichment_options(flags)
    client, _claims = create_authoring_client()
    references_with_older_card_copies: list[str] = []

    def preview_through_the_door(reference: dict) -> str:
        fields = {"referenceId": reference["id"], **({"refresh": "true"} if options["refresh"] else {}), **({"dryRun": "true"} if options["dry_run"] else {})}
        try:
            found = _ask_the_staff_door(client, "reference.preview", fields)
        except GraphQLRequestError as error:
            if not isinstance(error, GraphQLTimeoutError) and not SERVER_TIMEOUT.search(str(error)):
                raise
            return "failed"
        if found["action"] == "exists":
            return "alreadyHave"
        if found["action"] not in ("written", "would-write"):
            return "failed"
        if found["action"] == "written":
            _give_an_address_titled_reference_its_pages_title(client, reference, found.get("pageTitle"))
            if found.get("cardCopiesDiffer"):
                references_with_older_card_copies.append(reference["id"])
        return "withImage" if found.get("withImage") else "withoutImage"

    counts = reference_images.enrich_reference_previews(client, **options, preview_one=preview_through_the_door, listing_options=PREVIEW_LISTING)
    reference_images.print_enrichment_counts(counts, dry_run=options["dry_run"])
    if references_with_older_card_copies:
        print(f"{len(references_with_older_card_copies)} References have a new preview that their public cards do not show yet: an operator runs "
              "papyrus references backfill-public-fields to copy it.", file=sys.stderr)


def _largest_batch_of_titles(arguments: dict) -> int:
    return LONGEST_HOSTED_BATCH_WITH_PAGE_READS if arguments.get("fetch") else LONGEST_HOSTED_BATCH_FROM_STORED_TITLES


def _bound_a_hosted_batch(arguments: dict, largest: int) -> None:
    from ..command_runner import InvalidArgument

    wanted = arguments.get("limit")
    if wanted is not None and wanted > largest:
        raise InvalidArgument(f"--limit may be at most {largest} on the hosted tools, because a request ends after about 30 seconds. Run it again for the next batch, "
                              "or run it from the command line.", field="limit")
    arguments["limit"] = largest if wanted is None else wanted


def _wrapped_verb(words: str):
    return {verb.words: verb for verb in references.VERBS if verb.cli_function}[words]


def _moved_repair_titles():
    old = _wrapped_verb(REPAIR_TITLES_WORDS)
    verb = replace(old, cli_function=f"{__name__}:{references_repair_titles.__name__}",
                   options={name: rule for name, rule in old.options.items() if name != "site"},
                   help=f"{old.summary} It runs on your own sign-in. Hosted calls take at most {LONGEST_HOSTED_BATCH_FROM_STORED_TITLES} References "
                        f"({LONGEST_HOSTED_BATCH_WITH_PAGE_READS} with --fetch) a call: run it again for the next batch.",
                   examples=("papyrus references repair-titles --limit 20", "papyrus references repair-titles --write --fetch --limit 5"))
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=EDITOR), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        hosted = getattr(staff, "through", None) != "cli"
        if hosted:
            _bound_a_hosted_batch(arguments, _largest_batch_of_titles(arguments))
        return move.handler(staff, principal, **arguments)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


def _moved_enrich_images():
    old = _wrapped_verb(ENRICH_IMAGES_WORDS)
    verb = replace(old, cli_function=f"{__name__}:{references_enrich_images.__name__}",
                   help=f"{old.help} It runs on your own sign-in. A picture is kept only when its host serves a real PNG, JPEG, GIF, WebP or AVIF from a public address. Hosted "
                        f"calls take at most {LONGEST_HOSTED_BATCH_OF_PREVIEWS} References a call: run it again for the next batch.",
                   examples=("papyrus references enrich-images --limit 5 --dry-run", "papyrus references enrich-images --limit 5"))
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=EDITOR), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        hosted = getattr(staff, "through", None) != "cli"
        if hosted:
            _bound_a_hosted_batch(arguments, LONGEST_HOSTED_BATCH_OF_PREVIEWS)
        hosted_before, agent_before = _CALL_IS_HOSTED.set(hosted), _CALLER_IS_AN_AGENT.set(bool(getattr(principal, "is_agent", False)))
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _CALLER_IS_AN_AGENT.reset(agent_before)
            _CALL_IS_HOSTED.reset(hosted_before)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_moved_repair_titles(), _moved_enrich_images()))
