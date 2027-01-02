"""Work item B02: register the core procedures and register one Tactus procedure file, moved onto the caller's own site sign-in.

Both write ``ProcedureDefinition`` and ``ProcedureVersion`` rows, which the site's data API gives to the admin group, and store the source through the upload slots, so
the existing functions run on the caller's token with no new right. What this module adds:

* The rows name the person (and the agent) who ran the command. A run with AWS credentials, which is what a site's deploy is, records what it always did.
* ``seed-required`` on a sign-in knows less than the deploy: it may run far from the site's checkout. A core procedure the site replaced with its own file is left alone
  when no site registry is at hand, and so is one whose defaults come from the site's steering file when that file is not at hand. Each is named, never guessed.
* The hosted tools register the core procedures of the deployed package and take no folder or registry from the caller.
* ``register`` stores code the procedure runner executes, so it is for the admin, and an agent names the person who instructed it and quotes them. The command line checks
  the file with its own Tactus. The hosted tools carry none, so they ask the procedure runner to check the source (``procedure_source_check``), take the file as text and
  read no skill folders.

Two verbs stay in the ledger. ``sync-schedules`` needs rights on the schedule group that no door holds yet. ``write-listeners`` is the deploy's: it derives the
index from the definition files in Git and writes a document no signed-in person may write.
"""
from __future__ import annotations

import contextlib
import contextvars
import sys
from dataclasses import dataclass, replace

from ..grammar import procedures
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, ParityDeclaration

SEED_REQUIRED_WORDS = "procedures seed-required"
REGISTER_WORDS = "procedures register"
STEERING_FILE_DEFAULT = "$defaultCorpusKey"
CHECKOUT_ARGUMENTS = ("root", "siteRegistry")
CHECKOUT_REFUSALS = {
    SEED_REQUIRED_WORDS: "The hosted tools register the core procedures only and read no checkout: leave out --root and --site-registry. "
                         "The site's deploy registers the site's own procedures.",
    REGISTER_WORDS: "The hosted tools read no folder: leave out --root. A procedure whose agents name skill folders is registered from the command line.",
}


@dataclass(frozen=True)
class SignedInCaller:
    recorded_as: str
    through_the_hosted_tools: bool = False


_SIGNED_IN_CALLER: contextvars.ContextVar[SignedInCaller | None] = contextvars.ContextVar("papyrus_procedure_registration_caller", default=None)


def _signed_in_caller(staff, principal) -> SignedInCaller | None:
    """The person behind a signed-in call, or nothing for a command line run with AWS credentials. A hosted call is always signed in, whatever lane its function runs in."""
    from ..user_auth_mode import iam_requested

    if getattr(staff, "through", None) == "cli" and iam_requested():
        return None
    person = getattr(principal, "delegated_by", None) or principal.subject
    return SignedInCaller(f"{person} (through the agent {principal.subject})" if getattr(principal, "is_agent", False) else person,
                          through_the_hosted_tools=getattr(staff, "through", None) != "cli")


@contextlib.contextmanager
def _replaced(module, name: str, replacement):
    original = getattr(module, name)
    setattr(module, name, replacement)
    try:
        yield
    finally:
        setattr(module, name, original)


def _registration_recorded_as(register, caller: SignedInCaller):
    return lambda client, plan: register(client, plan, actor=caller.recorded_as)


def _why_a_signed_in_run_leaves_it_alone(client, plan: dict, *, site_registry_at_hand: bool) -> str | None:
    from ..procedure_registry import procedure_metadata_for_kind
    from ..steering import steering_config_chosen_by_site

    if plan["origin"] != "core":
        return None
    if STEERING_FILE_DEFAULT in procedure_metadata_for_kind(plan["procedureKey"])["defaults"].values() and not steering_config_chosen_by_site():
        return "its defaults come from the site's steering file, which is not at hand here"
    if site_registry_at_hand:
        return None
    definition = client.get_record("ProcedureDefinition", plan["procedureId"]) or {}
    current_version_id = definition.get("currentVersionId")
    if not current_version_id or current_version_id == plan["versionId"]:
        return None
    changelog = str((client.get_record("ProcedureVersion", current_version_id) or {}).get("changelog") or "")
    if changelog.startswith("Registered from ") and not changelog.startswith(f"Registered from {plan['procedureKey']} with "):
        return "the site replaced it with a procedure file of its own"
    return None


