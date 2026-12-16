"""Hoist ``<Citation data={{...}}/>`` and ``<CitationsList/>`` out of a Story body into the one Papyrus citation syntax.

A Papyrus body cites a source with a ``[@key]`` marker where it stands, the source's CSL-JSON in the front matter ``citations:`` under that key, and
``::citations{format="apa"}`` where the bibliography goes. The MDX components of the earlier Gatsby site (``<Citation data={{...}}/>``, ``<CitationsList/>``) are not
a body syntax: they print as plain text, so a save or a publish refuses them (``story_citation_components.component_problems``) and this module converts them.

Each component's ``data`` is read with the same safe JavaScript object-literal parser the citation check uses (nothing is evaluated). Its source gets a stable key,
the first author's family name and the year (``zechner2025``; a second work by the same author in the same year takes ``b``, ``c``...). The same address cited twice is
one key, and a source the front matter already holds under its address keeps the key it has. Citations that touch one another become one ``[@a; @b]`` marker.
Nothing is converted unless every component can be read: the refusal names each one that cannot.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Mapping

from .story_citation_components import KIND_CITATION, KIND_LIST, Component, find_components

CONVERT_REASON = "Convert <Citation> components to [@key] markers and front matter citations"
_TOP_LEVEL_KEY = re.compile(r"^[^\s#-][^\n]*?:")
_PEOPLE_SEPARATOR = re.compile(r"\s+and\s+|\s+&\s+|;", re.IGNORECASE)


class ConversionRefused(ValueError):
    """Some component cannot be converted; the message names each one."""


@dataclass(frozen=True)
class Conversion:
    body: str
    front_matter: str
    replaced: tuple[dict[str, Any], ...] = ()
    new_keys: tuple[str, ...] = ()
    reused_keys: tuple[str, ...] = ()
    lists: int = 0

    @property
    def changed(self) -> bool:
        return bool(self.replaced) or bool(self.lists)


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def _first_family(data: Mapping[str, Any]) -> str:
    """The word a key starts with: the first author's family name; for an organization (a ``literal`` name) its first word."""
    author = data.get("author")
    first: Any = None
    if isinstance(author, str):
        people = [part.strip() for part in _PEOPLE_SEPARATOR.split(author) if part.strip()]
        first = people[0] if people else None
    elif isinstance(author, list) and author:
        first = author[0]
    if isinstance(first, Mapping):
        if str(first.get("family") or "").strip():
            return str(first["family"]).split()[-1]
        organization = str(first.get("literal") or first.get("given") or "").split()
        return organization[0] if organization else ""
    if isinstance(first, str) and first.strip():
        words = first.split()
        return words[0].rstrip(",") if "," in first else words[-1]
    return ""


def _year(data: Mapping[str, Any]) -> str:
    issued = data.get("issued")
    parts = issued.get("date-parts") if isinstance(issued, Mapping) else None
    try:
        return str(int(parts[0][0]))
    except (TypeError, ValueError, IndexError, KeyError):
        pass
    for field_name in ("year", "date"):
        found = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", str(data.get(field_name) or ""))
        if found:
            return found.group(1)
    return "nd"


def _address(data: Mapping[str, Any]) -> str:
    url = str(data.get("URL") or data.get("url") or "").strip()
    if url:
        return url
    doi = str(data.get("DOI") or data.get("doi") or "").strip()
    return f"https://doi.org/{doi.removeprefix('doi:').strip()}" if doi and not doi.lower().startswith("http") else doi


def _identity(data: Mapping[str, Any]) -> str:
    return _address(data) or f"{str(data.get('title') or '').strip().lower()}|{_year(data)}"


def _base_key(data: Mapping[str, Any]) -> str:
    name = _first_family(data) or str(data.get("container-title") or "").split(" ")[0] or str(data.get("title") or "").split(" ")[0] or "source"
    word = re.sub(r"[^a-z0-9]", "", _ascii(name).lower()) or "source"
    return f"{word}{_year(data)}"


def _unused(base: str, taken: set[str]) -> str:
    if base not in taken:
        return base
    for letter in "bcdefghijklmnopqrstuvwxyz":
        if base + letter not in taken:
            return base + letter
    number = 2
    while f"{base}{number}" in taken:
        number += 1
    return f"{base}{number}"


