"""Everything the drafter has learned, and how each part is doing (PPY-e705a8, slice O5).

Two things teach the drafter: the examples people recorded (a Delivery with an active ``exampleState``, read through the sparse ``deliveriesByExample`` index) and the learned rules an admin
accepted (``learned_rules``, in force as rule files in the writing guidelines). Each is listed with who and when, and with its health: of the drafts written under it, how many went out
as the machine wrote them, how many a person changed, and how many have not gone out. Health is read from the stored Deliveries on demand and is never kept: the account's Deliveries are read
newest first through the account index and reading stops at the oldest start of anything listed, so it is bounded by how long the oldest item has been in force and by no number.

A draft was written under an example when its recorded inputs name the example's Delivery, and under a rule when the writing guideline version it recorded is one that held the rule's file
(the versions between the accept and the retire, from the rule's history).
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping

from . import delivery_text as dt
from .channel_announce import recorded_inputs
from .delivery_examples import ACTIVE, INDEX_BY_EXAMPLE, final_version, person_changed
from .learned_examples import partitions
from .learned_rules import ACCEPTED, RETIRE, RETIRED
from .records import SENT, json_list


@dataclass
class Health:
    drafts: int = 0
    sent_unedited: int = 0
    changed_by_a_person: int = 0
    not_sent: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {"drafts": self.drafts, "sentUnedited": self.sent_unedited, "changedByAPerson": self.changed_by_a_person, "notSent": self.not_sent}


@dataclass(frozen=True)
class Item:
    """One thing the drafter learned, with when it came into force and the test of whether a draft's recorded inputs read it."""
    id: str
    since: str
    reads: Callable[[Mapping[str, Any]], bool]


def example_rows(deliveries: Any, *, channel: str, kind: str) -> list[dict[str, Any]]:
    """Every active example for the channel and kind, newest first, through the sparse index. No budget: this is the list, not a draft."""
    streams = [deliveries.client.iterate_newest_first(INDEX_BY_EXAMPLE, key) for key in partitions(channel, kind)]
    return [dict(row) for row in heapq.merge(*streams, key=lambda row: str(row.get("exampleAt") or ""), reverse=True) if row.get("exampleState") == ACTIVE]


def example_item(row: Mapping[str, Any]) -> Item:
    return Item(row["id"], str(row.get("exampleAt") or ""), lambda inputs: row["id"] in (inputs.get("examples") or []))


def guideline_versions_with(rule: Mapping[str, Any]) -> tuple[int, int | None] | None:
    """The first writing guideline version that held the rule's file and the first one that no longer did (None while it is in force), from the rule's history. None for a rule never accepted."""
    accepted = next((entry for entry in rule["history"] if entry["state"] == ACCEPTED and entry.get("guidelineVersion") is not None), None)
    if accepted is None:
        return None
    retired = next((entry for entry in rule["history"] if entry["state"] == RETIRED and entry.get("guidelineVersion") is not None), None)
    return int(accepted["guidelineVersion"]), int(retired["guidelineVersion"]) if retired else None


def rule_item(rule: Mapping[str, Any]) -> Item | None:
    window = guideline_versions_with(rule)
    if window is None:
        return None
    first, after = window
    accepted_at = next(entry["at"] for entry in rule["history"] if entry["state"] == ACCEPTED)

    def reads(inputs: Mapping[str, Any]) -> bool:
        versions = [int(layer["versionNumber"]) for layer in inputs.get("guidelineLayers") or [] if layer.get("scope") == "publication" and layer.get("versionNumber") is not None]
        return any(first <= version and (after is None or version < after) for version in versions)

    return Item(rule["id"], accepted_at, reads)


def _outcome(row: Mapping[str, Any]) -> str:
    if row.get("state") != SENT:
        return "not_sent"
    final = final_version(row)
    entry = dt.entry_of(row, final) if final is not None else None
    return "changed" if person_changed(entry) else "unedited"


