"""The core concepts of a section: what an editor lists so every agent working in that section knows them (docs/newsroom-context-packs.md).

A section's ``coreConcepts`` is a list of ``{conceptLineageId, note, addedBy, addedAt}``. This module reads and writes it, finds the concept a name,
alias, ``#hashtag`` or node key means, and makes the concept an editor invents by typing a name. ``build_editor_concept_node`` writes the same node
``ensureEditorConcept`` writes in ``amplify/functions/category-action/reference-links.ts``; ``scripts/fixtures/editor-concept-vectors.json`` is read by
both, so the two cannot drift.

``papyrus knowledge sections list-concepts --section S`` lists; ``papyrus knowledge sections link-concept --section S --concept NAME [--note TEXT] [--create [--display-name TEXT]]`` and
``papyrus knowledge sections unlink-concept --section S --concept NAME`` write unless ``--dry-run``. A concept made by ``--create`` is made by the site's ``createEditorConcept`` mutation
(``signed_in_concepts.py``), so it works on a signed-in session with no AWS login, and it keeps the capitals the person typed.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .tenant_knowledge_keys import SEMANTIC_NODE_FEED_KEY, global_key, tenant_unique_id
from .editorial_context import find_section
from .graphql_authoring import create_authoring_client
from .options import normalize_string, parse_options, resolve_mutation_apply
from .publishing import utc_now_iso
from .tenancy import tenant_id_from_options

CORE_CONCEPTS_FIELD = "coreConcepts"
EDITOR_CONCEPT_KIND = "editor_concept"
CONCEPT_KEY_SEPARATOR = "--"
EDITOR_CONCEPT_CHANGE_REASON = "Invented by an editor with a hashtag"
COMMAND_ACTOR = "papyrus-cli"
REJECTED = "rejected"


def concept_slug(text: str) -> str:
    """``#Fake Website  Networks`` is ``fake-website-networks``: lower case, each run of other characters one hyphen, at most 80 characters."""
    stripped = re.sub(r"^#+", "", text.strip()).lower()
    return re.sub(r"[^a-z0-9]+", "-", stripped).strip("-")[:80]


BARE_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def display_name_for(typed: str, given: str | None = None) -> str:
    """The name a new concept shows. ``--display-name`` wins. Else the words as typed, capitals kept (``Information flow control``, ``Non-interference``),
    except that a ``#hashtag`` or a bare lower-case slug (``fake-website-networks``) reads with spaces, as a hashtag always has."""
    stripped = typed.strip()
    name = " ".join(stripped.lstrip("#").split())
    if given:
        name = " ".join(given.split())
    elif stripped.startswith("#") or BARE_SLUG.match(name):
        name = name.replace("-", " ")
    if not name:
        raise ValueError("A concept needs a name.")
    if concept_slug(name) != concept_slug(typed):
        raise ValueError(f"The name {name!r} is not the same words as {typed!r}, which makes the concept's key; give --display-name with the same words.")
    return name


def editor_concept_key(slug: str) -> str:
    return f"{EDITOR_CONCEPT_KIND}{CONCEPT_KEY_SEPARATOR}{slug}"


def editor_concept_lineage_id(slug: str) -> str:
    return tenant_unique_id(f"semantic-node-{editor_concept_key(slug)}")


def build_editor_concept_node(name: str, actor: str, now: str, display_name: str | None = None) -> dict[str, Any]:
    slug = concept_slug(name)
    if not slug:
        raise ValueError("A concept needs a name.")
    lineage_id = editor_concept_lineage_id(slug)
    return {
        "id": f"{lineage_id}-v1", "lineageId": lineage_id, "versionNumber": 1, "versionState": "current", "versionCreatedAt": now,
        "versionCreatedBy": actor, "changeReason": EDITOR_CONCEPT_CHANGE_REASON, "nodeKey": editor_concept_key(slug),
        "nodeKind": EDITOR_CONCEPT_KIND, "displayName": display_name or slug.replace("-", " "), "status": "accepted", "aliases": [], "createdAt": now,
        "updatedAt": now, "newsroomFeedKey": global_key(SEMANTIC_NODE_FEED_KEY),
    }


