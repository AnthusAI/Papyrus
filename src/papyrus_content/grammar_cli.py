"""The papyrus command line, front end of the papyrus grammar (PPY-6326a5).

``papyrus <group> [<sub-noun>] <verb> [<id>] [--flag value]`` is parsed by ``command_grammar`` and run through ``command_runner.run_command``, the same
handlers the hosted ``papyrus`` tool reaches. This module owns what only a command line has: ``--json``, ``--body-file``, the site and the lane, text
output and exit codes.

Every group is moved (``Group.cli_migrated``); a word that is no group's is answered by the old dispatch, which only says it is unsupported.
"""
from __future__ import annotations

import importlib
import json
import os
import sys
from typing import Any, Callable, TextIO

from .command_grammar import CommandLineError, Guide, Help, Run, parse_command, usage_line
from .command_registry import CLI_GROUPS, EDITORIAL, OPERATOR_WRITE, TEXT_RENDERERS, Verb
from .grammar_help import guide_topic, guide_topics, render_help

CLI_ONLY_FLAGS = ("--json", "--body-file")
GUIDE_WORDS = {"help", "--help", "-h", "guide"}


def _strip_cli_flags(args: list[str]) -> tuple[list[str], bool, str | None]:
    """The line without ``--json`` and ``--body-file PATH`` (read before any ``--``), whether ``--json`` was given, and the body path."""
    kept: list[str] = []
    as_json, body = False, None
    index = 0
    while index < len(args):
        token = args[index]
        if token == "--":
            kept.extend(args[index:])
            break
        if token == "--json":
            as_json = True
        elif token == "--body-file" or token.startswith("--body-file="):
            if token == "--body-file":
                if index + 1 >= len(args):
                    raise CommandLineError("invalid_argument", "--body-file needs a path (or - for standard input).", "papyrus help")
                body, index = args[index + 1], index + 1
            else:
                body = token.split("=", 1)[1]
            if not body:
                raise CommandLineError("invalid_argument", "--body-file needs a path (or - for standard input).", "papyrus help")
        else:
            kept.append(token)
        index += 1
    return kept, as_json, body


def _take_front_matter_file(tokens: list[str]) -> tuple[list[str], str | None]:
    """The line without ``--front-matter-file PATH`` (read before any ``--``) and the path. The command line reads the file and gives its text as ``--front-matter``:
    the file ``stories export-files`` writes is the file a save takes back."""
    kept: list[str] = []
    path = None
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            kept.extend(tokens[index:])
            break
        if token == "--front-matter-file" or token.startswith("--front-matter-file="):
            if token == "--front-matter-file":
                if index + 1 >= len(tokens):
                    raise CommandLineError("invalid_argument", "--front-matter-file needs a path.", "papyrus help")
                path, index = tokens[index + 1], index + 1
            else:
                path = token.split("=", 1)[1]
            if not path:
                raise CommandLineError("invalid_argument", "--front-matter-file needs a path.", "papyrus help")
        else:
            kept.append(token)
        index += 1
    return kept, path


def claims(args: list[str]) -> bool:
    """True when the grammar owns this line: no words, help, --help, -h, guide or a group."""
    try:
        words = _strip_cli_flags(args)[0]
    except CommandLineError:
        words = [word for word in args if word not in CLI_ONLY_FLAGS]
    if not words:
        return True
    return words[0] in GUIDE_WORDS | CLI_GROUPS


def cli_runnable(verb: Verb) -> bool:
    return verb.noun in CLI_GROUPS


def _wrapped_words(args: list[str]) -> bool:
    """True when the line starts with the words of an operator verb that wraps a CLI function (``system pages project ...``)."""
    from .command_registry import BY_PATH

    words = []
    for token in args:
        if token.startswith("-") and token != "-":
            break
        words.append(token)
    return any(BY_PATH.get(tuple(words[:size])) is not None and BY_PATH[tuple(words[:size])].cli_function for size in (3, 2, 1) if len(words) >= size)


