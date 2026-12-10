"""A site's design system for figures, and the seam it is loaded through.

A design system is data, not code: a ``mapping.json`` that names the figure roles (``ink``, ``inset``, ``focal`` ...) and type roles
(``head``, ``label`` ...) and points each at a token, the tokens themselves (every color has a light and a dark value), the font files,
and some worked examples (folders holding a ``figure.svg`` and a ``figure.json``).

``DesignSystemSource`` is the loading seam. ``DirectorySource`` reads a folder. A backend source (a site's design-system records, read
through the signed-in CLI) implements the same four methods and ``load_design_system`` needs no change. A source returns text and bytes by
a path relative to the design system's root, so a record store can answer the same names.

``mapping.json`` carries its tokens either inline (``"tokens": {...}``) or as ``"tokens_file": "tokens.json"``, relative to the root.
Font entries are ``{"family", "file", "weight"}`` with the file relative to the root; an entry with no ``file`` names a generic family
(``sans-serif``) and nothing is embedded (only the neutral default does this).

A folder can also be a design system in the *native* layout, the one a Claude design system is kept in: ``design-system.json`` (its ``title``
names the publication), ``tokens.json``, a ``figures.json`` holding the same keys as ``mapping.json`` (its tokens are ``tokens.json``), the
brand book ``README.md`` with any further ``*.md`` sections, component guidelines ``components/NAME/README.md`` with their previews, the fonts and
the examples. The brand book and the guidelines are the design system's *guide*: they are kept with it and an agent reads them before drawing
(``papyrus figures show-design-system --guide``).
"""
from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

THEME_IDS = ("light", "dark")
FIGURE_ROLES = (
    "page", "ground", "inset", "ink", "ink-muted", "focal", "on-focal", "focal-mark", "machine-fill", "on-machine", "machine-mark",
    "human-fill", "on-human", "human-mark", "hatch", "brand", "on-brand",
)
#: Fills and the text set on them. A figure never inverts a region: by day the text is darker than its fill, by night lighter (the figure rules, section 5).
TEXT_ON_FILL = (("ink", "ground"), ("ink", "inset"), ("on-focal", "focal"), ("on-machine", "machine-fill"), ("on-human", "human-fill"))
#: The least contrast between a figure's ground and the page around it, so the figure stands out as an object on the page (the figure rules, section 4).
MIN_GROUND_PAGE_CONTRAST = 1.08
PURE_COLORS = ("#ffffff", "#fff", "#000000", "#000")
MAPPING_FILE = "mapping.json"
NATIVE_INDEX_FILE = "design-system.json"
NATIVE_FIGURES_FILE = "figures.json"
NATIVE_TOKENS_FILE = "tokens.json"
GUIDE_SUFFIXES = (".md",)
TYPE_ROLES = ("numeral", "head", "statement", "label", "stamp")
CANVAS_KEYS = ("diagram_width", "illustration_width", "illustration_height", "phone_width", "max_height", "margin", "phone_text_min", "phone_line_min", "export_scale")
GENERIC_FAMILIES = ("sans-serif", "serif", "system-ui")


class DesignSystemError(ValueError):
    """The design system cannot be used to draw; the message says what to fix."""


class DesignSystemSource(Protocol):
    """Where a design system comes from. ``name`` is a path relative to the design system's root (``mapping.json``, ``fonts/X.ttf``)."""

    description: str

    def read_text(self, name: str) -> str: ...

    def read_bytes(self, name: str) -> bytes: ...

    def list_examples(self) -> list[str]:
        """The names of the worked examples, each a folder holding ``figure.svg`` and ``figure.json`` (read with ``read_text(f"{name}/figure.svg")``)."""
        ...

    def list_files(self) -> list[str]:
        """Every file the design system holds, by path relative to its root."""
        ...


