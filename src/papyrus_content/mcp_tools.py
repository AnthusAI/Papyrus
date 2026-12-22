"""The hosted MCP surface: the papyrus and papyrus_write tool definitions, the reader tools and the card commands. The commands themselves run in command_runner."""
from __future__ import annotations

from typing import Any, Callable

from .command_grammar import CommandLineError, Guide, Help, parse_command, tokenize, usage_line
from .command_registry import BY_PATH, EDITORIAL, GRAMMAR, GROUPS, OPERATOR_WRITE, READER_TOOLS, STAFF, SYSTEM_READ, Verb
from .command_runner import ApprovalRequired, GuidanceRequired, InvalidArgument, Principal, ToolForbidden, _identity, _shown, _validate, run_command
from .grammar_help import guide_topic, guide_topics, render_help

def list_tools(principal: Principal, *, staff: Any = None, reader: Callable[[dict], dict] | None = None) -> list[dict[str, Any]]:
    """A staff identity is offered ``papyrus`` and, where a write is runnable, ``papyrus_write``; a reader is offered the two reader tools."""
    _identity(principal)
    if principal.kind == "staff":
        return _unified_definitions(staff)
    if reader is None:
        return []
    return [{"name": name, "description": command.description + " " + SESSION_HELP,
             "inputSchema": {**command.input_schema, "properties": {**command.input_schema["properties"], "provenance": UNIFIED_SCHEMA["properties"]["provenance"]}}} for name, command in READER_TOOLS.items()]


def call_tool(principal: Principal, name: str, arguments: dict, *, staff: Any = None,
              reader: Callable[[dict], dict] | None = None, meta: dict | None = None) -> dict:
    """The hosted entry point. A staff identity calls ``papyrus`` or ``papyrus_write``; a reader calls a reader tool. ``meta``, when given, is filled with
    what the card needs beside the result (``papyrus.availableCommands``).

    ``reader`` invokes the site's existing Reader Steering handler, including its policy.
    """
    _identity(principal)
    if principal.kind == "staff":
        if name not in UNIFIED_TOOLS:
            raise ToolForbidden("Tool is unavailable to this identity. This server offers papyrus and papyrus_write.")
        return call_unified_tool(principal, name, arguments, staff=staff, meta=meta)
    command = READER_TOOLS.get(name)
    if command is None:
        raise ToolForbidden("Tool is unavailable to this identity.")
    if not isinstance(arguments, dict):
        raise InvalidArgument("Call this tool with named arguments.")
    from .story_provenance import declaration
    try:
        declaration(arguments.get("provenance"), agent_only=principal.is_agent)
    except ValueError as error:
        raise InvalidArgument(str(error), field="provenance") from error
    arguments = {key: value for key, value in arguments.items() if key != "provenance"}
    _validate(command.schema_for(principal.is_operator), arguments)
    if reader is None:
        raise RuntimeError("Reader Steering is unavailable.")
    return reader({"siteSubject": principal.site_subject, "isStaff": False, "action": "comment" if name == "reader_comment" else "submit", "payload": arguments})



class ReaderSteeringInvoke:
    """Invoke the site's existing reader function using an injected Lambda client."""

    def __init__(self, client: Any, function_name: str, publication: str):
        if not function_name or not publication:
            raise ValueError("Reader function and publication are required.")
        self.client, self.function_name, self.publication = client, function_name, publication

    def __call__(self, event: dict) -> dict:
        import json
        response = self.client.invoke(FunctionName=self.function_name, InvocationType="RequestResponse",
                                      Payload=json.dumps({**event, "publication": self.publication}).encode())
        if response.get("FunctionError"):
            raise RuntimeError("Reader Steering failed.")
        result = json.loads(response["Payload"].read())
        if not isinstance(result, dict) or not isinstance(result.get("statusCode"), int):
            raise RuntimeError("Reader Steering returned an invalid response.")
        return result


# --- The papyrus and papyrus_write tools (PPY-b46a52) ------------------------------------------------------------------------------------------------

UNIFIED_TOOLS = ("papyrus", "papyrus_write")
SESSION_HELP = "Supply provenance on reads and writes, or set the X-Papyrus-Provenance header; `papyrus guide provenance` shows how."

UNIFIED_SCHEMA = {"type": "object",
                  "properties": {"command": {"type": "string", "maxLength": 4000}, "argv": {"type": "array", "items": {"type": "string"}, "maxItems": 64},
                                 "body": {"type": "string"}, "site": {"type": "string", "minLength": 1},
                                 "provenance": {"type": "object", "description": "Declare the actor for this call when the connection has no X-Papyrus-Provenance header.",
                                                "properties": {"actorKind": {"enum": ["agent", "person"]},
                                                               "executionMode": {"enum": ["interactive", "autonomous"]},
                                                               "agentVendor": {"type": "string"}, "agentProduct": {"type": "string"},
                                                               "modelName": {"type": "string"}, "modelVersion": {"type": "string"},
                                                               "modelVersionStatus": {"enum": ["reported", "unavailable"]}},
                                                "required": ["actorKind"], "additionalProperties": False}},
                  "additionalProperties": False}

