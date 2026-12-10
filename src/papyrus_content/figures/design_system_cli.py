"""The site's design system as backend data, under ``papyrus figures``:

    papyrus figures show-design-system [--version N]
    papyrus figures download-design-system DIR [--version N] [--force]
    papyrus figures publish-design-system DIR --reason TEXT [--author-label NAME] [--dry-run]

``show-design-system`` is a typed read that also runs on the hosted tool (``staff_visuals.figure_show_design_system``); ``download-design-system`` reads what the signed-in
site stores into a folder, and ``publish-design-system`` publishes a design system folder (the site repository's, at deploy) as the next version.
A folder is ``mapping.json``, its tokens file, the fonts it names, ``examples/NAME/figure.svg`` + ``figure.json``, and an optional ``settings.json``
(``{"requireDarkFigures": true}``); or a design system in the native layout (``design-system.json``, ``figures.json``, ``tokens.json``, the brand book ``README.md``,
``components/NAME/README.md``, the fonts and the examples), whose brand book and guidelines are kept as its guide (``show-design-system --guide``). ``figures render`` uses the stored design system when it is given no ``--design-system`` folder.
"""
from __future__ import annotations

import json
from pathlib import Path

from papyrus_content.guidelines import GuidelineError
from papyrus_content.options import normalize_string, parse_options, resolve_mutation_apply

from . import records
from .design_system import DesignSystemError, DirectorySource

NONE_SAYS = ("figures\tshow-design-system\tnone\tThis site has no design system. Draw with `papyrus figures render FOLDER --neutral-default` and tell the person you did, or ask for one. "
             "A site repository publishes one with `papyrus figures publish-design-system DIR --reason TEXT`.")
NEXT = "`papyrus figures download-design-system DIR` writes these files to a folder; `papyrus figures render FOLDER` draws with this design system."
GUIDE_NEXT = "Read the guide before you draw: `papyrus figures show-design-system --guide` prints the brand book and the component guidelines."


def _folder_and_flags(tokens: list[str], command: str) -> tuple[str, dict]:
    if not tokens or tokens[0].startswith("--"):
        raise ValueError(f"figures {command}-design-system needs the design system folder: papyrus figures {command}-design-system DIR.")
    return tokens[0], parse_options(tokens[1:])


def _version(options: dict) -> int | None:
    value = options.get("version")
    if value is None:
        return None
    try:
        return int(str(value))
    except ValueError as error:
        raise ValueError("--version must be a version number.") from error


def describe_stored(stored: "records.StoredDesignSystem", guide: bool = False) -> dict:
    from .design_system import guide_order, is_guide_file, read_layout

    layout, mapping, names = read_layout(stored.source)
    guide_files = sorted((name for name in names if layout == "native" and is_guide_file(name)), key=guide_order)
    row = stored.row
    return {
        "publication": stored.document.get("publication"), "version": stored.version, "itemId": stored.reference["itemId"], "contentHash": stored.reference["contentHash"],
        "savedBy": row.get("versionCreatedBy"), "savedAt": row.get("versionCreatedAt"), "reason": row.get("changeReason"),
        "figureRoles": sorted(mapping.get("figure_roles", {})), "typeRoles": sorted(mapping.get("type_roles", {})), "canvas": mapping.get("canvas", {}),
        "files": sorted(stored.document["files"]), "fonts": stored.document.get("media") or {},
        "examples": stored.source.list_examples(), "settings": stored.settings, "layout": layout, "guide": guide_files,
        **({"guideText": {name: stored.source.read_text(name) for name in guide_files}} if guide else {}),
    }


def read_stored(opened, version: int | None):
    """The stored design system (a ``StoredDesignSystem``) or None when the site stores none; a bad version or a damaged record is a ``ValueError``."""
    try:
        return opened.read(version)
    except (DesignSystemError, GuidelineError) as error:
        raise ValueError(str(error)) from error


