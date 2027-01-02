"""The adapter that lets a wrapped command-line verb run, unchanged, as a registered command on the caller's own site sign-in (parity route 1).

A parity module names a verb that ``grammar/<group>.py`` declares with ``wrapped(...)`` and calls ``move_wrapped_verb`` for it. The result is the four things discovery wants: the
registered command (its argument rule built from the options, positionals and required flags the wrapped verb already declares), the verb that runs it, the handler and the
declaration. The handler gives the function the caller's client through ``graphql_authoring.caller_client`` (never the environment), runs it with the words rebuilt from the
arguments, captures what it prints and its exit code, and answers ``{text, exitCode}`` (and ``json`` when the function was asked for JSON and printed it).

Two surfaces run the same handler. The command line prints the captured text as the function printed it, reads and writes the files its flags name itself, and lets the
function's own errors surface as they did. The hosted tools refuse the flags that choose a sign-in or a backend, take a file input as ``body`` or ``<name>Text`` and return a
file output in the answer, bound a call by time and size, and, where the function pages, answer one batch with a continue token.

This module is support for parity modules, not one: it is listed in ``SUPPORT_MODULES``.
"""
from __future__ import annotations

import contextlib
import importlib
import io
import json
import re
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, NamedTuple

from ..command_registry import EDITORIAL, STAFF, Positional, RegisteredCommand, Verb, argument_name
from .roles import INSTRUCTION_ARGUMENTS, ParityDeclaration, ParityDeclarationError, site_is_unsettled

REFUSED_ON_THE_CONNECTOR = ("auth", "backend", "site", "tenant", "endpoint", "profile")
BATCH_SECONDS_ON_THE_CONNECTOR = 20.0
MAX_FILE_BYTES = 1_000_000
MAX_TEXT_BYTES = 200_000
CONTINUE_ARGUMENT = "after"
BODY_ARGUMENT = "body"
SERIAL_RUN_WAIT_SECONDS = 5.0

_CAPTURE_LOCK = threading.Lock()


@dataclass(frozen=True)
class PagingRule:
    """How a wrapped function pages: the flag that takes the continue token, the flag that bounds a batch, the largest batch a hosted call may run, and where the next token
    appears in what the function printed (the key of its JSON, else the first group of ``token_pattern``)."""

    token_flag: str = "next-token"
    batch_flag: str = "limit"
    batch_size: int = 50
    token_key: str = "nextToken"
    token_pattern: str = r"next[-_ ]?token\W+([A-Za-z0-9+/=_.\-]+)"


class ParityModuleParts(NamedTuple):
    """The four names a parity module exports, in the order ``MOVED, COMMANDS, VERBS, HANDLERS = module_parts(moves)`` unpacks them."""

    moved: dict
    commands: tuple
    verbs: tuple
    handlers: dict


@dataclass(frozen=True)
class WrappedMove:
    words: str
    declaration: ParityDeclaration
    command: RegisteredCommand
    verb: Verb
    handler_name: str
    handler: Callable


MOVED: dict = {}
COMMANDS: tuple = ()
VERBS: tuple = ()
HANDLERS: dict = {}


def module_parts(moves: Iterable[WrappedMove]) -> ParityModuleParts:
    moves = tuple(moves)
    return ParityModuleParts({move.words: move.declaration for move in moves}, tuple(move.command for move in moves), tuple(move.verb for move in moves),
                             {move.handler_name: move.handler for move in moves})


COMMAND_LINE_ONLY_SENTENCES = (
    "Operator command: runs on the command line only, with AWS credentials (papyrus --auth iam).",
    "Writes to the site, so it runs on the command line only, with AWS credentials (papyrus --auth iam).",
    "Runs on the command line only, signed in with papyrus login or with AWS credentials (papyrus --auth iam).",
)


def _help_for_the_signed_in_caller(help_text: str, declaration: ParityDeclaration) -> str:
    sentence = f"Runs on the caller's own sign-in ({declaration.least_role} or above), on the command line after papyrus login and on the connector; AWS credentials are not needed."
    for stale in COMMAND_LINE_ONLY_SENTENCES:
        help_text = help_text.replace(stale, sentence)
    return help_text