def drafts_under(deliveries: Any, *, channel: str, account_id: str, items: Iterable[Item]) -> dict[str, list[tuple[dict[str, Any], str]]]:
    """For each item, the account's drafts written under it with how each ended (``unedited``, ``changed`` or ``not_sent``), read newest first through the account index until the oldest item's
    start. A Delivery with no recorded inputs was written before drafts recorded what they read, and is under none."""
    items = list(items)
    found: dict[str, list[tuple[dict[str, Any], str]]] = {item.id: [] for item in items}
    if not items:
        return found
    oldest = min(item.since for item in items)
    for row in deliveries.for_account(channel, account_id):
        if str(row.get("createdAt") or "") < oldest:
            break
        inputs = recorded_inputs(row)
        if inputs is None:
            continue
        outcome = _outcome(row)
        for item in items:
            if str(row.get("createdAt") or "") >= item.since and item.reads(inputs):
                found[item.id].append((row, outcome))
    return found


def health_of(deliveries: Any, *, channel: str, account_id: str, items: Iterable[Item]) -> dict[str, Health]:
    """Each item's health: how its drafts ended."""
    health: dict[str, Health] = {}
    for identifier, drafts in drafts_under(deliveries, channel=channel, account_id=account_id, items=items).items():
        counted = health[identifier] = Health(drafts=len(drafts))
        for _, outcome in drafts:
            if outcome == "unedited":
                counted.sent_unedited += 1
            elif outcome == "changed":
                counted.changed_by_a_person += 1
            else:
                counted.not_sent += 1
    return health


def change_of(deliveries: Any, row: Mapping[str, Any], words_of: Callable[[str], str] = str.strip) -> tuple[str, str] | None:
    """What a person changed in a sent draft: the machine's version and the version that went out, or None when either's words are missing."""
    from .delivery_examples import machine_version

    final = final_version(row)
    machine = machine_version(row, final) if final is not None else None
    if final is None or machine is None:
        return None
    before, after = deliveries.files.get(row["id"], dt.version_file(machine)), deliveries.files.get(row["id"], dt.version_file(final))
    return (words_of(before), words_of(after)) if before is not None and after is not None else None


def recorded_by(row: Mapping[str, Any]) -> dict[str, Any]:
    line = next((entry for entry in reversed(json_list(row.get("history"))) if str(entry.get("note") or "").startswith("example recorded: active")), {})
    return {"by": line.get("by"), "at": line.get("at") or row.get("exampleAt")}


def overview(deliveries: Any, rules: Mapping[str, Mapping[str, Any]], *, channel: str, kind: str, account_id: str, reason_of: Callable[[Mapping[str, Any]], str | None]) -> dict[str, Any]:
    """``{examples, rules}``: each active example and each accepted or retired rule with who, when and its health."""
    rows = example_rows(deliveries, channel=channel, kind=kind)
    in_force = [rule for rule in rules.values() if rule["state"] in (ACCEPTED, RETIRED) and rule.get("change") != RETIRE and guideline_versions_with(rule) is not None]
    items = [example_item(row) for row in rows] + [item for item in (rule_item(rule) for rule in in_force) if item is not None]
    health = health_of(deliveries, channel=channel, account_id=account_id, items=items)
    return {
        "examples": [{"delivery": row["id"], "scope": row.get("exampleScope"), **recorded_by(row), "reason": reason_of(row), "health": health[row["id"]].as_dict()} for row in rows],
        "rules": [{"id": rule["id"], **({"narrows": rule["targets"]} if rule.get("targets") else {}), "state": rule["state"], "channel": rule["channel"], "guidance": rule["guidance"], "severity": rule["severity"],
                   "accepted": next(entry for entry in rule["history"] if entry["state"] == ACCEPTED), "retired": next((entry for entry in rule["history"] if entry["state"] == RETIRED), None),
                   "health": health[rule["id"]].as_dict()} for rule in in_force],
    }
