"""The fuzzy duplicate rules of a Concept, answered from an index (never a table scan).

``knowledge_snapshot/entity_duplicates.py`` decides when two names are one thing. Three of its rules compare a name with other names of the kind
(``acronym``: ``NTSB`` and ``National Transportation Safety Board``; ``surname``: ``Musk`` and ``Elon Musk``; ``containment``: ``Redwood`` and
``Redwood Research``). Each check already says under which keys a name is filed (``file_under``) and under which keys the names it could match are
filed (``look_under``). A ``ConceptMatchKey`` row is one such filing: the stream consumer of ``amplify/functions/entity-label-sync`` writes a row for
every key of every name of an accepted, current Concept (``sync_node``), and a create reads the rows under the keys its own name looks under
(``fuzzy_candidates``), then asks the same ``DuplicateFinder`` the operator lane asks. The cost of a create follows the few names that share a key, never
the size of the kind. A row left behind by a Concept that was since rejected or replaced is harmless: the Concepts found are read afresh and
``is_target`` filters them.

``matchKey`` is ``<kind>#<check>#<side>#<value>`` (``organization#acronym#short#ntsb``), with the tenant in front on a shared stack, like ``nameKey``.
"""
from __future__ import annotations

import hashlib
from collections.abc import Iterable
from typing import Any

from .entity_labels.keys import fold
from .entity_labels.lookup import current_nodes
from .knowledge_snapshot.entity_duplicates import CHECKS, DuplicateFinder, default_rules, is_target, names_of, read_name
from .knowledge_snapshot.keys import kind_key
from .tenant_knowledge_keys import global_key

MODEL = "ConceptMatchKey"
#: The rules the labels cannot answer (``same_name`` and ``leading_word`` are label lookups: ``concept_candidates.nodes_named``).
FUZZY_CHECKS = ("acronym", "surname", "containment")


def _lineage(node: Any) -> str:
    return str(node.get("lineageId") or node["id"])


def _checks(kind: str) -> list[str]:
    rules = default_rules()
    return list(dict.fromkeys(rule.check for rule in rules.rules if rule.check in FUZZY_CHECKS and (rule.kinds is None or kind in rule.kinds)))


def _key(kind: str, check: str, side: str, value: str, tenant_id: str | None) -> str:
    return global_key(f"{kind}#{check}#{side}#{value}", tenant_id)


def keys_of(node: Any, *, tenant_id: str | None = None) -> list[str]:
    """Every match key of an accepted, current Concept: the keys each of its names is filed under for each fuzzy rule of its kind. None for any other."""
    if not is_target(node):
        return []
    kind, rules = kind_key(node.get("nodeKind") or ""), default_rules()
    found: dict[str, None] = {}
    for text in names_of(node):
        name = read_name(text, rules)
        for check in _checks(kind):
            for side, value in CHECKS[check].file_under(name, rules):
                found[_key(kind, check, side, value, tenant_id)] = None
    return list(found)


def lookup_keys(kind: str, name: str, *, tenant_id: str | None = None) -> list[str]:
    """The keys under which the names that could match ``name`` are filed. The surname rule also needs every full name with the same last word (it fires only
    when exactly one has it), so a full name looks under its own surname's ``full`` key too."""
    kind, rules = kind_key(kind), default_rules()
    candidate = read_name(name, rules)
    found: dict[str, None] = {}
    for check in _checks(kind):
        for side, value in CHECKS[check].look_under(candidate, rules):
            found[_key(kind, check, side, value, tenant_id)] = None
    if "surname" in _checks(kind) and candidate.plain:
        found[_key(kind, "surname", "full", candidate.plain[-1], tenant_id)] = None
    return list(found)


def _distinct_key(kind: str, name: str, tenant_id: str | None) -> str:
    return global_key(f"{kind_key(kind)}#distinct#{fold(name)}", tenant_id)


