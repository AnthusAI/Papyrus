"""Work item B03: rebuild pages, bring one Story's live page up to date and inspect a page, moved onto the caller's own site sign-in.

All three ask the site's existing ``refreshSitePages`` mutation, which already admits editors and admins and runs in the content-actions function. That function holds
the page-cache rights and keeps the 25-path cap and the dry run above 5 paths, so the move adds no right and no schema field, and nothing here decides either rule.

What this module does decide:

* ``rerender`` is for admins; ``update-live`` and ``inspect`` are for editors, whose token the site already lets run them.
* An agent may not give ``--force-paths``: going over the cap is a person's decision after reading the dry run.
* ``inspect`` only reads. The old ``--fix`` repair is ``update-live`` or ``stories page refresh``, so the flags of a repair are gone from it.
* A signed-in request has about 30 seconds (less on the hosted tools). A hosted ``rerender`` therefore starts the job and answers with its ``--status`` command, while the
  command line follows the job; and an ``update-live`` that outlasts its request is reported as not known, never as failed.
"""
from __future__ import annotations

import contextvars
import json
import sys
from dataclasses import replace

from ..grammar import system
from ..options import parse_boolean_option
from ..page_refresh import cli as page_refresh_cli
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

RERENDER_WORDS = "system pages rerender"
UPDATE_LIVE_WORDS = "system pages update-live"
INSPECT_WORDS = "system pages inspect"
REPAIR_FLAGS_INSPECT_NO_LONGER_TAKES = ("fix", "run", "force-paths", "dry-run")
REPAIR_ADVICE_IN_THE_SITES_VERDICT = " (or inspect --fix)"
LONGEST_LIVE_PAGE_CHECK_SECONDS = 10
SECONDS_ON_THE_CONNECTOR = 24.0

_CALL_IS_HOSTED: contextvars.ContextVar[bool] = contextvars.ContextVar("papyrus_page_command_is_hosted", default=True)


def _ask_the_site():
    """The function that sends one page operation to the site: the caller's sign-in, or the AWS lane when a command line names it. A hosted call never looks at the lane."""
    from ..user_auth_mode import iam_requested

    if not _CALL_IS_HOSTED.get() and iam_requested():
        return page_refresh_cli.run_operator, True
    from ..graphql_authoring import create_authoring_client

    client, _claims = create_authoring_client()
    return (lambda name, arguments: page_refresh_cli.run_signed_in(client, name, arguments)), False


def _limit_the_live_page_check(arguments: dict) -> None:
    seconds = arguments.setdefault("verifySeconds", LONGEST_LIVE_PAGE_CHECK_SECONDS)
    if seconds > LONGEST_LIVE_PAGE_CHECK_SECONDS:
        raise ValueError(f"--verify-seconds may be at most {LONGEST_LIVE_PAGE_CHECK_SECONDS} on your sign-in, because the site ends a request after 30 seconds. "
                         f"Check the live page later with: papyrus {INSPECT_WORDS} --story {arguments['storyLineageId']}")


def _update_live_or_say_the_outcome_is_not_known(ask, name: str, arguments: dict) -> dict:
    from ..operator_errors import GraphQLTimeoutError
    from ..projection_trigger import SERVER_TIMEOUT

    try:
        return ask(name, arguments)
    except Exception as error:
        if not isinstance(error, GraphQLTimeoutError) and not SERVER_TIMEOUT.search(str(error)):
            raise
        return {"ok": None, "operation": name, "status": "unknown", "check": f"papyrus {INSPECT_WORDS} --story {arguments['storyLineageId']}",
                "error": "the site did not answer in time; it may still be building the pages, and nothing says it failed"}


def _print_and_exit_as_the_page_commands_do(result: dict, *, as_json: bool) -> None:
    print(json.dumps(result, indent=2) if as_json else page_refresh_cli.render_text(result))
    if result.get("status") in ("still-running", "unknown"):
        raise SystemExit(page_refresh_cli.EXIT_RUNNING)
    if "error" in result:
        raise SystemExit(page_refresh_cli.EXIT_REFUSED)
    if not result.get("ok"):
        if not as_json:
            print("The command did not finish cleanly: see the lines above.", file=sys.stderr)
        raise SystemExit(page_refresh_cli.EXIT_FAILED)


def _switch(options: dict, name: str) -> bool:
    return parse_boolean_option(options.get(name), default=False, label=f"--{name}")