def front_matter_citations(front_matter: str | None) -> dict[str, dict[str, Any]]:
    import yaml

    try:
        loaded = yaml.safe_load(front_matter or "") or {}
    except yaml.YAMLError as error:
        raise ConversionRefused(f"The front matter is not valid YAML ({error}); fix it before converting.") from error
    entries = loaded.get("citations") if isinstance(loaded, Mapping) else None
    return {str(key): dict(value) for key, value in entries.items() if isinstance(value, Mapping)} if isinstance(entries, Mapping) else {}


def front_matter_with_citations(front_matter: str | None, entries: Mapping[str, Mapping[str, Any]]) -> str:
    """The front matter with its ``citations:`` mapping set to ``entries``; every other line is left as written."""
    import yaml

    block = yaml.safe_dump({"citations": {key: dict(value) for key, value in entries.items()}}, sort_keys=False, allow_unicode=True, width=10_000, default_flow_style=False)
    lines = (front_matter or "").rstrip("\n").split("\n") if (front_matter or "").strip() else []
    start = next((number for number, line in enumerate(lines) if re.match(r"citations\s*:", line)), None)
    if start is None:
        return "\n".join(lines + block.rstrip("\n").split("\n")) + "\n"
    end = next((number for number in range(start + 1, len(lines)) if _TOP_LEVEL_KEY.match(lines[number])), len(lines))
    return "\n".join(lines[:start] + block.rstrip("\n").split("\n") + lines[end:]) + "\n"


def convert(body: str, front_matter: str | None) -> Conversion:
    """The body and front matter with every ``<Citation>`` hoisted and every ``<CitationsList>`` replaced. Raises ``ConversionRefused`` naming each unreadable component."""
    from .markus_renderer.citations import FORMATTERS

    text = str(body or "").replace("\r\n", "\n")
    components = find_components(text)
    if not components:
        return Conversion(text, front_matter or "")
    unreadable = [component for component in components if component.error]
    if unreadable:
        raise ConversionRefused("Nothing was converted. These cannot be read, so fix their data (a plain object literal) first: "
                                + "; ".join(f"{component.label()}: {component.error}" for component in unreadable))
    existing = front_matter_citations(front_matter)
    entries = dict(existing)
    key_by_identity = {_identity(entry): key for key, entry in existing.items() if _address(entry)}
    new_keys: list[str] = []
    reused: list[str] = []
    replaced: list[dict[str, Any]] = []
    pieces: list[str] = []
    cursor, pending, lists = 0, [], 0

    def flush_marker() -> str:
        marker = "[" + "; ".join(f"@{key}" for key in pending) + "]"
        pending.clear()
        return marker

    for component in components:
        gap = text[cursor:component.start]
        if component.kind == KIND_CITATION:
            data = dict(component.data or {})
            identity = _identity(data)
            key = key_by_identity.get(identity)
            if key is None:
                key = _unused(_base_key(data), set(entries))
                entries[key] = data
                key_by_identity[identity] = key
                new_keys.append(key)
            elif key in existing and key not in reused:
                reused.append(key)
            replaced.append({"line": component.line, "key": key, "title": str(data.get("title") or "")})
            if pending and gap:   # something stands between this citation and the one before: that marker ends there
                pieces.append(flush_marker())
            pieces.append(gap)
            if key not in pending:
                pending.append(key)
        else:
            name = str(component.attributes.get("citationFormat") or "apa")
            if name not in FORMATTERS:
                raise ConversionRefused(f"{component.label()} asks for the format {name!r}; the known formats are {', '.join(sorted(FORMATTERS))}. Nothing was converted.")
            if pending:
                pieces.append(flush_marker())
            pieces.append(gap)
            before = "".join(pieces)
            if before and not before.endswith("\n\n"):
                pieces.append("\n" if before.endswith("\n") else "\n\n")
            pieces.append(f'::citations{{format="{name}"}}')
            after = text[component.end:component.end + 2]
            if after and not after.startswith("\n"):
                pieces.append("\n\n")
            lists += 1
        cursor = component.end
    if pending:
        pieces.append(flush_marker())
    pieces.append(text[cursor:])
    new_body = re.sub(r"(::citations\{[^}]*\}\n\n)[ \t]+", r"\1", re.sub(r"[ \t]+(\n\n::citations\{)", r"\1", "".join(pieces)))
    new_front = front_matter_with_citations(front_matter, entries) if new_keys else (front_matter or "")
    return Conversion(new_body, new_front, tuple(replaced), tuple(new_keys), tuple(reused), lists)


def unified_diff(before: str, after: str, name: str) -> str:
    return "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), f"{name} (now)", f"{name} (converted)", n=1))
