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

Import and export work on a folder, which a hosted function does not have and must never read or write on its own disk for a caller. No existing hosted command does the
job (``stories export-files`` and ``import-translation`` work on one Story, not on the Items of a Markus folder), so the hosted tools carry the same result as content: the
folder's text files go in and come out as one ``bundle``, a JSON text ``{"files": {"articles/hello.md": "<file text>"}}``, at most ``BUNDLE_LIMIT_BYTES`` bytes. Pictures and other
binary media are not carried; a folder that needs them runs from the command line. Past the limit the call is refused and says so. The command line keeps its folder form
(``--content-dir``, ``--out``) and also accepts ``--bundle FILE``. No AWS right is added: the bundle is built in a scratch folder with the caller's own token.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import tempfile
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import Any, Iterator

from ..grammar import system
from ..options import parse_options
from .adapter import MAX_FILE_BYTES, module_parts, move_wrapped_verb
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
BUNDLE_LIMIT_BYTES = MAX_FILE_BYTES
BUNDLE_FLAG = "bundle"
FLAGS_THAT_NAME_A_FOLDER_ON_THE_CALLERS_COMPUTER_TO_IMPORT = ("content-dir", "image-source-dir", "aliases-file")
FLAGS_THAT_NAME_A_FOLDER_ON_THE_CALLERS_COMPUTER_TO_EXPORT = ("out", "clean")
BUNDLE_TOO_LONG = ("The files are longer than {limit} bytes in all, too long for one hosted call. Import them from the command line: papyrus system content import-markus "
                   "--content-dir ./content --dry-run.")
EXPORT_TOO_LONG = ("The exported files are longer than {limit} bytes in all, too long for one hosted answer. Export them from the command line: papyrus system content "
                   "export-published --out ./export.")

_BUNDLE_IS_THE_CALLERS_OWN: contextvars.ContextVar[bool] = contextvars.ContextVar("papyrus_markus_bundle_is_a_file_the_command_line_caller_named", default=False)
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


class MediaLeftOutOfTheBundle:
    """Stands in for the media store of an export that answers with text only: no picture is downloaded, and the answer names the ones it left out."""

    def get(self, storage_path: str, dest: Path) -> None:
        return None


def _files_of_a_bundle(path: str) -> dict[str, str]:
    try:
        parsed = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError('The bundle is not JSON text. It looks like {"files": {"articles/hello.md": "<the file\'s text>"}}.') from None
    files = parsed.get("files") if isinstance(parsed, dict) else None
    if not isinstance(files, dict) or not files or not all(isinstance(name, str) and isinstance(text, str) for name, text in files.items()):
        raise ValueError('The bundle needs a non-empty "files" object of file path to file text, like {"files": {"articles/hello.md": "<the file\'s text>"}}.')
    for name in files:
        pure = PurePosixPath(name)
        if pure.is_absolute() or ".." in pure.parts or "\\" in name or not pure.parts:
            raise ValueError(f"The bundle file {name!r} is not a path inside the folder: use paths like articles/hello.md.")
    return files


def _flag_value(flags: list[str], name: str) -> str | None:
    value = parse_options(flags).get(name)
    return None if value in (None, False, "") else str(value)


def _without_flag(flags: list[str], name: str) -> list[str]:
    kept: list[str] = []
    skip_value = False
    for word in flags:
        if skip_value:
            skip_value = False
        elif word == f"--{name}":
            skip_value = True
        elif not word.startswith(f"--{name}="):
            kept.append(word)
    return kept


def _refuse_folders_of_the_callers_computer(flags: list[str], names: tuple[str, ...]) -> None:
    for name in names:
        if _flag_value(flags, name):
            raise ValueError(f"--{name} names a folder on your own computer, which a hosted call does not have. Give the files as bundleText, or run the command from the command line.")