def _prints_its_own_json(words: list[str]) -> bool:
    """True when the line names a verb that moved from a wrapped function with a ``--json`` of its own, so the flag is the function's and not the envelope's."""
    from .command_registry import BY_PATH

    verb = next((BY_PATH[tuple(words[:size])] for size in (3, 2, 1) if tuple(words[:size]) in BY_PATH), None)
    return verb is not None and _was_wrapped(verb) and "json" in verb.command.optional


def _read_body(path: str, stdin: TextIO) -> str:
    try:
        return stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError):
        raise CommandLineError("invalid_argument", f"Could not read the body from {'standard input' if path == '-' else path}.", "papyrus help") from None


def _legacy_help_words(words: list[str]) -> list[str] | None:
    """For ``help <words>`` naming no group of the grammar: the old dispatch's help line (it says the word is unsupported), else None."""
    if not words or words[0] != "help" or len(words) < 2:
        return None
    if words[1] not in CLI_GROUPS:
        return [*words[1:], "--help"]
    return None


def _signing_in_notes() -> list[str]:
    """From the old top-level help: its signing-in and backend blocks, verbatim."""
    from papyrus.operator.help_text import TOP_LEVEL_HELP

    tail: list[str] = []
    block = ""
    for line in TOP_LEVEL_HELP.splitlines():
        if line and not line.startswith(" "):
            block = line
            if line.startswith(("Signing in", "Backend selection")):
                tail += ["", line]
        elif block.startswith(("Signing in", "Backend selection")):
            tail.append(line)
    return tail


def _top_help() -> str:
    return "\n".join([render_help((), cli_runnable, surface="cli"), *_signing_in_notes(),
                      "", "Set PAPYRUS_PROVENANCE once per shell session. Run papyrus guide provenance for human and agent examples."])


def _guide_text(topic: str | None, as_json: bool) -> tuple[Any, str]:
    """The guide answer as (envelope result, text): the packaged workflow guides, the same ones the hosted tools serve."""
    if topic is None:
        topics = guide_topics()
        return {"topics": topics}, "\n".join(["Workflow guides (papyrus guide NAME):", *(f"  {item['name']}  {item['title']} — {item['summary']}" for item in topics)])
    found = guide_topic(topic)
    return found, found["text"]


def _was_wrapped(verb: Verb) -> bool:
    """True for a verb that moved from a wrapped command-line function onto the caller's token."""
    from .command_registry import PARITY

    return verb.words in PARITY.declarations


def _site_and_client_if_settled(verb: Verb):
    """The site and the signed-in client of a moved verb when this machine settles them, else no site and a client that says why. The verb's function checks its
    flags before it asks for a site, so a run with a wrong flag answers with the usage error whether or not a site is settled. A verb that runs before the site
    checks asks for one here only when its role gate has to know who is signed in."""
    from . import graphql_authoring, site_selection
    from .cli_user_auth import AuthError
    from .command_registry import PARITY
    from .parity.roles import ADMIN, UnsettledSite

    if verb.before_site_checks and PARITY.declarations[verb.words].least_role != ADMIN:
        return None, UnsettledSite(ValueError(f"papyrus {verb.words} runs without a site."))
    try:
        choice = site_selection.choose()
    except AuthError:
        choice = None
    try:
        return choice, graphql_authoring.create_authoring_client()[0]
    except (AuthError, ValueError) as error:
        return None, UnsettledSite(error)


def _not_signed_in(error: ValueError, verb: Verb) -> "_Failure":
    return _failure("not_signed_in", str(error).splitlines()[0], verb, exit_code=2, usage="papyrus login <site>")


def _name_the_site(site: str | None) -> None:
    """Map a named site onto PAPYRUS_SITE."""
    if site:
        from .navigation_commands import cli_site_entries

        wanted = site.strip().lower().rstrip(".")
        wanted = wanted[len("https://"):] if wanted.startswith("https://") else wanted
        entries = cli_site_entries()
        match = next((entry for entry in entries if wanted in (entry.id.lower(), entry.domain.lower())), None)
        if match is None:
            signed = ", ".join(entry.domain for entry in entries) or "none"
            raise CommandLineError("unknown_site", f"You are not signed in to {site}. Signed in: {signed}. Run papyrus login {site}.", "papyrus sites list")
        os.environ["PAPYRUS_SITE"] = match.domain