def move_wrapped_verb(wrapped_verb: Verb, declaration: ParityDeclaration | None = None, *, paging: PagingRule | None = None,
                      seconds_on_the_connector: float = BATCH_SECONDS_ON_THE_CONNECTOR) -> WrappedMove:
    """The parts of one wrapped verb moved onto the caller's token. A declared file input or output names the function's own flag (``{argument: flag spelling}``)."""
    declaration = declaration or ParityDeclaration()
    if not wrapped_verb.cli_function or wrapped_verb.options is None:
        raise ParityDeclarationError(f"{wrapped_verb.words!r} is not a wrapped command-line verb that declares its options, so the adapter cannot move it.")
    options = dict(wrapped_verb.options)
    spelling_of = {argument_name(spelling): spelling for spelling in options}
    if len(spelling_of) != len(options):
        raise ParityDeclarationError(f"{wrapped_verb.words!r}: two of its flags spell the same tool argument.")
    file_flags = {**declaration.file_inputs, **declaration.file_outputs}
    for name, spelling in file_flags.items():
        if spelling not in options:
            raise ParityDeclarationError(f"{wrapped_verb.words!r}: the file argument {name!r} names the flag {spelling!r}, which the verb does not declare.")
    reserved = {BODY_ARGUMENT, *(f"{name}Text" for name in declaration.file_inputs), *([CONTINUE_ARGUMENT] if paging else []), *file_flags}
    clash = sorted((set(spelling_of) - {argument_name(spelling) for spelling in file_flags.values()}) & reserved)
    if clash:
        raise ParityDeclarationError(f"{wrapped_verb.words!r}: the flag --{spelling_of[clash[0]]} is a name the adapter uses for a file or a continue token.")
    if paging:
        for flag in (paging.token_flag, paging.batch_flag):
            if flag not in options:
                raise ParityDeclarationError(f"{wrapped_verb.words!r}: the paging rule names --{flag}, which the verb does not declare.")

    file_arguments = {argument_name(spelling) for spelling in file_flags.values()}
    required = tuple(argument_name(spelling) for spelling in wrapped_verb.required)
    schema_required = {name: dict(options[spelling_of[name]]) for name in required if name not in file_arguments}
    schema_optional = {argument_name(spelling): dict(rule) for spelling, rule in options.items() if argument_name(spelling) not in file_arguments and argument_name(spelling) not in required}
    single_body = len(declaration.file_inputs) == 1
    for name in declaration.file_inputs:
        schema_optional[f"{name}Text"] = {"type": "string"}
    if single_body:
        schema_optional[BODY_ARGUMENT] = {"type": "string"}
    if paging:
        schema_optional[CONTINUE_ARGUMENT] = {"type": "string", "minLength": 1}
    command_word = "-".join(word for word in (wrapped_verb.sub_noun, wrapped_verb.verb) if word)
    handler_name = "parity_wrapped_" + re.sub(r"\W", "_", f"{wrapped_verb.noun}_{command_word}")
    command = RegisteredCommand(wrapped_verb.noun, command_word, STAFF, handler_name, schema_required, schema_optional,
                                writes="reads" if wrapped_verb.writes is False else "writes",
                                operator_extra={name: {"type": "string"} for name in file_flags})
    flags = {name: spelling for name, spelling in spelling_of.items()}
    flags.update({f"{name}Text": f"{spelling}-text" for name, spelling in declaration.file_inputs.items()})
    if paging:
        flags[CONTINUE_ARGUMENT] = CONTINUE_ARGUMENT
    moved_verb = Verb(f"{wrapped_verb.noun}:{command_word}", wrapped_verb.noun, wrapped_verb.verb, wrapped_verb.stage, wrapped_verb.summary, _help_for_the_signed_in_caller(wrapped_verb.help, declaration), wrapped_verb.examples,
                      sub_noun=wrapped_verb.sub_noun, lane=EDITORIAL, positionals=tuple(Positional(argument_name(item.name), item.label, item.variadic) for item in wrapped_verb.positionals),
                      flags=flags, required=tuple(name for name in required if name not in file_arguments),
                      body=BODY_ARGUMENT if single_body else "", guide=wrapped_verb.guide,
                      before_site_checks=wrapped_verb.before_site_checks, required_files=tuple(name for name, spelling in file_flags.items() if argument_name(spelling) in required))
    plan = _Plan(wrapped_verb.words, wrapped_verb.cli_function, spelling_of, tuple(options), {name: options[spelling]["type"] for name, spelling in
                 ((argument_name(spelling), spelling) for spelling in options)}, {name: bool(options[spelling_of[name]].get("repeatable")) for name in spelling_of},
                 tuple(argument_name(item.name) for item in wrapped_verb.positionals), {argument_name(item.name): item.variadic for item in wrapped_verb.positionals},
                 dict(declaration.file_inputs), dict(declaration.file_outputs), single_body, required, paging, seconds_on_the_connector)

    def handler(staff, principal, **arguments):
        return run_wrapped(plan, staff, arguments)

    handler.plan = plan
    return WrappedMove(wrapped_verb.words, declaration, command, moved_verb, handler_name, handler)


