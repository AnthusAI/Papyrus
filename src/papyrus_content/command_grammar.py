"""A pure parser for the papyrus grammar: ``<group> [<sub-noun>] <verb> [<id>] [--flag value]``.

It turns one command line (or a list of words) into a registered command's JSON arguments, a help request or a guide request. It runs no shell: the
line is split with ``shlex`` and nothing is expanded. Every failure is a ``CommandLineError`` that carries a code, a message and the exact usage line
that fixes the call. It performs no I/O and knows nothing about sites; which verbs a site offers arrives as the ``runnable`` predicate.

The error codes it raises are invalid_command, invalid_request, unknown_command, unknown_flag, unknown_topic, invalid_argument, missing_argument and
unavailable. The CLI front end (``grammar_cli``) adds site_required, unknown_site and forbidden, which need the signed-in sites and the lane.
"""
from __future__ import annotations

import difflib
import json
import re
import shlex
from dataclasses import dataclass
from typing import Any, Callable

from .command_registry import BY_PATH, GROUPS, GROUPS_BY_NAME, GRAMMAR, Group, Verb

MAX_COMMAND_LENGTH = 4000
HELP_USAGE = "papyrus help"
GUIDE_USAGE = "papyrus guide [--list | <topic>]"
TOPIC = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
INTEGER = re.compile(r"-?\d+")
NUMBER = re.compile(r"-?\d+(\.\d+)?")


