"""Work item A10: the editorial policy verbs (show the pack, list, import, add, export) moved onto the caller's own site sign-in.

Seven verbs run their existing function through the adapter. The old functions build their policy store with no client, which reads the environment's credentials, so each
runs through a shim of this file that hands the same function a store built on the caller's client. The shim changes nothing else.

Roles follow the site's data rules: the editor group may read editorial policies and settings and the effective editorial context, and only the admin group may write a
policy or the settings. So the three reads are editor verbs and the four that write a policy are admin verbs.

``guidelines apply-copy-edits`` stays out: it runs the classifier lane and the rewrite options, which call a paid model with a key the hosted tools do not hold, so it
stays a ledger entry until the paid-run route exists.
"""
from __future__ import annotations

import contextlib
from dataclasses import replace

from ..grammar import guidelines as guidelines_grammar
from .adapter import move_wrapped_verb, module_parts
from .roles import ADMIN, EDITOR, ParityDeclaration

THIS_MODULE = "parity.A10"

DECLARATIONS = {
    "guidelines show-policy-pack": ParityDeclaration(least_role=EDITOR),
    "guidelines list-policies": ParityDeclaration(least_role=EDITOR),
    "guidelines export-policies": ParityDeclaration(least_role=EDITOR, file_outputs={"file": "file"}),
    "guidelines import-style-profile": ParityDeclaration(least_role=ADMIN, file_inputs={"profile": "profile"}),
    "guidelines import-starter-policies": ParityDeclaration(least_role=ADMIN),
    "guidelines ensure-default-policies": ParityDeclaration(least_role=ADMIN),
    "guidelines add-policies": ParityDeclaration(least_role=ADMIN, file_inputs={"file": "file"}),
}

SHIM_OF_WORDS = {
    "guidelines show-policy-pack": "show_policy_pack_on_the_callers_client",
    "guidelines list-policies": "list_policies_on_the_callers_client",
    "guidelines export-policies": "export_policies_on_the_callers_client",
    "guidelines import-style-profile": "import_style_profile_on_the_callers_client",
    "guidelines import-starter-policies": "import_starter_policies_on_the_callers_client",
    "guidelines ensure-default-policies": "ensure_default_policies_on_the_callers_client",
    "guidelines add-policies": "add_policies_on_the_callers_client",
}


@contextlib.contextmanager
def _policy_store_built_on_the_callers_client():
    from .. import editorial_commands
    from ..graphql_authoring import create_authoring_client

    client, _ = create_authoring_client()
    original_store = editorial_commands.GraphQLEditorialStore

    def store_on_the_callers_client(*arguments, **keywords):
        return original_store(execute=client.graphql, tenant_id=getattr(client, "tenant_id", None))

    editorial_commands.GraphQLEditorialStore = store_on_the_callers_client
    try:
        yield editorial_commands
    finally:
        editorial_commands.GraphQLEditorialStore = original_store


def show_policy_pack_on_the_callers_client(flags: list[str]) -> None:
    with _policy_store_built_on_the_callers_client() as commands:
        commands.editorial_pack(flags)


def import_style_profile_on_the_callers_client(flags: list[str]) -> None:
    with _policy_store_built_on_the_callers_client() as commands:
        commands.editorial_import(flags)


def _policies_subcommand(subcommand: str, flags: list[str]) -> None:
    with _policy_store_built_on_the_callers_client() as commands:
        commands.editorial_policies([subcommand, *flags])


def list_policies_on_the_callers_client(flags: list[str]) -> None:
    _policies_subcommand("list", flags)


def export_policies_on_the_callers_client(flags: list[str]) -> None:
    _policies_subcommand("export", flags)


def import_starter_policies_on_the_callers_client(flags: list[str]) -> None:
    _policies_subcommand("import-starter", flags)


def ensure_default_policies_on_the_callers_client(flags: list[str]) -> None:
    _policies_subcommand("ensure-defaults", flags)


def add_policies_on_the_callers_client(flags: list[str]) -> None:
    _policies_subcommand("add", flags)


WRAPPED_VERBS = {verb.words: verb for verb in guidelines_grammar.VERBS if verb.cli_function}

EXAMPLES = {
    "guidelines show-policy-pack": ("papyrus guidelines show-policy-pack --section news --language es-419",),
    "guidelines list-policies": ("papyrus guidelines list-policies --json",),
    "guidelines export-policies": ("papyrus guidelines export-policies --file policies.yml --language es-419",),
    "guidelines import-style-profile": ("papyrus guidelines import-style-profile --profile publications/anthus/style-profile.yml",),
    "guidelines import-starter-policies": ("papyrus guidelines import-starter-policies plain-language",),
    "guidelines ensure-default-policies": ("papyrus guidelines ensure-default-policies",),
    "guidelines add-policies": ("papyrus guidelines add-policies --file pack.yml --dry-run",),
}


COMMAND_LINE_FILE_INPUTS = {"guidelines import-style-profile": ("profile",), "guidelines add-policies": ("file",), "guidelines export-policies": ("file",)}
COMMAND_LINE_FILE_OUTPUTS = {"guidelines export-policies": {"file": "file"}}
SHOW_POLICY_PACK_WORDS = "guidelines show-policy-pack"


def _refusing_a_server_side_output_path(handler):
    """On the hosted tools the pack comes back in the answer; a path to write is a command-line file."""
    def run(staff, principal, **arguments):
        from ..command_runner import InvalidArgument

        if getattr(staff, "through", None) != "cli" and "output" in arguments:
            raise InvalidArgument("--output writes a file on the machine that runs the command, so it is not available on the hosted tools: the pack is in the answer.", field="output")
        return handler(staff, principal, **arguments)

    return run


def _moves():
    for words, declaration in DECLARATIONS.items():
        wrapped_verb = replace(WRAPPED_VERBS[words], cli_function=f"{THIS_MODULE}:{SHIM_OF_WORDS[words]}")
        move = move_wrapped_verb(wrapped_verb, declaration)
        verb = replace(move.verb, examples=EXAMPLES[words], local_inputs=COMMAND_LINE_FILE_INPUTS.get(words, ()), local_outputs=COMMAND_LINE_FILE_OUTPUTS.get(words, {}))
        move = replace(move, verb=verb)
        if words == SHOW_POLICY_PACK_WORDS:
            move = replace(move, handler=_refusing_a_server_side_output_path(move.handler))
        yield move


MOVED, COMMANDS, VERBS, HANDLERS = module_parts(_moves())
