"""Account spacing plus optional publication-defined groups. The matcher reads raw
source fields; their names, values and meaning belong to the publication."""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from .link_reads import stories_of_announcement
from .records import RecordError

_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")


def _minutes(value: object) -> bool:
    # Keep the existing scalar semantics; bound new group windows to one year.
    return type(value) is int and 1 <= value <= 525600


def validate(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != {"minMinutes", "groups"} or not _minutes(value["minMinutes"]):
        raise ValueError("Grouped spacing needs minMinutes and groups.")
    groups = value["groups"]
    if not isinstance(groups, dict) or not 1 <= len(groups) <= 32:
        raise ValueError("Set between one and 32 pacing groups.")
    for name, group in groups.items():
        if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
            raise ValueError("Use a short identifier for each pacing group.")
        if not isinstance(group, dict) or set(group) != {"minutes", "sourceField", "sourceValue"} or not _minutes(group["minutes"]):
            raise ValueError(f"Pacing group {name} needs minutes, sourceField and sourceValue.")
        field, expected = group["sourceField"], group["sourceValue"]
        if not isinstance(field, str) or not _IDENTIFIER.fullmatch(field):
            raise ValueError(f"Pacing group {name} needs one source field name.")
        if not isinstance(expected, str) or not expected.strip() or len(expected) > 128:
            raise ValueError(f"Pacing group {name} needs one non-empty source field value.")
    return value


@dataclass(frozen=True)
class Pacing:
    minutes: int | None
    groups: Mapping[str, int] | None = None  # None: legacy mode; {}: classified, only the account limit applies.


def for_delivery(document: Mapping, channel: str, account: str, row: Mapping, client) -> Pacing:
    value = (document.get("spacing") or {}).get(f"{channel}#{account}")
    if not isinstance(value, dict):
        return Pacing(value)
    validate(value)
    links = stories_of_announcement(client, row["announcementId"])
    sources = [client.get_record("Item", link["objectId"]) if link.get("objectId") else None for link in links]
    if any(source is None for source in sources):
        raise RecordError("Cannot pace this announcement: a linked source version could not be read.")
    # A delivery can match multiple groups (e.g. section plus distribution tier).
    # If the source relation is not visible yet, conservatively apply every group
    # rather than bypassing a cooldown.
    groups = {
        name: group["minutes"]
        for name, group in value["groups"].items()
        if not sources or any(source.get(group["sourceField"]) == group["sourceValue"] for source in sources)
    }
    return Pacing(value["minMinutes"], groups)
