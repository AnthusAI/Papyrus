"""A site client that answers only the design-system index read: ``itemBySlug`` for the design-system lineage, with one current version or none.

The figure-guidance commands read that index to say whether the site stores a design system (PPY-f28b43). A test that runs one of them needs a client that
answers it, stored or none; any other read fails loudly.
"""
from __future__ import annotations

from papyrus_content.figures.records import KIND
from papyrus_content.guidelines.document import slug_for


class DesignSystemIndex:
    tenant_id = None

    def __init__(self, version: int | None = None):
        self.version = version
        self.reads: list[tuple[str, str]] = []

    def list_by_index(self, index: str, key: str) -> list[dict]:
        self.reads.append((index, key))
        if index != "itemBySlug" or key != slug_for(KIND):
            raise AssertionError(f"Unexpected read {index} {key}")
        if self.version is None:
            return []
        return [{"id": f"design-system-v{self.version}", "type": "doctrine", "status": "private", "versionState": "current", "versionNumber": self.version, "slug": key}]