PAPYRUS_DESCRIPTION = (
    "Read the newsroom with one CLI command per call: `<group> [<sub-noun>] <verb> [<id>] [--flag value]`. "
    "Pass `command` (shell-quoted) or `argv`; Markdown goes in `body`. "
    "Use papyrus_write for [write] commands. Groups: {groups}. "
    "Start with `help`, `<group> --help`, `<group> <verb> --help` (flags, examples); `guide --list` lists workflow recipes and `skills list` the skills you can load. "
    "For writes, quote the `--version-id` and `--revision` returned by `show`. This server serves one site (`--site` optional). "
    "Errors return `{{ok:false, error:{{code, message, usage}}}}`; `usage` is the line that fixes the call.")

PAPYRUS_WRITE_DESCRIPTION = (
    "Papyrus newsroom, write side: the papyrus grammar for [write] commands only (for example {examples}). "
    "Read first with papyrus: `show` returns the `--version-id` and `--revision` every write must quote, and a stale one is refused with `stale_revision`. "
    "Declare who is doing the work before any call, reads included: run `papyrus guide provenance`. "
    "Pass `command` or `argv`; put Story Markdown in `body`, never in the command line. Run `<group> <verb> --help` on papyrus for flags. "
    "Errors return `{{ok:false, error:{{code, message, usage}}}}`.")


def _write_examples() -> str:
    """The first editorial write verb of each stage, in grammar order, up to six: the examples the write tool's description names."""
    firsts: dict[str, str] = {}
    for verb in GRAMMAR:
        if verb.route and verb.lane == EDITORIAL and verb.access == "write":
            firsts.setdefault(verb.stage, verb.words)
    return ", ".join(list(firsts.values())[:6])


WRITE_EXAMPLES = _write_examples()


def _runnable(verb: Verb, staff: Any) -> bool:
    """A verb runs, is listed and is shown in help only where the site's available commands include its words and the site has its handler. A system read
    parses for anyone and is refused to a person outside the site's admin group."""
    if verb.lane not in (EDITORIAL, SYSTEM_READ) or verb.cli_function:
        return False
    command = verb.command
    return (command.audience == STAFF and verb.words in getattr(staff, "available_commands", ())
            and callable(getattr(staff, command.handler, None)))


def _listed(verb: Verb, staff: Any) -> bool:
    """Shown in help and in the tool description: a system read only to the site's admin group."""
    return _runnable(verb, staff) and (verb.lane == EDITORIAL or bool(getattr(staff, "site_admin", False)))