def _site_for(verb: Verb, site: str | None):
    """Name the site and, for a verb that works on a site, settle which one now. Returns the choice (or None)."""
    from . import site_selection
    from .cli_user_auth import AuthError, SiteRequired

    _name_the_site(site)
    if verb.route == "sites:list":
        return None
    # --- PPY-50ce3b: a command-line command that wraps an old function settles its own site, lazily, as it always did (validate-definitions needs none) ---
    if verb.cli_function:
        return None
    # --- end PPY-50ce3b ---
    try:
        return site_selection.choose()
    except SiteRequired as error:
        hosts = ", ".join(error.hosts)
        raise CommandLineError("site_required", f"You can work on {len(error.hosts)} sites; name one with --site: {hosts}.", f"{usage_line(verb, True)} --site <site>") from None
    except AuthError as error:
        raise CommandLineError("unknown_site", str(error), getattr(error, "usage", None) or "papyrus sites list") from None


def _principal(verb: Verb, choice, arguments: dict[str, Any]):
    from . import user_auth_mode
    from .command_runner import Principal

    operator = user_auth_mode.iam_requested()
    if operator and verb.sign_in_only:
        raise _failure("forbidden", f"papyrus {verb.words} is picture work, which runs on your sign-in and not with AWS credentials: the site's image door admits an editor's "
                       "sign-in only. Sign in with papyrus login, then run the command again without --auth iam (and with PAPYRUS_GRAPHQL_AUTH unset).", verb,
                       usage=f"papyrus login {_site_host(choice)}")
    # --- PPY-7f1d9e: a wrapped command that is given its own --auth (system content export-published --auth guest) chooses its own lane ---
    own_lane = bool(verb.cli_function) and "--auth" in (arguments.get("argv") or ())
    # --- end PPY-7f1d9e ---
    if verb.lane == OPERATOR_WRITE and not operator and not own_lane and not verb.runs_locally(arguments.get("argv")):
        raise _failure("forbidden", f"papyrus {verb.words} is an operator command. Run it with AWS credentials: papyrus --auth iam {verb.words} …", verb,
                       usage="papyrus --auth iam " + usage_line(verb, True).removeprefix("papyrus "))
    subject = "operator" if operator else None
    if subject is None and choice is not None:
        from .cli_user_auth import enrolled_person

        subject = enrolled_person(choice.config.publication)
    # An editorial verb never takes an operator branch, so the CLI and the hosted tool give the same result; only the operator-only flags a verb lists
    # in cli_flags (checked against the operator schema) make the principal an operator's.
    uses_operator_flags = bool(arguments) and any(name in arguments for name in verb.cli_flags if name not in verb.local_inputs)
    operator_lane_is_kept = verb.lane != EDITORIAL or _was_wrapped(verb)
    return Principal("staff", subject or "cli", is_operator=(operator and operator_lane_is_kept) or uses_operator_flags)


def _site_host(choice) -> str:
    """The site to sign in to, for a refusal's usage line: the one chosen for this run, else the one named in the environment, else a placeholder."""
    if choice is not None:
        from .cli_user_auth import site_host

        return site_host(choice.config)
    return os.environ.get("PAPYRUS_SITE", "").strip() or "<site>"


