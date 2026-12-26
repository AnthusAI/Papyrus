"""Work item A09: the edition verbs (plan, dispatch research, dispatch reporting, purge) and the export of editors' idea decisions moved onto the caller's own sign-in.

Each verb runs the function it always ran on the caller's client; the planning code reads through a GraphQL helper of its own, which a shim points at the caller's client for the
length of the call. Two verbs of the item stay in the ledger: ``ideas write-digest`` saves its digest into the private local ideas folder of whoever runs it, which a hosted call
has no counterpart for, and ``ideas choose-for-sections`` builds its own model client from a model key.
Reading verbs (plan, export-decisions) are for editors, whose token already reads every record they touch. The dispatch verbs create and update Assignments and
relations, which the site lets an editor only append, and purge deletes editions, so those three are for the admin group. Purge is a dry run unless ``--confirm`` is given.
The writer of a dispatch reads each planned record's fields as ``expected`` while the planner names them ``input``; the shim maps one to the other (a fix to the writer is for the integrator).
"""
import contextlib
import tempfile
from dataclasses import replace

from ..grammar import editions, ideas
from ..grammar._flag_types import SWITCH
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

PLAN_WORDS = "editions plan"
DISPATCH_RESEARCH_WORDS = "editions dispatch-research"
DISPATCH_REPORTING_WORDS = "editions dispatch-reporting"
PURGE_WORDS = "editions purge"
EXPORT_DECISIONS_WORDS = "ideas export-decisions"
CONFIRM_ARGUMENT = "confirm"


def _editions_command_reading_through_the_callers_client(command_name: str, flags: list[str]) -> None:
    """The planning code reads the site through the newsroom module's own GraphQL helper, which signs in from the environment and never sees the caller's client. Within
    one call that helper is pointed at the caller's client, so every read and write of the call runs on the caller's token."""
    from papyrus_newsroom import coverage_theme

    from .. import editions_commands
    from ..graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()

    def execute_on_the_callers_client(query, variables=None, *, timeout=None):
        return client.graphql(query, variables)

    def apply_plan_records_that_carry_their_fields_as_input(client, plan):
        """The planner names each record's fields ``input``; the function that writes them reads ``expected``, so a real plan would stop with a missing key."""
        records = [{**record, "expected": record.get("expected") or record.get("input")} for record in plan.get("records") or []]
        return original_apply(client, {**plan, "records": records})

    original_apply = editions_commands.apply_edition_planning_plan
    with contextlib.ExitStack() as stack:
        original = coverage_theme.execute_graphql
        coverage_theme.execute_graphql = execute_on_the_callers_client
        stack.callback(setattr, coverage_theme, "execute_graphql", original)
        editions_commands.apply_edition_planning_plan = apply_plan_records_that_carry_their_fields_as_input
        stack.callback(setattr, editions_commands, "apply_edition_planning_plan", original_apply)
        getattr(editions_commands, command_name)(flags)


def editions_plan_on_the_callers_token(flags: list[str]) -> None:
    _editions_command_reading_through_the_callers_client("editions_plan", flags)


def editions_dispatch_research_on_the_callers_token(flags: list[str]) -> None:
    _editions_command_reading_through_the_callers_client("editions_dispatch_research", flags)


def editions_dispatch_reporting_on_the_callers_token(flags: list[str]) -> None:
    _editions_command_reading_through_the_callers_client("editions_dispatch_reporting", flags)


def _verb_on_the_callers_token(verb, function):
    return replace(verb, cli_function=f"papyrus_content.parity.A09:{function.__name__}")


def _wrapped_verb(words: str):
    """The wrapped verb as its grammar module declares it; the merged registry does not exist yet while a parity module is imported."""
    return next(verb for verb in (*editions.VERBS, *ideas.VERBS) if verb.words == words and verb.cli_function)


def _report_goes_to_a_scratch_folder_when_hosted(move):
    """The planning functions write a report folder beside the checkout. A hosted call has no folder of its own to name, so it is refused a ``--output`` and its report is
    written to a scratch folder that goes with the call; on the command line the function keeps writing where it always did."""
    inner = move.handler

    def handler(staff, principal, **arguments):
        from ..command_runner import InvalidArgument

        if getattr(staff, "through", None) == "cli":
            return inner(staff, principal, **arguments)
        if "output" in arguments:
            raise InvalidArgument("--output is not available on the hosted tools: a hosted call has no folder of its own to write a report to.", field="output")
        with tempfile.TemporaryDirectory(prefix="papyrus-edition-report-") as scratch:
            return inner(staff, principal, **{**arguments, "output": scratch})

    return type(move)(move.words, move.declaration, move.command, move.verb, move.handler_name, handler)


def _purge_deletes_only_when_confirmed(verb):
    """The verb with the switch that confirms a deletion added to the flags the function takes."""
    help_text = f"{verb.help} Without --confirm it is always a dry run."
    return replace(verb, options={**verb.options, CONFIRM_ARGUMENT: SWITCH}, help=help_text, examples=("papyrus editions purge --mode edition-only --edition 2026-12-08",
                                                                                                         "papyrus editions purge --mode edition-only --edition 2026-12-08 --confirm"))


def _confirmation_turns_the_dry_run_off(move):
    inner = move.handler

    def handler(staff, principal, **arguments):
        confirmed = bool(arguments.pop(CONFIRM_ARGUMENT, False))
        return inner(staff, principal, **{**arguments, "dryRun": arguments.get("dryRun") or not confirmed})

    return type(move)(move.words, move.declaration, move.command, move.verb, move.handler_name, handler)


PLAN_MOVE = _report_goes_to_a_scratch_folder_when_hosted(move_wrapped_verb(_verb_on_the_callers_token(_wrapped_verb(PLAN_WORDS), editions_plan_on_the_callers_token), ParityDeclaration(least_role=EDITOR)))
DISPATCH_RESEARCH_MOVE = _report_goes_to_a_scratch_folder_when_hosted(move_wrapped_verb(_verb_on_the_callers_token(_wrapped_verb(DISPATCH_RESEARCH_WORDS), editions_dispatch_research_on_the_callers_token), ParityDeclaration(least_role=ADMIN)))
DISPATCH_REPORTING_MOVE = _report_goes_to_a_scratch_folder_when_hosted(move_wrapped_verb(_verb_on_the_callers_token(_wrapped_verb(DISPATCH_REPORTING_WORDS), editions_dispatch_reporting_on_the_callers_token), ParityDeclaration(least_role=ADMIN)))
PURGE_MOVE = _confirmation_turns_the_dry_run_off(move_wrapped_verb(_purge_deletes_only_when_confirmed(_wrapped_verb(PURGE_WORDS)), ParityDeclaration(least_role=ADMIN)))
EXPORT_DECISIONS_MOVE = move_wrapped_verb(_wrapped_verb(EXPORT_DECISIONS_WORDS), ParityDeclaration(least_role=EDITOR, file_outputs={"out": "out"}))

MOVED, COMMANDS, VERBS, HANDLERS = module_parts((PLAN_MOVE, DISPATCH_RESEARCH_MOVE, DISPATCH_REPORTING_MOVE, PURGE_MOVE, EXPORT_DECISIONS_MOVE))