@dataclass(frozen=True)
class _Plan:
    words: str
    function: str
    spelling_of: Mapping[str, str]
    option_order: tuple[str, ...]
    kinds: Mapping[str, str]
    repeatable: Mapping[str, bool]
    positional_names: tuple[str, ...]
    variadic: Mapping[str, bool]
    file_inputs: Mapping[str, str]
    file_outputs: Mapping[str, str]
    single_body: bool
    required: tuple[str, ...]
    paging: PagingRule | None
    seconds_on_the_connector: float


def _errors():
    from ..command_runner import InvalidArgument, ToolError, ToolForbidden

    return InvalidArgument, ToolError, ToolForbidden


def _stopped(message: str):
    InvalidArgument, ToolError, _ = _errors()

    class RunTooLong(ToolError):
        code = "unavailable"

    return RunTooLong(message)


def _argv(plan: _Plan, arguments: Mapping[str, Any], file_paths: Mapping[str, str]) -> list[str]:
    """The words the function always took: the positionals first, then each flag the call gave, in the order the verb declares them."""
    words: list[str] = []
    for name in plan.positional_names:
        if name in arguments:
            value = arguments[name]
            words.extend(str(value).split() if plan.variadic[name] else [str(value)])
    positional = set(plan.positional_names)
    for spelling in plan.option_order:
        name = argument_name(spelling)
        if name in positional:
            continue
        if spelling in file_paths:
            words.extend([f"--{spelling}", file_paths[spelling]])
            continue
        if name not in arguments:
            continue
        value = arguments[name]
        if plan.kinds[name] == "boolean":
            if value:
                words.append(f"--{spelling}")
            continue
        for each in (value if plan.repeatable[name] and isinstance(value, list) else [value]):
            words.extend([f"--{spelling}", json.dumps(each) if isinstance(each, (dict, list)) else str(each)])
    return words


def _function_of(plan: _Plan) -> Callable[[list[str]], Any]:
    module, _, name = plan.function.partition(":")
    target = module if module.startswith(("papyrus_content.", "papyrus.")) else f"{__package__.rsplit('.', 1)[0]}.{module}"
    return getattr(importlib.import_module(target), name)


def _exit_code(value: Any) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    return value if isinstance(value, int) else 1


def _captured_run(function: Callable, argv: list[str], client: Any, *, capture_errors: bool, on_the_command_line: bool) -> dict:
    """Run the function with the caller's client in this thread's context, capturing what it prints. Returns text, errors, exit code and any exception.
    With no client (a command-line run that has settled no site) the function settles its own site when it asks for one."""
    from ..graphql_authoring import caller_client

    out, err = io.StringIO(), io.StringIO()
    outcome: dict[str, Any] = {"exitCode": 0, "error": None}
    redirects = [contextlib.redirect_stdout(out)] + ([contextlib.redirect_stderr(err)] if capture_errors else [])
    with contextlib.ExitStack() as stack:
        for redirect in redirects:
            stack.enter_context(redirect)
        if client is not None:
            stack.enter_context(caller_client(client))
        try:
            outcome["exitCode"] = _exit_code(function(argv))
        except SystemExit as stop:
            outcome["exitCode"] = _exit_code(stop.code) if not isinstance(stop.code, str) else 1
            if isinstance(stop.code, str):
                print(stop.code, file=err if capture_errors else __import__("sys").stderr)
        except Exception as error:   # noqa: BLE001 - on the command line the function's own error surfaces as it always did; on the connector it is answered
            outcome["error"] = error
    outcome["text"], outcome["errorText"] = out.getvalue(), err.getvalue()
    return outcome