def _unified_definitions(staff: Any) -> list[dict]:
    runnable = [verb for verb in GRAMMAR if _listed(verb, staff)]
    groups = ", ".join(f"{group.name} ({group.summary.rstrip('.')})" for group in GROUPS if any(verb.noun == group.name for verb in runnable))
    tools = [{"name": "papyrus", "title": "Papyrus (read)", "description": PAPYRUS_DESCRIPTION.format(groups=groups or "none") + " " + SESSION_HELP, "inputSchema": UNIFIED_SCHEMA,
              "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}}]
    if any(verb.access == "write" for verb in runnable):
        tools.append({"name": "papyrus_write", "title": "Papyrus (write)", "description": PAPYRUS_WRITE_DESCRIPTION.format(examples=WRITE_EXAMPLES), "inputSchema": UNIFIED_SCHEMA,
                      "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": False}})
    return tools


def _unified_input(arguments: Any) -> tuple[str | None, list[str] | None, str | None, str | None]:
    usage = "papyrus help"
    if not isinstance(arguments, dict):
        raise CommandLineError("invalid_request", "Expected an object with command or argv.", usage)
    unknown = sorted(set(arguments) - set(UNIFIED_SCHEMA["properties"]))
    if unknown:
        raise CommandLineError("invalid_request", f"Unknown input {_shown(unknown[0])}. This tool accepts command, argv, body, site and provenance.", usage)
    command, argv, body, site = (arguments.get(key) for key in ("command", "argv", "body", "site"))
    if ((command is not None and not isinstance(command, str)) or (body is not None and not isinstance(body, str))
            or (site is not None and (not isinstance(site, str) or not site.strip()))
            or (argv is not None and (not isinstance(argv, list) or len(argv) > 64 or not all(isinstance(word, str) for word in argv)))):
        raise CommandLineError("invalid_request", "command, body and site are text, and argv is a list of at most 64 words.", usage)
    if command is not None and argv is not None:
        raise CommandLineError("invalid_request", "Give command or argv, not both.", usage)
    return command, argv, body, site


def _normal_site(name: str) -> str:
    return name.strip().lower().rstrip(".")


#: The views an MCP Apps host can draw (the files of lib/mcp/views) and the command words each may send. A verb that names a view (``Verb.view``) has its result drawn by it.
VIEW_COMMANDS = {
    "story": ("stories show", "stories evidence list", "stories procedure show", "stories set-rating", "references show", "reviews list", "reviews answer"),
    "reference": ("references show", "references approve", "references reject", "references set-rating", "stories show"),
    "queue": ("today", "reviews list", "reviews answer", "stories list", "stories show", "references show"),
    "preview": ("stories preview show", "stories show"),
    "upload": ("images uploads create", "images candidates create"),
}
VIEW_VERBS = {verb.path: verb.view for verb in GRAMMAR if verb.view}
VIEW_COMMAND_WORDS = tuple(dict.fromkeys(words for words_of_view in VIEW_COMMANDS.values() for words in words_of_view))


def view_commands(staff: Any) -> list[str]:
    """The view commands this site runs, for a view to decide which controls to draw."""
    return [words for words in VIEW_COMMAND_WORDS if _runnable(BY_PATH[tuple(words.split())], staff)]


def call_unified_tool(principal: Principal, name: str, arguments: dict, *, staff: Any, meta: dict | None = None) -> dict:
    """Run one papyrus command on the tool it belongs to (papyrus reads, papyrus_write writes). Every outcome the grammar can explain is an envelope; a failure from the site itself
    is raised as it is, carrying the command's usage line for the service to return."""
    try:
        command, argv, body, site = _unified_input(arguments)
        tokens = argv if argv is not None else tokenize(command or "")
        parsed = parse_command(tokens, body=body, site=site, runnable=lambda verb: _runnable(verb, staff), tool=name)
        if parsed.site is not None and _normal_site(parsed.site) not in staff.site_names:
            names = sorted(staff.site_names)
            raise CommandLineError("unknown_site", f"This server serves {names[0]} only; omit --site." if names else "This server serves one site; omit --site.", "papyrus help")
        if isinstance(parsed, Help):
            from .help_context import withheld_for

            listed, withheld, named = (lambda verb: _listed(verb, staff)), withheld_for(staff), BY_PATH.get(parsed.path)
            context = {"context": [withheld(named).as_dict()]} if named is not None and not listed(named) else {}
            return {"ok": True, "result": {"text": render_help(parsed.path, listed, withheld=withheld, elsewhere=parsed.elsewhere), **context}}
        if isinstance(parsed, Guide):
            listed = lambda verb: _listed(verb, staff)
            return {"ok": True, "result": {"topics": guide_topics(listed)} if parsed.topic is None else guide_topic(parsed.topic, listed)}
        verb = parsed.verb
        if verb.lane == OPERATOR_WRITE:
            raise CommandLineError("forbidden", "CLI-only command.", usage_line(verb))
        if verb.lane == SYSTEM_READ and not getattr(staff, "site_admin", False):
            raise CommandLineError("forbidden", f"papyrus {verb.words} is for the site's admin group (admin). Ask an admin, or run it on the command line with operator credentials.", usage_line(verb))
    except CommandLineError as error:
        return error.envelope()
    try:
        from .story_provenance import declaration, editing_as
        try:
            actor = declaration(arguments.get("provenance"), agent_only=principal.is_agent)
        except ValueError as error:
            from .story_provenance import provenance_usage

            return CommandLineError("invalid_provenance", str(error), provenance_usage("mcp")).envelope()   # the usage says how to fix the declaration
        if actor["actorKind"] == "agent" and not principal.is_agent:
            from dataclasses import replace

            principal = replace(principal, is_agent=True)
        with editing_as(actor):
            result = run_command(principal, verb, parsed.arguments, staff=staff)
    except (GuidanceRequired, ApprovalRequired) as error:   # a refusal the grammar explains, with the hint that names what to read (PPY-c2747f) or who decides
        from .hints import Facts, attach

        return attach(CommandLineError(error.code, error.message, getattr(error, "usage", None) or usage_line(verb)).envelope(),
                      Facts(verb.words, parsed.arguments, result=error.finding, error=error.code, surface="mcp", runnable=lambda found: _runnable(found, staff),
                            is_agent=principal.is_agent, staff=staff))
    except Exception as error:
        from .hints import Facts, for_refusal

        try:
            error.papyrus_usage = usage_line(verb)
            error.papyrus_hints = for_refusal(error, Facts(verb.words, parsed.arguments, surface="mcp", runnable=lambda found: _runnable(found, staff), is_agent=principal.is_agent, staff=staff))
        except AttributeError:
            pass
        raise
    if meta is not None and verb.view:
        meta["papyrus"] = {"view": verb.view, "availableCommands": view_commands(staff)}
    from .hints import Facts, attach

    return attach({"ok": True, "result": result}, Facts(verb.words, parsed.arguments, result=result, surface="mcp", runnable=lambda found: _runnable(found, staff),
                                                         is_agent=principal.is_agent, staff=staff))