def _staff(client, verb: Verb):
    from .command_runner import StaffReads

    # The signed-in lane is a person's own session: it decides References as that person, and takes the site's own one-publication declaration
    # from the site file it publishes (never from a flag or this process's environment). The IAM lane is neither.
    from . import env, user_auth_mode

    signed_in = not user_auth_mode.iam_requested()
    # The declaration is the site's own public file, found for the signed-in site, or on the IAM lane for the site the operator named (`--site`, PAPYRUS_SITE);
    # an operator who named none gets False from the selection, never a borrowed site's declaration.
    declared = bool(getattr(client, "tenant_id", None)) and env.site_single_publication(getattr(client, "endpoint", None))
    staff = StaffReads(client, single_publication=declared, decides_as_signed_in_person=signed_in)
    # --- PPY-9ee137, PPY-7f1d9e: whether the signed-in token puts the person in the site's admin group (guidelines are saved, and the system is read, by it) ---
    staff.site_admin = _signed_in_admin(client)
    staff.skill_audiences = frozenset({"editor", "agent"})   # the command line lists the skills for procedure agents too; a connector lists editors' only
    staff.through = "cli"
    # --- end PPY-9ee137, PPY-7f1d9e ---
    if verb.route == "sites:list":
        from .navigation_commands import cli_site_entries

        staff.sites = tuple(cli_site_entries())
    return staff


def _signed_in_hosts(choice) -> frozenset[str]:
    """The hosts of the site this run works on (its public host and its newsroom host); none when no site was chosen (a test's client)."""
    if choice is None:
        return frozenset()
    from .cli_user_auth import site_aliases

    return frozenset(origin.split("://", 1)[-1] for origin in site_aliases(choice.config.publication))


def _signed_in_admin(client) -> bool:
    """True when the signed-in session's token names the ``admin`` group. It describes what to expect and grants nothing: the site checks the real token on every request."""
    from .images.handlers import Caller
    from .images.profile_handlers import identify

    try:
        return bool(identify(client, Caller()).is_admin)
    except Exception:   # noqa: BLE001 - no sign-in registry or a client with no endpoint (tests, the IAM lane): not an admin by token
        return False


def _call_function(verb: Verb, argv: list[str]) -> int:
    """Run the CLI function a ``cli_function`` verb wraps with the words after the verb, unparsed. It returns an exit code or None."""
    # --- PPY-50ce3b: the site's .env is read as the old dispatch did ---
    from .env import load_dotenv

    load_dotenv()
    # --- end PPY-50ce3b ---
    module, _, name = verb.cli_function.partition(":")
    target = module if module.startswith(("papyrus_content.", "papyrus.")) else f"{__package__}.{module}"
    result = getattr(importlib.import_module(target), name)(argv)
    return 0 if result is None else int(result)



def _list_from_operator_backend(arguments: dict[str, Any], noun: str = "assignments") -> bool:
    """``--backend`` is a command-line choice of where one run reads from, never a tool argument: it is taken out of the arguments here. The local backend (and the
    operator fixture root) lists through the operator backend, which needs no site, sign-in or AWS credentials; the cloud backend returns False and the verb runs as it does.
    ``noun`` is the list the verb gives: ``assignments`` or ``references`` (the pod's References, newest first, in the publication's default corpus)."""
    from papyrus.operator.commands import references as pod_listing
    from papyrus.operator.config import load_operator_config

    config = load_operator_config(backend_override=arguments.pop("backend", None))
    if config.backend != "local" and not config.fixture_root:
        return False
    if noun == "references":
        pod_listing.list_references_from_backend(config, limit=int(arguments.get("limit") or 25), status=str(arguments.get("status") or ""))
        return True
    pod_listing.list_assignments_from_backend(config, limit=int(arguments.get("limit") or 25), status=str(arguments.get("status") or ""),
                                              assignment_type=str(arguments.get("type") or ""))
    return True


def _wrapped_help(verb: Verb) -> str:
    """The help of a verb that wraps a command-line function: its usage line, lane and the flags the grammar declares for it. It never runs the function."""
    return "Usage: " + render_help(verb.path, cli_runnable, surface="cli")


def _command_help(path: tuple[str, ...]) -> str:
    """The help of a group or command. A command that wraps a function, or did before it moved onto the caller's token, opens with ``Usage:``."""
    from .command_registry import BY_PATH

    verb = BY_PATH.get(path)
    return _wrapped_help(verb) if verb is not None and _was_wrapped(verb) else render_help(path, cli_runnable, surface="cli")


