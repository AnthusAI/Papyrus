"""The figure library behind ``papyrus figures`` (the commands are in ``staff_visuals.StaffFigureCommands``, PPY-9ee137): rendering folders, the ``::image``
line, the site's stored design system. Nothing here writes to a site.

With neither ``--design-system`` nor ``--neutral-default``, ``render`` uses the design system the signed-in site stores (``papyrus figures design show``); a folder
given with ``--design-system`` overrides it. With none stored there is no default: it stops and says to use the neutral default or ask.

Exit status: 0 when every figure passed, 1 when any had a problem. A usage error raises ``ValueError`` like the other commands.
"""
from __future__ import annotations

import sys
from pathlib import Path

from .checks import image_directive
from .design_system import DesignSystem, DesignSystemError, DirectorySource, load_design_system
from .neutral import neutral_design_system
from .renderer import FigureResult, load_metadata, open_browser, packaged_text, render_figure



def _split(tokens: list[str], value_flags: tuple[str, ...], switch_flags: tuple[str, ...]) -> tuple[list[str], dict[str, str | bool]]:
    positional: list[str] = []
    options: dict[str, str | bool] = {}
    pending = list(tokens)
    while pending:
        token = pending.pop(0)
        flag, equals, inline = token.partition("=")
        if flag in value_flags:
            if equals:
                options[flag] = inline
            elif pending and not pending[0].startswith("--"):
                options[flag] = pending.pop(0)
            else:
                raise ValueError(f"{flag} needs a value.")
        elif flag in switch_flags and not equals:
            options[flag] = True
        elif token.startswith("--"):
            raise ValueError(f"Unknown flag {token}; `papyrus figures --help` lists the commands.")
        else:
            positional.append(token)
    return positional, options


def no_design_system(reason: str = "") -> str:
    return (
        "No design system" + (f": {reason}" if reason else ".") + " A figure is never drawn in an invented house style. If the site has one, sign in to it (`papyrus login`) "
        "and `figures render` uses it, or pass a folder with --design-system DIR (`papyrus figures download-design-system DIR` writes the site's). If the site has none, "
        "pass --neutral-default for the unbranded default and say so in your note to the person; never invent a brand."
    )


def stored_design_system(client=None) -> DesignSystem:
    """The design system the signed-in site (or ``client``'s site) stores. Raises ``ValueError`` saying what to do when it cannot be read or the site has none."""
    from . import records

    try:
        stored = records.open_records(client).read()
    except DesignSystemError as error:
        raise ValueError(str(error)) from error
    except Exception as error:  # noqa: BLE001 - not signed in, no endpoint, offline: the reason is shown, and nothing is guessed
        raise ValueError(no_design_system(f"reading the site's design system failed ({error}).")) from error
    if stored is None:
        raise ValueError(no_design_system("the site stores none."))
    print(f"figures: using the site's stored design system, {stored.document.get('publication') or 'this site'} version {stored.version}", file=sys.stderr)
    return load_design_system(stored.source)


def rules_text(*, packaged_only: bool = False) -> str:
    """The figure rules of the signed-in site (its own, when it saved them), or the packaged general rules when the site saved none. A site that cannot be
    read raises: the packaged rules are printed only for a site that has none of its own, or when ``--packaged`` asks for them."""
    packaged = packaged_text("rules.md")
    if packaged_only:
        return packaged
    from papyrus_content.guidelines.figure_rules import figure_rules

    from papyrus_content.graphql_authoring import create_authoring_client

    try:
        client, _ = create_authoring_client()
        found = figure_rules(client, packaged)
    except Exception as error:  # noqa: BLE001 - not signed in, no endpoint, offline: say so and stop; the packaged rules are not a stand-in
        raise ValueError(f"could not read the site's figure rules ({error}). Sign in, or pass --packaged for the general rules.") from error
    whose = "the site's own" if found["source"] == "site" else "the packaged general"
    version = f", version {found['reference']['versionNumber']}" if found["reference"] else ""
    print(f"figures: using {whose} figure rules{version}", file=sys.stderr)
    return found["text"]


def resolve_design_system(options: dict[str, str | bool]) -> DesignSystem:
    """The design system the flags name; with neither, the one the signed-in site stores. Never an invented one."""
    directory, neutral = options.get("--design-system"), bool(options.get("--neutral-default"))
    if directory and neutral:
        raise ValueError("Pass --design-system DIR or --neutral-default, not both.")
    if directory:
        return load_design_system(DirectorySource(str(directory)))
    if neutral:
        return neutral_design_system()
    return stored_design_system()


def render_folders(folders: list[str], *, design_system_dir: str | None = None, neutral: bool = False, out: str | None = None, check_only: bool = False,
                   design_system_loader=None, receipt=None) -> tuple[DesignSystem, list[FigureResult]]:
    """Check each figure folder and, unless ``check_only``, write its light and dark pictures. ``design_system_loader`` reads the site's stored design system
    when neither a folder nor ``neutral`` names one (the default is the signed-in site's). Raises ``DesignSystemError`` or ``RendererUnavailable``."""
    if design_system_dir and neutral:
        raise ValueError("Pass --design-system DIR or --neutral-default, not both.")
    if design_system_dir:
        design_system = load_design_system(DirectorySource(str(design_system_dir)))
    elif neutral:
        design_system = neutral_design_system()
    else:
        design_system = (design_system_loader or stored_design_system)()
    receipt = receipt() if callable(receipt) else receipt   # the guidance receipt is known once the design system is (PPY-66fe84)
    results: list[FigureResult] = []
    out_dir = Path(out) if out else None
    with open_browser() as browser:
        for folder in folders:
            try:
                results.append(render_figure(browser, Path(folder), design_system, out_dir, write_pictures=not check_only, receipt=receipt))
            except ValueError as error:
                results.append(FigureResult(Path(folder).name, problems=[str(error)]))
    return design_system, results


def directive_for(folder: Path) -> str:
    """The ``::image{}`` line for a figure folder's Story, from its figure.json."""
    metadata = load_metadata(folder)
    missing = [key for key in ("slug", "layout", "alt", "caption") if not metadata.get(key)]
    if missing:
        raise ValueError(f"figure.json is missing {', '.join(missing)}.")
    return image_directive(metadata)
