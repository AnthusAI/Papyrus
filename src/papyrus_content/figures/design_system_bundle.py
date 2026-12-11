"""The site's design system handed to the agent with its figure guidance (PPY-f28b43, under PPY-74ef89).

An agent that is about to draw usually reads its figure guidance somewhere other than ``figures design show``: the figure rules, the shape library, a figure
check, the editorial context pack, the figures skill. The registry option ``withDesignSystem`` (``--with-design-system`` on the command line and in the
hosted papyrus tool's command) adds to any of those answers what the agent needs to draw in the house style, so an agent connected only over MCP, with no
checkout and no shell, gets it from the tool answer alone:

* the version, its content hash and the layout it is kept in;
* every figure role's colour resolved in light and in dark, and each type role's family, size and weight;
* the canvas sizes;
* the fonts by family, weight, file name and size (the bytes stay in the store; the renderer embeds them);
* the guide: the brand book and the component guidelines, in full;
* each worked example's ``figure.json``, with the name of its ``figure.svg``; previews, stylesheets and other files are named, never inlined;
* the site's figure settings.

A site that stores none gets a plain statement and the neutral-default rule instead: never invent a brand.

Without the option, the figure rules and a figure check carry a one-line ``designSystemPointer`` (one index query, nothing downloaded) that says whether a
design system exists and how to fetch it. Fonts are never fetched here: the role colours come from the mapping and the tokens, which are text.
"""
from __future__ import annotations

import json

from .design_system import THEME_IDS, DesignSystem, guide_order, is_guide_file, read_layout

#: The argument (and ``--with-design-system`` flag) every figure-guidance command takes.
OPTION = "withDesignSystem"
FLAG = "--with-design-system"
#: The key of the answer the option fills.
KEY = "figureDesignSystem"
POINTER_KEY = "designSystemPointer"

NONE_TEXT = ("This site stores no design system for figures. Never invent a brand, colours, fonts or a logo: draw with the neutral default "
             "(`--neutral-default` on figures check and figures render) and say in your note to the person that you did, or ask for a design system to be published.")
HELP = (f"{FLAG} adds the site's design system to the answer, so an agent can draw in the house style from this answer alone: its version, every figure role's colour "
        "in light and dark, the type roles, canvas and fonts (by name, never the font files), the brand book and component guidelines in full and each worked example's "
        "figure.json; or, when the site stores none, says so with the rule never to invent a brand.")


def _tokens(source, mapping: dict) -> dict:
    if "tokens" in mapping:
        return mapping["tokens"]
    return json.loads(source.read_text(mapping["tokens_file"]))


def _type_roles(mapping: dict, tokens: dict) -> dict:
    styles = {style["name"]: (style, group["family"]) for group in tokens["type"]["groups"] for style in group["styles"]}
    uppercase = set(mapping.get("uppercase_type_roles", []))
    roles = {}
    for role, style_name in mapping["type_roles"].items():
        style, family_key = styles[style_name]
        roles[role] = {"style": style_name, "family": mapping["fonts"][family_key]["family"], "fontSize": style["fontSize"], "fontWeight": style["fontWeight"],
                       **({"letterSpacing": style["letterSpacing"]} if "letterSpacing" in style else {}), "uppercase": role in uppercase, "class": f"t-{role}"}
    return roles


def bundle_of(stored) -> dict:
    """What ``--with-design-system`` returns for a stored design system (a ``records.StoredDesignSystem``). Downloads nothing beyond the stored document."""
    source = stored.source
    layout, mapping, names = read_layout(source)
    tokens = _tokens(source, mapping)
    colors = DesignSystem(name="", mapping=mapping, tokens=tokens, fonts={})
    media = stored.document.get("media") or {}
    examples = []
    for example in source.list_examples():
        try:
            metadata = json.loads(source.read_text(f"{example}/figure.json"))
        except ValueError:
            metadata = None
        examples.append({"name": example, "svg": f"{example}/figure.svg", "metadata": metadata})
    guide_files = sorted((name for name in names if layout == "native" and is_guide_file(name)), key=guide_order)
    shown = set(guide_files) | {f"{example['name']}/{leaf}" for example in examples for leaf in ("figure.svg", "figure.json")}
    return {
        "stored": True, "publication": stored.document.get("publication"), "version": stored.version, "contentHash": stored.reference.get("contentHash"), "layout": layout,
        "roles": {theme: colors.role_colors(theme) for theme in THEME_IDS},
        "typeRoles": _type_roles(mapping, tokens),
        "canvas": mapping.get("canvas", {}),
        "fonts": [{"key": key, "family": font["family"], "weight": font.get("weight"), **({"file": font["file"], "byteSize": (media.get(font["file"]) or {}).get("byteSize")}
                                                                                           if font.get("file") else {"file": None})}
                  for key, font in mapping.get("fonts", {}).items()],
        "guide": {name: source.read_text(name) for name in guide_files},
        "examples": examples,
        "otherFiles": sorted(name for name in source.file_names() if name not in shown and name not in media),
        "settings": stored.settings,
        "next": ("Colours in figure.svg are {role} names and type is a t-<role> class; figures check checks the source against this design system in both themes. "
                 "`papyrus figures design show --guide` reads the same design system on its own."),
    }