def _is_session_verb(verb: Verb) -> bool:
    """login, logout, whoami, doctor and links: the session group, which touches no content."""
    from .grammar.session import VERBS

    return any(verb.noun == session.noun for session in VERBS)


def _run_verb(parsed: Run, args: list[str], tokens: list[str], *, enforce_root_guard, client, as_json: bool, out: TextIO) -> int:
    from . import graphql_authoring, request_meter
    from .command_runner import ToolError, ToolForbidden, run_command
    from .operator_errors import GraphQLRequestError
    from .parity.roles import site_is_unsettled

    verb = parsed.verb
    # --- PPY-50ce3b: --help never reaches a wrapped function (mutations write by default and most of them do not read --help), and it answers before sign-in and the root guard ---
    from .command_help import wants_help

    if verb.cli_function and wants_help(parsed.arguments["argv"]):
        print(_wrapped_help(verb), file=out)
        return 0
    # --- end PPY-50ce3b ---
    # --- operator and session groups (PPY-6326a5): login, logout, whoami, doctor and links run ahead of the root guard and any --site check, as they always did ---
    from .story_provenance import cli_declaration, editing_as
    try:
        actor = cli_declaration()
    except ValueError as error:
        from .story_provenance import provenance_usage

        # Signing in, signing out and reading who you are are not content writes: they need no declaration of authorship (a declaration that is present is still honoured).
        if not _is_session_verb(verb):
            raise _failure("invalid_provenance", str(error), verb, usage=provenance_usage("cli")) from error
        actor = None
    if enforce_root_guard is not None and not verb.before_site_checks:
        enforce_root_guard(args)
    # --- end operator and session groups ---
    if "backend" in verb.cli_flags and client is None and _list_from_operator_backend(parsed.arguments, verb.noun):
        return 0
    # --- PPY-7f1d9e: a local verb needs no site (a wrapped command already settles none: see _site_for) ---
    if client is None and _was_wrapped(verb):
        if not verb.before_site_checks:
            _name_the_site(parsed.site)
        choice, client = _site_and_client_if_settled(verb)
    else:
        choice = None if (client is not None or verb.local or verb.before_site_checks) else _site_for(verb, parsed.site)
    # --- end PPY-7f1d9e ---
    principal = _principal(verb, choice, parsed.arguments)
    if actor and actor["actorKind"] == "agent":
        from dataclasses import replace

        from . import user_auth_mode
        from .parity.roles import declares_a_scheduled_knowledge_run

        principal = replace(principal, is_agent=True, is_scheduled_knowledge_run=user_auth_mode.iam_requested() and declares_a_scheduled_knowledge_run(actor))
    if verb.cli_function:
        with editing_as(actor):
            return _call_function(verb, parsed.arguments["argv"])
    try:
        client = client or (None if verb.local else graphql_authoring.create_authoring_client()[0])   # a local verb runs with no site and no sign-in
    except ValueError as error:   # no site selected and nothing to sign in through: the refusal says how to sign in
        if "papyrus login" not in str(error):
            raise
        raise _not_signed_in(error, verb) from None
    try:
        with editing_as(actor), request_meter.run(f"cli:{verb.words}", units=request_meter.cli_units(tokens), emit="stderr"):
            staff = _staff(client, verb)
            staff.site_hosts = _signed_in_hosts(choice)   # which host's addresses are this site's, for a Story given by its web address
            staff.local_inputs = {name: parsed.arguments.pop(name) for name in verb.local_inputs if name in parsed.arguments}
            outputs = {name: staff.local_inputs.pop(name) for name in verb.local_outputs if name in staff.local_inputs}
            if _was_wrapped(verb):   # the wrapped function writes the files it was given itself, as it always did
                staff.local_outputs, outputs = outputs, {}
            result = run_command(principal, verb, parsed.arguments, staff=staff)
            result = _write_outputs(verb, result, outputs)
    except ToolForbidden as error:
        raise _failure("forbidden", str(error), verb) from None
    except ToolError as error:
        failure = _failure(error.code, error.message, verb, usage=getattr(error, "usage", None))   # a refusal that a person resolves says how (ApprovalRequired)
        if hasattr(error, "finding"):   # the guidance tripwire's refusal carries the hint that names what to read (PPY-c2747f)
            from .hints import Facts, select

            failure.hints = select(Facts(verb.words, parsed.arguments, result=error.finding, error=error.code, surface="cli", is_agent=principal.is_agent))
        else:
            failure.hints = _refusal_hints(error, verb, parsed.arguments, principal)
        raise failure from None
    except ValueError as error:
        from .cli_user_auth import AuthError

        if (site_is_unsettled(staff) or isinstance(error, AuthError)) and "papyrus login" in str(error):
            raise _not_signed_in(error, verb) from None
        raise
    except GraphQLRequestError as error:
        if _was_wrapped(verb):   # the entry point explains the site's refusal, sign-in recovery included, and exits as it always did for these commands
            raise
        failure = _failure("site_error", (str(error).splitlines() or ["The site could not complete the request."])[0], verb, exit_code=1)
        failure.hints = _refusal_hints(error, verb, parsed.arguments, principal)
        raise failure from None
    from .hints import Facts, select

    try:
        hints = select(Facts(verb.words, parsed.arguments, result=result, surface="cli", is_agent=principal.is_agent, staff=staff))
    except Exception:   # noqa: BLE001 - a hint is advice; the result stands without it
        hints = []
    _print_result(verb, result, parsed.arguments, as_json, out, hints)
    if isinstance(result, dict) and isinstance(result.get("exitCode"), int) and not isinstance(result.get("exitCode"), bool) and result["exitCode"]:
        return result["exitCode"]
    return 1 if isinstance(result, dict) and result.get("ok") is False else 0   # a check that found problems (figures check, figures render) exits 1; a moved verb keeps its own exit code


