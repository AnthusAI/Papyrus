"""What the Markus directive reference must cover, read from the code (PPY-ca18fb).

``docs/markus-content-markup.md`` has one ``###`` heading for each directive Papyrus accepts, and ``papyrus guide markus-directives`` names every one.
This module lists the directives the code accepts and compares them with those two texts, so a directive added to the renderer without a section
fails a test. Three layers are read:

* Markus's registry as Papyrus registers it (``papyrus_registry()``): containers (``:::name``) and leaves (``::name``);
* Papyrus content markup, lowered before Markus runs (``markus_renderer/content_markup.py``): ``::image``, ``::video``, ``::citations``;
* page blocks of authored pages (``projection/standard/blocks.py``): ``::band``, ``::column``, ``::button``, ``::island``, ``::include``, ``::raw``, ``::endraw``.
"""

from __future__ import annotations

import re
import typing
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
REFERENCE_FILE = REPOSITORY / "docs" / "markus-content-markup.md"
REFERENCE_HEADING = "## Directive reference"
_HEADING_NAME = re.compile(r"`(:{2,3})([a-z][a-z-]*)(?:\{[^`]*)?`")
_FENCED_MARKDOWN = re.compile(r"```markdown\n(.*?)```", re.S)


def registered_directives() -> set[tuple[str, str]]:
    """``(marker, name)`` of every directive the code accepts: ``:::`` for a container, ``::`` for a leaf or a line directive."""
    from .markus_renderer import content_markup
    from .markus_renderer.wiki_directives import papyrus_registry
    from .projection.standard import blocks

    registry = papyrus_registry()
    found = {(("::" if spec.leaf else ":::"), name) for name, spec in registry._specs.items()}
    patterns = (content_markup._IMAGE_DIRECTIVE_RE, content_markup._VIDEO_DIRECTIVE_RE, content_markup._CITATIONS_DIRECTIVE_RE, blocks.RAW_OPEN, blocks.RAW_CLOSE)
    found |= {("::", name) for pattern in patterns for name in re.findall(r"::([a-z]+)", pattern.pattern)}
    found |= {("::", name) for name in re.search(r"::\(([a-z|]+)\)", blocks.DIRECTIVE.pattern).group(1).split("|")}
    return found


def _literal_values(annotation: object) -> set[str]:
    if typing.get_origin(annotation) is typing.Literal:
        return {str(value) for value in typing.get_args(annotation)}
    return set().union(*(_literal_values(argument) for argument in typing.get_args(annotation)), set())


def expected_words() -> dict[str, set[str]]:
    """For each directive (``marker + name``), the attributes and enumerated values its section must name in code spans."""
    from .markus_renderer import content_markup, images, video
    from .markus_renderer.wiki_directives import papyrus_registry
    from .projection.standard import blocks, front_layout, home_page_blocks, includes, knowledge_blocks

    words: dict[str, set[str]] = {}
    for name, spec in papyrus_registry()._specs.items():
        if spec.canonical is not None:   # note, warning, tip, caution, feature-card, feature-grid are the same block under another name
            continue
        fields = set(spec.schema.model_fields) - {"id"}
        values = set().union(*(_literal_values(field.annotation) for field in spec.schema.model_fields.values()), set())
        words[(("::" if spec.leaf else ":::") + name)] = fields | values
    words["::image"] = set(content_markup.IMAGE_ATTRIBUTES) | set(images.DEFAULT_LAYOUT_SIZES)
    words["::video"] = set(video.ALLOWED_ATTRIBUTES) | set(video.LAYOUTS) | {"~" + spec.label for spec in video.REGISTRY.values()}
    words["::citations"] = {"format"}
    words["::band"] = set(blocks.ATTRIBUTES["band"]) | set(blocks.TONES) | set(blocks.SIZES)
    words["::column"] = set(blocks.ATTRIBUTES["column"]) | set(blocks.PANELS)
    words["::button"] = set(blocks.ATTRIBUTES["button"]) | set(blocks.BUTTON_SIZES) | set(blocks.BUTTON_VARIANTS)
    words["::island"] = {"name", "height", "summary"}
    knowledge = set(knowledge_blocks.BLOCKS) | {attribute for attributes in knowledge_blocks.BLOCKS.values() for attribute in attributes}
    words["::include"] = (set(includes.KINDS) | {"spime", "story-updated"} | set(includes.LISTING_ATTRIBUTES) | front_layout.TOP_ATTRIBUTES | home_page_blocks.ATTRIBUTES
                        | home_page_blocks.THREADS_ATTRIBUTES | {"mode", "expanded"} | knowledge | {"name", "depends"})
    return words


def reference_sections(text: str | None = None) -> dict[str, str]:
    """The ``###`` sections of the Directive reference that are headed by a directive, keyed by ``marker + name``; a heading that names two (``::raw`` and ``::endraw``) gives both the section."""
    text = REFERENCE_FILE.read_text() if text is None else text
    start = text.find(REFERENCE_HEADING)
    if start < 0:
        return {}
    end = text.find("\n## ", start + len(REFERENCE_HEADING))
    body = text[start:end if end >= 0 else len(text)]
    sections: dict[str, str] = {}
    for chunk in re.split(r"\n(?=### )", body)[1:]:
        heading = chunk.splitlines()[0]
        for marker, name in _HEADING_NAME.findall(heading):
            sections[marker + name] = chunk
    return sections


def reference_problems(text: str | None = None) -> list[str]:
    """Every way the reference falls short of the code: a directive without a section, a section for no directive, an attribute or value a section leaves out, an example that does not parse."""
    sections = reference_sections(text)
    registered = {marker + name for marker, name in registered_directives()}
    problems = [f"{key} is accepted by the renderer and has no `###` section in the Directive reference" for key in sorted(registered - set(sections))]
    problems += [f"the Directive reference has a section for {key}, which the renderer does not accept" for key in sorted(set(sections) - registered)]
    wanted = expected_words()
    for key, chunk in sections.items():
        for word in sorted(wanted.get(key, ())):
            if (word[1:] not in chunk) if word.startswith("~") else (f"`{word}`" not in chunk):   # "~Name" is a plain word (a provider's name), anything else a code span
                problems.append(f"the section for {key} does not name `{word}`")
    return problems


def example_problems(text: str | None = None) -> list[str]:
    """The first Markdown example of each Markus directive's section must be accepted by Papyrus's registry."""
    import markusmd
    from markusmd.render import make_markdown

    from .markus_renderer.wiki_directives import papyrus_registry

    registry = papyrus_registry()
    problems = []
    for key, chunk in reference_sections(text).items():
        name = key.lstrip(":")
        found = _FENCED_MARKDOWN.search(chunk)
        spec = registry.resolve(name)
        if found is None or spec is None or spec.leaf == key.startswith(":::"):
            continue   # not a Markus directive, or the page block of the same name (``::column``)
        try:
            markusmd.parse(found.group(1), registry=registry).to_dict(markdown=make_markdown(allow_html=False))
        except Exception as error:   # the message is the registry's own
            problems.append(f"the example under {key} is refused: {error}")
    return problems


def guide_problems(guide_text: str) -> list[str]:
    """The agent guide names every directive (as ``::name`` or ``:::name`` in a code span)."""
    named = {marker + name for marker, name in _HEADING_NAME.findall(guide_text)}
    return [f"the markus-directives guide does not name {key}" for key in sorted({marker + name for marker, name in registered_directives()} - named)]
