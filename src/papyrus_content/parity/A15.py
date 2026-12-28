"""Work item A15: the session and system reads (links, whoami, the access and schema checks, the published list, the address check and the two procedure guards)
moved onto the caller's own site sign-in.

Six verbs run their existing function unchanged through the adapter. Three need a decision of their own, written below:

* ``whoami`` keeps the command line's function (the sign-ins stored on this machine) and answers on the hosted tools who the server says the caller is.
* ``system config check-access`` builds its own client in the old function, so a shim checks the caller's client instead; the AWS identity line stays with the old function,
  run only by an operator on the command line with ``--auth iam``.
* ``system pages verify-addresses`` fetches a web address the caller names, so the hosted tools accept only an address that resolves to the public internet.
"""
from __future__ import annotations

import ipaddress
import json
import socket
from dataclasses import replace
from urllib.parse import urlsplit

from ..grammar import procedures, session, system
from .adapter import module_parts, move_wrapped_verb
from ..user_auth_mode import iam_requested
from .roles import ADMIN, EDITOR, ParityDeclaration, role_of_caller

READ_ON_SHARED_STACK = ParityDeclaration(least_role=EDITOR, offered_on_shared_stack=True, offered_on_tenant_backend_without_owned_rows=True)
SITE_SELECTION_ARGUMENTS = ("sites", "all", "config", "publication", "noRenew")


def _on_the_command_line(staff) -> bool:
    return getattr(staff, "through", None) == "cli"


def _text_answer(lines: list[str], *, exit_code: int = 0, as_json=None) -> dict:
    answer = {"text": "".join(f"{line}\n" for line in lines), "exitCode": exit_code}
    if as_json is not None:
        answer["json"] = as_json
    if exit_code:
        answer["ok"] = False
    return answer


def _who_the_server_says_the_caller_is(staff, principal, **arguments) -> dict:
    from ..command_runner import InvalidArgument

    given = [name for name in SITE_SELECTION_ARGUMENTS if name in arguments]
    if given:
        raise InvalidArgument(f"--{given[0]} chooses a sign-in kept on a machine, so it is not available on the hosted tools: a hosted call answers for your own sign-in.", field=given[0])
    client = getattr(staff, "client", None)
    identity = {"subject": principal.subject, "kind": "agent" if getattr(principal, "is_agent", False) else "person", "role": role_of_caller(principal, staff),
                "groups": ["admin"] if role_of_caller(principal, staff) == ADMIN else ["editor"], "tenantId": getattr(client, "tenant_id", None)}
    if getattr(principal, "delegated_by", None):
        identity["onBehalfOf"] = principal.delegated_by
    return _text_answer([json.dumps(identity, indent=2, sort_keys=True)], as_json=identity)


def _check_the_callers_client_reaches_the_site(staff, principal, **arguments) -> dict:
    client = staff.client
    client.inspect_reachability()
    endpoint = getattr(client, "endpoint", None)
    return _text_answer([f"GraphQL endpoint: {endpoint}" if endpoint else "GraphQL endpoint: the site you are signed in to",
                         "Auth source: the signed-in lane (`papyrus login`); no AWS credentials are used", "GraphQL reachability: ok"])


def _refuse_an_address_that_is_not_the_public_internet(address: str) -> None:
    from ..command_runner import InvalidArgument

    parts = urlsplit(address)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise InvalidArgument("--site-url must be an https address on the public internet, such as https://example.com. Check a local preview from the command line.", field="siteUrl")
    try:
        resolved = {item[4][0] for item in socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)}
    except OSError:
        raise InvalidArgument(f"The host {parts.hostname} does not resolve, so its addresses cannot be checked.", field="siteUrl") from None
    if not resolved or any(not ipaddress.ip_address(ip.split("%")[0]).is_global for ip in resolved):
        raise InvalidArgument("--site-url must be an address on the public internet; this host resolves to a private or local address. Check a local preview from the command line.", field="siteUrl")


def _on_the_connector_only(guard, move_handler):
    def run(staff, principal, **arguments):
        if not _on_the_command_line(staff):
            guard(arguments)
        return move_handler(staff, principal, **arguments)

    return run


def _whoami_handler(move_handler):
    def run(staff, principal, **arguments):
        return move_handler(staff, principal, **arguments) if _on_the_command_line(staff) else _who_the_server_says_the_caller_is(staff, principal, **arguments)

    return run


def _check_access_handler(move_handler):
    def run(staff, principal, **arguments):
        if _on_the_command_line(staff) and iam_requested():
            return move_handler(staff, principal, **arguments)
        return _check_the_callers_client_reaches_the_site(staff, principal, **arguments)

    return run


def _verify_addresses_guard(arguments: dict) -> None:
    _refuse_an_address_that_is_not_the_public_internet(str(arguments.get("siteUrl") or ""))


WRAPPED_VERBS = {verb.path: verb for module in (session, system, procedures) for verb in module.VERBS}


def _moved(words: str, declaration: ParityDeclaration, *, writes: bool = False, handler_for=None, examples: tuple[str, ...] = ()):
    move = move_wrapped_verb(WRAPPED_VERBS[tuple(words.split())], declaration)
    if writes:
        move = replace(move, command=replace(move.command, writes="writes"))
    if examples:
        move = replace(move, verb=replace(move.verb, examples=examples))
    if handler_for:
        move = replace(move, handler=handler_for(move.handler))
    return move


MOVES = (
    _moved("links", READ_ON_SHARED_STACK),
    _moved("whoami", READ_ON_SHARED_STACK, handler_for=_whoami_handler),
    _moved("system config check-access", READ_ON_SHARED_STACK, handler_for=_check_access_handler, examples=("papyrus system config check-access",)),
    _moved("system config check-schema", READ_ON_SHARED_STACK, examples=("papyrus system config check-schema --type Item --fields id,title",)),
    _moved("system content list-published", ParityDeclaration(least_role=EDITOR, offered_on_shared_stack=True), examples=("papyrus system content list-published",)),
    _moved("system pages verify-addresses", ParityDeclaration(least_role=ADMIN, file_inputs={"preSwitchFile": "pre-switch-file"}),
           handler_for=lambda handler: _on_the_connector_only(_verify_addresses_guard, handler)),
    _moved("procedures check-wake-guard", ParityDeclaration(least_role=ADMIN, no_instruction_flags=("dryRun",)), writes=True,
           examples=("papyrus procedures check-wake-guard --procedure-key digest --dry-run",)),
    _moved("procedures check-reference-action-contract", READ_ON_SHARED_STACK),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