def _refusal_hints(error: BaseException, verb: Verb, arguments: dict, principal) -> list[dict]:
    from .hints import Facts, for_refusal

    return for_refusal(error, Facts(verb.words, arguments, surface="cli", is_agent=principal.is_agent))


def _write_outputs(verb: Verb, result: Any, outputs: dict[str, str]) -> Any:
    """Write each file a verb's local output flag named from the answer (``Verb.local_outputs``), and say where it went: ``written`` on the answer."""
    from pathlib import Path

    if not outputs:
        return result
    written = {}
    for name, target in outputs.items():
        content: Any = result
        for word in verb.local_outputs[name].split("."):
            content = content.get(word) if isinstance(content, dict) else None
        if not isinstance(content, str):
            raise _failure("nothing_to_write", f"The answer has no {verb.local_outputs[name]} to write to {target}: this command writes it only for an issue of a roundup list, given --email-settings.", verb)
        Path(target).write_text(content, encoding="utf-8")
        written[name] = str(target)
    return {**result, "written": written}


class _Failure(Exception):
    def __init__(self, error: CommandLineError, exit_code: int):
        super().__init__(error.message)
        self.error, self.exit_code = error, exit_code
        self.hints: list[dict] = []


def _failure(code: str, message: str, verb: Verb, *, exit_code: int = 1, usage: str | None = None) -> _Failure:
    """A refusal. ``usage`` is how to fix what was refused; it defaults to the command's own line, which fixes a call that is wrong in itself."""
    return _Failure(CommandLineError(code, message, usage or usage_line(verb, True)), exit_code)