def show_lines(info: dict | None) -> list[str]:
    """The lines ``figures show-design-system`` prints: one tab-separated line per fact, or that the site has none."""
    if info is None:
        return [NONE_SAYS]
    return [
        f"figures\tshow-design-system\t{info['publication'] or 'this site'}\tversion {info['version']}\t{info['itemId']}",
        f"figures\tshow-design-system\tsaved\t{info['savedBy']}\t{info['savedAt']}\t{info['reason']}",
        f"figures\tshow-design-system\tcontent hash\t{info['contentHash']}",
        f"figures\tshow-design-system\tfigure roles\t{', '.join(info['figureRoles'])}",
        f"figures\tshow-design-system\ttype roles\t{', '.join(info['typeRoles'])}",
        f"figures\tshow-design-system\tfonts\t{', '.join(f'{name} ({entry['byteSize']} bytes)' for name, entry in info['fonts'].items()) or 'none (a generic font family)'}",
        f"figures\tshow-design-system\texamples\t{', '.join(info['examples']) or 'none'}",
        f"figures\tshow-design-system\tsettings\t{', '.join(f'{key} = {str(value).lower()}' for key, value in info['settings'].items()) or 'none set'}",
        f"figures\tshow-design-system\tguide\t{', '.join(info.get('guide') or []) or 'none (a design system in the mapping layout has no guide)'}",
        f"figures\tshow-design-system\tnext\t{NEXT if not info.get('guide') or info.get('guideText') else NEXT + ' ' + GUIDE_NEXT}",
    ] + [line for name, text in (info.get("guideText") or {}).items() for line in (f"", f"===== {name} =====", *text.splitlines())]


def design_system_pull(tokens: list[str], opened=None) -> int:
    folder, options = _folder_and_flags(tokens, "download")
    stored = read_stored(opened or records.open_records(), _version(options))
    if stored is None:
        print(NONE_SAYS.replace("\tshow-design-system\t", "\tdownload-design-system\t", 1))
        return 1
    target = Path(folder)
    if target.exists() and any(target.iterdir()) and not options.get("force"):
        raise ValueError(f"{folder} is not empty. Download into a new folder, or pass --force to write over files of the same name.")
    try:
        written = stored.write_to(target)
    except DesignSystemError as error:
        raise ValueError(str(error)) from error
    for name in written:
        print(f"figures\tdownload-design-system\twrote\t{name}")
    print(f"figures\tdownload-design-system\tversion {stored.version}\t{len(written)} file(s) into {folder}")
    return 0


def design_system_push(tokens: list[str], opened=None) -> int:
    folder, options = _folder_and_flags(tokens, "publish")
    apply = resolve_mutation_apply(options, "figures publish-design-system")
    reason = normalize_string(options.get("reason"))
    if not reason:
        raise ValueError("--reason is required.")
    opened = opened or records.open_records()
    source = DirectorySource(folder)
    try:
        settings = records.read_settings_file(folder)
        document, assets, current = opened.plan_push(source, settings)
    except DesignSystemError as error:
        raise ValueError(str(error)) from error
    number = int(current.get("versionNumber") or 0) + 1 if current else 1
    unchanged = current is not None and current.get("contentHash") == records.digest_of(document)
    files = [*document["files"], *assets]
    summary = (f"unchanged at version {current['versionNumber']}" if unchanged else f"version {number}") + f"\t{len(files)} file(s), {len(assets)} font(s)"
    if not apply:
        print(f"figures\tpublish-design-system\tdry run\t{summary}")
        for name in files:
            print(f"figures\tpublish-design-system\tfile\t{name}")
        return 0
    from papyrus_content.story_commands import _version_author

    actor = _version_author(options, apply, opened.client)
    try:
        result = opened.push(source, actor=actor, reason=reason, settings=settings)
    except (DesignSystemError, GuidelineError) as error:
        raise ValueError(str(error)) from error
    reference = result["reference"]
    print(f"figures\tpublish-design-system\t{'saved' if result['changed'] else 'unchanged'}\tversion {reference['versionNumber']}\t{reference['itemId']}")
    return 0


# --- operator and session groups (PPY-6326a5): the grammar's figures download-design-system and publish-design-system pass the words after them to these ---
def download_command(argv: list[str]) -> int:
    return design_system_pull(argv)


def publish_command(argv: list[str]) -> int:
    return design_system_push(argv)
# --- end operator and session groups ---