def content_import_markus_from_a_bundle(flags: list[str]) -> int | None:
    bundle = _flag_value(flags, BUNDLE_FLAG)
    if not bundle:
        if not _CALL_IS_HOSTED.get():
            return content_import_markus(flags)
        raise ValueError("Give the files to import as bundleText: JSON text like {\"files\": {\"articles/hello.md\": \"<the file's text>\"}}. A hosted call has no folder.")
    if _CALL_IS_HOSTED.get():
        _refuse_folders_of_the_callers_computer(flags, FLAGS_THAT_NAME_A_FOLDER_ON_THE_CALLERS_COMPUTER_TO_IMPORT)
    if _flag_value(flags, "content-dir"):
        raise ValueError("Give either --content-dir or --bundle, not both.")
    files = _files_of_a_bundle(bundle)
    with tempfile.TemporaryDirectory(prefix="papyrus-markus-bundle-") as scratch:
        for name, text in files.items():
            target = Path(scratch) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", newline="")
        return content_import_markus([*_without_flag(flags, BUNDLE_FLAG), "--content-dir", scratch])


def content_export_published_to_a_bundle(flags: list[str]) -> int | None:
    from ..graphql_authoring import create_authoring_client
    from ..markus_export import EmptyExportError, ExportError, export_content

    bundle = _flag_value(flags, BUNDLE_FLAG)
    if not _CALL_IS_HOSTED.get() and (not _BUNDLE_IS_THE_CALLERS_OWN.get() or _flag_value(flags, "out")):
        return content_export_published(_without_flag(flags, BUNDLE_FLAG))
    if not bundle:
        raise ValueError("A hosted call returns the files in its answer; there is no --out folder to write.")
    if _CALL_IS_HOSTED.get():
        _refuse_folders_of_the_callers_computer(flags, FLAGS_THAT_NAME_A_FOLDER_ON_THE_CALLERS_COMPUTER_TO_EXPORT)
    elif _runs_with_aws_credentials():
        raise ValueError("--bundle works on a sign-in; with AWS credentials write the folder with --out.")
    options = parse_options(_without_flag(flags, BUNDLE_FLAG))
    _refuse_flags_that_need_aws_credentials(flags, FLAGS_THAT_NEED_AWS_CREDENTIALS_TO_EXPORT)
    client, _claims = create_authoring_client()
    with _refusal_of_the_site_in_plain_words(EXPORT_PUBLISHED_WORDS, "the site's editors and admins"), tempfile.TemporaryDirectory(prefix="papyrus-markus-bundle-") as scratch:
        try:
            report = export_content(client, MediaLeftOutOfTheBundle(), Path(scratch), drafts=bool(options.get("drafts")), clean=False, allow_empty=bool(options.get("allow-empty")),
                                    site=options.get("site"))
        except ExportError as error:
            label = "no items" if isinstance(error, EmptyExportError) else "export failed"
            print(json.dumps({"ok": False, "error": label, "errors": error.errors}, indent=2) if options.get("json") else f"{label}: " + "; ".join(error.errors))
            return 1
        files = {item["path"]: (Path(scratch) / item["path"]).read_text(encoding="utf-8") for item in report.items}
        left_out = sorted({media["srcPath"] for media in report.media})
    document = json.dumps({"files": files, "mediaNotIncluded": left_out}, indent=1)
    if len(document.encode("utf-8")) > BUNDLE_LIMIT_BYTES:
        raise ValueError(EXPORT_TOO_LONG.format(limit=BUNDLE_LIMIT_BYTES))
    Path(bundle).write_text(document, encoding="utf-8")
    if options.get("json"):
        print(json.dumps({**report.to_dict(), "mediaNotIncluded": left_out}, indent=2))
    else:
        print(f"Exported {len(report.items)} items ({report.mode}) into the bundle; {len(left_out)} pictures or other media files are not carried (export from the command line to get them).")
    return 0


