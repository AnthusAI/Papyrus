"""The operator commands of ``papyrus system`` (PPY-7f1d9e): each is a CLI-only verb that hands the words after it, unparsed, to the command it replaced.

``Verb.cli_function`` names one function here (``system_cli:pages_rerender``). It takes the argument list and returns an exit code. ``--help`` is answered from
the command's typed help in the grammar (``papyrus_content.grammar.system``) and runs nothing. The commands themselves are the ones the removed ops group ran; only
their words changed (docs/operator-cli.md lists each).
"""
from __future__ import annotations

from typing import Callable

#: function name -> (usage key, content group, content command, leading words the old command expected)
CONTENT_COMMANDS: dict[str, tuple[str, str, str, tuple[str, ...]]] = {
    "pages_rerender": ("system pages rerender", "content", "rerender", ()),
    "pages_project": ("system pages project", "content", "project", ()),
    "pages_inspect": ("system pages inspect", "content", "inspect-page", ()),
    "pages_update_live": ("system pages update-live", "content", "update-live", ()),
    "pages_create_renditions": ("system pages create-renditions", "content", "renditions", ()),
    "deployments_start_rebuild": ("system deployments start-rebuild", "content", "rebuild", ()),
    "deployments_upload_preview": ("system deployments upload-preview", "content", "upload-preview", ()),
    "config_set_publish_approval": ("system config set-publish-approval", "content", "publish-gate", ("set",)),
    "config_check_access": ("system config check-access", "content", "inspect", ()),
    "config_check_schema": ("system config check-schema", "content", "schema-check", ()),
    "content_list_published": ("system content list-published", "content", "list", ("articles",)),
    "content_seed_edition": ("system content seed-edition", "content", "seed-edition", ()),
    "content_backfill_body_attachments": ("system content backfill-body-attachments", "content", "backfill-item-body-attachments", ()),
    "content_scrub_inline_bodies": ("system content scrub-inline-bodies", "content", "scrub-item-inline-body", ()),
    "content_derive_markus": ("system content derive-markus", "content", "markus-derive", ()),
    "content_import_markus": ("system content import-markus", "content", "import-markus", ()),
    "content_export_published": ("system content export-published", "content", "export-published", ()),
    "content_copy_backend": ("system content copy-backend", "content", "copy-backend", ()),
    "content_convert_bodies": ("system content convert-bodies", "content", "convert-bodies", ()),
    "content_adopt_tenant_data": ("system content adopt-tenant-data", "content", "adopt-tenant-data", ()),
    "content_backfill_tenant_id": ("system content backfill-tenant-id", "content", "backfill-tenant-id", ()),
    "content_clear_tenant_id": ("system content clear-tenant-id", "content", "clear-tenant-id", ()),
    "corpora_check_local": ("system corpora check-local", "corpora", "status", ()),
    "corpora_bootstrap_worker": ("system corpora bootstrap-worker", "corpora", "worker-bootstrap", ()),
    "corpora_sync_from_cloud": ("system corpora sync-from-cloud", "corpora", "sync-from-cloud", ()),
    "corpora_sync_to_cloud": ("system corpora sync-to-cloud", "corpora", "sync-to-cloud", ()),
}
HELP_WORDS = ("--help", "-h")


def _answer_help(key: str) -> int:
    from .command_registry import BY_PATH
    from .grammar_cli import cli_runnable
    from .grammar_help import render_help

    path = tuple(key.split())
    print("Usage: " + render_help(path, cli_runnable, surface="cli") if path in BY_PATH else f"Usage: papyrus {key} [FLAGS...]")
    return 0


def _legacy(key: str, group: str, command: str, leading: tuple[str, ...]) -> Callable[[list[str]], int]:
    def run(argv: list[str]) -> int:
        if any(word in HELP_WORDS for word in argv):
            return _answer_help(key)
        from papyrus_content import cli as content_cli

        content_cli.load_dotenv()
        content_cli.dispatch(group, command, [*leading, *argv])
        return 0

    run.__name__ = key.replace(" ", "_").replace("-", "_")
    return run


for _name, (_key, _group, _command, _leading) in CONTENT_COMMANDS.items():
    globals()[_name] = _legacy(_key, _group, _command, _leading)


def site_copy(argv: list[str]) -> int:
    if any(word in HELP_WORDS for word in argv):
        return _answer_help("system site copy")
    from .site_copy_commands import site_copy as copy

    return copy(argv)


def content_convert_guideline_files(argv: list[str]) -> int:
    if any(word in HELP_WORDS for word in argv):
        return _answer_help("system content convert-guideline-files")
    from .guidelines.cli import convert_command

    return convert_command(argv, None)
