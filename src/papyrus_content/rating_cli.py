"""The operation-table adapter behind ``papyrus stories raise-rating-review`` (the other rating commands are grammar verbs that run the operations directly)."""
from __future__ import annotations

from typing import Mapping, TextIO

from papyrus_content.images import cli as images_cli
from papyrus_content.images.handlers import Handler

GROUP = "ratings"


def command(argv: list[str], *, handlers: dict[str, Handler] | None = None, environ: Mapping[str, str] | None = None, stdout: TextIO | None = None) -> int:
    if handlers is None:
        from .rating_handlers import signed_in_handlers

        handlers = signed_in_handlers()
    return images_cli.command(argv, group=GROUP, handlers=handlers, environ=environ, stdout=stdout)


def raise_review_command(argv: list[str]) -> int:
    """``papyrus stories raise-rating-review``: the words after the command, run as the ``suggestions-review`` operation."""
    return command(["suggestions-review", *argv])
