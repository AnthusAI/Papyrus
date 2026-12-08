"""The columns of one schedule row, shared by ``papyrus stories list-scheduled`` and the text of the schedule on ``stories show`` (docs/scheduled-publishing.md)."""

from __future__ import annotations

from typing import Any


def _when(entry: dict[str, Any]) -> str:
    return f"{entry.get('label') or entry.get('scheduledPublishAt')} ({entry.get('scheduledPublishAt')})" if entry.get("label") else str(entry.get("scheduledPublishAt"))


def schedule_line(entry: dict[str, Any]) -> list[str]:
    """The columns that describe one schedule, after ``stories <command> <verb> <lineage>``."""
    columns = [str(entry.get("title") or ""), f"version {entry.get('versionNumber')}", str(entry.get("state")), _when(entry), f"by {entry.get('scheduledBy') or 'unknown'}"]
    if entry.get("message"):
        columns.append(str(entry["message"]))
    return columns