def _run_serially(plan: _Plan, function: Callable, argv: list[str], client: Any, *, on_the_command_line: bool) -> dict:
    """Standard output is the process's, so runs through the adapter take turns. On the connector a run that overstays its time is refused (a thread cannot be stopped,
    so the next call waits for it, or is refused while it is still running)."""
    import contextvars

    if on_the_command_line:
        with _CAPTURE_LOCK:
            return _captured_run(function, argv, client, capture_errors=False, on_the_command_line=True)
    if not _CAPTURE_LOCK.acquire(timeout=SERIAL_RUN_WAIT_SECONDS):
        raise _stopped(f"papyrus {plan.words} cannot start: another command of this site is still running. Try again in a moment.")
    box: dict[str, Any] = {}
    context = contextvars.copy_context()

    def work():
        try:
            box["outcome"] = context.run(_captured_run, function, argv, client, capture_errors=True, on_the_command_line=False)
        finally:
            _CAPTURE_LOCK.release()

    thread = threading.Thread(target=work, name=f"parity-{plan.words}", daemon=True)
    thread.start()
    thread.join(plan.seconds_on_the_connector)
    if thread.is_alive():
        raise _stopped(f"papyrus {plan.words} ran too long for one hosted call and was not finished. Narrow it (a smaller scope or limit), or run it from the command line.")
    return box["outcome"]


def _refuse_connector_flags(plan: _Plan, arguments: Mapping[str, Any]) -> None:
    InvalidArgument, _, _ = _errors()
    for name in REFUSED_ON_THE_CONNECTOR:
        if name in arguments:
            raise InvalidArgument(f"--{name} is not available on the hosted tools: a hosted call runs on your own sign-in and chooses no site, backend or credentials.", field=name)


def _file_inputs(plan: _Plan, arguments: dict, local_inputs: Mapping[str, Any], folder: Path, *, on_the_command_line: bool) -> dict[str, str]:
    InvalidArgument, _, _ = _errors()
    paths: dict[str, str] = {}
    body = arguments.pop(BODY_ARGUMENT, None) if plan.single_body else None
    for name, spelling in plan.file_inputs.items():
        text = arguments.pop(f"{name}Text", None)
        text = body if text is None else text
        given_path = local_inputs.get(name)
        if given_path is not None:
            paths[spelling] = str(given_path)
        elif text is not None:
            if len(text.encode("utf-8")) > MAX_FILE_BYTES:
                raise InvalidArgument(f"The text for --{spelling} is longer than {MAX_FILE_BYTES} bytes.", field=f"{name}Text")
            target = folder / f"input-{name}"
            target.write_text(text, encoding="utf-8")
            paths[spelling] = str(target)
        elif argument_name(spelling) in plan.required:
            raise InvalidArgument(f"Missing the text for --{spelling}: give it as {'body or ' if plan.single_body else ''}{name}Text.", field=f"{name}Text")
    return paths


def _next_token(plan: _Plan, text: str) -> str | None:
    rule = plan.paging
    try:
        parsed = json.loads(text)
    except ValueError:
        parsed = None
    if isinstance(parsed, dict):
        token = parsed.get(rule.token_key)
        return str(token) if token else None
    found = re.search(rule.token_pattern, text, re.IGNORECASE)
    return found.group(1) if found else None


def _set_at(answer: dict, dotted: str, value: str) -> None:
    *parents, last = dotted.split(".")
    for word in parents:
        answer = answer.setdefault(word, {})
    answer[last] = value


