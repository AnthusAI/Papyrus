"""``papyrus announcements stories list|recent|explain|dry-run|pause|resume|withdraw|settings show|settings update|account status|review ...``: a thin adapter over the operation table, like ``papyrus guidelines``."""
from __future__ import annotations

from typing import Callable, Mapping, TextIO

from papyrus_content.images import cli as images_cli
from papyrus_content.images.handlers import Handler

GROUP = "announcements"


def route_tree() -> dict:
    return images_cli.route_tree(GROUP)


def usage_for(words: list[str]) -> str | None:
    return images_cli.usage_for(words, GROUP)


def default_handlers() -> dict[str, Handler]:
    """Every announcements operation that is built, on the signed-in lane: the settings and the X rows, the review policy (PPY-97c0f2), and the list, a Story's lines and
    ``explain`` (PPY-e4ae3a). They are the operation table's own handlers (``images/handlers.py``), so a person at a terminal, an agent's tool and the console door all reach the same code."""
    from papyrus_content.images.handlers import HANDLERS
    from papyrus_content.images.operations import OPERATIONS

    names = {operation.name for operation in OPERATIONS if operation.group == GROUP}
    return {name: handler for name, handler in HANDLERS.items() if name in names}


def command(argv: list[str], *, handlers: dict[str, Handler] | None = None, environ: Mapping[str, str] | None = None, stdout: TextIO | None = None, stdin: TextIO | None = None,
            preflight: Callable[[], None] | None = None) -> int:
    if handlers is None:
        handlers = default_handlers()
        preflight = preflight or signed_in_preflight
    # `settings update --dry-run` shows the settings as they would be, through every check a save makes (`settings check`), instead of echoing the input.
    return images_cli.command(argv, group=GROUP, handlers=handlers, environ=environ, stdout=stdout, stdin=stdin, preflight=preflight, previews={"announcements_settings_set": "announcements_settings_check"})


def signed_in_preflight() -> None:
    """Resolve the site and the sign-in as the handlers will, so a command that asks for a secret is refused first when it cannot run."""
    from papyrus_content.graphql_authoring import create_authoring_client

    create_authoring_client()


# --- PPY-50ce3b: ``papyrus announcements save-x-app-keys``, called by the grammar with the words after the command ---
def save_app_keys_command(argv: list[str]) -> int:
    """Save the X app's client ID and secret: the old ``account set-app``, which keeps the secret prompts and the environment-or-standard-input-only rule."""
    return command(["account", "set-app", *argv])


def save_linkedin_app_keys_command(argv: list[str]) -> int:
    """Save the LinkedIn app's client ID and secret: the secret is asked for hidden, or read from the environment or standard input, never from a flag."""
    return command(["save-linkedin-app-keys", *argv])