def none_bundle() -> dict:
    return {"stored": False, "text": NONE_TEXT}


def design_system_bundle(client) -> dict:
    """The design system ``client``'s site stores, as ``--with-design-system`` returns it, or the statement that it stores none. A damaged record raises ``ValueError``."""
    from . import records
    from .design_system_cli import read_stored

    stored = read_stored(records.open_records(client), None)
    return none_bundle() if stored is None else bundle_of(stored)


def pointer(client) -> str:
    """The one line every figure-guidance answer carries without the option: one index query, nothing downloaded."""
    from . import records

    row = records.open_records(client).current_row()
    if row is None:
        return f"This site stores no design system for figures: never invent a brand; use --neutral-default and say so. {FLAG} repeats this with the answer."
    return (f"This site has a design system for figures (version {row.get('versionNumber')}). Add {FLAG} to get it with this answer (role colours in light and dark, fonts, "
            "guide and worked examples), or read it with `papyrus figures design show --guide`.")


def attach(result: dict, client, wanted: bool | None, *, point: bool = False) -> dict:
    """``result`` with the design system under ``figureDesignSystem`` when the option is given, else (``point``) with the one-line pointer. A stored design system
    that cannot be read is the command's error, never skipped."""
    if wanted:
        try:
            return {**result, KEY: design_system_bundle(client)}
        except ValueError as error:
            from papyrus_content import command_runner

            raise command_runner.InvalidArgument(f"The site's design system could not be read: {error}", field=OPTION) from error
    if point:
        return {**result, POINTER_KEY: pointer(client)}
    return result


def bundle_lines(bundle: dict | None) -> list[str]:
    """The text lines ``--with-design-system`` adds to a command's printed answer, after a blank line."""
    if not bundle:
        return []
    if not bundle.get("stored"):
        return ["", "===== design system =====", bundle["text"]]
    lines = ["", "===== design system =====", f"{bundle['publication'] or 'this site'}, version {bundle['version']}, {bundle['contentHash']} ({bundle['layout']} layout)"]
    for theme in THEME_IDS:
        lines.append(f"roles ({theme}): " + ", ".join(f"{role} {color}" for role, color in bundle["roles"][theme].items()))
    for role, style in bundle["typeRoles"].items():
        lines.append(f"type role {role} (class {style['class']}): {style['family']} {style['fontSize']} weight {style['fontWeight']}"
                     + (f" letter-spacing {style['letterSpacing']}" if "letterSpacing" in style else "") + (" uppercase" if style["uppercase"] else ""))
    lines.append("canvas: " + ", ".join(f"{key} {value}" for key, value in bundle["canvas"].items()))
    lines.append("fonts: " + ", ".join(f"{font['family']} {font['weight']} ({font['file']}, {font['byteSize']} bytes)" if font["file"] else f"{font['family']} (a generic family)"
                                       for font in bundle["fonts"]))
    for example in bundle["examples"]:
        lines.append(f"example {example['name']}: {json.dumps(example['metadata'], ensure_ascii=False)} (source {example['svg']})")
    lines.append("settings: " + (", ".join(f"{key} = {json.dumps(value)}" for key, value in bundle["settings"].items()) or "none set"))
    if bundle["otherFiles"]:
        lines.append("other files (not shown): " + ", ".join(bundle["otherFiles"]))
    lines.append(f"next: {bundle['next']}")
    for name, text in bundle["guide"].items():
        lines += ["", f"===== {name} =====", *text.splitlines()]
    return lines


def pointer_lines(result: dict) -> list[str]:
    return [f"design system: {result[POINTER_KEY]}"] if result.get(POINTER_KEY) and not result.get(KEY) else []


def added_lines(result: dict) -> list[str]:
    """What a figure-guidance command's text renderer prints after its own lines: the design system on the option, else the pointer."""
    return bundle_lines(result.get(KEY)) or pointer_lines(result)