def _print_result(verb: Verb, result: dict, arguments: dict, as_json: bool, out: TextIO, hints: list[dict] | None = None) -> None:
    """The result, then one ``hint`` line a hint (in JSON, the envelope's ``hints`` beside ``result``; absent when there are none)."""
    from .hints import text_lines

    if arguments.get("json") and _was_wrapped(verb) and isinstance(result, dict) and "text" in result:   # the JSON its function always printed, with nothing around it
        print(result["text"], end="", file=out)
        return
    if as_json:
        print(json.dumps({"ok": True, "result": result, **({"hints": hints} if hints else {})}, indent=2, ensure_ascii=False, default=str), file=out)
        return
    render = TEXT_RENDERERS.get(verb.words)
    lines = [json.dumps(result, indent=2, ensure_ascii=False, default=str)] if render is None else list(render(result, arguments))
    if render is not None and isinstance(result, dict):   # a Story given by its address or public id: say which lineage it was
        lines = [*(f"resolved\t{found['given']}\t{found['form']}\tlineage {found['lineageId']}\tpublic id {found['publicId']}" for found in result.get("resolvedFrom") or []), *lines]
    for line in [*lines, *text_lines(hints or [])]:
        print(line, file=out)


def run(args: list[str], *, enforce_root_guard: Callable[[list[str]], None] | None = None, client=None, out: TextIO | None = None,
        err: TextIO | None = None) -> int:
    """Run one papyrus command line through the grammar. Returns the exit code: 0 done, 1 the site or a tool refused, 2 the line is wrong."""
    out, err = out or sys.stdout, err or sys.stderr
    as_json = "--json" in args[:args.index("--") if "--" in args else len(args)]
    try:
        # --- PPY-7f1d9e: an operator verb that wraps a CLI function gets every word after it unchanged, --json and --body-file included (they are that command's own flags) ---
        wrapped = _wrapped_words(list(args))
        tokens, as_json, body_path = (list(args), False, None) if wrapped else _strip_cli_flags(list(args))
        if as_json and _prints_its_own_json(tokens):
            end_of_flags = tokens.index("--") if "--" in tokens else len(tokens)
            tokens, as_json = [*tokens[:end_of_flags], "--json", *tokens[end_of_flags:]], False
        # --- end PPY-7f1d9e ---
        legacy = _legacy_help_words(tokens)
        if legacy is not None:
            from papyrus.operator.help_dispatch import answer_help

            status = answer_help(legacy)
            return 0 if status is None else status
        body = _read_body(body_path, sys.stdin) if body_path is not None else None
        if not wrapped:
            tokens, front_matter_path = _take_front_matter_file(tokens)
            if front_matter_path is not None:
                try:
                    with open(front_matter_path, encoding="utf-8") as handle:
                        tokens = [*tokens, "--front-matter", handle.read()]
                except (OSError, UnicodeDecodeError):
                    raise CommandLineError("invalid_argument", f"Could not read the front matter from {front_matter_path}.", "papyrus help") from None
        parsed = parse_command(tokens, body=body, site=os.environ.get("PAPYRUS_SITE") or None, runnable=cli_runnable, cli=True)
        if isinstance(parsed, Help):
            text = _top_help() if not parsed.path else _command_help(parsed.path)
            print(json.dumps({"ok": True, "result": {"text": text}}, indent=2, ensure_ascii=False) if as_json else text, file=out)
            return 0
        if isinstance(parsed, Guide):
            result, text = _guide_text(parsed.topic, as_json)
            print(json.dumps({"ok": True, "result": result}, indent=2, ensure_ascii=False) if as_json else text, file=out)
            return 0
        return _run_verb(parsed, args, tokens, enforce_root_guard=enforce_root_guard, client=client, as_json=as_json, out=out)
    except CommandLineError as error:
        return _report(error, 2, as_json, out, err)
    except _Failure as failure:
        return _report(failure.error, failure.exit_code, as_json, out, err, failure.hints)


def _report(error: CommandLineError, code: int, as_json: bool, out: TextIO, err: TextIO, hints: list[dict] | None = None) -> int:
    """A refusal: the envelope (with its hints) on --json, else the message, the usage line and one hint line each, on standard error."""
    from .hints import text_lines

    if as_json:
        print(json.dumps({**error.envelope(), **({"hints": hints} if hints else {})}, indent=2, ensure_ascii=False), file=out)
    else:
        print("\n".join([error.message, f"Usage: {error.usage}", *text_lines(hints or [])]), file=err)
    return code