def core_concepts(section: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The section's core concepts in the order the editor added them. A site whose schema has no such field, or a row with nothing in it, gives none."""
    raw = (section or {}).get(CORE_CONCEPTS_FIELD)
    try:
        value = json.loads(raw) if isinstance(raw, str) and raw.strip() else raw
    except ValueError:
        return []
    if not isinstance(value, list):
        return []
    found: dict[str, dict[str, Any]] = {}
    for entry in value:
        if isinstance(entry, dict) and str(entry.get("conceptLineageId") or "").strip():
            found.setdefault(str(entry["conceptLineageId"]), {
                "conceptLineageId": str(entry["conceptLineageId"]), "note": entry.get("note") or None,
                "addedBy": entry.get("addedBy") or None, "addedAt": entry.get("addedAt") or None,
            })
    return list(found.values())


def current_concept_nodes(store: Any) -> list[dict[str, Any]]:
    """The current version of every concept, rejected ones included (a caller decides what a rejected concept means)."""
    return [row for row in store.safe_list_records("SemanticNode") if row and row.get("versionState", "current") == "current"]


def current_concepts_by_index(client: Any) -> list[dict[str, Any]]:
    """The current version of every concept with one key-condition query on the ``versionState`` index (``current`` partition), paged: never a table list.
    A name search has to look at every name, and this is the cheapest honest read of them until a word index exists (docs/knowledge-base.md)."""
    return [row for row in client.list_by_index("semanticNodesByVersionState", "current") if row]


def nodes_by_lineage(nodes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(node.get("lineageId") or node["id"]): node for node in nodes}


def name_part(node_key: str) -> str:
    separator_at = node_key.find(CONCEPT_KEY_SEPARATOR)
    return node_key[separator_at + len(CONCEPT_KEY_SEPARATOR):] if separator_at > 0 else ""


def concept_label(node: dict[str, Any]) -> str:
    return str(node.get("displayName") or node.get("nodeKey") or node.get("lineageId") or node["id"])


def resolve_concept(client: Any, text: str, *, allow_rejected: bool = False) -> dict[str, Any] | None:
    """The one current concept ``text`` means; None when none does. More than one is an error that lists their node keys. Found with index queries
    (``entity_labels.lookup``), never by reading the concept table."""
    from .entity_labels.lookup import find_concepts

    found = [node for node in find_concepts(client, text) if allow_rejected or node.get("status") != REJECTED]
    if len(found) > 1:
        raise ValueError(f"{text!r} means more than one concept; use a node key: " + ", ".join(str(node.get("nodeKey")) for node in found))
    return found[0] if found else None


def _section_for(client: Any, value: str) -> dict[str, Any]:
    section = find_section(client, value)
    if section is None:
        raise ValueError(f"No newsroom section matches {value!r}.")
    return section


def _save(client: Any, section: dict[str, Any], entries: list[dict[str, Any]], now: str) -> None:
    client.update_record("NewsroomSection", {"id": section["id"], CORE_CONCEPTS_FIELD: json.dumps(entries, separators=(",", ":")), "updatedAt": now})


def _list(client: Any, section: dict[str, Any]) -> None:
    entries = core_concepts(section)
    if not entries:
        print(f"sections\tconcepts\t{section['id']}\tnone")
        return
    from .entity_labels.lookup import current_nodes

    nodes = current_nodes(client, [entry["conceptLineageId"] for entry in entries])
    for entry in entries:
        node = nodes.get(entry["conceptLineageId"])
        state = "no longer found" if node is None else ("rejected" if node.get("status") == REJECTED else "core")
        print("\t".join(["sections", "concepts", str(section["id"]), concept_label(node) if node else entry["conceptLineageId"], entry["conceptLineageId"], state, entry["note"] or ""]))


def _add(client: Any, section: dict[str, Any], options: dict[str, Any], apply: bool) -> None:
    text = normalize_string(options.get("concept"))
    if not text or text is True:
        raise ValueError("--concept is required.")
    note = normalize_string(options.get("note")) if options.get("note") is not True else None
    create = options.get("create") is True or str(options.get("create")).lower() in ("true", "yes", "1")
    now = utc_now_iso()
    from .entity_labels.lookup import current_node

    node = resolve_concept(client, text)
    made = False
    if node is None:
        invented = build_editor_concept_node(text, COMMAND_ACTOR, now, display_name_for(text, normalize_string(options.get("display-name")))) if concept_slug(text) else None
        existing = resolve_concept(client, text, allow_rejected=True) or (current_node(client, invented["lineageId"]) if invented else None)
        if existing is not None:
            raise ValueError(f"The concept {concept_label(existing)!r} was rejected, so a section cannot have it as a core concept.")
        if not create or invented is None:
            raise ValueError(f"No concept is named {text!r}. Name an existing concept, or add --create to make it.")
        node, made = invented, True
    lineage = str(node.get("lineageId") or node["id"])
    entries = core_concepts(section)
    held = next((entry for entry in entries if entry["conceptLineageId"] == lineage), None)
    mode = "write" if apply else "dry run"
    if held is not None and (note is None or note == held["note"]):
        print(f"sections\tconcepts\tunchanged\t{section['id']}\t{concept_label(node)}\t{lineage}")
        return
    action = "update note" if held is not None else ("create and add" if made else "add")
    print(f"sections\tconcepts\t{action}\t{section['id']}\t{concept_label(node)}\t{lineage}\t{mode}")
    if not apply:
        return
    if made:
        # An editor's token cannot write the graph directly; the site's own mutation makes the concept (and records that it was made from the CLI).
        from .signed_in_concepts import create_editor_concept

        create_editor_concept(client, text, normalize_string(options.get("display-name")))
    if held is not None:
        held["note"] = note
    else:
        entries.append({"conceptLineageId": lineage, "note": note, "addedBy": COMMAND_ACTOR, "addedAt": now})
    _save(client, section, entries, now)
    print(f"sections\tconcepts\tsaved\t{section['id']}\t{lineage}")


def _remove(client: Any, section: dict[str, Any], options: dict[str, Any], apply: bool) -> None:
    text = normalize_string(options.get("concept"))
    if not text or text is True:
        raise ValueError("--concept is required.")
    entries = core_concepts(section)
    core_ids = {entry["conceptLineageId"] for entry in entries}
    node = resolve_concept(client, text, allow_rejected=True)
    lineage = str(node.get("lineageId") or node["id"]) if node else (text if text in core_ids else None)
    if lineage is None or lineage not in core_ids:
        raise ValueError(f"Section {section['id']} does not have the core concept {text!r}.")
    print(f"sections\tconcepts\tremove\t{section['id']}\t{concept_label(node) if node else lineage}\t{lineage}\t{'write' if apply else 'dry run'}")
    if not apply:
        return
    _save(client, section, [entry for entry in entries if entry["conceptLineageId"] != lineage], utc_now_iso())
    print(f"sections\tconcepts\tsaved\t{section['id']}\t{lineage}")


def sections_concepts(flags: list[str]) -> None:
    """papyrus knowledge sections list-concepts --section S | link-concept --section S --concept NAME [--note TEXT] [--create] [--display-name TEXT] [--dry-run] | unlink-concept --section S --concept NAME [--dry-run]

    ``NAME`` is a name, an alias, a ``#hashtag`` or a node key. An unknown name fails unless ``--create``, which makes an ``editor_concept``
    concept as typing its hashtag in the console does, except that the name keeps the capitals typed (``--display-name`` gives other words with the same
    letters, for a lower-case slug such as ``non-interference``)."""
    if any(flag in ("--help", "-h") for flag in flags):
        print((sections_concepts.__doc__ or "").strip())
        return
    verb = flags[0] if flags and not flags[0].startswith("--") else "list"
    options = parse_options(flags[1:] if verb != "list" or (flags and not flags[0].startswith("--")) else flags)
    if verb not in ("list", "add", "remove"):
        raise ValueError("Usage: papyrus knowledge sections list-concepts | link-concept | unlink-concept --section S [--concept NAME] [--note TEXT] [--create] [--display-name TEXT] [--dry-run]")
    apply = resolve_mutation_apply(options, f"sections concepts {verb}") if verb != "list" else False
    value = normalize_string(options.get("section"))
    if not value or value is True:
        raise ValueError("--section is required.")
    client, _ = create_authoring_client(tenant_id_from_options(options))
    section = _section_for(client, value)
    {"list": lambda: _list(client, section), "add": lambda: _add(client, section, options, apply), "remove": lambda: _remove(client, section, options, apply)}[verb]()


# --- the papyrus knowledge sections commands (PPY-e509d3): one function for each of the three words ---
def sections_list_concepts(argv: list[str]) -> None:
    sections_concepts(["list", *argv])


def sections_link_concept(argv: list[str]) -> None:
    sections_concepts(["add", *argv])


def sections_unlink_concept(argv: list[str]) -> None:
    sections_concepts(["remove", *argv])
# --- end the papyrus knowledge sections commands ---