class DirectorySource:
    def __init__(self, root: Path | str):
        self.root = Path(root)
        self.description = str(self.root)

    def _path(self, name: str) -> Path:
        path = (self.root / name).resolve()
        if self.root.resolve() not in path.parents and path != self.root.resolve():
            raise DesignSystemError(f"{name} points outside the design system folder {self.root}")
        return path

    def read_text(self, name: str) -> str:
        try:
            return self._path(name).read_text(encoding="utf-8")
        except OSError as error:
            raise DesignSystemError(f"design system {self.root}: cannot read {name}: {error.strerror or error}") from error

    def read_bytes(self, name: str) -> bytes:
        try:
            return self._path(name).read_bytes()
        except OSError as error:
            raise DesignSystemError(f"design system {self.root}: cannot read {name}: {error.strerror or error}") from error

    def list_examples(self) -> list[str]:
        folder = self.root / "examples"
        if not folder.is_dir():
            return []
        return sorted(f"examples/{path.parent.name}" for path in folder.glob("*/figure.svg"))

    def list_files(self) -> list[str]:
        """Every file in the folder by its path relative to the root, leaving out hidden files and folders."""
        if not self.root.is_dir():
            raise DesignSystemError(f"design system {self.root}: there is no such folder")
        names = []
        for path in self.root.rglob("*"):
            relative = path.relative_to(self.root)
            if path.is_file() and not any(part.startswith(".") for part in relative.parts):
                names.append(relative.as_posix())
        return sorted(names)


@dataclass
class DesignSystem:
    name: str
    mapping: dict
    tokens: dict
    fonts: dict[str, bytes | None]  # font key -> file bytes (None for a generic family)
    examples: list[str] = field(default_factory=list)
    source: DesignSystemSource | None = None
    layout: str = "mapping"                                  # "mapping" (mapping.json) or "native" (design-system.json, figures.json, tokens.json)
    guide: dict[str, str] = field(default_factory=dict)      # the brand book and component guidelines, by path (native layout only)

    @property
    def canvas(self) -> dict:
        return self.mapping["canvas"]

    def font_families(self) -> set[str]:
        return {font["family"] for font in self.mapping["fonts"].values()}

    def role_colors(self, theme_id: str) -> dict[str, str]:
        color_by_token = {token["name"]: token["value"][theme_id] for token in self.tokens["color"]["tokens"]}
        return {role: color_by_token[token_name] for role, token_name in self.mapping["figure_roles"].items()}

    def type_style_rules(self, canvas_width: int) -> str:
        size_scale = canvas_width / self.canvas["diagram_width"]
        styles = {style["name"]: (style, group["family"]) for group in self.tokens["type"]["groups"] for style in group["styles"]}
        rules = []
        for type_role, style_name in self.mapping["type_roles"].items():
            style, family_key = styles[style_name]
            family = self.mapping["fonts"][family_key]["family"]
            fallback = "" if family in GENERIC_FAMILIES else ",sans-serif"
            declarations = [
                f"font-family:{family if family in GENERIC_FAMILIES else chr(39) + family + chr(39)}{fallback}",
                f"font-size:{float(str(style['fontSize']).removesuffix('px')) * size_scale:.2f}px",
                f"font-weight:{style['fontWeight']}",
            ]
            if "letterSpacing" in style:
                declarations.append(f"letter-spacing:{style['letterSpacing']}")
            if type_role in self.mapping.get("uppercase_type_roles", []):
                declarations.append("text-transform:uppercase")
            rules.append(f".t-{type_role}{{{';'.join(declarations)}}}")
        return "\n".join(rules)

    def font_face_rules(self) -> str:
        rules = []
        for key, font in self.mapping["fonts"].items():
            data = self.fonts.get(key)
            if data is None:
                continue
            encoded = base64.b64encode(data).decode()
            rules.append(f"@font-face{{font-family:'{font['family']}';font-weight:{font['weight']};src:url(data:font/ttf;base64,{encoded}) format('truetype');font-display:block}}")
        return "\n".join(rules)

    @property
    def embeds_fonts(self) -> bool:
        return all(data is not None for data in self.fonts.values())


