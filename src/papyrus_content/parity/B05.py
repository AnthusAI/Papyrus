"""Work item B05: the cloud knowledge runs, moved onto the caller's own site sign-in: list them with their costs, undo one, restore what an undo took back.

``runs list`` reads a ledger no signed-in token can reach, so on a sign-in the rows come from the staff door's ``knowledge.runs`` and the existing command prints them as it
always did. ``runs undo`` and ``runs restore`` write Items and published pages, which the site's data API already gives a staff token, so the existing functions run on it.

* Listing is for editors: the owner decided they may see what a run cost. The door reads its own publication's ledger only, so ``--table`` and ``--region`` need AWS credentials.
* Undo and restore are for admins, though the site would let an editor's token write each row: one call can take a whole run's pages down.
* ``--amplify-outputs`` is gone from undo and restore, as from every moved verb: they run on the site the caller is signed in to.
* With AWS credentials on the command line the listing reads the table directly, as before: the door admits a person's token and never an AWS role.

``knowledge snapshot write`` and ``knowledge snapshot archive`` stay in the ledger.
"""
from __future__ import annotations

import contextvars
from dataclasses import dataclass, replace
from typing import Any

from ..grammar.knowledge import VERBS as KNOWLEDGE_VERBS
from ..options import normalize_string, parse_options
from ._staff_door_client import DoorActor, actor_of_call, run_staff_operation
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

LIST_WORDS = "knowledge runs list"
UNDO_WORDS = "knowledge runs undo"
RESTORE_WORDS = "knowledge runs restore"
RUNS_OPERATION = "knowledge.runs"
FLAGS_THAT_NEED_AWS_CREDENTIALS = ("table", "region")
SIGN_IN_CHOOSING_FLAG = "amplify-outputs"
SECONDS_ON_THE_CONNECTOR = 24.0
WRAPPED_VERBS = {verb.words: verb for verb in KNOWLEDGE_VERBS if verb.cli_function}


@dataclass(frozen=True)
class SignedInListing:
    actor: DoorActor
    publication: str


_SIGNED_IN_LISTING: contextvars.ContextVar[SignedInListing | None] = contextvars.ContextVar("papyrus_signed_in_knowledge_run_listing", default=None)


class LedgerThroughTheStaffDoor:
    """The table the existing command queries on a sign-in: its one page is the door's answer for the publication and the number of runs the call asked for."""

    def __init__(self, listing: SignedInListing, last: str):
        self._listing, self._last = listing, last

    def query(self, **_condition: Any) -> dict[str, Any]:
        from ..graphql_authoring import create_authoring_client

        client, _claims = create_authoring_client()
        return {"Items": run_staff_operation(client, RUNS_OPERATION, {"site": self._listing.publication, "last": self._last}, self._listing.actor)["rows"]}


def knowledge_runs_list(flags: list[str]) -> None:
    from ..knowledge_cloud.runs import DEFAULT_LAST, knowledge_runs

    listing = _SIGNED_IN_LISTING.get()
    if listing is None:
        return knowledge_runs(flags)
    options = parse_options(flags)
    for name in FLAGS_THAT_NEED_AWS_CREDENTIALS:
        if normalize_string(options.get(name)):
            raise ValueError(f"--{name} needs AWS credentials (papyrus --auth iam): on a sign-in the site reads its own publication's run ledger. Leave it out.")
    return knowledge_runs(["--site", listing.publication, *flags], table=LedgerThroughTheStaffDoor(listing, str(options.get("last") or DEFAULT_LAST)))


def _runs_with_aws_credentials(staff: Any) -> bool:
    from ..user_auth_mode import iam_requested

    return getattr(staff, "through", None) == "cli" and iam_requested()


def _moved_list():
    old = WRAPPED_VERBS[LIST_WORDS]
    verb = replace(old, cli_function=f"{__name__}:{knowledge_runs_list.__name__}", summary="List the latest knowledge runs with what each stage took and cost.",
                   help="List the latest cloud knowledge runs of --site, the publication you are signed in to, newest first: status, time and estimated cost, in total and for each stage. "
                        "--last says how many (5 by default). It runs on an editor's own sign-in and only reads. --table and --region need AWS credentials.",
                   examples=("papyrus knowledge runs list --site shipped --last 3", "papyrus knowledge runs list --site shipped --json"))
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=EDITOR), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        if _runs_with_aws_credentials(staff):
            return move.handler(staff, principal, **arguments)
        token = _SIGNED_IN_LISTING.set(SignedInListing(actor_of_call(principal, arguments), arguments.pop("site")))
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _SIGNED_IN_LISTING.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


def _moved_on_the_callers_token(words: str, *, help_text: str, examples: tuple[str, ...], file_outputs: dict[str, str] | None = None):
    old = WRAPPED_VERBS[words]
    verb = replace(old, help=f"{old.help} {help_text}", examples=examples, options={name: rule for name, rule in old.options.items() if name != SIGN_IN_CHOOSING_FLAG})
    return move_wrapped_verb(verb, ParityDeclaration(least_role=ADMIN, file_outputs=file_outputs or {}), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)


MOVES = (
    _moved_list(),
    _moved_on_the_callers_token(
        UNDO_WORDS, file_outputs={"liveOut": "live-out"},
        help_text="For the site's admin, on their own sign-in. It retires every Item the run created and unpublishes the live ones; nothing is deleted from the Items. --live-out keeps the ids of "
                  "the pages that were live. A run too large for one hosted call goes on where it stopped when you send it again, or run it from the command line.",
        examples=("papyrus knowledge runs undo --run-id knowledge-shipped-weekly-1", "papyrus knowledge runs undo --run-id knowledge-shipped-weekly-1 --apply --live-out live-ids.json")),
    _moved_on_the_callers_token(
        RESTORE_WORDS,
        help_text="For the site's admin, on their own sign-in. Each Item returns to the stage it had; a page that was live returns as a draft. A run too large for one hosted call goes on where it "
                  "stopped when you send it again, or run it from the command line.",
        examples=("papyrus knowledge runs restore --run-id knowledge-shipped-weekly-1", "papyrus knowledge runs restore --run-id knowledge-shipped-weekly-1 --apply")),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
