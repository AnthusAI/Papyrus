"""Work item B08: start a rebuild, import Markus files and export the published items, moved onto the caller's own site sign-in. ``system content derive-markus`` stays in the
command-line-only ledger: it derives local files with a tool installed on the machine and reaches no AWS.

What each verb runs on a sign-in, and why no AWS right is added:

* ``system deployments start-rebuild --staging`` asks the site's existing ``requestStagingBuild`` mutation, which starts the build with the content-actions function's own Amplify
  rights. The least role is admin: a build costs money and puts pages live, although the site would let an editor's token ask. ``--reader`` starts a build of another Amplify app
  that no site mutation reaches, and ``--app-id`` and ``--branch`` choose an app, so those three need AWS credentials (``papyrus --auth iam``). The site starts nothing while a
  build is pending. It cannot tell whether the last build failed, so a failed build is read first (``papyrus-infra amplify job-log --latest-failed``) and only then started again.
* ``system content import-markus`` writes Items and media with the caller's own token, which the site's data API lets editors and admins do, and uploads media with the
  signed-in account's identity-pool credentials. The least role is admin, because one call writes many Stories. It is create-only unless ``--replace``: an item that already
  exists is left as it is, and ``--force`` (which overwrites an item edited in the CMS) goes with ``--replace``. The tenant is the signed-in site's own, so ``--tenant`` and
  ``--bucket`` need AWS credentials. The reader rebuild, the page projection and the draft checks all need AWS rights a sign-in does not hold, so on a sign-in they are not run
  and the output says which commands do them.
* ``system content export-published`` only reads what an editor's token reads (the published items, or with ``--drafts`` the items in the CMS), downloads media with the
  identity-pool credentials, and writes local files. The least role is editor. The guest lane is gone from it: a guest read needs no sign-in, so it is not a move.

Import and export work on a folder of the caller's own machine, so the hosted tools do not offer them and refuse them: a hosted function has no such folder, and must never
read or write its own disk for a caller.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import sys
from dataclasses import replace
from typing import Any, Iterator

from ..grammar import system
from ..options import parse_options
from .adapter import module_parts, move_wrapped_verb
from .roles import ADMIN, EDITOR, ParityDeclaration

START_REBUILD_WORDS = "system deployments start-rebuild"
IMPORT_MARKUS_WORDS = "system content import-markus"
EXPORT_PUBLISHED_WORDS = "system content export-published"
STAGING_BUILD_MUTATION = "mutation RequestStagingBuild($input: AWSJSON!) { requestStagingBuild(input: $input) }"
FLAGS_THAT_NEED_AWS_CREDENTIALS_TO_START = ("reader", "app-id", "branch")
FLAGS_THAT_NEED_AWS_CREDENTIALS_TO_IMPORT = ("tenant", "bucket", "rebuild-app-id", "rebuild-branch")
FLAGS_THAT_NEED_AWS_CREDENTIALS_TO_EXPORT = ("tenant", "bucket")
FLAG_ONLY_THE_MOVED_IMPORT_TAKES = {"replace": system.SWITCH}
FLAGS_THE_EXPORT_NO_LONGER_TAKES = ("auth",)
SIGNS_OF_A_REFUSAL_BY_THE_SITE = ("unauthorized", "not authorized", "forbidden")
REFUSED_STATUS_CODES = (401, 403)
LEFT_UNDONE_ON_A_SIGN_IN = ("papyrus system pages rerender --all", "papyrus guidelines check-unchecked-drafts")
SECONDS_ON_THE_CONNECTOR = 24.0

_CALL_IS_HOSTED: contextvars.ContextVar[bool] = contextvars.ContextVar("papyrus_build_and_markus_command_is_hosted", default=True)


def media_store_for_the_caller(bucket: str | None):
    """The media store of a sign-in: the account's own identity-pool credentials, never an AWS profile's."""
    from ..story_images import open_media_store

    return open_media_store(bucket)


def _runs_with_aws_credentials() -> bool:
    from ..user_auth_mode import iam_requested

    return not _CALL_IS_HOSTED.get() and iam_requested()


def _refuse_flags_that_need_aws_credentials(flags: list[str], names: tuple[str, ...]) -> None:
    options = parse_options(flags)
    for name in names:
        if options.get(name) not in (None, False, ""):
            raise ValueError(f"--{name} needs AWS credentials (papyrus --auth iam): on a sign-in the command works on the site you are signed in to, with its own builds and "
                             "storage. Leave it out.")


def _site_refused(error: Exception) -> bool:
    text = str(error).lower()
    return getattr(error, "status_code", None) in REFUSED_STATUS_CODES or any(sign in text for sign in SIGNS_OF_A_REFUSAL_BY_THE_SITE)


@contextlib.contextmanager
def _refusal_of_the_site_in_plain_words(words: str, who: str) -> Iterator[None]:
    from ..command_runner import ToolForbidden
    from ..operator_errors import GraphQLRequestError

    try:
        yield
    except (GraphQLRequestError, PermissionError) as error:
        if not _site_refused(error):
            raise
        raise ToolForbidden(f"papyrus {words} is for {who}. Your signed-in account is not in that group, so the site refused it.") from None


@contextlib.contextmanager
def _replaced_attributes(module: Any, **replacements: Any) -> Iterator[None]:
    """Runs of the adapter take turns (one holds the capture lock), so a module's name is put back before the next run starts."""
    originals = {name: getattr(module, name) for name in replacements}
    for name, value in replacements.items():
        setattr(module, name, value)
    try:
        yield
    finally:
        for name, value in originals.items():
            setattr(module, name, value)