def is_guide_file(name: str) -> bool:
    """A file of the guide: the brand book (``README.md``), a further top-level ``*.md`` section, or a component's ``components/NAME/README.md``."""
    parts = name.split("/")
    if len(parts) == 1:
        return name.endswith(GUIDE_SUFFIXES)
    return len(parts) == 3 and parts[0] == "components" and parts[2] == "README.md"


def guide_order(name: str) -> tuple[int, str]:
    return (0 if name == "README.md" else 1 if "/" not in name else 2, name)


def _json_file(source: DesignSystemSource, name: str) -> dict:
    try:
        value = json.loads(source.read_text(name))
    except ValueError as error:
        raise DesignSystemError(f"design system {source.description}: {name} is not valid JSON: {error}") from error
    if not isinstance(value, dict):
        raise DesignSystemError(f"design system {source.description}: {name} must hold a JSON object")
    return value


def read_layout(source: DesignSystemSource) -> tuple[str, dict, list[str]]:
    """Which layout the source is in, its mapping (the native layout's ``figures.json`` with ``tokens.json`` as its tokens file) and every file it holds."""
    names = source.list_files()
    if MAPPING_FILE in names:
        return "mapping", _json_file(source, MAPPING_FILE), names
    if NATIVE_FIGURES_FILE in names:
        mapping = _json_file(source, NATIVE_FIGURES_FILE)
        if "tokens" in mapping or "tokens_file" in mapping:
            raise DesignSystemError(f"design system {source.description}: {NATIVE_FIGURES_FILE} takes its tokens from {NATIVE_TOKENS_FILE}; remove \"tokens\" and \"tokens_file\"")
        mapping["tokens_file"] = NATIVE_TOKENS_FILE
        if "publication" not in mapping and NATIVE_INDEX_FILE in names:
            title = _json_file(source, NATIVE_INDEX_FILE).get("title")
            if isinstance(title, str) and title.strip():
                mapping["publication"] = title.strip()
        return "native", mapping, names
    raise DesignSystemError(f"design system {source.description}: needs {MAPPING_FILE}, or {NATIVE_FIGURES_FILE} with {NATIVE_TOKENS_FILE} (the native layout)")


def load_design_system(source: DesignSystemSource) -> DesignSystem:
    """Read and validate a design system in either layout. Raises ``DesignSystemError`` naming the first thing to fix."""
    layout, mapping, names = read_layout(source)
    if "tokens" in mapping:
        tokens = mapping["tokens"]
    elif "tokens_file" in mapping:
        try:
            tokens = json.loads(source.read_text(mapping["tokens_file"]))
        except ValueError as error:
            raise DesignSystemError(f"design system {source.description}: {mapping['tokens_file']} is not valid JSON: {error}") from error
    else:
        raise DesignSystemError(f"design system {source.description}: mapping.json needs \"tokens\" or \"tokens_file\"")
    fonts: dict[str, bytes | None] = {}
    for key, font in mapping.get("fonts", {}).items():
        if "family" not in font:
            raise DesignSystemError(f"design system {source.description}: font {key} has no family")
        fonts[key] = source.read_bytes(font["file"]) if font.get("file") else None
    guide = {name: source.read_text(name) for name in sorted((name for name in names if is_guide_file(name)), key=guide_order)} if layout == "native" else {}
    design_system = DesignSystem(
        name=mapping.get("publication") or source.description, mapping=mapping, tokens=tokens, fonts=fonts,
        examples=source.list_examples(), source=source, layout=layout, guide=guide,
    )
    problems = design_system_problems(design_system)
    if problems:
        raise DesignSystemError(f"design system {source.description} cannot be used to draw:\n- " + "\n- ".join(problems))
    return design_system


