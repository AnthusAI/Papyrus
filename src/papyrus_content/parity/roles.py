"""Who may run a moved verb: the two staff roles, the declaration a parity module makes for each of its verbs, and the gate every parity handler runs behind.

A moved verb is declared with the least role that may run it. The default is the strictest, ``admin``, so a verb that says nothing is never opened to editors by
accident. A caller's role is the role of the person behind it: an agent has no role of its own and inherits its person's. An admin write by an agent also quotes
whose instruction it followed (``onInstructionOf``) and their words (``quote``), the same record a Reference decision keeps.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

EDITOR = "editor"
ADMIN = "admin"
ROLES = (EDITOR, ADMIN)
INSTRUCTION_ARGUMENTS = ("onInstructionOf", "quote")
SCHEDULED_KNOWLEDGE_RUN_VENDOR = "Papyrus"
SCHEDULED_KNOWLEDGE_RUN_PRODUCT = "scheduled-knowledge-run"


def declares_a_scheduled_knowledge_run(actor: Mapping[str, Any]) -> bool:
    """True for the declaration the scheduled knowledge run's task makes (infra/knowledge-run/command-line-environment.json): an autonomous agent named for it."""
    return (actor.get("actorKind") == "agent" and actor.get("executionMode") == "autonomous"
            and actor.get("agentVendor") == SCHEDULED_KNOWLEDGE_RUN_VENDOR and actor.get("agentProduct") == SCHEDULED_KNOWLEDGE_RUN_PRODUCT)


class ParityDeclarationError(ValueError):
    """A parity module declares something the discovery cannot accept; raised when the registry is built, so a bad declaration fails every import and every test."""


@dataclass(frozen=True)
class ParityDeclaration:
    """What a parity module says about one verb it moves, keyed in ``MOVED`` by the verb's words.

    Every default is the cautious one: admin only, offered on a dedicated stack's hosted tools, never on a shared stack, never on a tenant backend that cannot show
    that its unkeyed rows are its own, and open to agents (a person-only verb says so).

    ``scheduled_knowledge_run_needs_no_instruction`` lets the scheduled knowledge run, and nothing else, make this admin write without quoting a person's instruction:
    the caller must be on the AWS operator lane and declare itself the scheduled run (``declares_a_scheduled_knowledge_run``). A person's agent, on any lane, still quotes.
    Declare it for the one verb the run's stages call that way.

    ``no_instruction_flags`` names the arguments (by argument name, for example ``dryRun`` and ``check``) that turn the call into one that writes nothing. A call that carries
    one of them as true is exempt from the agent's quote of an instruction, and from nothing else: the verb stays admin only. Declare it only for a verb whose handler
    really has a no-write path for that flag.
    """

    least_role: str = ADMIN
    file_inputs: Mapping[str, str] = field(default_factory=dict)
    file_outputs: Mapping[str, str] = field(default_factory=dict)
    offered_on_hosted_tools: bool = True
    offered_on_shared_stack: bool = False
    offered_on_tenant_backend_without_owned_rows: bool = False
    person_only: bool = False
    no_instruction_flags: tuple[str, ...] = ()
    scheduled_knowledge_run_needs_no_instruction: bool = False

    def __post_init__(self) -> None:
        if self.least_role not in ROLES:
            raise ParityDeclarationError(f"A verb's least role is one of {', '.join(ROLES)}, not {self.least_role!r}.")


def coerced_declaration(value: Any, words: str) -> ParityDeclaration:
    if isinstance(value, ParityDeclaration):
        return value
    if isinstance(value, Mapping):
        try:
            return ParityDeclaration(**value)
        except TypeError as error:
            raise ParityDeclarationError(f"The MOVED entry for {words!r} names a field a declaration does not have: {error}") from None
    raise ParityDeclarationError(f"The MOVED entry for {words!r} is a ParityDeclaration or a mapping of its fields.")


class UnsettledSite:
    """The client of a command-line run that has settled no site yet, with the reason. Nothing can be read or written through it: any use raises that reason.
    A wrapped function never sees it. It parses its flags first and settles its own site when it needs one, so its usage errors need no site."""

    tenant_id = None
    endpoint = None

    def __init__(self, reason: Exception):
        self._reason = reason

    def __getattr__(self, name: str):
        raise self._reason


def site_is_unsettled(staff: Any) -> bool:
    return isinstance(getattr(staff, "client", None), UnsettledSite)


def role_of_caller(principal: Any, staff: Any) -> str:
    """The role of the person behind the call. An operator on the AWS lane and a member of the site's admin group are admins; any other staff identity is an editor.
    An agent is not asked for a role of its own: it carries its person's token, and the staff adapter describes that token."""
    if getattr(principal, "is_operator", False) or getattr(staff, "site_admin", False):
        return ADMIN
    return EDITOR


def _quoted(arguments: Mapping[str, Any], name: str) -> bool:
    value = arguments.get(name)
    return isinstance(value, str) and bool(value.strip())


def _call_writes_nothing(declaration: ParityDeclaration, arguments: Mapping[str, Any]) -> bool:
    return any(arguments.get(name) is True for name in declaration.no_instruction_flags)


def enforce_role_gate(principal: Any, staff: Any, declaration: ParityDeclaration, arguments: Mapping[str, Any], *, words: str, writes: bool) -> str:
    """Refuse a call the declaration does not allow, before the handler runs; return the caller's role for the audit record.
    With no site settled there is no token to read a role from and no site to change, so an admin verb goes on to its own argument checks and its own sign-in refusal."""
    from ..command_runner import InvalidArgument, ToolForbidden

    role = role_of_caller(principal, staff)
    is_agent = bool(getattr(principal, "is_agent", False))
    if declaration.person_only and is_agent:
        raise ToolForbidden(f"papyrus {words} can be run only by a person, not by an agent. Ask the person to run it.")
    if declaration.least_role == ADMIN and role != ADMIN and not site_is_unsettled(staff):
        raise ToolForbidden(f"papyrus {words} is for the site's admin group (admin). Ask an admin to run it.")
    scheduled_run_is_exempt = declaration.scheduled_knowledge_run_needs_no_instruction and bool(getattr(principal, "is_scheduled_knowledge_run", False))
    if declaration.least_role == ADMIN and writes and is_agent and not scheduled_run_is_exempt and not _call_writes_nothing(declaration, arguments):
        missing = [name for name in INSTRUCTION_ARGUMENTS if not _quoted(arguments, name)]
        if missing:
            raise InvalidArgument(f"papyrus {words} is an admin write, so an agent quotes whose instruction it followed and their words: give --on-instruction-of and --quote.",
                                  field=missing[0])
    return role
