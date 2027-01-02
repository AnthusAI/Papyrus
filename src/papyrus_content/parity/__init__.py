"""Parity modules: the one place a verb that moved onto the caller's token is declared, so a move is a new file and never an edit to a shared one.

A module in this package exports four names:

* ``MOVED``: the verb's words -> a ``ParityDeclaration`` (least role, file inputs and outputs, whether it is offered on hosted tools, on a shared stack, on a tenant
  backend that does not own its unkeyed rows). A verb with no entry gets the cautious defaults.
* ``COMMANDS``: the ``RegisteredCommand`` rows the verbs run (a verb may instead name a command that already exists).
* ``VERBS``: the grammar ``Verb`` rows. A verb with the words of a wrapped command-line verb replaces it; any other words are added.
* ``HANDLERS``: handler name -> the function a command names; each runs on the staff adapter as ``handler(staff, principal, **arguments)`` behind the role gate
  and leaves an audit record.

``discover`` finds the modules, ``merge`` checks them and builds the combined registry and grammar, and ``command_registry`` and ``command_runner`` use the result.
With no module present the merge returns the registry and grammar it was given, unchanged.
"""
from __future__ import annotations

import functools
import importlib
import pkgutil
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Mapping

from .audit import write_audit
from .roles import (ADMIN, EDITOR, ParityDeclaration, ParityDeclarationError, coerced_declaration, enforce_role_gate,
                    role_of_caller)

PARITY_PACKAGE = "papyrus_content.parity"
SUPPORT_MODULES = frozenset({"roles", "audit", "adapter", "probe"})
REQUIRED_NAMES = ("MOVED", "COMMANDS", "VERBS", "HANDLERS")
INSTRUCTION_RULES = {"onInstructionOf": {"type": "string", "minLength": 1}, "quote": {"type": "string", "minLength": 1}}

__all__ = ["ADMIN", "EDITOR", "ParityDeclaration", "ParityDeclarationError", "ParityMerge", "ParityModule", "discover", "install_handlers", "merge", "role_of_caller"]


@dataclass(frozen=True)
class ParityModule:
    name: str
    moved: Mapping[str, Any]
    commands: tuple
    verbs: tuple
    handlers: Mapping[str, Callable]


def discover(package_name: str = PARITY_PACKAGE) -> tuple[ParityModule, ...]:
    """Every module directly inside the package, in name order, except the support modules and anything starting with an underscore. A module must export all four names."""
    package = importlib.import_module(package_name)
    found = []
    for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda item: item.name):
        if info.ispkg or info.name.startswith("_") or info.name in SUPPORT_MODULES or info.name.endswith("_test"):
            continue
        module = importlib.import_module(f"{package_name}.{info.name}")
        missing = [name for name in REQUIRED_NAMES if not hasattr(module, name)]
        if missing:
            raise ParityDeclarationError(f"The parity module {info.name} does not export {', '.join(missing)}.")
        found.append(ParityModule(info.name, dict(module.MOVED), tuple(module.COMMANDS), tuple(module.VERBS), dict(module.HANDLERS)))
    return tuple(found)


@dataclass(frozen=True)
class ParityMerge:
    """The checked result: the registry and grammar with the parity modules in, the handlers behind their gate, and the declaration of each verb."""

    registry: tuple
    grammar: tuple
    new_commands: tuple = ()
    handlers: Mapping[str, Callable] = field(default_factory=dict)
    declarations: Mapping[str, ParityDeclaration] = field(default_factory=dict)
    module_names: tuple[str, ...] = ()

    def withheld_words(self, *, shared_stack: bool, tenant: str | None, single_publication: bool) -> frozenset[str]:
        """The words of parity verbs a hosted tools function must not offer for this site: off by declaration, off on a shared stack, and off on a tenant backend
        that cannot show its unkeyed rows are its own, each unless the verb's declaration says otherwise."""
        withheld = set()
        for words, declaration in self.declarations.items():
            if (not declaration.offered_on_hosted_tools
                    or (shared_stack and not declaration.offered_on_shared_stack)
                    or (tenant and not single_publication and not declaration.offered_on_tenant_backend_without_owned_rows)):
                withheld.add(words)
        return frozenset(withheld)


def _with_instruction_arguments(command: Any) -> Any:
    missing = {name: rule for name, rule in INSTRUCTION_RULES.items() if name not in command.required and name not in command.optional}
    return replace(command, optional={**command.optional, **missing}) if missing else command


def _verb_with_files(verb: Any, declaration: ParityDeclaration) -> Any:
    """The verb with the declaration's file arguments made the command line's own: it reads each input file and writes each output file; the connector sends the content."""
    if not declaration.file_inputs and not declaration.file_outputs:
        return verb
    names = {**declaration.file_inputs, **declaration.file_outputs}
    return replace(verb, cli_flags={**verb.cli_flags, **names},
                   local_inputs=tuple(dict.fromkeys((*verb.local_inputs, *names))),
                   local_outputs={**verb.local_outputs, **declaration.file_outputs})