def run_wrapped(plan: _Plan, staff: Any, arguments: Mapping[str, Any]) -> dict:
    """Run the wrapped function for one call and answer what it did. The caller's client is ``staff.client``: the command line's signed-in client or the hosted call's."""
    InvalidArgument, ToolError, _ = _errors()
    on_the_command_line = getattr(staff, "through", None) == "cli"
    arguments = {name: value for name, value in arguments.items() if name not in INSTRUCTION_ARGUMENTS}
    if not on_the_command_line:
        _refuse_connector_flags(plan, arguments)
    _make_text_renderer_available(plan.words)
    after = arguments.pop(CONTINUE_ARGUMENT, None) if plan.paging else None
    with tempfile.TemporaryDirectory(prefix="papyrus-parity-") as scratch:
        folder = Path(scratch)
        paths = _file_inputs(plan, arguments, dict(getattr(staff, "local_inputs", None) or {}), folder, on_the_command_line=on_the_command_line)
        files_the_function_writes_itself = getattr(staff, "local_outputs", None) if on_the_command_line else None
        if files_the_function_writes_itself is None:
            outputs = {name: folder / f"output-{name}" for name in plan.file_outputs}
            paths.update({spelling: str(outputs[name]) for name, spelling in plan.file_outputs.items()})
        else:
            outputs = {}
            paths.update({plan.file_outputs[name]: str(path) for name, path in files_the_function_writes_itself.items()})
        batch_arguments = dict(arguments)
        if plan.paging and not on_the_command_line:
            wanted = arguments.get(argument_name(plan.paging.batch_flag))
            batch_arguments[argument_name(plan.paging.batch_flag)] = min(wanted, plan.paging.batch_size) if isinstance(wanted, int) else plan.paging.batch_size
            if after:
                batch_arguments[argument_name(plan.paging.token_flag)] = after
        argv = _argv(plan, batch_arguments, paths)
        if on_the_command_line:
            from ..env import load_dotenv

            load_dotenv()
        client = None if on_the_command_line and site_is_unsettled(staff) else staff.client
        outcome = _run_serially(plan, _function_of(plan), argv, client, on_the_command_line=on_the_command_line)
        error = outcome["error"]
        if error is not None:
            if on_the_command_line:
                print(outcome["text"], end="")
            if on_the_command_line or isinstance(error, (ToolError, PermissionError)) or type(error).__name__ == "GraphQLRequestError":
                raise error
            if isinstance(error, ValueError):
                raise InvalidArgument(str(error).splitlines()[0] if str(error) else f"papyrus {plan.words} was given something it cannot use.") from None
            raise _stopped(f"papyrus {plan.words} stopped with an error ({type(error).__name__}).") from None
        text = outcome["text"]
        answer: dict[str, Any] = {"text": text, "exitCode": outcome["exitCode"]}
        if not on_the_command_line:
            if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
                answer["text"], answer["truncated"] = text.encode("utf-8")[:MAX_TEXT_BYTES].decode("utf-8", "ignore"), True
            if outcome["errorText"]:
                answer["errorText"] = outcome["errorText"][:MAX_TEXT_BYTES]
        if arguments.get("json"):
            try:
                answer["json"] = json.loads(text)
            except ValueError:
                pass
        if outcome["exitCode"]:
            answer["ok"] = False
        for name, target in outputs.items():
            if not target.exists():
                continue
            if target.stat().st_size > MAX_FILE_BYTES and not on_the_command_line:
                raise _stopped(f"The file --{plan.file_outputs[name]} is longer than {MAX_FILE_BYTES} bytes, too long for one hosted answer. Narrow the request.")
            try:
                _set_at(answer, plan.file_outputs[name], target.read_text(encoding="utf-8"))
            except UnicodeDecodeError:
                raise _stopped(f"The file --{plan.file_outputs[name]} is not text, so a hosted answer cannot carry it.") from None
        if plan.paging and not on_the_command_line:
            token = _next_token(plan, text)
            if token:
                answer["continueToken"] = token
                answer["message"] = f"Still running: this batch is done and more remains; continue with --{CONTINUE_ARGUMENT} {token}."
        return answer


def text_lines(result: Any, arguments: Any = None) -> list[str]:
    """What the command line prints for an answer: the text the function printed, line for line."""
    text = result.get("text", "") if isinstance(result, dict) else ""
    lines = text.split("\n")
    return lines[:-1] if lines and lines[-1] == "" else lines


def _make_text_renderer_available(words: str) -> None:
    from .. import command_registry

    command_registry.TEXT_RENDERERS.setdefault(words, text_lines)