def deployments_start_rebuild(flags: list[str]) -> int:
    from .. import signed_in_lane as lane
    from ..graphql_authoring import create_authoring_client
    from .. import system_cli

    if _runs_with_aws_credentials():
        return system_cli.deployments_start_rebuild(flags)
    options = parse_options(flags)
    if bool(options.get("reader")) == bool(options.get("staging")):
        raise ValueError("Pass exactly one of --reader or --staging.")
    _refuse_flags_that_need_aws_credentials(flags, FLAGS_THAT_NEED_AWS_CREDENTIALS_TO_START)
    client, _claims = create_authoring_client()
    with _refusal_of_the_site_in_plain_words(START_REBUILD_WORDS, "the site's admin group"):
        try:
            answer = lane.fetch(client, STAGING_BUILD_MUTATION, "requestStagingBuild", {"input": json.dumps({})}, noun="Starting the build",
                                forbidden=lambda: lane.Refusal("forbidden"))
        except lane.Refusal as refusal:
            if str(refusal) == "forbidden":
                raise PermissionError("Not authorized") from None
            print(json.dumps({"started": False, "error": str(refusal)}, indent=2))
            return 1
    if answer.get("ok") is False:
        messages = "; ".join(str(entry.get("message") or entry) for entry in answer.get("errors") or []) or "The site did not start the build."
        print(json.dumps({"started": False, "error": messages}, indent=2))
        return 1
    outcome = answer.get("build") or {}
    print(json.dumps(outcome, indent=2))
    return 1 if outcome.get("error") else 0


def _create_only(real_plan_import, replace_existing: bool, left_as_they_are: list[str]):
    def plan_import(options, client, store):
        plan = real_plan_import(options, client, store)
        if not replace_existing:
            for planned in plan.items:
                if planned.action == "update":
                    left_as_they_are.append(planned.source.item_id)
                    planned.action, planned.needs_publish, planned.media_changed = "unchanged", False, False
        return plan

    return plan_import


def content_import_markus(flags: list[str]) -> int | None:
    from .. import markus_import_commands as commands
    from ..graphql_authoring import create_authoring_client

    if _runs_with_aws_credentials():
        return commands.content_import_markus(flags)
    options = parse_options(flags)
    _refuse_flags_that_need_aws_credentials(flags, FLAGS_THAT_NEED_AWS_CREDENTIALS_TO_IMPORT)
    replace_existing = bool(options.get("replace"))
    if options.get("force") and not replace_existing:
        raise ValueError("--force overwrites a Story edited in the CMS, so it goes with --replace: the import only creates until you say it may replace.")
    client, _claims = create_authoring_client()
    tenant = getattr(client, "tenant_id", None)
    signed_in_flags = [*flags, *(["--tenant", tenant] if tenant else []), "--no-trigger", "--no-check"]
    left_as_they_are: list[str] = []
    with _refusal_of_the_site_in_plain_words(IMPORT_MARKUS_WORDS, "the site's admin group"), _replaced_attributes(
            commands, S3MediaStore=media_store_for_the_caller, plan_import=_create_only(commands.plan_import, replace_existing, left_as_they_are)):
        code = commands.content_import_markus(signed_in_flags)
    if not options.get("json"):
        if left_as_they_are:
            print(f"  {len(left_as_they_are)} items that already exist were left as they are: add --replace to update them.")
        if not options.get("dry-run"):
            print(f"  not run on a sign-in: the page projection and the draft checks. Run {LEFT_UNDONE_ON_A_SIGN_IN[0]} and {LEFT_UNDONE_ON_A_SIGN_IN[1]}.")
    return code


