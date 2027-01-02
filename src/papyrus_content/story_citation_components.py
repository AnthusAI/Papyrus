"""The ``<Citation data={{...}}/>`` and ``<CitationsList/>`` components of a Story body, read the way the MDX compiler of the earlier Gatsby site read them.

They are not a Papyrus body syntax. A body cites with a ``[@key]`` marker, a front matter ``citations:`` entry and ``::citations{format="apa"}``; a component prints as
plain text, so a save or a publish refuses it (``component_problems``) and ``story_citation_convert`` turns it into the marker. This module reads the components for that
refusal, for the converter, and for the citation check of a version saved before the refusal. A component is a JSX element whose ``data`` attribute is a JavaScript
object literal::

    Native hooks "can be bypassed with the `--no-verify` option."<Citation
      data={{ type: "webpage", title: "githooks", URL: "https://git-scm.com/docs/githooks" }}
    />

It reads the two grammars with small scanners (a JSX tag scanner that respects strings, comments and nested braces, and a
JavaScript object-literal parser), never with a pattern over the whole tag and never by running the text, so a ``>`` or ``}}`` inside a title cannot end a component early.

``scan_body`` returns the body with each readable component replaced by the ``[@key]`` marker the citation check already understands (a component's passage
is the text before it, the same as for a marker), the CSL-JSON entry of each component, and ``uncovered``: citation-like markup the check cannot read
(a ``<Citation`` that does not parse, footnotes, reference-style links), which the check refuses to pass over silently."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

COMPONENT_KEY_PREFIX = "component-"
COMPONENT_POSITION_KEY_PREFIX = "component-position-"

UNCOVERED_COMPONENT = "citation-component"
UNCOVERED_FOOTNOTE = "footnote"
UNCOVERED_REFERENCE_LINK = "reference-link"


class ComponentSyntaxError(ValueError):
    """The text is not what the MDX compiler would accept here (the message says what was found and where)."""


# --- the JavaScript object literal ------------------------------------------------------------------------------------------------

_IDENTIFIER = re.compile(r"[A-Za-z_$][\w$]*")
_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}
_WORDS = {"true": True, "false": False, "null": None, "undefined": None}


class _ObjectLiteral:
    def __init__(self, text: str):
        self.text, self.index = text, 0

    def fail(self, message: str) -> ComponentSyntaxError:
        return ComponentSyntaxError(f"{message} at character {self.index} of the data")

    def skip(self) -> None:
        text = self.text
        while self.index < len(text):
            if text[self.index].isspace():
                self.index += 1
            elif text.startswith("//", self.index):
                end = text.find("\n", self.index)
                self.index = len(text) if end < 0 else end + 1
            elif text.startswith("/*", self.index):
                end = text.find("*/", self.index + 2)
                if end < 0:
                    raise self.fail("an unclosed comment")
                self.index = end + 2
            else:
                return

    def parse(self) -> Any:
        value = self.value()
        self.skip()
        if self.index != len(self.text):
            raise self.fail("unexpected text after the object")
        return value

    def value(self) -> Any:
        self.skip()
        if self.index >= len(self.text):
            raise self.fail("the data ends where a value was expected")
        character = self.text[self.index]
        if character == "{":
            return self.object()
        if character == "[":
            return self.array()
        if character in "\"'`":
            return self.string()
        number = _NUMBER.match(self.text, self.index)
        if number:
            self.index = number.end()
            return float(number.group()) if re.search(r"[.eE]", number.group()) else int(number.group())
        word = _IDENTIFIER.match(self.text, self.index)
        if word and word.group() in _WORDS:
            self.index = word.end()
            return _WORDS[word.group()]
        raise self.fail("a value that is not a literal (a variable, a call or an expression)")

    def string(self) -> str:
        text, quote = self.text, self.text[self.index]
        self.index += 1
        pieces: list[str] = []
        while self.index < len(text):
            character = text[self.index]
            if character == quote:
                self.index += 1
                return "".join(pieces)
            if quote == "`" and text.startswith("${", self.index):
                raise self.fail("a template string with an interpolation")
            if character == "\n" and quote != "`":
                raise self.fail("a string that runs past the end of its line")
            if character == "\\":
                self.index += 1
                if self.index >= len(text):
                    break
                escaped = text[self.index]
                if escaped == "u" and re.match(r"[0-9a-fA-F]{4}", text[self.index + 1:self.index + 5]):
                    pieces.append(chr(int(text[self.index + 1:self.index + 5], 16)))
                    self.index += 5
                    continue
                if escaped == "x" and re.match(r"[0-9a-fA-F]{2}", text[self.index + 1:self.index + 3]):
                    pieces.append(chr(int(text[self.index + 1:self.index + 3], 16)))
                    self.index += 3
                    continue
                if escaped == "\n":
                    self.index += 1
                    continue
                pieces.append(_SIMPLE_ESCAPES.get(escaped, escaped))
                self.index += 1
                continue
            pieces.append(character)
            self.index += 1
        raise self.fail("a string that is never closed")

    def array(self) -> list[Any]:
        self.index += 1
        items: list[Any] = []
        while True:
            self.skip()
            if self.index >= len(self.text):
                raise self.fail("an array that is never closed")
            if self.text[self.index] == "]":
                self.index += 1
                return items
            if self.text.startswith("...", self.index):
                raise self.fail("a spread inside an array")
            items.append(self.value())
            self.skip()
            if self.text[self.index:self.index + 1] == ",":
                self.index += 1
            elif self.text[self.index:self.index + 1] != "]":
                raise self.fail("an array item not followed by a comma")

    def key(self) -> str:
        character = self.text[self.index:self.index + 1]
        if character in ("\"", "'"):
            return self.string()
        word = _IDENTIFIER.match(self.text, self.index) or _NUMBER.match(self.text, self.index)
        if not word:
            raise self.fail("a key that is not a name, a string or a number")
        self.index = word.end()
        return word.group()

    def object(self) -> dict[str, Any]:
        self.index += 1
        found: dict[str, Any] = {}
        while True:
            self.skip()
            if self.index >= len(self.text):
                raise self.fail("an object that is never closed")
            if self.text[self.index] == "}":
                self.index += 1
                return found
            if self.text.startswith("...", self.index) or self.text[self.index] == "[":
                raise self.fail("a spread or computed key")
            key = self.key()
            self.skip()
            if self.text[self.index:self.index + 1] != ":":
                raise self.fail(f"the key {key!r} without a value (shorthand properties are variables)")
            self.index += 1
            found[key] = self.value()
            self.skip()
            if self.text[self.index:self.index + 1] == ",":
                self.index += 1
            elif self.text[self.index:self.index + 1] != "}":
                raise self.fail("a property not followed by a comma")


def parse_object_literal(text: str) -> Any:
    """A JavaScript object (or array, string, number) literal as Python data. Raises ``ComponentSyntaxError`` for anything not a plain literal."""
    return _ObjectLiteral(text).parse()


# --- the JSX element --------------------------------------------------------------------------------------------------------------

def _skip_braced_expression(text: str, start: int) -> int:
    """The index just past the ``}`` that closes the ``{`` at ``start``, skipping strings, template literals and comments."""
    depth, index = 0, start
    while index < len(text):
        character = text[index]
        if character in "\"'`":
            index += 1
            while index < len(text) and text[index] != character:
                index += 2 if text[index] == "\\" else 1
        elif text.startswith("//", index):
            end = text.find("\n", index)
            index = len(text) if end < 0 else end
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            index = len(text) if end < 0 else end + 1
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    raise ComponentSyntaxError("an expression in braces is never closed")


_ATTRIBUTE_NAME = re.compile(r"[A-Za-z_][\w:.-]*")


def _read_element(text: str, start: int, name: str = "Citation", *, needs_data: bool = True) -> tuple[int, Any]:
    """Reads the ``<Citation ... />`` that begins at ``start`` (or another component, by ``name``): (the index after it, its ``data`` object, or for a component
    that needs none a dict of its string attributes). Raises ``ComponentSyntaxError``."""
    index = start + len(f"<{name}")
    data: Any = None
    has_data = False
    attributes: dict[str, Any] = {}
    while True:
        while index < len(text) and text[index].isspace():
            index += 1
        if index >= len(text):
            raise ComponentSyntaxError("the tag is never closed")
        if text.startswith("/>", index):
            index += 2
            break
        if text[index] == ">":
            closing = text.find(f"</{name}>", index)
            if closing < 0:
                raise ComponentSyntaxError("the tag is opened but never closed")
            index = closing + len(f"</{name}>")
            break
        if text[index] == "{":
            raise ComponentSyntaxError("the tag spreads props ({...}); the check cannot read them")
        attribute = _ATTRIBUTE_NAME.match(text, index)
        if not attribute:
            raise ComponentSyntaxError(f"unexpected {text[index]!r} in the tag")
        index = attribute.end()
        value: Any = True
        if text[index:index + 1] == "=":
            index += 1
            if index >= len(text):
                raise ComponentSyntaxError("the tag is never closed")
            if text[index] == "{":
                end = _skip_braced_expression(text, index)
                if attribute.group() == "data":
                    value = parse_object_literal(text[index + 1:end - 1])
                else:
                    value = text[index + 1:end - 1].strip().strip("\"'")
                index = end
            elif text[index] in "\"'":
                close = text.find(text[index], index + 1)
                if close < 0:
                    raise ComponentSyntaxError("an attribute string is never closed")
                value, index = text[index + 1:close], close + 1
            else:
                raise ComponentSyntaxError(f"the value of {attribute.group()} is not a string or an expression")
        attributes[attribute.group()] = value
        if attribute.group() == "data":
            data, has_data = value, True
    if not needs_data:
        return index, attributes
    if not has_data:
        raise ComponentSyntaxError("the component has no data attribute")
    if not isinstance(data, dict):
        raise ComponentSyntaxError("data is not an object literal")
    return index, data


# --- the body ---------------------------------------------------------------------------------------------------------------------

_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_INLINE_CODE = re.compile(r"(`+)(?!`)[^\n]+?(?<!`)\1(?!`)")
_COMPONENT_START = re.compile(r"<Citation(?=[\s/>])")
_FOOTNOTE = re.compile(r"\[\^[^\]\s]+\]")
_REFERENCE_LINK = re.compile(r"(?<!\])\[[^\[\]\n]+\]\[[^\[\]\n]*\]")
_REFERENCE_DEFINITION = re.compile(r"^ {0,3}\[(?!\^)(?!@)[^\]\n]+\]:[ \t]*\S+", re.MULTILINE)


def _code_masked(body: str) -> str:
    """The body with fenced code and inline code blanked out (same length, newlines kept), so markup shown as an example is not read as markup."""
    lines, in_fence, fence_character = body.split("\n"), False, ""
    for number, line in enumerate(lines):
        fence = _FENCE.match(line)
        if fence and (not in_fence or fence.group(1)[0] == fence_character):
            in_fence, fence_character = not in_fence, fence.group(1)[0]
            lines[number] = " " * len(line)
        elif in_fence:
            lines[number] = " " * len(line)
        else:
            lines[number] = _INLINE_CODE.sub(lambda found: " " * len(found.group()), line)
    return "\n".join(lines)


@dataclass(frozen=True)
class Uncovered:
    kind: str
    line: int
    text: str
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "line": self.line, "text": self.text, "reason": self.reason}


@dataclass(frozen=True)
class BodyScan:
    marked_body: str
    entries: tuple[tuple[str, dict[str, Any]], ...] = ()
    uncovered: tuple[Uncovered, ...] = field(default_factory=tuple)


def component_key(data: dict[str, Any], position: int) -> str:
    """A component's key: a hash of its URL (or DOI address), so the same source cited twice is one source; its position among the components when it has no address."""
    address = _address_of(data)
    return f"{COMPONENT_KEY_PREFIX}{hashlib.sha1(address.encode('utf-8')).hexdigest()[:8]}" if address else f"{COMPONENT_POSITION_KEY_PREFIX}{position}"


def _address_of(data: dict[str, Any]) -> str:
    url = str(data.get("URL") or data.get("url") or "").strip()
    if url:
        return url
    doi = str(data.get("DOI") or data.get("doi") or "").strip()
    return (doi if doi.lower().startswith("http") else f"https://doi.org/{doi.removeprefix('doi:').strip()}") if doi else ""


def is_component_key(key: str) -> bool:
    return str(key).startswith(COMPONENT_KEY_PREFIX)


def _line_of(body: str, index: int) -> int:
    return body.count("\n", 0, index) + 1


def _snippet(text: str) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    return flat if len(flat) <= 120 else flat[:117] + "..."


@lru_cache(maxsize=32)
def scan_body(body: str) -> BodyScan:
    body = str(body or "").replace("\r\n", "\n")
    masked = _code_masked(body)
    pieces: list[str] = []
    entries: dict[str, dict[str, Any]] = {}
    uncovered: list[Uncovered] = []
    cursor, position = 0, 0
    for start in _COMPONENT_START.finditer(masked):
        if start.start() < cursor:
            continue
        position += 1
        try:
            end, data = _read_element(body, start.start())
        except ComponentSyntaxError as error:
            uncovered.append(Uncovered(UNCOVERED_COMPONENT, _line_of(body, start.start()), _snippet(body[start.start():start.start() + 160]),
                                       f"a <Citation> component the check cannot read ({error}). Fix its data so it is a plain object literal."))
            continue
        key = component_key(data, position)
        entries.setdefault(key, dict(data))
        pieces.append(body[cursor:start.start()] + f"[@{key}]")
        cursor = end
    pieces.append(body[cursor:])
    for found in _FOOTNOTE.finditer(masked):
        uncovered.append(Uncovered(UNCOVERED_FOOTNOTE, _line_of(body, found.start()), found.group(),
                                   "a footnote: the check reads [@key] markers and inline links to an address. Cite the source one of those ways."))
    for found in list(_REFERENCE_LINK.finditer(masked)) + list(_REFERENCE_DEFINITION.finditer(masked)):
        uncovered.append(Uncovered(UNCOVERED_REFERENCE_LINK, _line_of(body, found.start()), _snippet(found.group()),
                                   "a reference-style link: the check reads inline links ([words](https://...)). Write it as an inline link or a [@key] marker."))
    uncovered.sort(key=lambda row: (row.line, row.kind))
    return BodyScan("".join(pieces), tuple(entries.items()), tuple(uncovered))


# --- the components as the body holds them (for the save/publish refusal and the converter) ----------------------------------------

_LIST_START = re.compile(r"<CitationsList(?=[\s/>])")
KIND_CITATION = "citation"
KIND_LIST = "list"


@dataclass(frozen=True)
class Component:
    """One ``<Citation .../>`` or ``<CitationsList .../>`` in a body: where it is, what it holds, or why it cannot be read."""
    kind: str
    start: int
    end: int
    line: int
    data: dict[str, Any] | None = None     # a citation's CSL-JSON
    attributes: dict[str, Any] = field(default_factory=dict)   # a list's attributes (``citationFormat``)
    error: str = ""
    text: str = ""

    def label(self) -> str:
        """How a message names it: its kind and line, and its title when it has one."""
        title = str((self.data or {}).get("title") or "").strip()
        return f"{'<CitationsList>' if self.kind == KIND_LIST else '<Citation>'} on line {self.line}" + (f" ({title})" if title else "")


def find_components(body: str) -> list[Component]:
    """Every ``<Citation>`` and ``<CitationsList>`` in the body outside code, in reading order. One that cannot be read is returned with its ``error``."""
    text = str(body or "").replace("\r\n", "\n")
    masked = _code_masked(text)
    starts = sorted([(found.start(), KIND_CITATION) for found in _COMPONENT_START.finditer(masked)] + [(found.start(), KIND_LIST) for found in _LIST_START.finditer(masked)])
    components: list[Component] = []
    cursor = 0
    for start, kind in starts:
        if start < cursor:
            continue
        line = _line_of(text, start)
        try:
            if kind == KIND_CITATION:
                end, data = _read_element(text, start)
                components.append(Component(kind, start, end, line, data=dict(data), text=text[start:end]))
            else:
                end, attributes = _read_element(text, start, "CitationsList", needs_data=False)
                components.append(Component(kind, start, end, line, attributes=attributes, text=text[start:end]))
            cursor = end
        except ComponentSyntaxError as error:
            components.append(Component(kind, start, start, line, error=str(error), text=_snippet(text[start:start + 160])))
    return components


def component_problems(body: str) -> list[tuple[int, str]]:
    """The plain refusal of a body that holds ``<Citation>`` or ``<CitationsList>``: one (line, message) per component, each naming it and what to write instead."""
    problems = []
    for component in find_components(body):
        instead = ("a front matter `citations:` entry and a `[@key]` marker where it stands" if component.kind == KIND_CITATION
                   else "the line `::citations{format=\"apa\"}`")
        reason = f" It also cannot be read ({component.error})." if component.error else ""
        problems.append((component.line, f"{component.label()} is not a Papyrus body syntax and would print as plain text. Write {instead} instead; "
                                         f"`papyrus stories citations convert LINEAGE` does it for a saved Story.{reason}"))
    return problems