def _moved(words: str, function, least_role: str, *, help_text: str, examples: tuple[str, ...], file_inputs: dict[str, str] | None = None,
           file_outputs: dict[str, str] | None = None, options: dict | None = None):
    old = WRAPPED_VERBS[words]
    verb = replace(old, cli_function=f"{__name__}:{function.__name__}", help=f"{old.summary} {help_text}", examples=examples, required=(),
                   options=options if options is not None else old.options)
    declaration = ParityDeclaration(least_role=least_role, file_inputs=file_inputs or {}, file_outputs=file_outputs or {})
    move = move_wrapped_verb(verb, declaration, seconds_on_the_connector=SECONDS_ON_THE_CONNECTOR)

    def handler(staff, principal, **arguments):
        from ..command_runner import InvalidArgument

        hosted = getattr(staff, "through", None) != "cli"
        if hosted and file_inputs:
            given = arguments.get("bundleText", arguments.get("body"))
            if isinstance(given, str) and len(given.encode("utf-8")) > BUNDLE_LIMIT_BYTES:
                raise InvalidArgument(BUNDLE_TOO_LONG.format(limit=BUNDLE_LIMIT_BYTES), field="bundleText")
        token = _CALL_IS_HOSTED.set(hosted)
        own = _BUNDLE_IS_THE_CALLERS_OWN.set("bundle" in (getattr(staff, "local_outputs", None) or {}) or "bundle" in (getattr(staff, "local_inputs", None) or {}))
        try:
            return move.handler(staff, principal, **arguments)
        finally:
            _BUNDLE_IS_THE_CALLERS_OWN.reset(own)
            _CALL_IS_HOSTED.reset(token)

    handler.plan = move.handler.plan
    return replace(move, handler=handler)


BUNDLE_OPTION = {BUNDLE_FLAG: system.TEXT}

MOVES = (
    _moved(START_REBUILD_WORDS, deployments_start_rebuild, ADMIN, examples=("papyrus system deployments start-rebuild --staging",),
           help_text="Starts a build of this site's staging branch on your own sign-in; it starts none while one is pending. A build costs money: if the last one failed, read its log "
                     "first (papyrus-infra amplify job-log --latest-failed) and fix the cause. --reader, --app-id and --branch need AWS credentials (papyrus --auth iam).",
           options={name: rule for name, rule in WRAPPED_VERBS[START_REBUILD_WORDS].options.items()}),
    _moved(IMPORT_MARKUS_WORDS, content_import_markus_from_a_bundle, ADMIN, file_inputs={"bundle": BUNDLE_FLAG},
           examples=("papyrus system content import-markus --content-dir ./content --dry-run", "papyrus system content import-markus --content-dir ./content --replace"),
           help_text="Runs on your own sign-in and only creates: an item that already exists is left as it is unless you add --replace (--force, which overwrites an item edited in "
                     "the CMS, goes with it). The page projection and the draft checks are not run on a sign-in; the output names the commands that do them. --tenant, --bucket and "
                     "the --rebuild-* flags need AWS credentials (papyrus --auth iam). From the command line it reads --content-dir. On the hosted tools give the folder's text files "
                     f"as the bundle text, JSON text like {{\"files\": {{\"articles/hello.md\": \"<the file's text>\"}}}}, at most {BUNDLE_LIMIT_BYTES} bytes in all; pictures are not "
                     "carried, so a folder with pictures imports from the command line.",
           options={**WRAPPED_VERBS[IMPORT_MARKUS_WORDS].options, **FLAG_ONLY_THE_MOVED_IMPORT_TAKES, **BUNDLE_OPTION}),
    _moved(EXPORT_PUBLISHED_WORDS, content_export_published_to_a_bundle, EDITOR, file_outputs={"bundle": BUNDLE_FLAG},
           examples=("papyrus system content export-published --out ./export", "papyrus system content export-published --out ./export --drafts"),
           help_text="Reads on your own sign-in what an editor's token reads (the published items, or with --drafts the items in the CMS) and writes files to --out. It changes "
                     "nothing on the site. --tenant and --bucket need AWS credentials (papyrus --auth iam). The hosted tools answer with the files as one bundle, JSON text "
                     f"{{\"files\": {{path: text}}}} with the pictures it left out listed beside it, at most {BUNDLE_LIMIT_BYTES} bytes; pictures are not carried and are listed, so export "
                     "them from the command line.",
           options={**{name: rule for name, rule in WRAPPED_VERBS[EXPORT_PUBLISHED_WORDS].options.items() if name not in FLAGS_THE_EXPORT_NO_LONGER_TAKES}, **BUNDLE_OPTION}),
)

MOVED, COMMANDS, VERBS, HANDLERS = module_parts(MOVES)