def content_export_published(flags: list[str]) -> int | None:
    from .. import markus_export_commands as commands

    if _runs_with_aws_credentials():
        return commands.content_export_published(flags)
    _refuse_flags_that_need_aws_credentials(flags, FLAGS_THAT_NEED_AWS_CREDENTIALS_TO_EXPORT)
    with _refusal_of_the_site_in_plain_words(EXPORT_PUBLISHED_WORDS, "the site's editors and admins"), _replaced_attributes(commands, S3MediaStore=media_store_for_the_caller):
        return commands.content_export_published(flags)


WRAPPED_VERBS = {verb.words: verb for verb in system.VERBS if verb.cli_function}
ON_THE_COMMAND_LINE_ONLY = ("{words} works with a folder on your own computer, so it runs from the command line: papyrus {words} {example}. A hosted tool has no such folder "
                            "and reads and writes none for you.")


def _moved(words: str, function, least_role: str, *, help_text: str, examples: tuple[str, ...], offered_on_hosted_tools: bool = True, options: dict | None = None,
           folder_example: str = ""):
    old = WRAPPED_VERBS[words]
    verb = replace(old, cli_function=f"{__name__}:{function.__name__}", help=f"{old.summary} {help_text}", examples=examples, options=options if options is not None else old.options)
    move = move_wrapped_verb(verb, ParityDeclaration(least_role=least_role, offered_on_hosted_tools=offered_on_hosted_tools), seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        from ..command_runner import InvalidArgument

        hosted = getattr(staff, "through", None) != "cli"
        if hosted and not offered_on_hosted_tools:
            raise InvalidArgument(ON_THE_COMMAND_LINE_ONLY.format(words=f"papyrus {words}", example=folder_example).replace("papyrus papyrus", "papyrus"))
        token = _CALL_IS_HOSTED.set(hosted)
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _CALL_IS_HOSTED.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


MOVES = (
    _moved(START_REBUILD_WORDS, deployments_start_rebuild, ADMIN, examples=("papyrus system deployments start-rebuild --staging",),
           help_text="Starts a build of this site's staging branch on your own sign-in; it starts none while one is pending. A build costs money: if the last one failed, read its log "
                     "first (papyrus-infra amplify job-log --latest-failed) and fix the cause. --reader, --app-id and --branch need AWS credentials (papyrus --auth iam).",
           options={name: rule for name, rule in WRAPPED_VERBS[START_REBUILD_WORDS].options.items()}),
    _moved(IMPORT_MARKUS_WORDS, content_import_markus, ADMIN, offered_on_hosted_tools=False, folder_example="--content-dir ./content --dry-run",
           examples=("papyrus system content import-markus --content-dir ./content --dry-run", "papyrus system content import-markus --content-dir ./content --replace"),
           help_text="Runs on your own sign-in and only creates: an item that already exists is left as it is unless you add --replace (--force, which overwrites an item edited in "
                     "the CMS, goes with it). The page projection and the draft checks are not run on a sign-in; the output names the commands that do them. --tenant, --bucket and "
                     "the --rebuild-* flags need AWS credentials (papyrus --auth iam).",
           options={**WRAPPED_VERBS[IMPORT_MARKUS_WORDS].options, **FLAG_ONLY_THE_MOVED_IMPORT_TAKES}),
    _moved(EXPORT_PUBLISHED_WORDS, content_export_published, EDITOR, offered_on_hosted_tools=False, folder_example="--out ./export",
           examples=("papyrus system content export-published --out ./export", "papyrus system content export-published --out ./export --drafts"),
           help_text="Reads on your own sign-in what an editor's token reads (the published items, or with --drafts the items in the CMS) and writes files to --out. It changes "
                     "nothing on the site. --tenant and --bucket need AWS credentials (papyrus --auth iam).",
           options={name: rule for name, rule in WRAPPED_VERBS[EXPORT_PUBLISHED_WORDS].options.items() if name not in FLAGS_THE_EXPORT_NO_LONGER_TAKES}),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
