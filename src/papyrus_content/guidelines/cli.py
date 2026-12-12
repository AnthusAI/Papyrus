"""The one-time conversion of a site's writing guidelines to guideline files: ``papyrus system content convert-guideline-files`` (PPY-9ee137). The other
guideline commands are ``papyrus guidelines ...`` in ``staff_guidelines.py``."""
from __future__ import annotations

import json
import sys
from typing import Any, Callable, TextIO

from papyrus_content.actor_identity import actor_kind
from papyrus_content.images import cli as images_cli
from papyrus_content.images.handlers import error_envelope

CONVERT_USAGE = ("Usage: papyrus system content convert-guideline-files [--apply] [--section KEY]... [--language TAG]...\n"
                 "  Convert this site's writing guidelines from one JSON document each to guideline files, once. Without --apply it only reports, for every lineage, whether the\n"
                 "  files read back as the same guidelines; with --apply (an admin who is a person) each lineage is saved as its next version. Run again, it converts nothing.")


def _flags(argv: list[str], names: tuple[str, ...], switches: tuple[str, ...] = ()) -> tuple[dict[str, list[str]], list[str], str | None]:
    """``({flag: [values]}, leftover words, problem)`` for the few flags a command of this module reads itself."""
    found: dict[str, list[str]] = {}
    rest, left = list(argv), []
    while rest:
        word = rest.pop(0)
        flag, _, inline = word.partition("=")
        if flag in switches and not inline:
            found.setdefault(flag, []).append("true")
        elif flag in names:
            if inline:
                found.setdefault(flag, []).append(inline)
            elif rest and not rest[0].startswith("--"):
                found.setdefault(flag, []).append(rest.pop(0))
            else:
                return found, left, f"{flag} needs a value."
        else:
            left.append(word)
    return found, left, None


def _print(out: TextIO, envelope: dict) -> int:
    out.write(json.dumps(envelope, indent=2) + "\n")
    return 0 if envelope["ok"] else images_cli.ERROR_EXIT_CODE


def convert_command(argv: list[str], stdout: TextIO | None, *, client_factory: Callable[[], Any] | None = None, files: Any = None) -> int:
    """``papyrus system content convert-guideline-files``: the one-time conversion of a site's writing guidelines (``convert_v1.py``). A dry run unless ``--apply``."""
    from . import convert_v1

    out = stdout or sys.stdout
    if argv in (["--help"], ["-h"]):
        out.write(CONVERT_USAGE + "\n")
        return 0
    flags, left, problem = _flags(argv, ("--section", "--language"), ("--apply",))
    if problem or left:
        return _print(out, error_envelope("guidelines_convert", "invalid_input", problem or f"{left[0]} is not a flag of guidelines convert.", details={"path": left[0] if left else "arguments"}))
    apply = "--apply" in flags
    from papyrus_content.images.handlers import Caller
    from papyrus_content.images.profile_handlers import identify

    if client_factory is None:
        from papyrus_content.graphql_authoring import create_authoring_client

        client_factory = lambda: create_authoring_client()[0]   # noqa: E731
    client = client_factory()
    caller = identify(client, Caller(kind=actor_kind()))
    if apply and not (caller.is_admin and caller.subject):
        return _print(out, error_envelope("guidelines_convert", "not_authorized", "Only an admin who is signed in may convert the guidelines. Nothing was saved.", details={}))
    sections = flags.get("--section") or _site_sections(client)
    languages = flags.get("--language") or _site_languages(client)
    results = convert_v1.convert_site(client, files, sections=sections, languages=languages, apply=apply, actor=caller.subject or "dry run")
    refused = [item for item in results if item["state"] == "refused"]
    summary = {state: sum(1 for item in results if item["state"] == state) for state in ("ready", "converted", "already_files", "refused")}
    return _print(out, {"ok": not refused, "op": "guidelines_convert", "result": {"applied": apply, "lineages": results, "summary": summary}, "warnings": []})


def _site_sections(client: Any) -> list[str]:
    """Every section key, enabled or not, read from the sections' own index (a small partition for each state), never by listing the table."""
    rows = [row for state in ("enabled", "disabled") for row in client.list_by_index("newsroomSectionsByEnabledStatus", state)]
    return [str(row.get("id") or "").split("#")[-1] for row in rows if row.get("id")]


def _site_languages(client: Any) -> list[str]:
    from papyrus_content.editorial_checks import GraphQLEditorialStore, settings_from
    from papyrus_content.editorial_languages import site_languages

    settings = settings_from(GraphQLEditorialStore(execute=client.graphql, tenant_id=getattr(client, "tenant_id", None)))
    return site_languages(settings)["enabled"]