def seed_required_procedures(flags: list[str]) -> None:
    from .. import newsroom_commands, procedure_deploy
    from ..graphql_authoring import create_authoring_client

    caller = _SIGNED_IN_CALLER.get()
    if caller is None:
        newsroom_commands.newsroom_seed_required_procedures(flags)
        return
    plan_every_procedure = newsroom_commands.plan_deploy

    def plan_the_procedures_this_caller_can_know(*, site_registry, root):
        client = create_authoring_client()[0]
        kept = []
        for plan in plan_every_procedure(site_registry=site_registry, root=root):
            reason = _why_a_signed_in_run_leaves_it_alone(client, plan, site_registry_at_hand=site_registry is not None)
            if reason is None:
                kept.append(plan)
            else:
                print(f"procedures\tseed-required\tleft-alone\t{plan['procedureKey']}\t{reason}; the site's deploy registers it", file=sys.stderr)
        return kept

    with _replaced(newsroom_commands, "plan_deploy", plan_the_procedures_this_caller_can_know), \
            _replaced(procedure_deploy, "register_site_procedure", _registration_recorded_as(procedure_deploy.register_site_procedure, caller)):
        newsroom_commands.newsroom_seed_required_procedures(flags)


def _plan_from_sent_text(plan_registration):
    """The plan of a file that arrived as text: it is recorded under the procedure's key, not the name of the scratch file that held it."""
    return lambda source_path, *, procedure_key, **options: {**plan_registration(source_path, procedure_key=procedure_key, **options), "sourcePath": f"{procedure_key}.tac"}


def _registry_of_a_file_that_names_no_skills(source: str):
    from ..command_runner import InvalidArgument
    from ..procedure_source_check import registry_from_the_checker
    from ..site_procedures import skill_directories

    registry = registry_from_the_checker(source)
    folders = skill_directories(registry)
    if folders:
        raise InvalidArgument(f"The procedure's agents name skill folders ({', '.join(folders)}), which a hosted call cannot carry. Register it from the command line, in the "
                              "checkout that holds them.", field="fileText")
    return registry


def register_procedure_file(flags: list[str]) -> None:
    from .. import site_procedures

    caller = _SIGNED_IN_CALLER.get()
    if caller is None:
        site_procedures.procedures_register(flags)
        return
    with _replaced(site_procedures, "register_site_procedure", _registration_recorded_as(site_procedures.register_site_procedure, caller)), \
            contextlib.ExitStack() as hosted:
        if caller.through_the_hosted_tools:
            hosted.enter_context(_replaced(site_procedures, "tactus_registry", _registry_of_a_file_that_names_no_skills))
            hosted.enter_context(_replaced(site_procedures, "registration_plan", _plan_from_sent_text(site_procedures.registration_plan)))
        site_procedures.procedures_register(flags)


def _refuse_a_checkout_named_by_a_hosted_call(staff, arguments: dict, *, refusal: str) -> None:
    from ..command_runner import InvalidArgument

    for name in CHECKOUT_ARGUMENTS:
        if getattr(staff, "through", None) != "cli" and name in arguments:
            raise InvalidArgument(refusal, field=name)


WRAPPED_VERBS = {verb.words: verb for verb in procedures.VERBS if verb.cli_function}


def _moved(words: str, function, declaration: ParityDeclaration, *, help_text: str, examples: tuple[str, ...]):
    verb = replace(WRAPPED_VERBS[words], cli_function=f"{__name__}:{function.__name__}", help=help_text, examples=examples)
    move = move_wrapped_verb(verb, declaration)

    def handler(staff, principal, **arguments):
        _refuse_a_checkout_named_by_a_hosted_call(staff, arguments, refusal=CHECKOUT_REFUSALS[words])
        token = _SIGNED_IN_CALLER.set(_signed_in_caller(staff, principal))
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _SIGNED_IN_CALLER.reset(token)

    return replace(move, handler=handler)


MOVES = (
    _moved(SEED_REQUIRED_WORDS, seed_required_procedures, ParityDeclaration(least_role=ADMIN, no_instruction_flags=("dryRun", "check")),
           help_text="Register every core procedure, and with a site's checkout (--root, or --site-registry) the site's own, as published versions. Unchanged ones write nothing. --dry-run says "
                     "what would change; --check fails when anything differs. For the site's admin. The site's deploy runs it too. On your sign-in, a core procedure the site replaced with its "
                     "own file, or whose defaults come from the site's steering file, is left alone and named when that file is not at hand.",
           examples=("papyrus procedures seed-required --dry-run", "papyrus procedures seed-required --check")),
    _moved(REGISTER_WORDS, register_procedure_file, ParityDeclaration(least_role=ADMIN, file_inputs={"file": "file"}, no_instruction_flags=("dryRun",)),
           help_text="Check a Tactus procedure file and publish it, with the skill folders its agents name (under --root), as a new version of the procedure --key. The same files write nothing. "
                     "For the site's admin; an agent names the person who instructed it and quotes them: the procedure runner executes what is registered. The hosted tools take the file as text; one that names skill folders is registered from the command line.",
           examples=("papyrus procedures register --file procedures/digest.tac --key digest --dry-run", "papyrus procedures register --file procedures/digest.tac --key digest")),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