def _gated(handler: Callable, *, words: str, declaration: ParityDeclaration, writes: bool) -> Callable:
    @functools.wraps(handler)
    def run(self, principal, **arguments):
        try:
            role = enforce_role_gate(principal, self, declaration, arguments, words=words, writes=writes)
        except Exception:
            write_audit(principal, words=words, role=role_of_caller(principal, self), writes=writes, arguments=arguments, outcome="refused")
            raise
        try:
            result = handler(self, principal, **arguments)
        except Exception:
            write_audit(principal, words=words, role=role, writes=writes, arguments=arguments, outcome="failed")
            raise
        write_audit(principal, words=words, role=role, writes=writes, arguments=arguments, outcome="done")
        return result

    return run


def merge(modules: Iterable[ParityModule], *, registry: tuple, grammar: tuple, groups: Iterable[Any]) -> ParityMerge:
    """Check the modules against the registry and grammar they join and build the combined ones. Every refusal names the module and the words."""
    modules = tuple(modules)
    if not modules:
        return ParityMerge(registry, grammar)
    group_names = {group.name for group in groups}
    routes = {command.route: command for command in registry}
    positions = {verb.path: index for index, verb in enumerate(grammar)}
    result_grammar = list(grammar)
    claimed_words: dict[str, str] = {}
    claimed_handlers: dict[str, str] = {}
    new_commands: dict[str, Any] = {}
    declarations: dict[str, ParityDeclaration] = {}
    declaration_of_route: dict[str, ParityDeclaration] = {}
    words_of_route: dict[str, str] = {}
    handler_functions: dict[str, Callable] = {}
    for module in modules:
        for command in module.commands:
            if command.route in routes or command.route in new_commands:
                raise ParityDeclarationError(f"{module.name}: the command {command.route} is already registered.")
            if command.handler not in module.handlers:
                raise ParityDeclarationError(f"{module.name}: the command {command.route} names the handler {command.handler}, which HANDLERS does not hold.")
            if command.handler in claimed_handlers:
                raise ParityDeclarationError(f"{module.name}: the handler {command.handler} already runs {claimed_handlers[command.handler]}; each command has its own handler.")
            claimed_handlers[command.handler] = command.route
            new_commands[command.route] = command
        unknown_handlers = sorted(set(module.handlers) - {command.handler for command in module.commands})
        if unknown_handlers:
            raise ParityDeclarationError(f"{module.name}: HANDLERS names {unknown_handlers[0]}, which no command of the module runs.")
        verb_words = {verb.words for verb in module.verbs}
        stray = sorted(set(module.moved) - verb_words)
        if stray:
            raise ParityDeclarationError(f"{module.name}: MOVED names {stray[0]!r}, which is not the words of one of its verbs.")
        for verb in module.verbs:
            words = verb.words
            if words in claimed_words:
                raise ParityDeclarationError(f"{module.name}: the words {words!r} are already moved by {claimed_words[words]}.")
            claimed_words[words] = module.name
            if verb.noun not in group_names:
                raise ParityDeclarationError(f"{module.name}: {words!r} is in the group {verb.noun!r}, which does not exist.")
            if verb.cli_function or not verb.route:
                raise ParityDeclarationError(f"{module.name}: {words!r} must run a registered command, not a command-line function.")
            if verb.lane != "editorial":
                raise ParityDeclarationError(f"{module.name}: {words!r} is an editorial verb on the caller's token; its lane is not {verb.lane!r}.")
            if verb.route not in routes and verb.route not in new_commands:
                raise ParityDeclarationError(f"{module.name}: {words!r} runs {verb.route}, which no registered command or COMMANDS row provides.")
            declaration = coerced_declaration(module.moved.get(words, ParityDeclaration()), words)
            if verb.route in declaration_of_route and declaration_of_route[verb.route] != declaration:
                raise ParityDeclarationError(f"{module.name}: the verbs that run {verb.route} are declared differently.")
            declaration_of_route[verb.route] = declaration
            words_of_route.setdefault(verb.route, words)
            declarations[words] = declaration
            replaced = positions.get(verb.path)
            placed = _verb_with_files(verb, declaration)
            if replaced is None:
                positions[verb.path] = len(result_grammar)
                result_grammar.append(placed)
            else:
                old = result_grammar[replaced]
                if not old.cli_function:
                    raise ParityDeclarationError(f"{module.name}: {words!r} is already a verb that runs a registered command; only a wrapped command-line verb is replaced.")
                result_grammar[replaced] = replace(placed, guide=placed.guide or old.guide)
        for command in module.commands:
            if command.route not in declaration_of_route:
                raise ParityDeclarationError(f"{module.name}: the command {command.route} has no verb in VERBS, so nothing could run it.")
            declaration = declaration_of_route[command.route]
            checked = _with_instruction_arguments(command) if declaration.least_role == ADMIN and command.writes == "writes" else command
            new_commands[command.route] = checked
            handler_functions[command.handler] = _gated(module.handlers[command.handler], words=words_of_route[command.route], declaration=declaration,
                                                        writes=checked.writes == "writes")
    return ParityMerge(registry + tuple(new_commands.values()), tuple(result_grammar), tuple(new_commands.values()), handler_functions, declarations,
                       tuple(module.name for module in modules))


def install_handlers(staff_class: type, merged: ParityMerge) -> None:
    """Put each parity handler on the staff adapter, where a registered command finds it by name. A name the adapter already has is a collision, never an override."""
    for name, handler in merged.handlers.items():
        if hasattr(staff_class, name):
            raise ParityDeclarationError(f"The handler {name} already exists on {staff_class.__name__}.")
        setattr(staff_class, name, handler)