def design_system_problems(design_system: DesignSystem) -> list[str]:
    mapping, tokens = design_system.mapping, design_system.tokens
    problems: list[str] = []
    missing_canvas = [key for key in CANVAS_KEYS if key not in mapping.get("canvas", {})]
    if missing_canvas:
        problems.append(f"canvas is missing {missing_canvas}")
    for roles, label in ((FIGURE_ROLES, "figure_roles"), (TYPE_ROLES, "type_roles")):
        absent = [role for role in roles if role not in mapping.get(label, {})]
        if absent:
            problems.append(f"{label} is missing {absent}")
    if not mapping.get("fonts"):
        problems.append("fonts is empty")
    try:
        color_tokens = {token["name"]: token["value"] for token in tokens["color"]["tokens"]}
        styles = {style["name"]: group["family"] for group in tokens["type"]["groups"] for style in group["styles"]}
    except (KeyError, TypeError):
        return problems + ["tokens need color.tokens[{name, value: {light, dark}}] and type.groups[{family, styles}]"]
    for token_name, value in color_tokens.items():
        for theme_id in THEME_IDS:
            if theme_id not in value:
                problems.append(f"color token {token_name} has no {theme_id} value; light and dark are both mandatory")
    for role, token_name in mapping.get("figure_roles", {}).items():
        if token_name not in color_tokens:
            problems.append(f"figure role {role} names color token {token_name}, which does not exist")
    for role, style_name in mapping.get("type_roles", {}).items():
        family_key = styles.get(style_name)
        if family_key is None:
            problems.append(f"type role {role} names style {style_name}, which does not exist")
        elif family_key not in mapping.get("fonts", {}):
            problems.append(f"type role {role} uses font family key {family_key}, which mapping fonts does not define")
    if not problems:
        problems += color_problems(design_system)
    return problems


def _rgb(value: str) -> list[int] | None:
    text = str(value).strip().lower()
    if not re.fullmatch(r"#(?:[0-9a-f]{3}|[0-9a-f]{6})", text):
        return None
    digits = text[1:] if len(text) == 7 else "".join(character * 2 for character in text[1:])
    return [int(digits[index:index + 2], 16) for index in (0, 2, 4)]


def _luminance(color: list[int]) -> float:
    def channel(value: int) -> float:
        fraction = value / 255
        return fraction / 12.92 if fraction <= 0.04045 else ((fraction + 0.055) / 1.055) ** 2.4

    return 0.2126 * channel(color[0]) + 0.7152 * channel(color[1]) + 0.0722 * channel(color[2])


def color_problems(design_system: DesignSystem) -> list[str]:
    """The checks on the role colors themselves, in both themes: the ground stands out from the page, no region is inverted, no role is pure white or black.
    A color written other than as ``#rgb`` or ``#rrggbb`` is not judged here; the rendered contrast checks still measure it."""
    problems: list[str] = []
    for theme_id in THEME_IDS:
        colors = design_system.role_colors(theme_id)
        for role, value in colors.items():
            if str(value).strip().lower() in PURE_COLORS:
                problems.append(f"{theme_id}: figure role {role} is pure {'white' if 'f' in str(value).lower() else 'black'} ({value}); figures never use pure white or pure black")
        page, ground = _rgb(colors["page"]), _rgb(colors["ground"])
        if page and ground:
            lighter, darker = sorted((_luminance(page), _luminance(ground)), reverse=True)
            ratio = (lighter + 0.05) / (darker + 0.05)
            if ratio < MIN_GROUND_PAGE_CONTRAST:
                problems.append(f"{theme_id}: the figure's ground ({colors['ground']}) is {ratio:.2f}:1 against the page ({colors['page']}); it needs {MIN_GROUND_PAGE_CONTRAST}:1 so the figure stands out from the page")
        for text_role, fill_role in TEXT_ON_FILL:
            text, fill = _rgb(colors[text_role]), _rgb(colors[fill_role])
            if not (text and fill):
                continue
            inverted = _luminance(text) > _luminance(fill) if theme_id == "light" else _luminance(text) < _luminance(fill)
            if inverted:
                side = "lighter" if theme_id == "light" else "darker"
                problems.append(f"{theme_id}: {text_role} ({colors[text_role]}) is {side} than {fill_role} ({colors[fill_role]}); a figure never inverts a region "
                                f"(text is darker than its fill in light, lighter in dark)")
    return problems