def pages_rerender(flags: list[str]) -> None:
    paths, options = page_refresh_cli.split_flags(flags)
    name, arguments = page_refresh_cli.operation_for(paths, options, rerender=True)
    ask, _ = _ask_the_site()
    check = " ".join(["papyrus", RERENDER_WORDS, *(flag for flag in flags if flag != "--status"), "--status"])
    if _switch(options, "status"):
        result = page_refresh_cli.rerender_status(ask, name, arguments, check=check)
    elif _CALL_IS_HOSTED.get():
        result = page_refresh_cli.start_rerender(ask, name, arguments, check=check)
        if result.get("scheduled"):
            result = {**result, "check": check, "hint": f"The re-render was started and has not ended yet. See how it ended with: {check}"}
    else:
        result = page_refresh_cli.rerender_with_job(ask, name, arguments, check=check)
    _print_and_exit_as_the_page_commands_do(result, as_json=_switch(options, "json"))


def pages_update_live(flags: list[str]) -> None:
    paths, options = page_refresh_cli.split_flags(flags)
    name, arguments = page_refresh_cli.operation_for(paths, options, rerender=False, update_live=True)
    ask, on_the_aws_lane = _ask_the_site()
    if not on_the_aws_lane:
        _limit_the_live_page_check(arguments)
    result = _update_live_or_say_the_outcome_is_not_known(ask, name, arguments)
    _print_and_exit_as_the_page_commands_do(result, as_json=_switch(options, "json"))


def pages_inspect(flags: list[str]) -> None:
    paths, options = page_refresh_cli.split_flags(flags)
    if len(paths) > 1:
        raise ValueError("inspect looks at one page: give one --path.")
    name, arguments = page_refresh_cli.operation_for(paths, options, rerender=False, inspect=True)
    ask, _ = _ask_the_site()
    result = ask(name, {key: arguments[key] for key in ("storyLineageId", "path") if key in arguments})
    if isinstance(result.get("verdict"), str):
        result = {**result, "verdict": result["verdict"].replace(REPAIR_ADVICE_IN_THE_SITES_VERDICT, "")}
    _print_and_exit_as_the_page_commands_do(result, as_json=_switch(options, "json"))


WRAPPED_VERBS = {verb.words: verb for verb in system.VERBS if verb.cli_function}


def _refuse_an_agent_that_goes_over_the_path_cap(principal, words: str, arguments: dict) -> None:
    from ..command_runner import ToolForbidden

    if "forcePaths" in arguments and getattr(principal, "is_agent", False):
        raise ToolForbidden(f"papyrus {words} does not take --force-paths from an agent: going over the cap on paths is a person's decision after reading the dry run. "
                            "Narrow the request, or ask the person to run it.")


def _moved(words: str, function, least_role: str, *, help_text: str, examples: tuple[str, ...], dropped_flags: tuple[str, ...] = (), no_instruction_flags: tuple[str, ...] = ()):
    old = WRAPPED_VERBS[words]
    verb = replace(old, cli_function=f"{__name__}:{function.__name__}", help=f"{old.summary} {help_text}", examples=examples,
                   options={name: rule for name, rule in old.options.items() if name not in dropped_flags})
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=least_role, no_instruction_flags=no_instruction_flags), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        _refuse_an_agent_that_goes_over_the_path_cap(principal, words, arguments)
        hosted = getattr(staff, "through", None) != "cli"
        token = _CALL_IS_HOSTED.set(hosted)
        try:
            answer = move.handler(staff, principal, **arguments)
        finally:
            _CALL_IS_HOSTED.reset(token)
        if hosted and answer["exitCode"] == page_refresh_cli.EXIT_RUNNING:
            answer.pop("ok", None)
        return answer

    return replace(move, handler=handler)


MOVES = (
    _moved(RERENDER_WORDS, pages_rerender, ADMIN, no_instruction_flags=("dryRun",),
           help_text="Give one of --story, --indexes or --all. More than 5 paths are a dry run until --run, and 25 paths is the most one call purges; only a person may raise that "
                     "with --force-paths. The hosted tools start the job and answer at once: ask how it ended with --status.",
           examples=("papyrus system pages rerender --story LINEAGE --dry-run", "papyrus system pages rerender --story LINEAGE --status")),
    _moved(UPDATE_LIVE_WORDS, pages_update_live, EDITOR,
           help_text="More than 5 paths are a dry run until --run, and 25 paths is the most one call purges; only a person may raise that with --force-paths.",
           examples=("papyrus system pages update-live --story LINEAGE --dry-run", "papyrus system pages update-live --story LINEAGE --run")),
    _moved(INSPECT_WORDS, pages_inspect, EDITOR, dropped_flags=REPAIR_FLAGS_INSPECT_NO_LONGER_TAKES,
           help_text="Give --story or --path. It only reads; its verdict names the command that repairs the page.",
           examples=("papyrus system pages inspect --story LINEAGE", "papyrus system pages inspect --path /articles/my-story/")),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