def record_distinct(client: Any, kind: str, name: str, lineages: Iterable[str], *, now: str) -> int:
    """Remember that a caller said ``name`` is not the Concepts ``lineages`` (a near-duplicate warning that was answered): one ``distinct`` row under each, so
    a later create of the same name does not meet the same warning. Never read as a name's filing; ``sync_node`` leaves these rows alone."""
    tenant_id, key, written = getattr(client, "tenant_id", None), None, 0
    key = _distinct_key(kind, name, tenant_id)
    for lineage in dict.fromkeys(str(item) for item in lineages):
        row_id = _row_id(lineage, key)
        if row_id in {row["id"] for row in client.list_by_index("conceptMatchKeysByEntity", lineage)}:
            continue
        row = {"id": row_id, "tenantId": tenant_id, "entityId": lineage, "nodeKind": kind_key(kind), "matchKey": key, "createdAt": now, "updatedAt": now}
        client.create_record(MODEL, {field: value for field, value in row.items() if value is not None})
        written += 1
    return written


def _is_distinct(row: Any) -> bool:
    return "#distinct#" in str(row.get("matchKey") or "")


def _row_id(lineage: str, key: str) -> str:
    return f"{lineage}#{hashlib.sha256(key.encode('utf-8')).hexdigest()[:20]}"


def sync_node(client: Any, node: Any, *, now: str) -> dict[str, int]:
    """Bring the rows of one Concept to what its names say: ``created`` and ``deleted`` counts. Idempotent. A Concept that is not an accepted, current one has
    none (it was rejected, or is no longer a target of the duplicate check)."""
    tenant_id = getattr(client, "tenant_id", None)
    lineage = _lineage(node)
    kind = kind_key(node.get("nodeKind") or "")
    wanted = {_row_id(lineage, key): key for key in keys_of(node, tenant_id=tenant_id)}
    have = {row["id"] for row in client.list_by_index("conceptMatchKeysByEntity", lineage) if not _is_distinct(row)}
    counts = {"created": 0, "deleted": 0}
    for row_id, key in wanted.items():
        if row_id not in have:
            row = {"id": row_id, "tenantId": tenant_id, "entityId": lineage, "nodeKind": kind, "matchKey": key, "createdAt": now, "updatedAt": now}
            client.create_record(MODEL, {name: value for name, value in row.items() if value is not None})
            counts["created"] += 1
    for row_id in have - wanted.keys():
        client.delete_record(MODEL, row_id)
        counts["deleted"] += 1
    return counts


def remove_node(client: Any, node: Any) -> int:
    """Delete every row of a Concept that is gone."""
    rows = list(client.list_by_index("conceptMatchKeysByEntity", _lineage(node)))
    for row in rows:
        client.delete_record(MODEL, row["id"])
    return len(rows)


def fuzzy_candidates(client: Any, kind: str, names: Iterable[str]) -> list[dict]:
    """The accepted, current Concepts of ``kind`` that could be a fuzzy duplicate of any of ``names``: one query per key a name looks under, then one lineage
    read per Concept found. Give them to ``add_plan`` with the Concepts ``concept_candidates.clash_candidates`` finds."""
    tenant_id, wanted, names = getattr(client, "tenant_id", None), kind_key(kind), [str(name) for name in names]
    lineages: list[str] = []
    for name in names:
        for key in lookup_keys(wanted, str(name), tenant_id=tenant_id):
            lineages.extend(str(row["entityId"]) for row in client.list_by_index("conceptMatchKeysByKey", key))
    answered = {str(row["entityId"]) for name in names for row in client.list_by_index("conceptMatchKeysByKey", _distinct_key(wanted, str(name), tenant_id))}
    return [node for node in current_nodes(client, lineages).values() if is_target(node) and kind_key(node.get("nodeKind") or "") == wanted and _lineage(node) not in answered]


def find_fuzzy_duplicate(client: Any, kind: str, name: str):
    """The hit the operator lane would find for ``name``, from the indexes alone (``DuplicateFinder`` over ``fuzzy_candidates``)."""
    return DuplicateFinder(fuzzy_candidates(client, kind, [name])).find(kind, name)