class CommandLineError(ValueError):
    def __init__(self, code: str, message: str, usage: str):
        super().__init__(message)
        self.code, self.message, self.usage = code, message, usage

    def envelope(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": self.message, "usage": self.usage}}


@dataclass(frozen=True)
class Run:
    verb: Verb
    arguments: dict[str, Any]
    site: str | None = None


@dataclass(frozen=True)
class Help:
    path: tuple[str, ...]
    site: str | None = None
    elsewhere: bool = False   # ``papyrus <group> --help --elsewhere``: the commands of the group this connection does not run, each with why


@dataclass(frozen=True)
class Guide:
    topic: str | None
    site: str | None = None


def _always(verb: Verb) -> bool:
    return True


def tokenize(command: str) -> list[str]:
    if len(command) > MAX_COMMAND_LENGTH:
        raise CommandLineError("invalid_command", f"The command is longer than {MAX_COMMAND_LENGTH} characters.", HELP_USAGE)
    try:
        return shlex.split(command, comments=False, posix=True)
    except ValueError:
        raise CommandLineError("invalid_command", "Unclosed quote in command.", HELP_USAGE) from None


# --- usage lines -------------------------------------------------------------------------------------------------------------------------------

def _placeholder(rule: dict, name: str) -> str:
    if name == "body":
        return "TEXT"
    if "enum" in rule:
        return "|".join(rule["enum"])
    return {"integer": "N", "number": "N", "object": "JSON", "string": "VALUE"}.get(rule["type"], "VALUE")


def verb_schema(verb: Verb, cli: bool = False) -> dict[str, Any]:
    """The verb's argument schema. ``cli`` adds the operator-only arguments the verb's ``cli_flags`` name, and no other operator argument."""
    if verb.cli_function:
        if verb.options is None:
            return {"type": "object", "properties": {}, "required": [], "additionalProperties": True}
        return {"type": "object", "properties": dict(verb.options), "required": list(verb.required), "additionalProperties": False}
    schema = verb.command.schema_for(False)
    if not (cli and verb.cli_flags):
        return schema
    operator = verb.command.schema_for(True)["properties"]
    return {**schema, "properties": {**schema["properties"], **{name: operator[name] for name in verb.cli_flags}}}


def _flag_items(verb: Verb, cli: bool = False) -> tuple[list[str], list[str]]:
    """The usage fragments of the required and the optional flags, in schema order. ``cli`` adds the verb's operator-only CLI flags."""
    schema = verb_schema(verb, cli)
    positional = {item.name for item in verb.positionals}
    names = [name for name in schema["properties"] if name not in positional and name not in verb.fixed]
    required = [name for name in names if name in schema["required"] or name in verb.required or (cli and name in verb.required_files)]
    fragments = {}
    for name in names:
        rule = schema["properties"][name]
        flag = f"--{verb.cli_flags[name] if cli and name in verb.cli_flags else verb.flag_name(name)}"
        fragments[name] = flag if rule["type"] == "boolean" else f"{flag} {_placeholder(rule, name)}"
    return [fragments[name] for name in required], [f"[{fragments[name]}]" for name in names if name not in required]


def _positional_label(item, optional: bool = False) -> str:
    label = f"<{item.label}...>" if item.variadic else f"<{item.label}>"
    return f"[{label}]" if optional else label


def positional_is_optional(verb: Verb, item) -> bool:
    """A positional the schema does not require (``knowledge concepts search`` takes none with ``--list``)."""
    if verb.cli_function:
        return item.name not in verb.required
    return item.name not in verb.command.schema_for(False)["required"] and item.name not in verb.required


def usage_line(verb: Verb, cli: bool = False) -> str:
    if verb.cli_function and verb.options is None:
        return f"papyrus {verb.words} [FLAGS...]"
    required, optional = _flag_items(verb, cli)
    return " ".join(["papyrus", verb.words, *(_positional_label(item, positional_is_optional(verb, item)) for item in verb.positionals), *required, *optional])


def _verbs_under(group: Group, sub: str, runnable: Callable[[Verb], bool]) -> list[Verb]:
    return [verb for verb in GRAMMAR if verb.noun == group.name and verb.sub_noun == sub and runnable(verb)]


def group_usage(group: str, runnable: Callable[[Verb], bool] = _always, sub: str = "") -> str:
    entry = GROUPS_BY_NAME[group]
    if entry.sub_nouns and not sub:
        direct = [verb.verb for verb in _verbs_under(entry, "", runnable)]
        if direct:
            return f"papyrus {group} <{'|'.join([*direct, *entry.sub_nouns])}>"
        return f"papyrus {group} <{'|'.join(entry.sub_nouns)}> <verb>"
    verbs = [verb.verb for verb in _verbs_under(entry, sub, runnable)]
    return f"papyrus {group}{' ' + sub if sub else ''} <{'|'.join(verbs)}>"


def _groups_usage(runnable: Callable[[Verb], bool]) -> str:
    names = [group.name for group in GROUPS if any(runnable(verb) for verb in GRAMMAR if verb.noun == group.name)]
    return f"papyrus <group> <verb> ...  groups: {', '.join(names)}"


def _suggest(word: str, candidates: list[str]) -> str:
    close = difflib.get_close_matches(word, candidates, n=1, cutoff=0.6)
    return f" Did you mean '{close[0]}'?" if close else ""


# --- resolving the command path ----------------------------------------------------------------------------------------------------------------

def _resolve(words: list[str], runnable: Callable[[Verb], bool], *, partial: bool) -> tuple[str, str, Verb | None]:
    """The group, sub-noun and verb the leading words name. ``partial`` accepts a group or sub-noun with no verb."""
    group = GROUPS_BY_NAME.get(words[0])
    if group is None:
        visible = [entry.name for entry in GROUPS if any(runnable(verb) for verb in GRAMMAR if verb.noun == entry.name)]
        raise CommandLineError("unknown_command", f"Unknown group '{words[0]}'.{_suggest(words[0], [*visible, 'help', 'guide'])}", _groups_usage(runnable))
    rest = words[1:]
    sub = ""
    if group.sub_nouns and rest and rest[0] in group.sub_nouns:
        sub, rest = rest[0], rest[1:]
    if not rest:
        if partial:
            return group.name, sub, None
        raise CommandLineError("unknown_command", f"Say what to do with '{' '.join(words)}'.", group_usage(group.name, runnable, sub))
    word = rest[0]
    candidates = _verbs_under(group, sub, runnable)
    verb = BY_PATH.get(tuple(w for w in (group.name, sub, word) if w))
    if verb is None:
        names = [item.verb for item in candidates] or list(group.sub_nouns)
        if group.sub_nouns and not sub:
            names = [*(item.verb for item in candidates), *group.sub_nouns]
        raise CommandLineError("unknown_command", f"Unknown command '{' '.join(words[:len(words) - len(rest) + 1])}'.{_suggest(word, names)}", group_usage(group.name, runnable, sub))
    if not runnable(verb):
        raise CommandLineError("unavailable", f"papyrus {verb.words} is not available on this site.", usage_line(verb))
    return group.name, sub, verb


def _help_path(words: list[str], runnable: Callable[[Verb], bool]) -> tuple[str, ...]:
    if not words:
        return ()
    if words[0] in ("help", "guide"):
        return ()
    try:
        group, sub, verb = _resolve(words, runnable, partial=True)
    except CommandLineError as error:
        if error.code != "unavailable":
            raise
        group, sub, verb = _resolve(words, _always, partial=True)   # a command the site does not offer still has help: render_help says why it is not offered, or refuses it
    if verb is not None:
        return verb.path
    return tuple(word for word in (group, sub) if word)


# --- flags -------------------------------------------------------------------------------------------------------------------------------------

def _range(rule: dict) -> str:
    low, high = rule.get("minimum"), rule.get("maximum")
    if low is not None and high is not None:
        return f"a whole number from {low} to {high}"
    return f"a whole number of at least {low}" if low is not None else "a whole number"


def _convert(spelling: str, rule: dict, raw: str, usage: str) -> Any:
    kind = rule["type"]
    if kind == "integer":
        if not INTEGER.fullmatch(raw) or int(raw) < rule.get("minimum", int(raw)) or int(raw) > rule.get("maximum", int(raw)):
            raise CommandLineError("invalid_argument", f"{spelling} must be {_range(rule)}.", usage)
        return int(raw)
    if kind == "number":
        if not NUMBER.fullmatch(raw) or float(raw) < rule.get("minimum", float(raw)) or float(raw) > rule.get("maximum", float(raw)):
            raise CommandLineError("invalid_argument", f"{spelling} must be a number" + (f" from {rule['minimum']} to {rule['maximum']}." if "minimum" in rule and "maximum" in rule else "."), usage)
        return float(raw)
    if kind == "object":
        try:
            value = json.loads(raw)
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise CommandLineError("invalid_argument", f"{spelling} must be a JSON object.", usage)
        return value
    if "enum" in rule and raw not in rule["enum"]:
        raise CommandLineError("invalid_argument", f"{spelling} must be one of {', '.join(rule['enum'])}.", usage)
    if len(raw) < rule.get("minLength", 0):
        raise CommandLineError("invalid_argument", f"{spelling} must not be empty.", usage)
    return raw


def _take_site(tokens: list[str], site: str | None) -> tuple[list[str], str | None]:
    """Pull ``--site X`` or ``--site=X`` out of any position before ``--``."""
    kept: list[str] = []
    found: str | None = None
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            kept.extend(tokens[index:])
            break
        if token == "--site" or token.startswith("--site="):
            if token == "--site":
                if index + 1 >= len(tokens):
                    raise CommandLineError("invalid_argument", "--site needs a value.", HELP_USAGE)
                value, index = tokens[index + 1], index + 1
            else:
                value = token.split("=", 1)[1]
            if not value.strip():
                raise CommandLineError("invalid_argument", "--site must not be empty.", HELP_USAGE)
            if found is not None and found != value:
                raise CommandLineError("invalid_argument", "--site was given twice with different values.", HELP_USAGE)
            found = value
        else:
            kept.append(token)
        index += 1
    if found is not None and site is not None and found.strip().lower() != site.strip().lower():
        raise CommandLineError("invalid_argument", "The site argument and --site name different sites.", HELP_USAGE)
    return kept, found if found is not None else site


def _names_a_publication_with_site(tokens: list[str]) -> bool:
    """True for a command that requires ``--site``: there the flag is the command's own and names a publication, so it is never taken for the choice of a signed-in site."""
    verb = next((BY_PATH[tuple(tokens[:size])] for size in (3, 2, 1) if len(tokens) >= size and tuple(tokens[:size]) in BY_PATH), None)
    return verb is not None and "site" in verb.required


def _guide(tokens: list[str], site: str | None) -> Guide:
    rest = tokens[1:]
    if not rest or rest == ["--list"]:
        return Guide(None, site)
    if len(rest) == 1 and not rest[0].startswith("-") and TOPIC.fullmatch(rest[0]):
        return Guide(rest[0], site)
    raise CommandLineError("invalid_argument", "guide takes --list or one topic name.", GUIDE_USAGE)


def _require_tool(verb: Verb, tool: str | None) -> None:
    if tool is not None and (tool == "papyrus") != (verb.access == "read"):
        other = "papyrus_write" if verb.access == "write" else "papyrus"
        raise CommandLineError("wrong_tool", f"papyrus {verb.words} {'writes' if verb.access == 'write' else 'reads'}. Run it with {other}.", usage_line(verb))


def parse_command(tokens: list[str], *, body: str | None = None, site: str | None = None,
                  runnable: Callable[[Verb], bool] = _always, cli: bool = False, tool: str | None = None) -> Run | Help | Guide:
    """``tool`` names the hosted tool that runs the command (``papyrus`` reads, ``papyrus_write`` writes). A verb for the other tool is refused with ``wrong_tool``
    as soon as it is resolved, before its flags are checked, so a caller is told to switch tools before it is told what else is missing."""
    tokens = list(tokens)
    if tokens and tokens[0] == "papyrus":
        tokens = tokens[1:]
    # --- PPY-e509d3 (added to the CLI front end; named in the PR): --site after a command that wraps a CLI function is that function's own flag (ideas generate-from-monitors
    # --site KEY names a publication, stories backfill-reference-links --site KEY a corpus), so it stays in the words handed to the function. A leading ``papyrus --site X`` is
    # still the site: papyrus.cli reads it first. ---
    if cli:
        early = next((BY_PATH[tuple(tokens[:size])] for size in (3, 2, 1) if len(tokens) >= size and tuple(tokens[:size]) in BY_PATH and BY_PATH[tuple(tokens[:size])].cli_function), None)
        if early is not None:
            if not runnable(early):
                raise CommandLineError("unavailable", f"papyrus {early.words} is not available here.", usage_line(early))
            return Run(early, {"argv": _checked_words(early, tokens[len(early.path):])}, site)
    # --- end PPY-e509d3 ---
    if not _names_a_publication_with_site(tokens):
        tokens, site = _take_site(tokens, site)
    if not tokens or tokens in (["help"], ["--help"], ["-h"]):
        return Help((), site)
    if tokens[0] == "help":
        return Help(_help_path([t for t in tokens[1:] if not t.startswith("-")], runnable), site)
    if tokens[0] == "guide":
        return _guide(tokens, site)
    # --- CLI front end (PPY-6326a5 slice): an operator verb that wraps a CLI function gets every word after it unparsed, --help included ---
    if cli:
        wrapped = next((BY_PATH[tuple(tokens[:size])] for size in (3, 2, 1) if len(tokens) >= size and tuple(tokens[:size]) in BY_PATH
                        and BY_PATH[tuple(tokens[:size])].cli_function), None)
        if wrapped is not None:
            if not runnable(wrapped):
                raise CommandLineError("unavailable", f"papyrus {wrapped.words} is not available here.", usage_line(wrapped))
            return Run(wrapped, {"argv": _checked_words(wrapped, tokens[len(wrapped.path):])}, site)
    # --- end CLI front end ---
    if any(token in ("--help", "-h") for token in tokens[:tokens.index("--") if "--" in tokens else len(tokens)]):
        words = [token for token in tokens if not token.startswith("-")]
        return Help(_help_path(words[:3], runnable), site, elsewhere="--elsewhere" in tokens)
    # --- CLI front end (PPY-6326a5 slice): a top-level command, a verb with no group word (``today``) ---
    top = BY_PATH.get((tokens[0],))
    if top is not None:
        if not runnable(top):
            raise CommandLineError("unavailable", f"papyrus {top.words} is not available on this site.", usage_line(top, cli))
        _require_tool(top, tool)
        return Run(top, _arguments(top, tokens[1:], body, cli), site)
    # --- end CLI front end ---
    group, sub, verb = _resolve(tokens[:3], runnable, partial=True)
    if verb is None:
        return Help(tuple(word for word in (group, sub) if word), site)
    _require_tool(verb, tool)
    return Run(verb, _arguments(verb, tokens[len(verb.path):], body, cli), site)


#: Flags the papyrus command line itself reads on any wrapped verb: they are accepted, not declared per verb.
WRAPPED_PASS_THROUGH_FLAGS = {"auth": "a value", "site": "a value"}


def _checked_words(verb: Verb, tokens: list[str]) -> list[str]:
    """The words after a wrapped verb, checked against its declared flags when it has them (unknown flag, missing required one, bad value: the usage line, nothing runs).
    Help is answered before any check, and the words are always handed to the function as they were typed."""
    if verb.options is not None and not any(token in ("--help", "-h") for token in tokens):
        _arguments(verb, tokens, None, True)
    return tokens


def _arguments(verb: Verb, tokens: list[str], body: str | None, cli: bool = False) -> dict[str, Any]:
    usage = usage_line(verb, cli)
    schema = verb_schema(verb, cli)
    properties = schema["properties"]
    spellings = verb.flag_spellings(cli)
    given: dict[str, Any] = {}
    words: list[str] = []
    flagged: set[str] = set()
    index, only_words = 0, False
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if only_words or not token.startswith("-") or token == "-":
            words.append(token)
            continue
        if token == "--":
            only_words = True
            continue
        name, equals, inline = token.lstrip("-").partition("=")
        if verb.cli_function and token.startswith("--") and name in WRAPPED_PASS_THROUGH_FLAGS and name not in spellings:
            if not equals:
                if index >= len(tokens):
                    raise CommandLineError("invalid_argument", f"--{name} needs a value.", usage)
                index += 1
            continue
        if not token.startswith("--") or name not in spellings:
            # --- ranked discovery (PPY-388a28): a flag an old command had and the new one dropped says so ---
            from .grammar.search_verbs import RETIRED_FLAGS

            if (verb.words, name) in RETIRED_FLAGS:
                raise CommandLineError("unknown_flag", f"'--{name}' {RETIRED_FLAGS[(verb.words, name)]}", usage)
            # --- end ranked discovery ---
            close = difflib.get_close_matches(name, list(spellings), n=1, cutoff=0.6)
            hint = f" Did you mean '--{close[0]}'?" if close else ""
            raise CommandLineError("unknown_flag", f"Unknown flag '{token.split('=', 1)[0]}'.{hint}", usage)
        argument = spellings[name]
        rule = properties[argument]
        if argument in flagged and not rule.get("repeatable"):
            raise CommandLineError("invalid_argument", f"--{name} was given twice.", usage)
        if rule["type"] == "boolean":
            if equals and inline not in ("true", "false"):
                raise CommandLineError("invalid_argument", f"--{name} is true or false.", usage)
            value: Any = inline != "false" if equals else True
        else:
            if not equals:
                if index >= len(tokens):
                    raise CommandLineError("invalid_argument", f"--{name} needs a value.", usage)
                inline, index = tokens[index], index + 1
            value = _convert(f"--{name}", rule, inline, usage)
        flagged.add(argument)
        if rule.get("repeatable"):
            given[argument] = [*given.get(argument, []), value]
        else:
            given[argument] = value
    for item in verb.positionals:
        if not words:
            break
        taken = words if item.variadic else words[:1]
        words = [] if item.variadic else words[1:]
        if item.name in given:
            raise CommandLineError("invalid_argument", f"Give <{item.label}> once: as a word or as --{item.label}.", usage)
        given[item.name] = _convert(f"<{item.label}>", properties[item.name], " ".join(taken), usage)
    if words:
        raise CommandLineError("invalid_argument", f"Unexpected argument '{words[0]}'.", usage)
    if body is not None:
        if not verb.body:
            raise CommandLineError("invalid_argument", f"papyrus {verb.words} takes no body.", usage)
        if verb.body in given:
            raise CommandLineError("invalid_argument", f"Give the text once: in body or --{verb.flag_name(verb.body)}.", usage)
        given[verb.body] = _convert(f"--{verb.flag_name(verb.body)}", properties[verb.body], body, usage)
    given.update(verb.fixed)
    for name in [*(item.name for item in verb.positionals), *properties]:
        if (name in schema["required"] or name in verb.required) and name not in given:
            label = next((f"<{item.label}>" for item in verb.positionals if item.name == name), f"--{verb.flag_name(name)}")
            raise CommandLineError("missing_argument", f"Missing {label}.", usage)
    for name in verb.required_files if cli else ():
        if not ({name} if name in verb.local_outputs else {name, f"{name}Text", verb.body}) & set(given):
            raise CommandLineError("missing_argument", f"Missing --{verb.cli_flags[name]}.", usage)
    return given
