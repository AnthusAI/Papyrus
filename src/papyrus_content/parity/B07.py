"""Work item B07: ``references repair-titles`` moved onto the caller's own site sign-in. ``reviews mark-submission-handled`` is in ``B07_door``, and the other two verbs of the item stay in the ledger (see ``data/cli_only/B07.json``).

``repair-titles`` reads References through the site's own indexes and records each title with the ``correctReferenceCapture`` mutation, which admits editors and admins and checks
the title again on the server. With ``--fetch`` it also reads a page, but only through ``link_exploration.explore``, the one safe fetch: public addresses only, a size cap, no
credentials. The addresses are the ones stored on the References, never a caller's own, so a caller cannot point the server at anything new. No IAM grant, no schema field.

What this module decides:

* The least role is editor, because the site lets an editor read those models and call ``correctReferenceCapture`` today.
* A signed-in request has about 30 seconds, so a hosted call is bounded: it always carries a ``--limit`` (at most 10 References when it reads pages, at most 50 otherwise) and
  the command line is unbounded as before.
* ``--site`` is gone: the verb runs on the sign-in the caller already has, on both surfaces.
"""
from __future__ import annotations

import os
from dataclasses import replace

from ..grammar import references
from .adapter import module_parts, move_wrapped_verb
from .roles import EDITOR, ParityDeclaration

REPAIR_TITLES_WORDS = "references repair-titles"
LONGEST_HOSTED_BATCH_WITH_PAGE_READS = 10
LONGEST_HOSTED_BATCH_FROM_STORED_TITLES = 50
SECONDS_ON_THE_CONNECTOR = 24.0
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


MOVED, COMMANDS, VERBS, HANDLERS = module_parts((_moved(),))
